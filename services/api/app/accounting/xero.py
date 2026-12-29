"""Xero Accounting API adapter with paged reads and idempotent mutations."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any
from urllib.parse import urlencode

import httpx

from app import config
from app.accounting.base import TokenResponse, UpsertResult
from app.accounting.errors import AccountingConfigError, AccountingProviderError

if TYPE_CHECKING:
    from uuid import UUID

    from app.models import Contact, Invoice, InvoiceLineItem, Payment, SupplierInvoice

_AUTHORIZE_URL = "https://login.xero.com/identity/connect/authorize"
_TOKEN_URL = "https://identity.xero.com/connect/token"
_CONNECTIONS_URL = "https://api.xero.com/connections"
_API_BASE = "https://api.xero.com/api.xro/2.0"
_DEFAULT_SCOPE = (
    "openid profile email accounting.transactions "
    "accounting.contacts accounting.settings offline_access"
)
ROUNDING_LINE_DESCRIPTION = "MyTradePortal rounding adjustment"


def _xero_configured() -> bool:
    return bool(config.XERO_CLIENT_ID and config.XERO_CLIENT_SECRET)


def _tax_type(vat_rate: Decimal) -> str:
    if vat_rate == 0:
        return "NONE"
    if vat_rate == Decimal("0.20"):
        return "OUTPUT2"
    raise AccountingProviderError(
        f"Xero VAT mapping is configured only for 0% and 20%, not {vat_rate}",
        provider="xero",
    )


def _purchase_tax_type(vat_rate: Decimal) -> str:
    if vat_rate == 0:
        return "NONE"
    if vat_rate == Decimal("0.20"):
        return "INPUT2"
    raise AccountingProviderError(
        f"Xero purchase VAT mapping is configured only for 0% and 20%, not {vat_rate}",
        provider="xero",
    )


class XeroAdapter:
    """Xero organisation adapter. Supplier and customer records share Xero contacts."""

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
            raise AccountingProviderError("No Xero organisations connected", provider="xero")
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
        payload = {"grant_type": "refresh_token", "refresh_token": refresh_token}
        token_payload = await _post_token(_TOKEN_URL, payload)
        access_token = str(token_payload["access_token"])
        connections = await _get_connections(access_token)
        org = connections[0] if connections else {}
        return TokenResponse(
            access_token=access_token,
            refresh_token=str(token_payload.get("refresh_token", refresh_token)),
            expires_in=int(token_payload.get("expires_in", 1800)),
            scope=str(token_payload.get("scope", _DEFAULT_SCOPE)),
            provider_account_id=str(org.get("tenantId", "")),
            provider_account_name=str(org.get("tenantName", "")),
            token_payload=token_payload,
        )

    async def list_contacts(self, access_token: str, account_id: str) -> list[dict[str, Any]]:
        return await _get_paged(access_token, account_id, "/Contacts", "Contacts")

    async def list_invoices(
        self, access_token: str, account_id: str, invoice_type: str
    ) -> list[dict[str, Any]]:
        return await _get_paged(
            access_token,
            account_id,
            "/Invoices",
            "Invoices",
            params={"where": f'Type=="{invoice_type}"'},
        )

    async def list_payments(self, access_token: str, account_id: str) -> list[dict[str, Any]]:
        return await _get_paged(access_token, account_id, "/Payments", "Payments")

    async def get_contact(
        self, access_token: str, account_id: str, provider_id: str
    ) -> dict[str, Any] | None:
        result = await _get_accounting(access_token, account_id, f"/Contacts/{provider_id}")
        return _first(result, "Contacts")

    async def get_invoice(
        self, access_token: str, account_id: str, provider_id: str
    ) -> dict[str, Any] | None:
        result = await _get_accounting(access_token, account_id, f"/Invoices/{provider_id}")
        return _first(result, "Invoices")

    async def get_payment(
        self, access_token: str, account_id: str, provider_id: str
    ) -> dict[str, Any] | None:
        result = await _get_accounting(access_token, account_id, f"/Payments/{provider_id}")
        return _first(result, "Payments")

    async def list_payment_accounts(
        self, access_token: str, account_id: str
    ) -> list[dict[str, Any]]:
        result = await _get_accounting(access_token, account_id, "/Accounts")
        accounts = result.get("Accounts", [])
        return [
            {
                "id": str(account["AccountID"]),
                "code": str(account["Code"]) if account.get("Code") is not None else None,
                "name": str(account.get("Name") or account["AccountID"]),
                "currency_code": account.get("CurrencyCode"),
            }
            for account in accounts
            if account.get("Status", "ACTIVE") == "ACTIVE"
            and (account.get("Type") == "BANK" or account.get("EnablePaymentsToAccount") is True)
        ]

    async def upsert_contact(
        self,
        access_token: str,
        provider_account_id: str,
        contact: Contact,
        provider_id: str | None = None,
        idempotency_key: str | None = None,
    ) -> UpsertResult:
        entity: dict[str, Any] = {
            "Name": contact.name,
            "EmailAddress": contact.email,
            "Phones": [{"PhoneType": "MOBILE", "PhoneNumber": contact.phone}]
            if contact.phone
            else [],
        }
        if provider_id:
            entity["ContactID"] = provider_id
        result = await _post_accounting(
            access_token,
            provider_account_id,
            "/Contacts",
            {"Contacts": [entity]},
            idempotency_key=idempotency_key,
        )
        remote = _required_first(result, "Contacts", "contact")
        return UpsertResult(provider_id=str(remote["ContactID"]), payload=remote)

    async def upsert_invoice(
        self,
        access_token: str,
        provider_account_id: str,
        invoice: Invoice,
        line_items: list[InvoiceLineItem],
        provider_contact_id: str,
        provider_id: str | None = None,
        idempotency_key: str | None = None,
        remote_payload: dict[str, Any] | None = None,
    ) -> UpsertResult:
        remote_lines = (remote_payload or {}).get("LineItems") or []
        remote_ids = [line.get("LineItemID") for line in remote_lines]
        xero_lines: list[dict[str, Any]] = []
        for index, item in enumerate(line_items):
            line: dict[str, Any] = {
                "Description": item.description,
                "Quantity": float(item.quantity),
                "UnitAmount": float(item.unit_price.quantize(Decimal("0.0001"))),
                "TaxType": _tax_type(invoice.vat_rate),
            }
            if index < len(remote_ids) and remote_ids[index]:
                line["LineItemID"] = remote_ids[index]
            xero_lines.append(line)
        rounding = Decimal(str(invoice.rounding_adjustment or 0))
        if rounding != 0:
            xero_lines.append(
                {
                    "Description": ROUNDING_LINE_DESCRIPTION,
                    "Quantity": 1,
                    "UnitAmount": float(rounding),
                    "TaxType": "NONE",
                }
            )
        entity: dict[str, Any] = {
            "Type": "ACCREC",
            "Contact": {"ContactID": provider_contact_id},
            "Date": _iso_date(invoice.issue_date),
            "DueDate": _iso_date(invoice.due_date) if invoice.due_date else None,
            "InvoiceNumber": invoice.invoice_number,
            "Reference": f"MTP-INVOICE:{invoice.id}",
            "CurrencyCode": "GBP",
            "LineAmountTypes": "Exclusive",
            "Status": _xero_invoice_status(invoice.status),
            "LineItems": xero_lines,
        }
        if provider_id:
            entity["InvoiceID"] = provider_id
        result = await _post_accounting(
            access_token,
            provider_account_id,
            "/Invoices?unitdp=4",
            {"Invoices": [entity]},
            idempotency_key=idempotency_key,
        )
        remote = _required_first(result, "Invoices", "invoice")
        return UpsertResult(provider_id=str(remote["InvoiceID"]), payload=remote)

    async def upsert_payment(
        self,
        access_token: str,
        provider_account_id: str,
        payment: Payment,
        provider_invoice_id: str,
        provider_customer_id: str | None = None,
        provider_id: str | None = None,
        idempotency_key: str | None = None,
        payment_account: dict[str, str | None] | None = None,
    ) -> UpsertResult:
        if provider_id:
            raise AccountingProviderError("Xero payments cannot be edited", provider="xero")
        if not payment_account or not (payment_account.get("id") or payment_account.get("code")):
            raise AccountingConfigError("Select a Xero payment account before syncing payments")
        account: dict[str, str] = {}
        if payment_account.get("id"):
            account["AccountID"] = str(payment_account["id"])
        elif payment_account.get("code"):
            account["Code"] = str(payment_account["code"])
        entity = {
            "Invoice": {"InvoiceID": provider_invoice_id},
            "Account": account,
            "Date": _iso_date(payment.paid_at) if payment.paid_at else _today(),
            "Amount": float(payment.amount.quantize(Decimal("0.01"))),
            "Reference": f"MTP-PAYMENT:{payment.id}",
        }
        result = await _post_accounting(
            access_token,
            provider_account_id,
            "/Payments",
            {"Payments": [entity]},
            idempotency_key=idempotency_key,
        )
        remote = _required_first(result, "Payments", "payment")
        return UpsertResult(provider_id=str(remote["PaymentID"]), payload=remote)

    async def ensure_supplier_contact(
        self,
        access_token: str,
        provider_account_id: str,
        supplier_name: str,
        idempotency_key: str,
    ) -> str:
        result = await _post_accounting(
            access_token,
            provider_account_id,
            "/Contacts",
            {"Contacts": [{"Name": supplier_name, "IsSupplier": True}]},
            idempotency_key=idempotency_key,
        )
        remote = _required_first(result, "Contacts", "supplier contact")
        return str(remote["ContactID"])

    async def upsert_supplier_invoice(
        self,
        access_token: str,
        provider_account_id: str,
        bill: SupplierInvoice,
        provider_contact_id: str,
        provider_id: str | None,
        idempotency_key: str,
        remote_payload: dict[str, Any] | None = None,
    ) -> UpsertResult:
        remote_lines = (remote_payload or {}).get("LineItems") or []
        remote_ids = [line.get("LineItemID") for line in remote_lines]
        lines: list[dict[str, Any]] = []
        for index, item in enumerate(bill.lines):
            line: dict[str, Any] = {
                "Description": item.description,
                "Quantity": float(item.quantity),
                "UnitAmount": float(item.unit_cost.quantize(Decimal("0.0001"))),
                "TaxType": _purchase_tax_type(bill.vat_rate),
            }
            if index < len(remote_ids) and remote_ids[index]:
                line["LineItemID"] = remote_ids[index]
            lines.append(line)
        reference = f"MTP-SUPPLIER:{bill.id}"
        if bill.job_id:
            reference = f"MTP-JOB:{bill.job_id};{reference}"
        entity: dict[str, Any] = {
            "Type": "ACCPAY",
            "Contact": {"ContactID": provider_contact_id},
            "DateString": bill.issue_date.isoformat(),
            "DueDateString": bill.due_date.isoformat() if bill.due_date else None,
            "InvoiceNumber": bill.invoice_number,
            "Reference": reference,
            "CurrencyCode": bill.currency_code,
            "LineAmountTypes": "Exclusive",
            "Status": _xero_supplier_status(bill.status),
            "LineItems": lines,
        }
        if provider_id:
            entity["InvoiceID"] = provider_id
        result = await _post_accounting(
            access_token,
            provider_account_id,
            "/Invoices?unitdp=4",
            {"Invoices": [entity]},
            idempotency_key=idempotency_key,
        )
        remote = _required_first(result, "Invoices", "supplier invoice")
        return UpsertResult(provider_id=str(remote["InvoiceID"]), payload=remote)


def _xero_invoice_status(status: str) -> str:
    return {
        "draft": "DRAFT",
        "sent": "AUTHORISED",
        "paid": "AUTHORISED",
        "cancelled": "VOIDED",
        "refunded": "VOIDED",
    }.get(status, "DRAFT")


def _xero_supplier_status(status: str) -> str:
    return {
        "draft": "DRAFT",
        "authorised": "AUTHORISED",
        "paid": "AUTHORISED",
        "voided": "VOIDED",
    }.get(status, "DRAFT")


def _iso_date(value: Any) -> str:
    if isinstance(value, datetime):
        return value.date().isoformat()
    return str(value)[:10]


def _today() -> str:
    from datetime import UTC, datetime

    return datetime.now(UTC).date().isoformat()


def _first(result: dict[str, Any], key: str) -> dict[str, Any] | None:
    rows = result.get(key) or []
    return rows[0] if rows else None


def _required_first(result: dict[str, Any], key: str, label: str) -> dict[str, Any]:
    remote = _first(result, key)
    if remote is None:
        raise AccountingProviderError(f"Xero did not return a {label}", provider="xero")
    if remote.get("ValidationErrors"):
        raise AccountingProviderError(
            f"Xero rejected the {label}: {remote['ValidationErrors']}", provider="xero"
        )
    return remote


async def _post_token(url: str, payload: dict[str, str]) -> dict[str, Any]:
    auth = (config.XERO_CLIENT_ID, config.XERO_CLIENT_SECRET)
    async with httpx.AsyncClient(timeout=30) as client:
        response = await client.post(
            url, data=payload, auth=auth, headers={"Accept": "application/json"}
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
    async with httpx.AsyncClient(timeout=30) as client:
        response = await client.get(
            _CONNECTIONS_URL,
            headers={"Authorization": f"Bearer {access_token}", "Accept": "application/json"},
        )
    if response.status_code >= 400:
        raise AccountingProviderError(
            f"Xero connections endpoint returned {response.status_code}: {response.text}",
            status_code=response.status_code,
            provider="xero",
        )
    data: list[dict[str, Any]] = response.json()
    return data


async def _get_accounting(
    access_token: str,
    tenant_id: str,
    path: str,
    params: dict[str, Any] | None = None,
) -> dict[str, Any]:
    async with httpx.AsyncClient(timeout=30) as client:
        response = await client.get(
            f"{_API_BASE}{path}",
            params=params,
            headers={
                "Authorization": f"Bearer {access_token}",
                "Xero-tenant-id": tenant_id,
                "Accept": "application/json",
            },
        )
    if response.status_code == 404:
        return {}
    if response.status_code >= 400:
        raise AccountingProviderError(
            f"Xero API returned {response.status_code}: {response.text}",
            status_code=response.status_code,
            provider="xero",
        )
    data: dict[str, Any] = response.json()
    return data


async def _get_paged(
    access_token: str,
    tenant_id: str,
    path: str,
    result_key: str,
    params: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    output: list[dict[str, Any]] = []
    for page in range(1, 1001):
        result = await _get_accounting(
            access_token,
            tenant_id,
            path,
            params={**(params or {}), "page": page, "pageSize": 100},
        )
        rows = result.get(result_key) or []
        output.extend(rows)
        if len(rows) < 100:
            break
    else:
        raise AccountingProviderError("Xero pagination exceeded 1000 pages", provider="xero")
    return output


async def _post_accounting(
    access_token: str,
    tenant_id: str,
    path: str,
    body: dict[str, Any],
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    headers = {
        "Authorization": f"Bearer {access_token}",
        "Xero-tenant-id": tenant_id,
        "Accept": "application/json",
        "Content-Type": "application/json",
    }
    if idempotency_key:
        headers["Idempotency-Key"] = idempotency_key
    async with httpx.AsyncClient(timeout=30) as client:
        response = await client.post(f"{_API_BASE}{path}", json=body, headers=headers)
    if response.status_code >= 400:
        raise AccountingProviderError(
            f"Xero API returned {response.status_code}: {response.text}",
            status_code=response.status_code,
            provider="xero",
        )
    data: dict[str, Any] = response.json()
    return data
