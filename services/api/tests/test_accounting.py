"""Offline tests for Xero / QuickBooks Online accounting integrations."""

from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
from app import config
from app.accounting.base import TokenResponse, UpsertResult
from app.accounting.crypto import decrypt_token, encrypt_token
from app.accounting.oauth import create_oauth_state
from app.accounting.xero import XeroAdapter
from app.models import (
    AccountingContact,
    AccountingInvoice,
    AccountingProvider,
    Contact,
    Invoice,
    InvoiceLineItem,
    Payment,
)
from sqlalchemy import select


def configure_xero_double(adapter_mock: AsyncMock) -> None:
    adapter_mock.list_contacts.return_value = []
    adapter_mock.list_invoices.return_value = []
    adapter_mock.list_payments.return_value = []
    adapter_mock.list_payment_accounts.return_value = []


@pytest.fixture(autouse=True)
def _enable_providers(monkeypatch: Any) -> None:
    """Enable both providers for the duration of each test."""
    from app.routers import accounting as accounting_router

    monkeypatch.setattr(config, "XERO_CLIENT_ID", "xero-client-id")
    monkeypatch.setattr(config, "XERO_CLIENT_SECRET", "xero-client-secret")
    monkeypatch.setattr(config, "XERO_REDIRECT_URI", "https://test.local/accounting/xero/callback")
    monkeypatch.setattr(config, "QUICKBOOKS_CLIENT_ID", "qbo-client-id")
    monkeypatch.setattr(config, "QUICKBOOKS_CLIENT_SECRET", "qbo-client-secret")
    monkeypatch.setattr(
        config, "QUICKBOOKS_REDIRECT_URI", "https://test.local/accounting/quickbooks/callback"
    )
    # The router builds this dict at import time, so patch the captured copy too.
    monkeypatch.setitem(
        accounting_router._PROVIDER_CONFIG,
        "xero",
        {
            "client_id": "xero-client-id",
            "client_secret": "xero-client-secret",
            "redirect_uri": "https://test.local/accounting/xero/callback",
        },
    )
    monkeypatch.setitem(
        accounting_router._PROVIDER_CONFIG,
        "quickbooks",
        {
            "client_id": "qbo-client-id",
            "client_secret": "qbo-client-secret",
            "redirect_uri": "https://test.local/accounting/quickbooks/callback",
        },
    )


@pytest.fixture
async def contact(db: Any, tenant: Any) -> Contact:
    row = Contact(
        tenant_id=tenant.id,
        name="Alice Spark",
        email="alice@example.com",
        phone="+447700900123",
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return row


@pytest.fixture
async def invoice(db: Any, tenant: Any, contact: Contact) -> Invoice:
    row = Invoice(
        tenant_id=tenant.id,
        contact_id=contact.id,
        invoice_number="INV-001",
        status="sent",
        subtotal=Decimal("100.00"),
        vat_rate=Decimal("0.20"),
        vat_amount=Decimal("20.00"),
        total=Decimal("120.00"),
        due_date=datetime.utcnow() + timedelta(days=14),
    )
    row.line_items = [
        InvoiceLineItem(
            tenant_id=tenant.id,
            description="Install socket",
            quantity=Decimal("1"),
            unit_price=Decimal("100.0000"),
            total=Decimal("100.0000"),
        )
    ]
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return row


@pytest.fixture
async def payment(db: Any, tenant: Any, invoice: Invoice) -> Payment:
    row = Payment(
        tenant_id=tenant.id,
        invoice_id=invoice.id,
        amount=Decimal("120.00"),
        currency_code="GBP",
        status="completed",
        provider="manual",
        paid_at=datetime.utcnow(),
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return row


@pytest.fixture
async def tenant(admin_client: Any, db: Any) -> Any:
    """Return the tenant created by the admin_client fixture."""
    from app.models import Tenant, User

    user = await db.scalar(select(User).where(User.email == "admin@test.local"))
    assert user is not None
    return await db.get(Tenant, user.tenant_id)


class TestProviderStatus:
    async def test_list_providers(self, admin_client: Any) -> None:
        response = await admin_client.get("/accounting/providers")
        assert response.status_code == 200
        data = response.json()
        assert {p["provider"] for p in data} == {"xero", "quickbooks"}
        assert all(p["status"] == "disconnected" for p in data)

    async def test_provider_not_configured(self, admin_client: Any, monkeypatch: Any) -> None:
        from app.routers import accounting as accounting_router

        monkeypatch.setattr(config, "XERO_CLIENT_ID", "")
        monkeypatch.setitem(
            accounting_router._PROVIDER_CONFIG,
            "xero",
            {
                "client_id": "",
                "client_secret": "xero-client-secret",
                "redirect_uri": "https://test.local/accounting/xero/callback",
            },
        )
        response = await admin_client.get("/accounting/xero/authorize")
        assert response.status_code == 503
        assert response.json()["detail"] == "provider_not_configured"


class TestOAuth:
    async def test_authorize_url(self, admin_client: Any) -> None:
        response = await admin_client.get("/accounting/xero/authorize")
        assert response.status_code == 200
        data = response.json()
        assert "login.xero.com/identity/connect/authorize" in data["authorization_url"]
        assert data["state"]

    async def test_callback_creates_connection(
        self, admin_client: Any, db: Any, tenant: Any
    ) -> None:
        state = create_oauth_state("xero", tenant.id, "nonce-123")
        tokens = TokenResponse(
            access_token="access-123",
            refresh_token="refresh-123",
            expires_in=1800,
            scope="accounting.contacts",
            provider_account_id="xero-tenant-id",
            provider_account_name="Test Ltd",
        )

        with patch.object(XeroAdapter, "exchange_code", new=AsyncMock(return_value=tokens)):
            response = await admin_client.get(
                "/accounting/xero/callback",
                params={"code": "auth-code", "state": state},
            )

        assert response.status_code == 200
        data = response.json()
        assert data["connected"] is True
        assert data["provider_account_id"] == "xero-tenant-id"

        provider = await db.scalar(
            select(AccountingProvider).where(
                AccountingProvider.tenant_id == tenant.id,
                AccountingProvider.provider == "xero",
            )
        )
        assert provider is not None
        assert decrypt_token(provider.encrypted_access_token) == "access-123"
        assert decrypt_token(provider.encrypted_refresh_token) == "refresh-123"

    async def test_callback_to_different_xero_org_clears_old_remote_mappings(
        self, admin_client: Any, db: Any, tenant: Any, contact: Contact
    ) -> None:
        provider = AccountingProvider(
            tenant_id=tenant.id,
            provider="xero",
            status="connected",
            encrypted_access_token=encrypt_token("old-access"),
            provider_account_id="old-xero-org",
            token_payload={"access_token": "must-be-removed"},
        )
        db.add(provider)
        await db.flush()
        mapping = AccountingContact(
            tenant_id=tenant.id,
            provider="xero",
            contact_id=contact.id,
            provider_id="old-remote-contact",
        )
        db.add(mapping)
        await db.commit()
        state = create_oauth_state("xero", tenant.id, "nonce-new-org")
        tokens = TokenResponse(
            access_token="new-access",
            refresh_token="new-refresh",
            expires_in=1800,
            scope="accounting.contacts",
            provider_account_id="new-xero-org",
            token_payload={"access_token": "new-access", "refresh_token": "new-refresh"},
        )
        with patch.object(XeroAdapter, "exchange_code", new=AsyncMock(return_value=tokens)):
            response = await admin_client.get(
                "/accounting/xero/callback",
                params={"code": "auth-code", "state": state},
            )
        assert response.status_code == 200
        assert response.json()["provider_account_id"] == "new-xero-org"
        assert await db.get(AccountingContact, mapping.id) is None
        current = await db.scalar(
            select(AccountingProvider).where(
                AccountingProvider.tenant_id == tenant.id,
                AccountingProvider.provider == "xero",
            )
        )
        assert current is not None
        assert "access_token" not in current.token_payload
        assert "refresh_token" not in current.token_payload

    async def test_callback_invalid_state(self, admin_client: Any) -> None:
        response = await admin_client.get(
            "/accounting/xero/callback",
            params={"code": "auth-code", "state": "not-a-signed-state"},
        )
        assert response.status_code == 400

    async def test_quickbooks_callback_uses_realm_id_query_param(
        self, admin_client: Any, db: Any, tenant: Any, monkeypatch: Any
    ) -> None:
        from app.accounting import quickbooks as qbo_module

        state = create_oauth_state("quickbooks", tenant.id, "nonce-456")
        # The token response intentionally omits realmId; the callback param wins.
        token_payload = {
            "access_token": "qbo-access",
            "refresh_token": "qbo-refresh",
            "expires_in": 3600,
            "scope": "com.intuit.quickbooks.accounting",
        }
        monkeypatch.setattr(qbo_module, "_post_token", AsyncMock(return_value=token_payload))

        response = await admin_client.get(
            "/accounting/quickbooks/callback",
            params={"code": "auth-code", "state": state, "realmId": "123456789"},
        )

        assert response.status_code == 200
        data = response.json()
        assert data["connected"] is True
        assert data["provider_account_id"] == "123456789"

        provider = await db.scalar(
            select(AccountingProvider).where(
                AccountingProvider.tenant_id == tenant.id,
                AccountingProvider.provider == "quickbooks",
            )
        )
        assert provider is not None
        assert provider.provider_account_id == "123456789"


class TestDisconnect:
    async def test_disconnect_deletes_tokens(self, admin_client: Any, db: Any, tenant: Any) -> None:
        provider = AccountingProvider(
            tenant_id=tenant.id,
            provider="xero",
            status="connected",
            encrypted_access_token=encrypt_token("access"),
            encrypted_refresh_token=encrypt_token("refresh"),
        )
        db.add(provider)
        await db.commit()

        response = await admin_client.post("/accounting/xero/disconnect")
        assert response.status_code == 200
        assert response.json()["status"] == "disconnected"

        remaining = await db.scalar(
            select(AccountingProvider).where(
                AccountingProvider.tenant_id == tenant.id,
                AccountingProvider.provider == "xero",
            )
        )
        assert remaining is None


class TestSync:
    async def test_sync_creates_mappings(
        self,
        admin_client: Any,
        db: Any,
        tenant: Any,
        contact: Contact,
        invoice: Invoice,
        payment: Payment,
    ) -> None:
        provider = AccountingProvider(
            tenant_id=tenant.id,
            provider="xero",
            status="connected",
            encrypted_access_token=encrypt_token("access"),
            encrypted_refresh_token=encrypt_token("refresh"),
            access_token_expires_at=datetime.utcnow() + timedelta(hours=1),
            provider_account_id="xero-tenant-id",
            token_payload={"payment_account_id": "bank-account-id"},
        )
        db.add(provider)
        await db.commit()

        adapter_mock = AsyncMock()
        adapter_mock.upsert_contact.return_value = UpsertResult(provider_id="xero-contact-id")
        adapter_mock.upsert_invoice.return_value = UpsertResult(provider_id="xero-invoice-id")
        adapter_mock.upsert_payment.return_value = UpsertResult(provider_id="xero-payment-id")

        configure_xero_double(adapter_mock)
        with (
            patch("app.accounting.xero_sync.XeroAdapter", return_value=adapter_mock),
            patch("app.accounting.sync.get_adapter", return_value=adapter_mock),
        ):
            response = await admin_client.post("/accounting/xero/sync")

        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "ok"
        assert data["summary"]["contacts"]["created"] == 1
        assert data["summary"]["contacts"]["skipped"] == 0
        assert data["summary"]["invoices"]["created"] == 1
        assert data["summary"]["invoices"]["skipped"] == 0
        assert data["summary"]["payments"]["created"] == 1
        assert data["summary"]["payments"]["skipped"] == 0

        contact_mapping = await db.scalar(
            select(AccountingContact).where(
                AccountingContact.tenant_id == tenant.id,
                AccountingContact.contact_id == contact.id,
            )
        )
        assert contact_mapping is not None
        assert contact_mapping.provider_id == "xero-contact-id"

    async def test_sync_is_idempotent(
        self, admin_client: Any, db: Any, tenant: Any, contact: Contact, invoice: Invoice
    ) -> None:
        provider = AccountingProvider(
            tenant_id=tenant.id,
            provider="xero",
            status="connected",
            encrypted_access_token=encrypt_token("access"),
            encrypted_refresh_token=encrypt_token("refresh"),
            access_token_expires_at=datetime.utcnow() + timedelta(hours=1),
            provider_account_id="xero-tenant-id",
            token_payload={"payment_account_id": "bank-account-id"},
        )
        db.add(provider)
        await db.commit()

        adapter_mock = AsyncMock()
        adapter_mock.upsert_contact.return_value = UpsertResult(provider_id="xero-contact-id")
        adapter_mock.upsert_invoice.return_value = UpsertResult(provider_id="xero-invoice-id")
        adapter_mock.upsert_payment.return_value = UpsertResult(provider_id="xero-payment-id")

        configure_xero_double(adapter_mock)
        with (
            patch("app.accounting.xero_sync.XeroAdapter", return_value=adapter_mock),
            patch("app.accounting.sync.get_adapter", return_value=adapter_mock),
        ):
            first = await admin_client.post("/accounting/xero/sync")
            second = await admin_client.post("/accounting/xero/sync")

        assert first.json()["summary"]["contacts"]["created"] == 1
        assert first.json()["summary"]["contacts"]["skipped"] == 0
        assert second.json()["summary"]["contacts"]["created"] == 0
        assert second.json()["summary"]["contacts"]["skipped"] == 1
        assert adapter_mock.upsert_contact.await_count == 1
        assert adapter_mock.upsert_invoice.await_count == 1

        contact_mapping = await db.scalar(
            select(AccountingContact).where(
                AccountingContact.tenant_id == tenant.id,
                AccountingContact.contact_id == contact.id,
            )
        )
        assert contact_mapping is not None

        invoice_mappings = list(
            (
                await db.execute(
                    select(AccountingInvoice).where(
                        AccountingInvoice.tenant_id == tenant.id,
                        AccountingInvoice.invoice_id == invoice.id,
                    )
                )
            )
            .scalars()
            .all()
        )
        assert len(invoice_mappings) == 1

    async def test_sync_refreshes_expired_token(
        self, admin_client: Any, db: Any, tenant: Any, contact: Contact
    ) -> None:
        provider = AccountingProvider(
            tenant_id=tenant.id,
            provider="xero",
            status="connected",
            encrypted_access_token=encrypt_token("old-access"),
            encrypted_refresh_token=encrypt_token("refresh-123"),
            access_token_expires_at=datetime.utcnow() - timedelta(minutes=5),
            provider_account_id="xero-tenant-id",
            token_payload={"payment_account_id": "bank-account-id"},
        )
        db.add(provider)
        await db.commit()

        refreshed = TokenResponse(
            access_token="new-access",
            refresh_token="refresh-123",
            expires_in=1800,
            scope="accounting.contacts",
            provider_account_id="xero-tenant-id",
            token_payload={"payment_account_id": "bank-account-id"},
        )
        adapter_mock = AsyncMock()
        adapter_mock.refresh_access_token = AsyncMock(return_value=refreshed)
        adapter_mock.upsert_contact.return_value = UpsertResult(provider_id="xero-contact-id")

        configure_xero_double(adapter_mock)
        with (
            patch("app.accounting.xero_sync.XeroAdapter", return_value=adapter_mock),
            patch("app.accounting.sync.get_adapter", return_value=adapter_mock),
        ):
            response = await admin_client.post("/accounting/xero/sync")

        assert response.status_code == 200
        adapter_mock.refresh_access_token.assert_awaited_once_with("refresh-123")
        await db.refresh(provider)
        assert decrypt_token(provider.encrypted_access_token) == "new-access"

    async def test_sync_failure_status_is_persisted(
        self, admin_client: Any, db: Any, tenant: Any, contact: Contact
    ) -> None:
        # Expired access token and no refresh token triggers a global error.
        provider = AccountingProvider(
            tenant_id=tenant.id,
            provider="xero",
            status="connected",
            encrypted_access_token=encrypt_token("access"),
            encrypted_refresh_token=None,
            access_token_expires_at=datetime.utcnow() - timedelta(minutes=5),
            provider_account_id="xero-tenant-id",
            token_payload={"payment_account_id": "bank-account-id"},
        )
        db.add(provider)
        await db.commit()

        with patch("app.accounting.sync.get_adapter", return_value=AsyncMock()):
            response = await admin_client.post("/accounting/xero/sync")

        assert response.status_code == 502
        status_response = await admin_client.get("/accounting/xero/status")
        assert status_response.status_code == 200
        data = status_response.json()
        assert data["last_sync_status"] == "error"
        assert "No refresh token available" in data["last_sync_error"]
        assert data["last_sync_at"] is not None


class TestAdapterHTTP:
    async def test_xero_token_exchange_makes_expected_calls(self, monkeypatch: Any) -> None:
        token_response = {
            "access_token": "access-123",
            "refresh_token": "refresh-123",
            "expires_in": 1800,
            "scope": "accounting.contacts",
        }
        connections = [{"tenantId": "tenant-1", "tenantName": "Test Ltd"}]

        async def fake_post(url: str, **kwargs: Any) -> Any:
            class Resp:
                status_code = 200

                def json(self) -> Any:
                    return token_response

            return Resp()

        async def fake_get(url: str, **kwargs: Any) -> Any:
            class Resp:
                status_code = 200

                def json(self) -> Any:
                    return connections

            return Resp()

        client_mock = AsyncMock()
        client_mock.__aenter__ = AsyncMock(return_value=client_mock)
        client_mock.__aexit__ = AsyncMock(return_value=False)
        client_mock.post = fake_post
        client_mock.get = fake_get

        with patch("httpx.AsyncClient", return_value=client_mock):
            adapter = XeroAdapter()
            result = await adapter.exchange_code("code", "https://test.local/callback")

        assert result.access_token == "access-123"
        assert result.refresh_token == "refresh-123"
        assert result.provider_account_id == "tenant-1"
