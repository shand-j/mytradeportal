"""Accounting sync orchestrator with provider-agnostic idempotency.

Pushes CRM contacts, invoices, line items and payments to the connected
accounting provider. Mapping tables record provider IDs so repeated syncs
never duplicate records.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any

import structlog
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.accounting.crypto import decrypt_token, encrypt_token, safe_token_payload
from app.accounting.errors import AccountingConfigError, AccountingProviderError
from app.accounting.xero import XeroAdapter
from app.models import (
    AccountingContact,
    AccountingInvoice,
    AccountingPayment,
    AccountingProvider,
    Contact,
    Invoice,
    Payment,
)
from app.rls import set_tenant_in_session

if TYPE_CHECKING:
    from uuid import UUID

    from sqlalchemy.ext.asyncio import AsyncSession

    from app.accounting.base import AccountingAdapter, TokenResponse

logger = structlog.get_logger("app.accounting.sync")


def get_adapter(provider: str) -> AccountingAdapter:
    """Return the adapter instance for the given provider key."""
    if provider == "xero":
        return XeroAdapter()
    if provider == "quickbooks":
        from app.accounting.quickbooks import QuickBooksAdapter

        return QuickBooksAdapter()
    raise AccountingConfigError(f"Unknown accounting provider: {provider}")


class AccountingSync:
    """Push-typed sync from MyTradePortal to an accounting provider."""

    def __init__(
        self,
        db: AsyncSession,
        tenant_id: UUID,
        provider: AccountingProvider,
    ) -> None:
        self.db = db
        self.tenant_id = tenant_id
        self.provider = provider
        self.adapter = get_adapter(provider.provider)

    async def ensure_access_token(self) -> str:
        """Return a non-expired access token, refreshing if necessary."""
        if (
            self.provider.access_token_expires_at
            and self.provider.access_token_expires_at > datetime.utcnow()
        ):
            return decrypt_token(self.provider.encrypted_access_token)
        refresh_token = self.provider.encrypted_refresh_token
        if not refresh_token:
            raise AccountingProviderError(
                "No refresh token available",
                provider=self.provider.provider,
            )
        tokens = await self.adapter.refresh_access_token(decrypt_token(refresh_token))
        await self._persist_tokens(tokens)
        return tokens.access_token

    async def sync_all(self) -> dict[str, Any]:
        """Sync all contacts, issued invoices and completed payments.

        Returns a structured summary and updates the provider row with the
        latest sync status.
        """
        await set_tenant_in_session(self.db, self.tenant_id)
        self.provider.last_sync_status = "in_progress"
        self.provider.last_sync_error = None
        await self.db.flush()

        summary: dict[str, Any] = {
            "contacts": {"created": 0, "skipped": 0, "errors": []},
            "invoices": {"created": 0, "skipped": 0, "errors": []},
            "payments": {"created": 0, "skipped": 0, "errors": []},
        }
        try:
            access_token = await self.ensure_access_token()
            await self._sync_contacts(access_token, summary["contacts"])
            await self._sync_invoices(access_token, summary["invoices"])
            await self._sync_payments(access_token, summary["payments"])
            has_errors = any(stats["errors"] for stats in summary.values())
            self.provider.last_sync_status = "partial" if has_errors else "ok"
            self.provider.last_sync_error = _format_partial_error(summary) if has_errors else None
        except Exception as exc:
            status = "error"
            error = str(exc)
            self.provider.last_sync_status = status
            self.provider.last_sync_error = error
            self.provider.last_sync_at = datetime.utcnow()
            await self.db.flush()
            try:
                engine = self.db.get_bind()
                await _persist_sync_status(
                    engine, self.tenant_id, self.provider.provider, status, error
                )
            except Exception as persist_exc:
                logger.warning(
                    "accounting_sync_status_persist_failed",
                    tenant_id=str(self.tenant_id),
                    provider=self.provider.provider,
                    error=str(persist_exc),
                )
            logger.exception(
                "accounting_sync_failed",
                tenant_id=str(self.tenant_id),
                provider=self.provider.provider,
                error=error,
            )
            raise
        finally:
            if self.provider.last_sync_at is None:
                self.provider.last_sync_at = datetime.utcnow()
            await self.db.flush()
        return summary

    async def _sync_contacts(self, access_token: str, stats: dict[str, Any]) -> None:
        result = await self.db.execute(
            select(Contact).where(
                Contact.tenant_id == self.tenant_id,
                Contact.is_blocked.is_(False),
            )
        )
        provider_account_id = self.provider.provider_account_id
        assert provider_account_id is not None
        for contact in result.scalars().all():
            assert isinstance(contact, Contact)
            try:
                mapping = await _get_or_create_mapping(
                    self.db,
                    self.tenant_id,
                    self.provider.provider,
                    AccountingContact,
                    "contact_id",
                    contact.id,
                )
                if mapping.provider_id:
                    stats["skipped"] += 1
                    continue
                upsert = await self.adapter.upsert_contact(
                    access_token,
                    provider_account_id,
                    contact,
                )
                mapping.provider_id = upsert.provider_id
                stats["created"] += 1
            except Exception as exc:
                stats["errors"].append({"contact_id": str(contact.id), "error": str(exc)})
                logger.warning(
                    "accounting_sync_contact_failed",
                    tenant_id=str(self.tenant_id),
                    contact_id=str(contact.id),
                    error=str(exc),
                )

    async def _sync_invoices(self, access_token: str, stats: dict[str, Any]) -> None:
        provider_account_id = self.provider.provider_account_id
        assert provider_account_id is not None
        result = await self.db.execute(
            select(Invoice)
            .options(selectinload(Invoice.line_items))
            .where(
                Invoice.tenant_id == self.tenant_id,
                Invoice.status.in_(["sent", "paid"]),
            )
        )
        for invoice in result.scalars().all():
            assert isinstance(invoice, Invoice)
            try:
                contact_mapping = await self._require_mapping(
                    AccountingContact,
                    "contact_id",
                    invoice.contact_id,
                )
                mapping = await _get_or_create_mapping(
                    self.db,
                    self.tenant_id,
                    self.provider.provider,
                    AccountingInvoice,
                    "invoice_id",
                    invoice.id,
                )
                if mapping.provider_id:
                    stats["skipped"] += 1
                    continue
                upsert = await self.adapter.upsert_invoice(
                    access_token,
                    provider_account_id,
                    invoice,
                    invoice.line_items,
                    contact_mapping.provider_id,
                )
                mapping.provider_id = upsert.provider_id
                stats["created"] += 1
            except Exception as exc:
                stats["errors"].append({"invoice_id": str(invoice.id), "error": str(exc)})
                logger.warning(
                    "accounting_sync_invoice_failed",
                    tenant_id=str(self.tenant_id),
                    invoice_id=str(invoice.id),
                    error=str(exc),
                )

    async def _sync_payments(self, access_token: str, stats: dict[str, Any]) -> None:
        provider_account_id = self.provider.provider_account_id
        assert provider_account_id is not None
        result = await self.db.execute(
            select(Payment).where(
                Payment.tenant_id == self.tenant_id,
                Payment.status == "completed",
            )
        )
        for payment in result.scalars().all():
            assert isinstance(payment, Payment)
            try:
                invoice_mapping = await self._require_mapping(
                    AccountingInvoice,
                    "invoice_id",
                    payment.invoice_id,
                )
                invoice = await self.db.get(Invoice, payment.invoice_id)
                contact_mapping = (
                    await self._require_mapping(
                        AccountingContact,
                        "contact_id",
                        invoice.contact_id,
                    )
                    if invoice is not None
                    else None
                )
                mapping = await _get_or_create_mapping(
                    self.db,
                    self.tenant_id,
                    self.provider.provider,
                    AccountingPayment,
                    "payment_id",
                    payment.id,
                )
                if mapping.provider_id:
                    stats["skipped"] += 1
                    continue
                upsert = await self.adapter.upsert_payment(
                    access_token,
                    provider_account_id,
                    payment,
                    invoice_mapping.provider_id,
                    contact_mapping.provider_id if contact_mapping is not None else None,
                )
                mapping.provider_id = upsert.provider_id
                stats["created"] += 1
            except Exception as exc:
                stats["errors"].append({"payment_id": str(payment.id), "error": str(exc)})
                logger.warning(
                    "accounting_sync_payment_failed",
                    tenant_id=str(self.tenant_id),
                    payment_id=str(payment.id),
                    error=str(exc),
                )

    async def _require_mapping(
        self,
        model: Any,
        local_column: str,
        local_id: UUID,
    ) -> Any:
        mapping = await _get_or_create_mapping(
            self.db,
            self.tenant_id,
            self.provider.provider,
            model,
            local_column,
            local_id,
        )
        if not mapping.provider_id:
            raise AccountingProviderError(
                f"{model.__name__} has not been synced yet",
                provider=self.provider.provider,
            )
        return mapping

    async def _persist_tokens(self, tokens: TokenResponse) -> None:
        self.provider.encrypted_access_token = encrypt_token(tokens.access_token)
        if tokens.refresh_token:
            self.provider.encrypted_refresh_token = encrypt_token(tokens.refresh_token)
        self.provider.access_token_expires_at = datetime.utcnow().replace(
            microsecond=0
        ) + timedelta(seconds=tokens.expires_in)
        self.provider.scope = tokens.scope
        if tokens.provider_account_id:
            self.provider.provider_account_id = tokens.provider_account_id
        if tokens.provider_account_name:
            self.provider.provider_account_name = tokens.provider_account_name
        provider_metadata = safe_token_payload(tokens.token_payload)
        provider_metadata.update(
            {
                key: value
                for key, value in self.provider.token_payload.items()
                if key.startswith("payment_account_")
            }
        )
        self.provider.token_payload = provider_metadata
        await self.db.flush()


async def _get_or_create_mapping(
    db: AsyncSession,
    tenant_id: UUID,
    provider: str,
    model: Any,
    local_column: str,
    local_id: UUID,
) -> Any:
    result = await db.execute(
        select(model).where(
            model.tenant_id == tenant_id,
            model.provider == provider,
            getattr(model, local_column) == local_id,
        )
    )
    mapping = result.scalar_one_or_none()
    if mapping is None:
        mapping = model(
            tenant_id=tenant_id,
            provider=provider,
            **{local_column: local_id},
        )
        db.add(mapping)
        await db.flush()
    return mapping


def _format_partial_error(summary: dict[str, Any]) -> str:
    parts = [f"{kind}: {len(stats['errors'])} error(s)" for kind, stats in summary.items()]
    return "; ".join(parts)


async def _persist_sync_status(
    engine: Any,
    tenant_id: UUID,
    provider: str,
    status: str,
    error: str | None,
) -> None:
    """Persist sync status in an independent transaction.

    The caller's session may roll back (e.g. the endpoint returns an error),
    but the last-sync status must survive so staff can see what went wrong.
    """
    from sqlalchemy.ext.asyncio import AsyncSession

    async with AsyncSession(engine) as new_db, new_db.begin():
        row = await new_db.scalar(
            select(AccountingProvider).where(
                AccountingProvider.tenant_id == tenant_id,
                AccountingProvider.provider == provider,
            )
        )
        if row is not None:
            row.last_sync_status = status
            row.last_sync_error = error
            row.last_sync_at = datetime.utcnow()
