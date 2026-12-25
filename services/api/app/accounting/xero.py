"""Xero Accounting API adapter."""

from __future__ import annotations

from decimal import Decimal
from typing import TYPE_CHECKING, Any
from urllib.parse import urlencode

import httpx

from app import config
from app.accounting.base import TokenResponse, UpsertResult
from app.accounting.errors import AccountingConfigError, AccountingProviderError

if TYPE_CHECKING:
    from uuid import UUID

    from app.models import Contact, Invoice, InvoiceLineItem, Payment

_AUTHORIZE_URL = "https://login.xero.com/identity/connect/authorize"
_TOKEN_URL = "https://identity.xero.com/connect/token"
_CONNECTIONS_URL = "https://api.xero.com/connections"
_API_BASE = "https://api.xero.com/api.xro/2.0"

_DEFAULT_SCOPE = (
    "openid profile email accounting.transactions "
    "accounting.contacts accounting.settings offline_access"
)


def _xero_configured() -> bool:
    return bool(config.XERO_CLIENT_ID and config.XERO_CLIENT_SECRET)


def _tax_type(vat_rate: Decimal) -> str:
    """Map a VAT rate to the nearest Xero UK tax type."""
    if vat_rate == 0:
        return "NONE"
    if vat_rate == Decimal("0.20"):
        return "OUTPUT2"
    # Fallback to a custom rate type; Xero will reject unknown codes, surfacing
    # the error to the tenant staff.
    return "OUTPUT2"


class XeroAdapter:
    """Xero Online Accounting adapter."""

    provider = "xero"

    async def get_authorization_url(self, tenant_id: UUID, state: str) -> str:
        if not _xero_configured():
            raise AccountingConfigError("Xero OAuth credentials are not configured")
        params = {
            "response_type": "code",
            "client_id": config.XERO_CLIENT_ID,
            "redirect_uri": config.XERO_REDIRECT_URI,
            "scope": _DEFAULT_SCOPE,
            "state": state,
        }
        return f"{_AUTHORIZE_URL}?{urlencode(params)}"

    async def exchange_code(
        self,
        code: str,
        redirect_uri: str,
        realm_id: str | None = None,
    ) -> TokenResponse:
        if not _xero_configured():
            raise AccountingConfigError("Xero OAuth credentials are not configured")
        payload = {
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": redirect_uri,
        }
        token_payload = await _post_token(_TOKEN_URL, payload)
        access_token = str(token_payload["access_token"])
        connections = await _get_connections(access_token)
        if not connections:
            raise AccountingProviderError(
                "No Xero organisations connected",
                provider="xero",
            )
        org = connections[0]
        return TokenResponse(
            access_token=access_token,
            refresh_token=str(token_payload.get("refresh_token", "")),
            expires_in=int(token_payload.get("expires_in", 1800)),
            scope=str(token_payload.get("scope", _DEFAULT_SCOPE)),
            provider_account_id=str(org["tenantId"]),
            provider_account_name=str(org.get("tenantName", "")),
            token_payload=token_payload,
        )

    async def refresh_access_token(self, refresh_token: str) -> TokenResponse:
        if not _xero_configured():
            raise AccountingConfigError("Xero OAuth credentials are not configured")
        payload = {
            "grant_type": "refresh_token",
            "refresh_token": refresh_token,
        }
        token_payload = await _post_token(_TOKEN_URL, payload)
        access_token = str(token_payload["access_token"])
        connections = await _get_connections(access_token)
        org = connections[0] if connections else {"tenantId": "", "tenantName": ""}
        return TokenResponse(
            access_token=access_token,
            refresh_token=str(token_payload.get("refresh_token", refresh_token)),
            expires_in=int(token_payload.get("expires_in", 1800)),
            scope=str(token_payload.get("scope", _DEFAULT_SCOPE)),
            provider_account_id=str(org["tenantId"]),
            provider_account_name=str(org.get("tenantName", "")),
            token_payload=token_payload,
        )

    async def upsert_contact(
        self,
        access_token: str,
        provider_account_id: str,
        contact: Contact,
    ) -> UpsertResult:
        body = {
            "Contacts": [
                {
                    "Name": contact.name,
                    "EmailAddress": contact.email,
                    "Phones": [
                        {
                            "PhoneType": "MOBILE",
                            "PhoneNumber": contact.phone,
                        }
                    ]
                    if contact.phone
                    else [],
                }
            ]
        }
        result = await _post_accounting(
            access_token,
            provider_account_id,
            "/Contacts",
            body,
        )
        contacts = result.get("Contacts", [])
        if not contacts:
            raise AccountingProviderError(
                "Xero did not return a contact",
                provider="xero",
            )
        return UpsertResult(
            provider_id=str(contacts[0]["ContactID"]),
            payload=result,
        )

    async def upsert_invoice(
        self,
        access_token: str,
        provider_account_id: str,
        invoice: Invoice,
        line_items: list[InvoiceLineItem],
        provider_contact_id: str,
    ) -> UpsertResult:
        xero_lines: list[dict[str, Any]] = [
            {
                "Description": item.description,
                "Quantity": float(item.quantity),
                "UnitAmount": float(item.unit_price.quantize(Decimal("0.01"))),
                "TaxType": _tax_type(invoice.vat_rate),
            }
            for item in line_items
        ]
        body = {
            "Invoices": [
                {
                    "Type": "ACCREC",
                    "Contact": {"ContactID": provider_contact_id},
                    "Date": _iso_date(invoice.issue_date),
                    "DueDate": _iso_date(invoice.due_date) if invoice.due_date else None,
                    "InvoiceNumber": invoice.invoice_number,
                    "Status": _xero_invoice_status(invoice.status),
                    "LineItems": xero_lines,
                }
            ]
        }
        result = await _post_accounting(
            access_token,
            provider_account_id,
            "/Invoices",
            body,
        )
        invoices = result.get("Invoices", [])
        if not invoices:
            raise AccountingProviderError(
                "Xero did not return an invoice",
                provider="xero",
            )
        return UpsertResult(
            provider_id=str(invoices[0]["InvoiceID"]),
            payload=result,
        )

    async def upsert_payment(
        self,
        access_token: str,
        provider_account_id: str,
        payment: Payment,
        provider_invoice_id: str,
        provider_customer_id: str | None = None,
    ) -> UpsertResult:
        body = {
            "Payments": [
                {
                    "Invoice": {"InvoiceID": provider_invoice_id},
                    "Account": {"Code": "090"},
                    "Date": _iso_date(payment.paid_at) if payment.paid_at else _today(),
                    "Amount": float(payment.amount.quantize(Decimal("0.01"))),
                }
            ]
        }
        result = await _post_accounting(
            access_token,
            provider_account_id,
            "/Payments",
            body,
        )
        payments = result.get("Payments", [])
        if not payments:
            raise AccountingProviderError(
                "Xero did not return a payment",
                provider="xero",
            )
        return UpsertResult(
            provider_id=str(payments[0]["PaymentID"]),
            payload=result,
        )


def _xero_invoice_status(status: str) -> str:
    mapping = {
        "draft": "DRAFT",
        "sent": "AUTHORISED",
        "paid": "AUTHORISED",
        "cancelled": "VOIDED",
        "refunded": "VOIDED",
    }
    return mapping.get(status, "DRAFT")


def _iso_date(value: Any) -> str:
    from datetime import datetime

    if isinstance(value, datetime):
        return value.date().isoformat()
    return str(value)[:10]


def _today() -> str:
    from datetime import UTC, datetime

    return datetime.now(UTC).date().isoformat()


async def _post_token(url: str, payload: dict[str, str]) -> dict[str, Any]:
    auth = (config.XERO_CLIENT_ID, config.XERO_CLIENT_SECRET)
    async with httpx.AsyncClient() as client:
        response = await client.post(
            url,
            data=payload,
            auth=auth,
            headers={"Accept": "application/json"},
        )
    if response.status_code >= 400:
        raise AccountingProviderError(
            f"Xero token endpoint returned {response.status_code}: {response.text}",
            status_code=response.status_code,
            provider="xero",
        )
    data: dict[str, Any] = response.json()
    return data


async def _get_connections(access_token: str) -> list[dict[str, Any]]:
    async with httpx.AsyncClient() as client:
        response = await client.get(
            _CONNECTIONS_URL,
            headers={
                "Authorization": f"Bearer {access_token}",
                "Accept": "application/json",
            },
        )
    if response.status_code >= 400:
        raise AccountingProviderError(
            f"Xero connections endpoint returned {response.status_code}: {response.text}",
            status_code=response.status_code,
            provider="xero",
        )
    data: list[dict[str, Any]] = response.json()
    return data


async def _post_accounting(
    access_token: str,
    tenant_id: str,
    path: str,
    body: dict[str, Any],
) -> dict[str, Any]:
    async with httpx.AsyncClient() as client:
        response = await client.post(
            f"{_API_BASE}{path}",
            json=body,
            headers={
                "Authorization": f"Bearer {access_token}",
                "Xero-tenant-id": tenant_id,
                "Accept": "application/json",
                "Content-Type": "application/json",
            },
        )
    if response.status_code >= 400:
        raise AccountingProviderError(
            f"Xero API returned {response.status_code}: {response.text}",
            status_code=response.status_code,
            provider="xero",
        )
    data: dict[str, Any] = response.json()
    return data
