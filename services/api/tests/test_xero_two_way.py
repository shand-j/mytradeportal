"""Two-way Xero reconciliation, conflict and webhook replay tests."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any, cast
from unittest.mock import AsyncMock, patch

import pytest
from app import config
from app.accounting.base import UpsertResult
from app.accounting.crypto import encrypt_token
from app.accounting.xero import XeroAdapter
from app.accounting.xero_sync import XeroSync
from app.models import (
    AccountingContact,
    AccountingInvoice,
    AccountingPayment,
    AccountingProvider,
    AccountingWebhookEvent,
    Contact,
    Invoice,
    Job,
    Payment,
    SupplierInvoice,
    Tenant,
    User,
)
from sqlalchemy import func, select


@pytest.fixture(autouse=True)
def configure_provider(monkeypatch: Any) -> None:
    from app.routers import accounting as accounting_router

    monkeypatch.setattr(config, "XERO_CLIENT_ID", "xero-client-id")
    monkeypatch.setattr(config, "XERO_CLIENT_SECRET", "xero-client-secret")
    monkeypatch.setitem(
        accounting_router._PROVIDER_CONFIG,
        "xero",
        {
            "client_id": "xero-client-id",
            "client_secret": "xero-client-secret",
            "redirect_uri": "https://test.local/accounting/xero/callback",
        },
    )


@pytest.fixture
async def tenant(admin_client: Any, db: Any) -> Tenant:
    user = await db.scalar(select(User).where(User.email == "admin@test.local"))
    assert user is not None
    tenant_row = await db.get(Tenant, user.tenant_id)
    assert tenant_row is not None
    return cast("Tenant", tenant_row)


@pytest.fixture
async def provider(db: Any, tenant: Tenant) -> AccountingProvider:
    row = AccountingProvider(
        tenant_id=tenant.id,
        provider="xero",
        status="connected",
        encrypted_access_token=encrypt_token("access"),
        encrypted_refresh_token=encrypt_token("refresh"),
        access_token_expires_at=datetime.utcnow() + timedelta(hours=1),
        provider_account_id="xero-tenant-id",
        token_payload={"payment_account_id": "bank-account-id"},
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return row


def remote_contact() -> dict[str, Any]:
    return {
        "ContactID": "remote-contact-1",
        "Name": "Alice Remote",
        "EmailAddress": "alice.remote@example.com",
        "Phones": [{"PhoneType": "MOBILE", "PhoneNumber": "+447700900111"}],
        "UpdatedDateUTCString": "2026-12-29T10:00:00Z",
    }


def remote_invoice(*, due_date: str = "2027-01-15T00:00:00") -> dict[str, Any]:
    return {
        "InvoiceID": "remote-invoice-1",
        "Type": "ACCREC",
        "InvoiceNumber": "XERO-1001",
        "Reference": "Xero sale",
        "Contact": {"ContactID": "remote-contact-1", "Name": "Alice Remote"},
        "DateString": "2027-01-01T00:00:00",
        "DueDateString": due_date,
        "Status": "AUTHORISED",
        "CurrencyCode": "GBP",
        "SubTotal": "100.00",
        "TotalTax": "20.00",
        "Total": "120.00",
        "UpdatedDateUTCString": "2026-12-29T10:00:00Z",
        "LineItems": [
            {
                "LineItemID": "remote-line-1",
                "Description": "Remote electrical work",
                "Quantity": "1",
                "UnitAmount": "100.00",
                "LineAmount": "100.00",
            }
        ],
    }


def remote_payment() -> dict[str, Any]:
    return {
        "PaymentID": "remote-payment-1",
        "Invoice": {"InvoiceID": "remote-invoice-1", "Type": "ACCREC"},
        "Status": "AUTHORISED",
        "Amount": "120.00",
        "DateString": "2027-01-10T00:00:00Z",
        "UpdatedDateUTCString": "2027-01-10T10:00:00Z",
    }


def adapter_for_remotes(
    contacts: list[dict[str, Any]],
    invoices: list[dict[str, Any]],
    payments: list[dict[str, Any]],
) -> AsyncMock:
    adapter = AsyncMock()
    adapter.list_contacts.return_value = contacts
    adapter.list_invoices.side_effect = lambda _token, _account, kind: (
        invoices if kind == "ACCREC" else []
    )
    adapter.list_payments.return_value = payments

    def upsert_contact(_token: str, _account: str, contact: Contact, **kwargs: Any) -> UpsertResult:
        provider_id = kwargs.get("provider_id") or f"remote-contact-{contact.id}"
        return UpsertResult(
            provider_id=provider_id,
            payload={
                "ContactID": provider_id,
                "Name": contact.name,
                "EmailAddress": contact.email,
                "Phones": [],
            },
        )

    adapter.upsert_contact.side_effect = upsert_contact
    return adapter


async def test_ambiguous_create_retry_reuses_key_and_changed_payload_gets_new_key(
    db: Any, tenant: Tenant, provider: AccountingProvider
) -> None:
    contact = Contact(tenant_id=tenant.id, name="Retry Customer", email="retry@example.com")
    db.add(contact)
    await db.commit()
    adapter = adapter_for_remotes([], [], [])
    adapter.upsert_contact.side_effect = TimeoutError("response lost")
    first = XeroSync(db, tenant.id, provider)
    first.adapter = adapter
    summary = await first.sync_all()
    await db.commit()
    assert len(summary["contacts"]["errors"]) == 1
    first_key = adapter.upsert_contact.await_args.kwargs["idempotency_key"]

    remote: dict[str, Any] = {
        "ContactID": "recovered-contact-id",
        "Name": contact.name,
        "EmailAddress": contact.email,
        "Phones": [],
    }
    adapter.upsert_contact.side_effect = None
    adapter.upsert_contact.return_value = UpsertResult(
        provider_id="recovered-contact-id", payload=remote
    )
    second = XeroSync(db, tenant.id, provider)
    second.adapter = adapter
    summary = await second.sync_all()
    await db.commit()
    assert summary["contacts"]["created"] == 1
    assert adapter.upsert_contact.await_args.kwargs["idempotency_key"] == first_key

    contact.name = "Retry Customer Updated"
    await db.commit()
    third = XeroSync(db, tenant.id, provider)
    third.adapter = adapter
    await third.sync_all()
    await db.commit()
    assert adapter.upsert_contact.await_args.kwargs["idempotency_key"] != first_key
    assert adapter.upsert_contact.await_args.kwargs["provider_id"] == "recovered-contact-id"


async def test_remote_invoice_payment_and_replay_converge_without_duplicates(
    db: Any, tenant: Tenant, provider: AccountingProvider
) -> None:
    invoice_remote = remote_invoice()
    invoice_remote["Status"] = "PAID"
    invoice_remote["FullyPaidOnDateString"] = "2027-01-10T00:00:00Z"
    adapter = adapter_for_remotes([remote_contact()], [invoice_remote], [remote_payment()])

    sync = XeroSync(db, tenant.id, provider)
    sync.adapter = adapter
    first = await sync.sync_all()
    await db.commit()
    assert first["contacts"]["imported"] == 1
    assert first["invoices"]["imported"] == 1
    assert first["payments"]["imported"] == 1
    assert adapter.upsert_contact.await_count == 0
    assert adapter.upsert_invoice.await_count == 0

    invoice = await db.scalar(select(Invoice).where(Invoice.invoice_number == "XERO-1001"))
    assert invoice is not None
    assert invoice.status == "paid"
    assert invoice.paid_via == "xero"
    assert invoice.total == Decimal("120.00")

    second_sync = XeroSync(db, tenant.id, provider)
    second_sync.adapter = adapter
    second = await second_sync.sync_all()
    await db.commit()
    assert second["contacts"]["skipped"] == 2
    assert second["invoices"]["skipped"] == 2
    assert second["payments"]["skipped"] == 2
    assert await db.scalar(select(func.count(Contact.id))) == 1
    assert await db.scalar(select(func.count(Invoice.id))) == 1
    assert await db.scalar(select(func.count(Payment.id))) == 1
    assert await db.scalar(select(func.count(AccountingContact.id))) == 1
    assert await db.scalar(select(func.count(AccountingInvoice.id))) == 1
    assert await db.scalar(select(func.count(AccountingPayment.id))) == 1


async def test_remote_edit_applies_without_echo_and_two_sided_edit_conflicts(
    admin_client: Any, db: Any, tenant: Tenant, provider: AccountingProvider
) -> None:
    adapter = adapter_for_remotes([remote_contact()], [remote_invoice()], [])
    sync = XeroSync(db, tenant.id, provider)
    sync.adapter = adapter
    await sync.sync_all()
    await db.commit()
    invoice = await db.scalar(select(Invoice).where(Invoice.invoice_number == "XERO-1001"))
    assert invoice is not None

    changed_remote = remote_invoice(due_date="2027-02-01T00:00:00")
    adapter.list_invoices.side_effect = lambda _token, _account, kind: (
        [changed_remote] if kind == "ACCREC" else []
    )
    remote_edit = XeroSync(db, tenant.id, provider)
    remote_edit.adapter = adapter
    await remote_edit.sync_all()
    await db.commit()
    await db.refresh(invoice)
    assert invoice.due_date == datetime(2027, 2, 1)
    assert adapter.upsert_invoice.await_count == 0

    invoice.due_date = datetime(2027, 2, 10)
    conflicting_remote = remote_invoice(due_date="2027-03-01T00:00:00")
    adapter.list_invoices.side_effect = lambda _token, _account, kind: (
        [conflicting_remote] if kind == "ACCREC" else []
    )
    conflict_sync = XeroSync(db, tenant.id, provider)
    conflict_sync.adapter = adapter
    summary = await conflict_sync.sync_all()
    await db.commit()
    assert summary["invoices"]["conflicts"] == 1
    assert adapter.upsert_invoice.await_count == 0

    conflicts = await admin_client.get("/accounting/xero/conflicts")
    assert conflicts.status_code == 200
    conflict = conflicts.json()[0]
    resolved = await admin_client.post(
        f"/accounting/xero/conflicts/invoices/{conflict['id']}/resolve",
        json={"direction": "remote"},
    )
    assert resolved.status_code == 200
    await db.refresh(invoice)
    assert invoice.due_date == datetime(2027, 3, 1)


async def test_local_conflict_choice_pushes_on_next_sync(
    admin_client: Any, db: Any, tenant: Tenant, provider: AccountingProvider
) -> None:
    adapter = adapter_for_remotes([remote_contact()], [remote_invoice()], [])
    sync = XeroSync(db, tenant.id, provider)
    sync.adapter = adapter
    await sync.sync_all()
    await db.commit()
    invoice = await db.scalar(select(Invoice).where(Invoice.invoice_number == "XERO-1001"))
    assert invoice is not None
    invoice.due_date = datetime(2027, 4, 10)
    changed_remote = remote_invoice(due_date="2027-04-01T00:00:00")
    adapter.list_invoices.side_effect = lambda _token, _account, kind: (
        [changed_remote] if kind == "ACCREC" else []
    )
    conflict_sync = XeroSync(db, tenant.id, provider)
    conflict_sync.adapter = adapter
    await conflict_sync.sync_all()
    await db.commit()
    conflict = (await admin_client.get("/accounting/xero/conflicts")).json()[0]

    resolved = await admin_client.post(
        f"/accounting/xero/conflicts/invoices/{conflict['id']}/resolve",
        json={"direction": "local"},
    )
    assert resolved.json()["status"] == "resolved_local_pending_sync"
    pushed_remote = remote_invoice(due_date="2027-04-10T00:00:00")
    adapter.upsert_invoice.return_value = UpsertResult(
        provider_id="remote-invoice-1", payload=pushed_remote
    )
    push = XeroSync(db, tenant.id, provider)
    push.adapter = adapter
    summary = await push.sync_all()
    await db.commit()
    assert summary["invoices"]["updated"] == 1
    assert adapter.upsert_invoice.await_args.kwargs["provider_id"] == "remote-invoice-1"


async def test_payment_account_selection_and_no_plaintext_token_metadata(
    admin_client: Any, db: Any, provider: AccountingProvider
) -> None:
    adapter = AsyncMock()
    adapter.list_payment_accounts.return_value = [
        {"id": "bank-1", "code": "123", "name": "Business Current", "currency_code": "GBP"}
    ]
    with patch("app.routers.accounting.XeroAdapter", return_value=adapter):
        listed = await admin_client.get("/accounting/xero/payment-accounts")
        selected = await admin_client.patch(
            "/accounting/xero/payment-account", json={"account_id": "bank-1"}
        )
    assert listed.status_code == 200
    assert listed.json()[0]["code"] == "123"
    assert selected.status_code == 200
    assert selected.json()["payment_account_name"] == "Business Current"
    assert "access_token" not in provider.token_payload
    assert "refresh_token" not in provider.token_payload


async def test_xero_webhook_signature_and_replay(
    admin_client: Any, db: Any, provider: AccountingProvider, monkeypatch: Any
) -> None:
    monkeypatch.setattr(config, "XERO_WEBHOOK_KEY", "test-webhook-key")
    payload = {
        "events": [
            {
                "eventId": "xero-event-1",
                "resourceCategory": "Invoice",
                "resourceId": "remote-invoice-1",
                "eventType": "UPDATE",
                "tenantId": "xero-tenant-id",
            }
        ],
        "firstEventSequence": 1,
        "lastEventSequence": 1,
        "entropy": "test",
    }
    raw = json.dumps(payload, separators=(",", ":")).encode()
    signature = base64.b64encode(
        hmac.new(b"test-webhook-key", raw, hashlib.sha256).digest()
    ).decode()

    with patch("app.routers.xero_webhooks.process_xero_events", new=AsyncMock()) as process:
        first = await admin_client.post(
            "/webhooks/xero", content=raw, headers={"x-xero-signature": signature}
        )
        second = await admin_client.post(
            "/webhooks/xero", content=raw, headers={"x-xero-signature": signature}
        )
        invalid = await admin_client.post(
            "/webhooks/xero", content=raw, headers={"x-xero-signature": "invalid"}
        )
        empty_raw = b'{"events":[]}'
        empty_signature = base64.b64encode(
            hmac.new(b"test-webhook-key", empty_raw, hashlib.sha256).digest()
        ).decode()
        empty = await admin_client.post(
            "/webhooks/xero", content=empty_raw, headers={"x-xero-signature": empty_signature}
        )

    assert first.status_code == 200
    assert first.json()["received"] == 1
    assert second.status_code == 200
    assert second.json()["duplicates"] == 1
    assert invalid.status_code == 401
    assert empty.status_code == 200
    assert process.await_count == 1
    assert await db.scalar(select(func.count(AccountingWebhookEvent.id))) == 1


async def test_xero_wholesaler_bill_allocates_to_job_and_replays(
    db: Any, tenant: Tenant, provider: AccountingProvider
) -> None:
    contact = Contact(tenant_id=tenant.id, name="Costed Customer")
    db.add(contact)
    await db.flush()
    job = Job(tenant_id=tenant.id, contact_id=contact.id, title="Costed rewire")
    db.add(job)
    await db.commit()
    bill: dict[str, Any] = {
        "InvoiceID": "remote-bill-1",
        "Type": "ACCPAY",
        "InvoiceNumber": "CEF-998",
        "Reference": f"MTP-JOB:{job.id}",
        "Contact": {"ContactID": "supplier-contact", "Name": "CEF"},
        "DateString": "2027-01-03T00:00:00",
        "Status": "AUTHORISED",
        "CurrencyCode": "GBP",
        "SubTotal": "75.00",
        "TotalTax": "15.00",
        "Total": "90.00",
        "LineItems": [
            {
                "Description": "Cable",
                "Quantity": "3",
                "UnitAmount": "25.00",
                "LineAmount": "75.00",
            }
        ],
    }
    adapter = adapter_for_remotes([], [], [])
    adapter.list_invoices.side_effect = lambda _token, _account, kind: (
        [bill] if kind == "ACCPAY" else []
    )
    sync = XeroSync(db, tenant.id, provider)
    sync.adapter = adapter
    first = await sync.sync_all()
    await db.commit()
    assert first["supplier_invoices"]["imported"] == 1
    local = await db.scalar(
        select(SupplierInvoice).where(SupplierInvoice.invoice_number == "CEF-998")
    )
    assert local is not None
    assert local.job_id == job.id
    assert local.subtotal == Decimal("75.00")
    assert adapter.upsert_supplier_invoice.await_count == 0

    replay = XeroSync(db, tenant.id, provider)
    replay.adapter = adapter
    await replay.sync_all()
    await db.commit()
    assert await db.scalar(select(func.count(SupplierInvoice.id))) == 1


async def test_manual_wholesaler_bill_pushes_with_idempotency_key(
    db: Any, tenant: Tenant, provider: AccountingProvider
) -> None:
    contact = Contact(tenant_id=tenant.id, name="Local Cost Customer")
    db.add(contact)
    await db.flush()
    job = Job(tenant_id=tenant.id, contact_id=contact.id, title="Local cost job")
    db.add(job)
    await db.flush()
    created = await admin_create_bill(db, tenant.id, job.id)
    adapter = adapter_for_remotes([], [], [])
    adapter.ensure_supplier_contact.return_value = "supplier-contact-id"
    remote: dict[str, Any] = {
        "InvoiceID": "new-xero-bill",
        "Type": "ACCPAY",
        "InvoiceNumber": created.invoice_number,
        "Reference": f"MTP-JOB:{job.id};MTP-SUPPLIER:{created.id}",
        "Contact": {"ContactID": "supplier-contact-id", "Name": created.supplier_name},
        "DateString": created.issue_date.isoformat(),
        "Status": "AUTHORISED",
        "CurrencyCode": "GBP",
        "SubTotal": "25.00",
        "TotalTax": "5.00",
        "Total": "30.00",
        "LineItems": [
            {
                "Description": "Cable",
                "Quantity": "1",
                "UnitAmount": "25.00",
                "LineAmount": "25.00",
            }
        ],
    }
    adapter.upsert_supplier_invoice.return_value = UpsertResult(
        provider_id="new-xero-bill", payload=remote
    )
    sync = XeroSync(db, tenant.id, provider)
    sync.adapter = adapter
    summary = await sync.sync_all()
    await db.commit()
    assert summary["supplier_invoices"]["created"] == 1
    call = adapter.upsert_supplier_invoice.await_args
    assert call.args[5] is not None
    assert len(call.args[5]) == 128


async def admin_create_bill(db: Any, tenant_id: Any, job_id: Any) -> SupplierInvoice:
    from app.models import SupplierInvoiceLine

    bill = SupplierInvoice(
        tenant_id=tenant_id,
        job_id=job_id,
        supplier_name="CEF",
        invoice_number="LOCAL-1",
        issue_date=datetime(2027, 1, 1).date(),
        status="authorised",
        subtotal=Decimal("25.00"),
        vat_rate=Decimal("0.20"),
        vat_amount=Decimal("5.00"),
        total=Decimal("30.00"),
        lines=[
            SupplierInvoiceLine(
                tenant_id=tenant_id,
                description="Cable",
                category="materials",
                quantity=Decimal("1"),
                unit_cost=Decimal("25.00"),
                total=Decimal("25.00"),
            )
        ],
    )
    db.add(bill)
    await db.commit()
    await db.refresh(bill)
    return bill


async def test_legacy_mapping_without_baseline_conflicts_instead_of_overwriting(
    db: Any, tenant: Tenant, provider: AccountingProvider
) -> None:
    local = Contact(
        tenant_id=tenant.id,
        name="Local customer name",
        email="alice.remote@example.com",
    )
    db.add(local)
    await db.flush()
    mapping = AccountingContact(
        tenant_id=tenant.id,
        provider="xero",
        contact_id=local.id,
        provider_id="remote-contact-1",
        sync_state={},
    )
    db.add(mapping)
    await db.commit()
    remote: dict[str, Any] = {**remote_contact(), "Name": "Different Xero name"}
    adapter = adapter_for_remotes([remote], [], [])
    sync = XeroSync(db, tenant.id, provider)
    sync.adapter = adapter
    summary = await sync.sync_all()
    await db.commit()
    await db.refresh(local)
    assert summary["contacts"]["conflicts"] == 1
    assert local.name == "Local customer name"
    assert mapping.sync_state["status"] == "conflict"


async def test_xero_mutation_sends_idempotency_header_and_remote_id() -> None:
    response = AsyncMock()
    response.status_code = 200
    response.json = lambda: {
        "Contacts": [{"ContactID": "contact-1", "Name": "Header Customer", "Phones": []}]
    }
    client = AsyncMock()
    client.__aenter__ = AsyncMock(return_value=client)
    client.__aexit__ = AsyncMock(return_value=False)
    client.post = AsyncMock(return_value=response)
    contact = Contact(name="Header Customer", email="header@example.com")
    with patch("httpx.AsyncClient", return_value=client):
        result = await XeroAdapter().upsert_contact(
            "access",
            "organisation",
            contact,
            provider_id="contact-1",
            idempotency_key="stable-key",
        )
    assert result.provider_id == "contact-1"
    request = client.post.await_args
    assert request.kwargs["headers"]["Idempotency-Key"] == "stable-key"
    assert request.kwargs["json"]["Contacts"][0]["ContactID"] == "contact-1"


async def test_xero_date_and_status_compatibility_helpers() -> None:
    from app.accounting.xero_sync import (
        _parse_datetime,
        _remote_bill_status,
        _remote_status,
    )

    assert _parse_datetime("/Date(1518685950940+0000)/") == datetime.fromtimestamp(
        1518685950.940, tz=UTC
    ).replace(tzinfo=None)
    assert _parse_datetime("2027-01-01T09:30:00Z") == datetime(2027, 1, 1, 9, 30)
    assert _parse_datetime("not-a-date") is None
    assert _parse_datetime(None) is None
    assert _remote_status("PAID") == "paid"
    assert _remote_status("VOIDED") == "cancelled"
    assert _remote_status("UNKNOWN") == "draft"
    assert _remote_bill_status("PAID") == "paid"
    assert _remote_bill_status("VOIDED") == "voided"
    assert _remote_bill_status("UNKNOWN") == "draft"


async def test_xero_signature_requires_a_configured_matching_key(monkeypatch: Any) -> None:
    from app.routers.xero_webhooks import verify_xero_signature

    monkeypatch.setattr(config, "XERO_WEBHOOK_KEY", "signature-key")
    raw = b'{"events":[]}'
    signature = base64.b64encode(hmac.new(b"signature-key", raw, hashlib.sha256).digest()).decode()
    assert verify_xero_signature(raw, signature)
    assert not verify_xero_signature(raw + b" ", signature)
    assert not verify_xero_signature(raw, "")
    monkeypatch.setattr(config, "XERO_WEBHOOK_KEY", "")
    assert not verify_xero_signature(raw, signature)


def test_xero_rejects_unmapped_vat_instead_of_booking_twenty_percent() -> None:
    from app.accounting.errors import AccountingProviderError
    from app.accounting.xero import _purchase_tax_type, _tax_type

    assert _tax_type(Decimal("0")) == "NONE"
    assert _tax_type(Decimal("0.20")) == "OUTPUT2"
    assert _purchase_tax_type(Decimal("0")) == "NONE"
    assert _purchase_tax_type(Decimal("0.20")) == "INPUT2"
    with pytest.raises(AccountingProviderError, match="0% and 20%"):
        _tax_type(Decimal("0.05"))
    with pytest.raises(AccountingProviderError, match="0% and 20%"):
        _purchase_tax_type(Decimal("0.05"))
