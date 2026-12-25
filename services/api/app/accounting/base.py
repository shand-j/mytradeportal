"""Provider-neutral accounting adapter interface."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from uuid import UUID

    from app.models import Contact, Invoice, InvoiceLineItem, Payment


@dataclass
class TokenResponse:
    """Normalised OAuth token response from any accounting provider."""

    access_token: str
    refresh_token: str | None
    expires_in: int
    scope: str
    provider_account_id: str
    provider_account_name: str | None = None
    token_payload: dict[str, object] | None = None


@dataclass
class UpsertResult:
    """Result of upserting an entity to a provider."""

    provider_id: str
    payload: dict[str, object] | None = None


class AccountingAdapter(Protocol):
    """Interface implemented by Xero and QuickBooks Online adapters."""

    provider: str

    async def get_authorization_url(
        self,
        tenant_id: UUID,
        state: str,
    ) -> str:
        """Return the provider OAuth authorization URL for this tenant."""
        ...

    async def exchange_code(
        self,
        code: str,
        redirect_uri: str,
        realm_id: str | None = None,
    ) -> TokenResponse:
        """Exchange an OAuth authorization code for tokens.

        ``realm_id`` is QuickBooks-specific; Xero ignores it and discovers the
        organisation via the token's connections.
        """
        ...

    async def refresh_access_token(self, refresh_token: str) -> TokenResponse:
        """Refresh a stale access token."""
        ...

    async def upsert_contact(
        self,
        access_token: str,
        provider_account_id: str,
        contact: Contact,
    ) -> UpsertResult:
        """Create or update a contact in the provider and return its provider ID."""
        ...

    async def upsert_invoice(
        self,
        access_token: str,
        provider_account_id: str,
        invoice: Invoice,
        line_items: list[InvoiceLineItem],
        provider_contact_id: str,
    ) -> UpsertResult:
        """Create or update an invoice in the provider and return its provider ID."""
        ...

    async def upsert_payment(
        self,
        access_token: str,
        provider_account_id: str,
        payment: Payment,
        provider_invoice_id: str,
        provider_customer_id: str | None = None,
    ) -> UpsertResult:
        """Create or update a payment in the provider and return its provider ID."""
        ...
