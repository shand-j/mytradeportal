"""QuickBooks Online Accounting API adapter."""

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

_AUTHORIZE_URL = "https://appcenter.intuit.com/connect/oauth2"
_TOKEN_URL = "https://oauth.platform.intuit.com/oauth2/v1/tokens/bearer"
_API_BASE = "https://quickbooks.api.intuit.com/v3/company"

_DEFAULT_SCOPE = "com.intuit.quickbooks.accounting openid profile email"


def _qbo_configured() -> bool:
    return bool(config.QUICKBOOKS_CLIENT_ID and config.QUICKBOOKS_CLIENT_SECRET)


def _tax_code_ref(vat_rate: Decimal) -> dict[str, str] | None:
    """Return a QBO tax-code reference for a VAT rate.

    QBO tax codes are realm-specific, so these are best-effort defaults that
    can be overridden per tenant via settings.
    """
    if vat_rate == 0:
        return {"value": "0", "name": "Zero-rated"}
    return {"value": "14", "name": "20.0% VAT"}


class QuickBooksAdapter:
    """QuickBooks Online adapter."""

    provider = "quickbooks"

    async def get_authorization_url(self, tenant_id: UUID, state: str) -> str:
        if not _qbo_configured():
            raise AccountingConfigError("QuickBooks OAuth credentials are not configured")
        params = {
            "client_id": config.QUICKBOOKS_CLIENT_ID,
            "redirect_uri": config.QUICKBOOKS_REDIRECT_URI,
            "response_type": "code",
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
        if not _qbo_configured():
            raise AccountingConfigError("QuickBooks OAuth credentials are not configured")
        payload = {
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": redirect_uri,
        }
        token_payload = await _post_token(_TOKEN_URL, payload)
        # QBO sends the company/realm ID as a callback query parameter, not in
        # the token response. Prefer the callback value when present.
        if realm_id:
            token_payload = {**token_payload, "realmId": realm_id}
        return _token_response(token_payload)

    async def refresh_access_token(self, refresh_token: str) -> TokenResponse:
        if not _qbo_configured():
            raise AccountingConfigError("QuickBooks OAuth credentials are not configured")
        payload = {
            "grant_type": "refresh_token",
            "refresh_token": refresh_token,
        }
        token_payload = await _post_token(_TOKEN_URL, payload)
        return _token_response(token_payload)

    async def upsert_contact(
        self,
        access_token: str,
        provider_account_id: str,
        contact: Contact,
    ) -> UpsertResult:
        body: dict[str, Any] = {
            "DisplayName": contact.name,
        }
        if contact.email:
            body["PrimaryEmailAddr"] = {"Address": contact.email}
        if contact.phone:
            body["PrimaryPhone"] = {"FreeFormNumber": contact.phone}
        result = await _post(
            access_token,
            provider_account_id,
            "/customer",
            body,
        )
        return UpsertResult(
            provider_id=str(result["Customer"]["Id"]),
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
        qbo_lines: list[dict[str, Any]] = [
            {
                "DetailType": "SalesItemLineDetail",
                "Amount": float(item.total.quantize(Decimal("0.01"))),
                "SalesItemLineDetail": {
                    "ItemRef": {"value": "1", "name": "Services"},
                    "Qty": float(item.quantity),
                    "UnitPrice": float(item.unit_price.quantize(Decimal("0.01"))),
                    "TaxCodeRef": _tax_code_ref(invoice.vat_rate),
                },
                "Description": item.description,
            }
            for item in line_items
        ]
        body = {
            "Line": qbo_lines,
            "CustomerRef": {"value": provider_contact_id},
            "DocNumber": invoice.invoice_number,
        }
        if invoice.due_date is not None:
            body["DueDate"] = _iso_date(invoice.due_date)
        result = await _post(
            access_token,
            provider_account_id,
            "/invoice",
            body,
        )
        return UpsertResult(
            provider_id=str(result["Invoice"]["Id"]),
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
        body: dict[str, Any] = {
            "TotalAmt": float(payment.amount.quantize(Decimal("0.01"))),
            "Line": [
                {
                    "Amount": float(payment.amount.quantize(Decimal("0.01"))),
                    "LinkedTxn": [
                        {
                            "TxnId": provider_invoice_id,
                            "TxnType": "Invoice",
                        }
                    ],
                }
            ],
        }
        if provider_customer_id:
            body["CustomerRef"] = {"value": provider_customer_id}
        result = await _post(
            access_token,
            provider_account_id,
            "/payment",
            body,
        )
        return UpsertResult(
            provider_id=str(result["Payment"]["Id"]),
            payload=result,
        )


def _token_response(token_payload: dict[str, Any]) -> TokenResponse:
    realm_id = str(token_payload.get("realmId", ""))
    return TokenResponse(
        access_token=str(token_payload["access_token"]),
        refresh_token=str(token_payload.get("refresh_token", "")),
        expires_in=int(token_payload.get("expires_in", 3600)),
        scope=str(token_payload.get("scope", _DEFAULT_SCOPE)),
        provider_account_id=realm_id,
        provider_account_name=None,
        token_payload=token_payload,
    )


def _iso_date(value: Any) -> str:
    from datetime import datetime

    if isinstance(value, datetime):
        return value.date().isoformat()
    return str(value)[:10]


async def _post_token(url: str, payload: dict[str, str]) -> dict[str, Any]:
    auth = (config.QUICKBOOKS_CLIENT_ID, config.QUICKBOOKS_CLIENT_SECRET)
    async with httpx.AsyncClient() as client:
        response = await client.post(
            url,
            data=payload,
            auth=auth,
            headers={
                "Accept": "application/json",
                "Content-Type": "application/x-www-form-urlencoded",
            },
        )
    if response.status_code >= 400:
        raise AccountingProviderError(
            f"QuickBooks token endpoint returned {response.status_code}: {response.text}",
            status_code=response.status_code,
            provider="quickbooks",
        )
    data: dict[str, Any] = response.json()
    return data


async def _post(
    access_token: str,
    realm_id: str,
    path: str,
    body: dict[str, Any],
) -> dict[str, Any]:
    async with httpx.AsyncClient() as client:
        response = await client.post(
            f"{_API_BASE}/{realm_id}{path}",
            json=body,
            headers={
                "Authorization": f"Bearer {access_token}",
                "Accept": "application/json",
                "Content-Type": "application/json",
            },
        )
    if response.status_code >= 400:
        raise AccountingProviderError(
            f"QuickBooks API returned {response.status_code}: {response.text}",
            status_code=response.status_code,
            provider="quickbooks",
        )
    data: dict[str, Any] = response.json()
    return data
