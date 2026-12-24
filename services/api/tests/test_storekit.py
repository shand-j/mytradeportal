"""StoreKit entitlement acknowledgement and server-notification tests."""

from datetime import datetime, timedelta
from types import SimpleNamespace
from typing import Any
from uuid import UUID, uuid4

import pytest
from app.models import Subscription
from app.routers.billing import is_subscription_active
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

pytestmark = pytest.mark.asyncio


def _transaction(tenant_id: str, **overrides: Any) -> SimpleNamespace:
    now = datetime.utcnow()
    values = {
        "appAccountToken": tenant_id,
        "productId": "com.mytradeportal.launch.pro_monthly",
        "originalTransactionId": "original-e2e-1",
        "transactionId": "transaction-e2e-1",
        "rawEnvironment": "Sandbox",
        "rawOfferType": None,
        "expiresDate": int((now + timedelta(days=30)).timestamp() * 1000),
        "purchaseDate": int(now.timestamp() * 1000),
        "revocationDate": None,
        "subscriptionGroupIdentifier": "com.mytradeportal.launch.subscriptions",
    }
    values.update(overrides)
    if isinstance(values["appAccountToken"], str):
        values["appAccountToken"] = UUID(values["appAccountToken"])
    return SimpleNamespace(**values)


def _mock_verifier(
    monkeypatch: pytest.MonkeyPatch, transaction: SimpleNamespace, namespace: str = "billing"
) -> None:
    monkeypatch.setattr(
        f"app.routers.{namespace}.verify_storekit_transaction",
        lambda _signed: transaction,
    )


async def test_acknowledge_activates_verified_storekit_entitlement(
    admin_client: AsyncClient,
    db: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tenant_id = admin_client.headers["X-Tenant-ID"]
    transaction = _transaction(tenant_id)
    _mock_verifier(monkeypatch, transaction)

    response = await admin_client.post(
        "/billing/entitlement/acknowledge",
        json={"signed_transaction": "x" * 40},
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "active"
    assert body["provider"] == "storekit"
    assert body["plan_key"] == "pro"
    assert body["storekit_product_id"] == transaction.productId
    subscription = await db.scalar(select(Subscription).where(Subscription.tenant_id == tenant_id))
    assert subscription is not None
    assert subscription.storekit_original_transaction_id == transaction.originalTransactionId
    assert "signed" not in str(subscription.provider_payload)
    assert is_subscription_active(subscription)


async def test_acknowledge_rejects_another_tenants_app_account_token(
    admin_client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _mock_verifier(monkeypatch, _transaction(str(uuid4())))

    response = await admin_client.post(
        "/billing/entitlement/acknowledge",
        json={"signed_transaction": "x" * 40},
    )

    assert response.status_code == 403


async def test_acknowledge_does_not_activate_expired_subscription(
    admin_client: AsyncClient,
    db: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tenant_id = admin_client.headers["X-Tenant-ID"]
    expired = int((datetime.utcnow() - timedelta(days=1)).timestamp() * 1000)
    _mock_verifier(monkeypatch, _transaction(tenant_id, expiresDate=expired))

    response = await admin_client.post(
        "/billing/entitlement/acknowledge",
        json={"signed_transaction": "x" * 40},
    )

    assert response.status_code == 200, response.text
    assert response.json()["status"] == "canceled"
    subscription = await db.scalar(select(Subscription).where(Subscription.tenant_id == tenant_id))
    assert subscription is not None
    assert not is_subscription_active(subscription)


async def test_acknowledge_rejects_unknown_product(
    admin_client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tenant_id = admin_client.headers["X-Tenant-ID"]
    _mock_verifier(monkeypatch, _transaction(tenant_id, productId="com.example.unrelated"))

    response = await admin_client.post(
        "/billing/entitlement/acknowledge",
        json={"signed_transaction": "x" * 40},
    )

    assert response.status_code == 400


async def test_appstore_notification_records_cancellation_at_period_end(
    admin_client: AsyncClient,
    db: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tenant_id = admin_client.headers["X-Tenant-ID"]
    transaction = _transaction(tenant_id)
    db.add(
        Subscription(
            tenant_id=tenant_id,
            plan_key="pro",
            status="active",
            storekit_original_transaction_id=transaction.originalTransactionId,
            storekit_auto_renew_status=True,
        )
    )
    await db.commit()
    _mock_verifier(monkeypatch, transaction, namespace="webhooks")
    notification = SimpleNamespace(
        data=SimpleNamespace(
            signedTransactionInfo="signed-transaction",
            signedRenewalInfo="signed-renewal",
        ),
        notificationUUID=str(uuid4()),
        rawNotificationType="DID_CHANGE_RENEWAL_STATUS",
    )
    renewal = SimpleNamespace(
        rawAutoRenewStatus=0,
        autoRenewProductId=transaction.productId,
    )
    monkeypatch.setattr(
        "app.routers.webhooks.verify_storekit_notification",
        lambda _signed: notification,
    )
    monkeypatch.setattr(
        "app.routers.webhooks.verify_storekit_renewal_info",
        lambda _signed: renewal,
    )

    response = await admin_client.post(
        "/webhooks/appstore",
        json={"signedPayload": "signed-notification"},
    )

    assert response.status_code == 200, response.text
    assert response.json() == {"status": "ok"}
    subscription = await db.scalar(select(Subscription).where(Subscription.tenant_id == tenant_id))
    assert subscription is not None
    assert subscription.status == "active"
    assert subscription.storekit_auto_renew_status is False
    assert subscription.scheduled_change_action == "cancel"
    assert subscription.current_period_end is not None
