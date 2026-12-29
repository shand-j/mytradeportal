"""Accounting integration endpoints (Xero, QuickBooks Online).

Staff-only, tenant-scoped. Xero performs conflict-aware two-way reconciliation;
QuickBooks retains its existing outbound adapter until its two-way rollout.
"""

from __future__ import annotations

import secrets
from typing import Annotated, Any
from uuid import UUID  # noqa: TC003

import structlog
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app import config
from app.accounting.crypto import encrypt_token, safe_token_payload
from app.accounting.errors import (
    AccountingConfigError,
    AccountingProviderError,
    AccountingSyncError,
)
from app.accounting.oauth import create_oauth_state, decode_oauth_state
from app.accounting.sync import AccountingSync, get_adapter
from app.accounting.xero import XeroAdapter
from app.accounting.xero_sync import XeroSync
from app.database import get_db
from app.dependencies import ActiveUserDep, TenantDep  # noqa: TC001
from app.models import (
    AccountingContact,
    AccountingInvoice,
    AccountingPayment,
    AccountingProvider,
    AccountingSupplierInvoice,
    Tenant,
)
from app.rls import set_tenant_in_session
from app.schemas import (
    AccountingAuthorizeRead,
    AccountingConflictResolve,
    AccountingPaymentAccountRead,
    AccountingPaymentAccountUpdate,
    AccountingProviderRead,
    AccountingSyncResultRead,
)

router = APIRouter(prefix="/accounting", tags=["Accounting"])
logger = structlog.get_logger("api.accounting")
DbDep = Annotated[AsyncSession, Depends(get_db)]

_PROVIDER_CONFIG: dict[str, dict[str, str]] = {
    "xero": {
        "client_id": config.XERO_CLIENT_ID,
        "client_secret": config.XERO_CLIENT_SECRET,
        "redirect_uri": config.XERO_REDIRECT_URI,
    },
    "quickbooks": {
        "client_id": config.QUICKBOOKS_CLIENT_ID,
        "client_secret": config.QUICKBOOKS_CLIENT_SECRET,
        "redirect_uri": config.QUICKBOOKS_REDIRECT_URI,
    },
}


def _provider_configured(provider: str) -> bool:
    cfg = _PROVIDER_CONFIG.get(provider, {})
    return bool(cfg.get("client_id") and cfg.get("client_secret"))


def _require_configured(provider: str) -> None:
    if provider not in _PROVIDER_CONFIG:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unknown accounting provider: {provider}",
        )
    if not _provider_configured(provider):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="provider_not_configured",
        )


async def _get_provider(
    db: AsyncSession,
    tenant_id: UUID,
    provider: str,
    lock: bool = False,
) -> AccountingProvider | None:
    query = select(AccountingProvider).where(
        AccountingProvider.tenant_id == tenant_id,
        AccountingProvider.provider == provider,
    )
    if lock:
        query = query.with_for_update()
    result = await db.execute(query)
    return result.scalar_one_or_none()


def _provider_read(
    provider: AccountingProvider | None, provider_name: str
) -> AccountingProviderRead:
    if provider is None:
        return AccountingProviderRead(
            provider=provider_name,
            status="disconnected",
            connected=False,
            provider_account_id=None,
            provider_account_name=None,
            scope=None,
            last_sync_at=None,
            last_sync_status=None,
            last_sync_error=None,
        )
    return AccountingProviderRead(
        provider=provider.provider,
        status=provider.status,
        connected=provider.status == "connected",
        provider_account_id=provider.provider_account_id,
        provider_account_name=provider.provider_account_name,
        scope=provider.scope,
        last_sync_at=provider.last_sync_at,
        last_sync_status=provider.last_sync_status,
        last_sync_error=provider.last_sync_error,
        payment_account_id=provider.token_payload.get("payment_account_id"),
        payment_account_code=provider.token_payload.get("payment_account_code"),
        payment_account_name=provider.token_payload.get("payment_account_name"),
    )


@router.get("/providers")
async def list_providers(
    tenant: TenantDep,
    db: DbDep,
) -> list[AccountingProviderRead]:
    """List configured accounting providers and the tenant's connection status."""
    await set_tenant_in_session(db, tenant.id)
    providers = ["xero", "quickbooks"]
    statuses: list[AccountingProviderRead] = []
    for name in providers:
        provider = await _get_provider(db, tenant.id, name)
        statuses.append(_provider_read(provider, name))
    return statuses


@router.get("/{provider}/authorize")
async def authorize(
    provider: str,
    tenant: TenantDep,
) -> AccountingAuthorizeRead:
    """Return the provider's OAuth authorization URL and signed state token."""
    _require_configured(provider)
    nonce = secrets.token_urlsafe(16)
    state = create_oauth_state(provider, tenant.id, nonce)
    adapter = get_adapter(provider)
    url = await adapter.get_authorization_url(tenant.id, state)
    return AccountingAuthorizeRead(authorization_url=url, state=state)


@router.get("/{provider}/callback")
async def callback(
    provider: str,
    code: str,
    state: str,
    db: DbDep,
    realm_id: Annotated[str | None, Query(alias="realmId")] = None,
) -> AccountingProviderRead:
    """OAuth callback: exchange the code, validate state, and store tokens."""
    _require_configured(provider)
    try:
        decoded = decode_oauth_state(state)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="invalid_oauth_state",
        ) from exc
    if decoded.provider != provider:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="provider_mismatch",
        )

    await set_tenant_in_session(db, decoded.tenant_id)
    tenant = await db.get(Tenant, decoded.tenant_id)
    if tenant is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Tenant not found",
        )

    adapter = get_adapter(provider)
    redirect_uri = _PROVIDER_CONFIG[provider]["redirect_uri"]
    try:
        tokens = await adapter.exchange_code(code, redirect_uri, realm_id=realm_id)
    except AccountingConfigError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="provider_not_configured",
        ) from exc
    except AccountingProviderError as exc:
        logger.error(
            "accounting_callback_failed",
            tenant_id=str(decoded.tenant_id),
            provider=provider,
            status_code=exc.status_code,
            error=str(exc),
        )
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="provider_callback_failed",
        ) from exc

    existing = await _get_provider(db, tenant.id, provider)
    if existing is not None:
        if existing.provider_account_id != tokens.provider_account_id:
            for model, _ in _MAPPING_MODELS.values():
                await db.execute(
                    delete(model).where(
                        model.tenant_id == tenant.id,
                        model.provider == provider,
                    )
                )
        await db.delete(existing)
        await db.flush()

    from datetime import datetime, timedelta

    provider_row = AccountingProvider(
        tenant_id=tenant.id,
        provider=provider,
        status="connected",
        encrypted_access_token=encrypt_token(tokens.access_token),
        encrypted_refresh_token=encrypt_token(tokens.refresh_token)
        if tokens.refresh_token
        else None,
        access_token_expires_at=datetime.utcnow() + timedelta(seconds=tokens.expires_in),
        provider_account_id=tokens.provider_account_id,
        provider_account_name=tokens.provider_account_name,
        scope=tokens.scope,
        token_payload=safe_token_payload(tokens.token_payload),
    )
    db.add(provider_row)
    await db.commit()
    return _provider_read(provider_row, provider)


@router.post("/{provider}/disconnect")
async def disconnect(
    provider: str,
    tenant: TenantDep,
    current_user: ActiveUserDep,
    db: DbDep,
) -> AccountingProviderRead:
    """Disconnect the tenant from the provider and delete stored tokens."""
    _require_configured(provider)
    await set_tenant_in_session(db, tenant.id)
    existing = await _get_provider(db, tenant.id, provider)
    if existing is not None:
        await db.delete(existing)
        await db.commit()
    return _provider_read(None, provider)


@router.get("/{provider}/status")
async def provider_status(
    provider: str,
    tenant: TenantDep,
    db: DbDep,
) -> AccountingProviderRead:
    """Connection status and last sync summary for the provider."""
    _require_configured(provider)
    await set_tenant_in_session(db, tenant.id)
    existing = await _get_provider(db, tenant.id, provider)
    return _provider_read(existing, provider)


@router.post("/{provider}/sync")
async def sync(
    provider: str,
    tenant: TenantDep,
    current_user: ActiveUserDep,
    db: DbDep,
) -> AccountingSyncResultRead:
    """Reconcile both systems without duplicating records or hiding conflicts."""
    _require_configured(provider)
    await set_tenant_in_session(db, tenant.id)
    provider_row = await _get_provider(db, tenant.id, provider, lock=True)
    if provider_row is None or provider_row.status != "connected":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="provider_not_connected",
        )

    sync_engine: AccountingSync | XeroSync
    sync_engine = (
        XeroSync(db, tenant.id, provider_row)
        if provider == "xero"
        else AccountingSync(db, tenant.id, provider_row)
    )
    try:
        summary = await sync_engine.sync_all()
    except AccountingSyncError as exc:
        logger.error(
            "accounting_sync_failed",
            tenant_id=str(tenant.id),
            provider=provider,
            error=str(exc),
        )
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="provider_sync_failed",
        ) from exc
    except Exception as exc:
        logger.exception(
            "accounting_sync_unexpected_error",
            tenant_id=str(tenant.id),
            provider=provider,
        )
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="provider_sync_failed",
        ) from exc

    return AccountingSyncResultRead(
        status=provider_row.last_sync_status or "ok",
        provider=provider,
        summary=summary,
        last_sync_at=provider_row.last_sync_at,
        last_sync_error=provider_row.last_sync_error,
    )


@router.get("/{provider}/mappings/{kind}")
async def list_mappings(
    provider: str,
    kind: str,
    tenant: TenantDep,
    db: DbDep,
) -> list[dict[str, Any]]:
    """List provider ID mappings for a resource kind (contacts/invoices/payments)."""
    _require_configured(provider)
    await set_tenant_in_session(db, tenant.id)
    model_map: dict[str, Any] = {
        "contacts": AccountingContact,
        "invoices": AccountingInvoice,
        "payments": AccountingPayment,
        "supplier_invoices": AccountingSupplierInvoice,
    }
    model = model_map.get(kind)
    if model is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unknown mapping kind: {kind}",
        )
    local_column = {
        "contacts": "contact_id",
        "invoices": "invoice_id",
        "payments": "payment_id",
        "supplier_invoices": "supplier_invoice_id",
    }[kind]
    result = await db.execute(
        select(model).where(
            model.tenant_id == tenant.id,
            model.provider == provider,
        )
    )
    out: list[dict[str, Any]] = []
    for row in result.scalars().all():
        out.append(
            {
                "id": row.id,
                "tenant_id": row.tenant_id,
                "provider": row.provider,
                "local_id": getattr(row, local_column),
                "provider_id": row.provider_id,
                "sync_status": row.sync_state.get("status", "synced"),
                "sync_error": row.sync_state.get("last_error"),
                "created_at": row.created_at,
                "updated_at": row.updated_at,
            }
        )
    return out


@router.get("/{provider}/payment-accounts")
async def list_payment_accounts(
    provider: str,
    tenant: TenantDep,
    db: DbDep,
) -> list[AccountingPaymentAccountRead]:
    """List active Xero bank/payment-enabled accounts for staff selection."""
    if provider != "xero":
        raise HTTPException(status_code=400, detail="payment_accounts_not_supported")
    _require_configured(provider)
    await set_tenant_in_session(db, tenant.id)
    provider_row = await _get_provider(db, tenant.id, provider)
    if provider_row is None or provider_row.status != "connected":
        raise HTTPException(status_code=409, detail="provider_not_connected")
    token = await AccountingSync(db, tenant.id, provider_row).ensure_access_token()
    if not provider_row.provider_account_id:
        raise HTTPException(status_code=409, detail="provider_account_missing")
    accounts = await XeroAdapter().list_payment_accounts(token, provider_row.provider_account_id)
    return [AccountingPaymentAccountRead.model_validate(account) for account in accounts]


@router.patch("/{provider}/payment-account")
async def select_payment_account(
    provider: str,
    data: AccountingPaymentAccountUpdate,
    tenant: TenantDep,
    current_user: ActiveUserDep,
    db: DbDep,
) -> AccountingProviderRead:
    """Persist a validated payment account; never assume Xero's common 090 code."""
    if provider != "xero":
        raise HTTPException(status_code=400, detail="payment_accounts_not_supported")
    _require_configured(provider)
    await set_tenant_in_session(db, tenant.id)
    provider_row = await _get_provider(db, tenant.id, provider)
    if provider_row is None or provider_row.status != "connected":
        raise HTTPException(status_code=409, detail="provider_not_connected")
    if not provider_row.provider_account_id:
        raise HTTPException(status_code=409, detail="provider_account_missing")
    token = await AccountingSync(db, tenant.id, provider_row).ensure_access_token()
    accounts = await XeroAdapter().list_payment_accounts(token, provider_row.provider_account_id)
    selected = next(
        (
            account
            for account in accounts
            if account["id"] == data.account_id
            or (data.account_code is not None and account.get("code") == data.account_code)
        ),
        None,
    )
    if selected is None:
        raise HTTPException(status_code=400, detail="invalid_payment_account")
    metadata = dict(provider_row.token_payload)
    metadata.update(
        payment_account_id=selected["id"],
        payment_account_code=selected.get("code"),
        payment_account_name=selected["name"],
    )
    provider_row.token_payload = metadata
    await db.flush()
    return _provider_read(provider_row, provider)


_MAPPING_MODELS: dict[str, tuple[Any, str]] = {
    "contacts": (AccountingContact, "contact_id"),
    "invoices": (AccountingInvoice, "invoice_id"),
    "payments": (AccountingPayment, "payment_id"),
    "supplier_invoices": (AccountingSupplierInvoice, "supplier_invoice_id"),
}


@router.get("/{provider}/conflicts")
async def list_sync_conflicts(
    provider: str,
    tenant: TenantDep,
    db: DbDep,
) -> list[dict[str, Any]]:
    """Return every record requiring an explicit local/remote decision."""
    _require_configured(provider)
    await set_tenant_in_session(db, tenant.id)
    output: list[dict[str, Any]] = []
    for kind, (model, local_column) in _MAPPING_MODELS.items():
        rows = await db.execute(
            select(model).where(model.tenant_id == tenant.id, model.provider == provider)
        )
        for row in rows.scalars().all():
            state = row.sync_state or {}
            if state.get("status") != "conflict":
                continue
            output.append(
                {
                    "id": row.id,
                    "kind": kind,
                    "local_id": getattr(row, local_column),
                    "provider_id": row.provider_id,
                    "sync_status": "conflict",
                    "sync_error": state.get("last_error"),
                    "updated_at": row.updated_at,
                }
            )
    return output


@router.post("/{provider}/conflicts/{kind}/{mapping_id}/resolve")
async def resolve_sync_conflict(
    provider: str,
    kind: str,
    mapping_id: UUID,
    data: AccountingConflictResolve,
    tenant: TenantDep,
    current_user: ActiveUserDep,
    db: DbDep,
) -> dict[str, str]:
    """Keep the selected version, with remote applied now and local pushed next sync."""
    if provider != "xero":
        raise HTTPException(status_code=400, detail="two_way_sync_not_supported")
    _require_configured(provider)
    await set_tenant_in_session(db, tenant.id)
    provider_row = await _get_provider(db, tenant.id, provider, lock=True)
    if provider_row is None or provider_row.status != "connected":
        raise HTTPException(status_code=409, detail="provider_not_connected")
    model_column = _MAPPING_MODELS.get(kind)
    if model_column is None:
        raise HTTPException(status_code=400, detail="unknown_mapping_kind")
    model, _ = model_column
    mapping = await db.scalar(
        select(model).where(
            model.id == mapping_id,
            model.tenant_id == tenant.id,
            model.provider == provider,
        )
    )
    if mapping is None:
        raise HTTPException(status_code=404, detail="Mapping not found")
    if (mapping.sync_state or {}).get("status") != "conflict":
        raise HTTPException(status_code=409, detail="mapping_not_in_conflict")
    if data.direction == "remote":
        try:
            await XeroSync(db, tenant.id, provider_row).apply_remote_resolution(kind, mapping)
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return {"status": "resolved_remote"}
    state = dict(mapping.sync_state or {})
    state.update(status="pending", last_error=None)
    mapping.sync_state = state
    await db.flush()
    return {"status": "resolved_local_pending_sync"}
