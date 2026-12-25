"""Accounting integration endpoints (Xero, QuickBooks Online).

Staff-only, tenant-scoped. Provides OAuth start/callback, disconnect, status,
and explicit push sync for contacts, invoices and payments.
"""

from __future__ import annotations

import secrets
from typing import TYPE_CHECKING, Annotated, Any

import structlog
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app import config
from app.accounting.crypto import encrypt_token
from app.accounting.errors import (
    AccountingConfigError,
    AccountingProviderError,
    AccountingSyncError,
)
from app.accounting.oauth import create_oauth_state, decode_oauth_state
from app.accounting.sync import AccountingSync, get_adapter
from app.database import get_db
from app.dependencies import ActiveUserDep, TenantDep  # noqa: TC001
from app.models import (
    AccountingContact,
    AccountingInvoice,
    AccountingPayment,
    AccountingProvider,
    Tenant,
)
from app.rls import set_tenant_in_session
from app.schemas import (
    AccountingAuthorizeRead,
    AccountingProviderRead,
    AccountingSyncResultRead,
)

if TYPE_CHECKING:
    from uuid import UUID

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
) -> AccountingProvider | None:
    result = await db.execute(
        select(AccountingProvider).where(
            AccountingProvider.tenant_id == tenant_id,
            AccountingProvider.provider == provider,
        )
    )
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
        token_payload=tokens.token_payload or {},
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
    """Push contacts, invoices and payments to the provider.

    Idempotent: existing mappings are reused, so repeated calls do not
    duplicate records in the accounting provider.
    """
    _require_configured(provider)
    await set_tenant_in_session(db, tenant.id)
    provider_row = await _get_provider(db, tenant.id, provider)
    if provider_row is None or provider_row.status != "connected":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="provider_not_connected",
        )

    sync = AccountingSync(db, tenant.id, provider_row)
    try:
        summary = await sync.sync_all()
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
                "created_at": row.created_at,
                "updated_at": row.updated_at,
            }
        )
    return out
