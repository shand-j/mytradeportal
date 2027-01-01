"""Cross-channel entitlement ingestion, verification, and read-model tests."""

import hashlib
import hmac
import json
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import jwt
import pytest
import pytest_asyncio
from app import config as app_config
from app.database import engine
from app.dependencies import fair_use_guard, require_tier_feature
from app.entitlements import (
    app_store_entitlement_status,
    app_store_plan_key,
    entitlement_is_active,
    paddle_entitlement_status,
    select_effective_entitlement,
)
from app.models import AiAlertState, AiCallEvent, Subscription, SubscriptionEntitlement, Tenant
from app.plans import (
    PLAN_CATALOG,
    current_period,
    get_plan,
    lowest_plan_with_feature,
    resolve_plan_key,
)
from app.rls import set_tenant_in_session
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import HTTPException
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

pytestmark = pytest.mark.asyncio
_created_tenant_ids: set[UUID] = set()


@pytest_asyncio.fixture(autouse=True)
async def _cleanup_webhook_tenants() -> Any:
    yield
    if not _created_tenant_ids:
        return
    async with AsyncSession(engine) as session:
        for tenant_id in _created_tenant_ids:
            tenant = await session.get(Tenant, tenant_id)
            if tenant is not None:
                await session.delete(tenant)
        await session.commit()
    _created_tenant_ids.clear()


async def _create_tenant(*, paddle_subscription: bool = False) -> UUID:
    async with AsyncSession(engine) as session:
        tenant = Tenant(slug=f"ent-{uuid4().hex[:10]}", name="Entitlement Test Co")
        session.add(tenant)
        await session.flush()
        if paddle_subscription:
            session.add(
                Subscription(
                    tenant_id=tenant.id,
                    plan_key="pro",
                    status="incomplete",
                )
            )
        tenant_id = tenant.id
        await session.commit()
        _created_tenant_ids.add(tenant_id)
        return tenant_id


async def _fetch_entitlements(tenant_id: UUID) -> list[SubscriptionEntitlement]:
    async with AsyncSession(engine) as session:
        await set_tenant_in_session(session, tenant_id)
        rows = list(
            (
                await session.scalars(
                    select(SubscriptionEntitlement).where(
                        SubscriptionEntitlement.tenant_id == tenant_id
                    )
                )
            ).all()
        )
        for row in rows:
            session.expunge(row)
        return rows


async def _fetch_entitlement(
    tenant_id: UUID, channel: str | None = None
) -> SubscriptionEntitlement:
    rows = await _fetch_entitlements(tenant_id)
    if channel is not None:
        rows = [row for row in rows if row.channel == channel]
    assert len(rows) == 1
    return rows[0]


def _paddle_signature(body: bytes, secret: str) -> str:
    digest = hmac.new(secret.encode(), b"1234567890:" + body, hashlib.sha256).hexdigest()
    return f"ts=1234567890;h1={digest}"


def _paddle_event(
    tenant_id: UUID,
    *,
    event_type: str = "subscription.activated",
    event_id: str | None = None,
    status: str = "active",
    occurred_at: str = "2026-12-24T12:00:00Z",
    subscription_id: str | None = None,
) -> dict[str, Any]:
    return {
        "event_id": event_id or f"evt_{uuid4().hex}",
        "event_type": event_type,
        "occurred_at": occurred_at,
        "data": {
            "id": subscription_id or f"sub_{uuid4().hex}",
            "status": status,
            "custom_data": {"tenant_id": str(tenant_id), "plan_key": "pro"},
            "items": [
                {
                    "price": {"id": "pri_pro_month", "product_id": "pro_mtp_pro"},
                    "product": {"id": "pro_mtp_pro"},
                }
            ],
            "started_at": "2026-12-01T00:00:00Z",
            "current_billing_period": {
                "starts_at": "2026-12-01T00:00:00Z",
                # Relative future expiry: a hard-coded 2027-01-01 ends_at
                # time-bombed this fixture once that date passed, making
                # the entitlement inactive and failing CI on every PR.
                "ends_at": (datetime.now(UTC) + timedelta(days=30)).strftime("%Y-%m-%dT%H:%M:%SZ"),
            },
        },
    }


async def _post_paddle(
    client: AsyncClient, payload: dict[str, Any], secret: str = "whsec_entitlement_test"
) -> Any:
    body = json.dumps(payload).encode()
    return await client.post(
        "/webhooks/paddle",
        content=body,
        headers={
            "Paddle-Signature": _paddle_signature(body, secret),
            "Content-Type": "application/json",
        },
    )


@pytest.fixture
def apple_signing(monkeypatch: pytest.MonkeyPatch) -> ec.EllipticCurvePrivateKey:
    private_key = ec.generate_private_key(ec.SECP256R1())
    public_pem = (
        private_key.public_key()
        .public_bytes(
            serialization.Encoding.PEM,
            serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        .decode()
    )
    monkeypatch.setattr("app.app_store.APP_STORE_NOTIFICATION_PUBLIC_KEY", public_pem)
    monkeypatch.setattr("app.app_store.APP_STORE_BUNDLE_ID", "uk.co.mytradeportal.app")
    monkeypatch.setattr("app.app_store.APP_STORE_ENVIRONMENT", "Sandbox")
    monkeypatch.setattr(
        "app.entitlements.APP_STORE_PRODUCT_PLAN_MAP",
        json.dumps({"uk.co.mytradeportal.pro": "pro"}),
    )
    return private_key


def _signed_app_store_notification(
    private_key: ec.EllipticCurvePrivateKey,
    tenant_id: UUID | None,
    *,
    notification_type: str = "SUBSCRIBED",
    subtype: str | None = None,
    event_id: str | None = None,
    signed_date: int = 1_800_000_000_000,
    auto_renew_status: int | str = 1,
    subscription_id: str = "1000000000000001",
) -> str:
    transaction = {
        "originalTransactionId": subscription_id,
        "productId": "uk.co.mytradeportal.pro",
        "purchaseDate": signed_date - 1000,
        "originalPurchaseDate": signed_date - 1000,
        "expiresDate": signed_date + 2_592_000_000,
    }
    if tenant_id is not None:
        transaction["appAccountToken"] = str(tenant_id)
    renewal = {
        "originalTransactionId": subscription_id,
        "autoRenewStatus": auto_renew_status,
    }
    if notification_type == "DID_FAIL_TO_RENEW" and subtype == "GRACE_PERIOD":
        renewal["gracePeriodExpiresDate"] = signed_date + 5_184_000_000
    notification: dict[str, Any] = {
        "notificationType": notification_type,
        "notificationUUID": event_id or str(uuid4()),
        "signedDate": signed_date,
        "data": {
            "bundleId": "uk.co.mytradeportal.app",
            "environment": "Sandbox",
            "signedTransactionInfo": jwt.encode(transaction, private_key, algorithm="ES256"),
            "signedRenewalInfo": jwt.encode(renewal, private_key, algorithm="ES256"),
        },
    }
    if subtype:
        notification["subtype"] = subtype
    return jwt.encode(notification, private_key, algorithm="ES256")


@pytest.mark.parametrize(
    ("event_type", "provider_status", "expected"),
    [
        ("subscription.activated", "active", "active"),
        ("subscription.activated", "trialing", "active"),
        ("subscription.updated", "past_due", "billing_retry"),
        ("subscription.canceled", "canceled", "canceled"),
        ("subscription.updated", "paused", "canceled"),
        ("subscription.updated", "future_unknown_status", "expired"),
        ("subscription.updated", None, "expired"),
    ],
)
async def test_paddle_status_mapper_is_defensive(
    event_type: str, provider_status: str | None, expected: str
) -> None:
    assert paddle_entitlement_status(event_type, provider_status) == expected


@pytest.mark.parametrize(
    ("notification_type", "subtype", "auto_renew", "expected"),
    [
        ("SUBSCRIBED", "INITIAL_BUY", 1, "active"),
        ("DID_RENEW", None, "1", "active"),
        ("DID_FAIL_TO_RENEW", "GRACE_PERIOD", 0, "grace"),
        ("DID_FAIL_TO_RENEW", None, "0", "billing_retry"),
        ("EXPIRED", None, 0, "expired"),
        ("GRACE_PERIOD_EXPIRED", None, 0, "expired"),
        ("REFUND", None, 0, "refunded"),
        ("REVOKE", None, 0, "refunded"),
        ("DID_CHANGE_RENEWAL_STATUS", "AUTO_RENEW_DISABLED", 0, "active"),
        ("DID_CHANGE_RENEWAL_STATUS", "AUTO_RENEW_ENABLED", "1", "active"),
    ],
)
async def test_app_store_status_mapper(
    notification_type: str, subtype: str | None, auto_renew: int | str, expected: str
) -> None:
    assert app_store_entitlement_status(notification_type, subtype, auto_renew) == expected


async def test_paddle_activated_creates_entitlement(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    tenant_id = await _create_tenant(paddle_subscription=True)
    monkeypatch.setattr(
        "app.paddle_client.settings.paddle_webhook_secret", "whsec_entitlement_test"
    )
    event = _paddle_event(tenant_id)

    response = await _post_paddle(client, event)

    assert response.status_code == 200, response.text
    row = await _fetch_entitlement(tenant_id)
    assert row.channel == "paddle"
    assert row.plan_key == "pro"
    assert row.status == "active"
    assert row.event_id == event["event_id"]
    assert row.expires_at == datetime.strptime(
        event["data"]["current_billing_period"]["ends_at"], "%Y-%m-%dT%H:%M:%SZ"
    )
    assert row.raw_event_json["id"] == event["data"]["id"]
    assert entitlement_is_active(row)


async def test_paddle_replay_and_out_of_order_events_do_not_regress_state(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    tenant_id = await _create_tenant(paddle_subscription=True)
    monkeypatch.setattr(
        "app.paddle_client.settings.paddle_webhook_secret", "whsec_entitlement_test"
    )
    subscription_id = f"sub_{uuid4().hex}"
    current = _paddle_event(
        tenant_id,
        event_type="subscription.updated",
        occurred_at="2026-12-24T12:00:00Z",
        subscription_id=subscription_id,
    )
    stale = _paddle_event(
        tenant_id,
        event_type="subscription.past_due",
        status="past_due",
        occurred_at="2026-12-24T11:00:00Z",
        subscription_id=subscription_id,
    )

    first = await _post_paddle(client, current)
    stale_response = await _post_paddle(client, stale)
    replay = await _post_paddle(client, current)

    assert first.status_code == 200
    assert stale_response.status_code == 200
    assert replay.json()["status"] == "duplicate"
    row = await _fetch_entitlement(tenant_id)
    assert row.event_id == current["event_id"]
    assert row.status == "active"


async def test_paddle_equal_timestamps_use_event_id_as_tie_breaker(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    tenant_id = await _create_tenant(paddle_subscription=True)
    monkeypatch.setattr(
        "app.paddle_client.settings.paddle_webhook_secret", "whsec_entitlement_test"
    )
    subscription_id = f"sub_{uuid4().hex}"
    occurred_at = "2026-12-24T12:00:00Z"
    current = _paddle_event(
        tenant_id,
        event_id="evt_b",
        occurred_at=occurred_at,
        subscription_id=subscription_id,
    )
    lower = _paddle_event(
        tenant_id,
        event_id="evt_a",
        event_type="subscription.canceled",
        status="canceled",
        occurred_at=occurred_at,
        subscription_id=subscription_id,
    )
    higher = _paddle_event(
        tenant_id,
        event_id="evt_c",
        event_type="subscription.canceled",
        status="canceled",
        occurred_at=occurred_at,
        subscription_id=subscription_id,
    )

    await _post_paddle(client, current)
    lower_response = await _post_paddle(client, lower)
    assert lower_response.status_code == 200
    assert (await _fetch_entitlement(tenant_id)).status == "active"

    higher_response = await _post_paddle(client, higher)
    assert higher_response.status_code == 200
    row = await _fetch_entitlement(tenant_id)
    assert row.event_id == "evt_c"
    assert row.status == "canceled"


async def test_paddle_pending_cancellation_clears_only_on_terminal_provider_state(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    tenant_id = await _create_tenant(paddle_subscription=True)
    monkeypatch.setattr(
        "app.paddle_client.settings.paddle_webhook_secret", "whsec_entitlement_test"
    )
    subscription_id = f"sub_{uuid4().hex}"
    activated = _paddle_event(tenant_id, subscription_id=subscription_id)
    await _post_paddle(client, activated)
    pending_at = datetime(2026, 12, 24, 12, 30)
    async with AsyncSession(engine) as session:
        await set_tenant_in_session(session, tenant_id)
        entitlement = await session.scalar(
            select(SubscriptionEntitlement).where(SubscriptionEntitlement.tenant_id == tenant_id)
        )
        subscription = await session.scalar(
            select(Subscription).where(Subscription.tenant_id == tenant_id)
        )
        assert entitlement is not None and subscription is not None
        for row in (entitlement, subscription):
            row.cancellation_pending_at = pending_at
            row.provider_error = "cancellation_failed"
        await session.commit()

    updated = _paddle_event(
        tenant_id,
        event_type="subscription.updated",
        occurred_at="2026-12-24T13:00:00Z",
        subscription_id=subscription_id,
    )
    await _post_paddle(client, updated)
    async with AsyncSession(engine) as session:
        await set_tenant_in_session(session, tenant_id)
        entitlement = await session.scalar(
            select(SubscriptionEntitlement).where(SubscriptionEntitlement.tenant_id == tenant_id)
        )
        subscription = await session.scalar(
            select(Subscription).where(Subscription.tenant_id == tenant_id)
        )
        assert entitlement is not None and subscription is not None
        assert entitlement.cancellation_pending_at == pending_at
        assert entitlement.provider_error == "cancellation_failed"
        assert subscription.cancellation_pending_at == pending_at
        assert subscription.provider_error == "cancellation_failed"

    canceled = _paddle_event(
        tenant_id,
        event_type="subscription.canceled",
        status="canceled",
        occurred_at="2026-12-24T14:00:00Z",
        subscription_id=subscription_id,
    )
    await _post_paddle(client, canceled)
    row = await _fetch_entitlement(tenant_id)
    assert row.status == "canceled"
    assert row.cancellation_pending_at is None
    assert row.provider_error is None
    async with AsyncSession(engine) as session:
        subscription = await session.scalar(
            select(Subscription).where(Subscription.tenant_id == tenant_id)
        )
        assert subscription is not None
        assert subscription.cancellation_pending_at is None
        assert subscription.provider_error is None


async def test_paddle_canceled_revokes_entitlement(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    tenant_id = await _create_tenant(paddle_subscription=True)
    monkeypatch.setattr(
        "app.paddle_client.settings.paddle_webhook_secret", "whsec_entitlement_test"
    )
    subscription_id = f"sub_{uuid4().hex}"
    activated = _paddle_event(tenant_id, subscription_id=subscription_id)
    canceled = _paddle_event(
        tenant_id,
        event_type="subscription.canceled",
        status="canceled",
        occurred_at="2026-12-24T13:00:00Z",
        subscription_id=subscription_id,
    )
    canceled["data"]["canceled_at"] = "2026-12-24T13:00:00Z"

    await _post_paddle(client, activated)
    response = await _post_paddle(client, canceled)

    assert response.status_code == 200
    row = await _fetch_entitlement(tenant_id)
    assert row.status == "canceled"
    assert row.canceled_at == datetime(2026, 12, 24, 13, 0)
    assert not entitlement_is_active(row)


async def test_app_store_subscribed_creates_entitlement_and_replay_is_idempotent(
    client: AsyncClient,
    apple_signing: ec.EllipticCurvePrivateKey,
) -> None:
    tenant_id = await _create_tenant()
    signed_payload = _signed_app_store_notification(apple_signing, tenant_id)

    first = await client.post("/webhooks/app-store", json={"signedPayload": signed_payload})
    replay = await client.post("/webhooks/app-store", json={"signedPayload": signed_payload})

    assert first.status_code == 200, first.text
    assert first.json()["status"] == "applied"
    assert replay.json()["status"] == "duplicate"
    row = await _fetch_entitlement(tenant_id)
    assert row.channel == "app_store"
    assert row.plan_key == "pro"
    assert row.status == "active"
    assert row.raw_event_json["transaction"]["appAccountToken"] == str(tenant_id)


async def test_app_store_auto_renew_off_keeps_access_until_expiry(
    client: AsyncClient,
    apple_signing: ec.EllipticCurvePrivateKey,
) -> None:
    tenant_id = await _create_tenant()
    subscribed = _signed_app_store_notification(apple_signing, tenant_id)
    disabled = _signed_app_store_notification(
        apple_signing,
        tenant_id,
        notification_type="DID_CHANGE_RENEWAL_STATUS",
        subtype="AUTO_RENEW_DISABLED",
        signed_date=1_800_000_100_000,
        auto_renew_status=0,
    )

    await client.post("/webhooks/app-store", json={"signedPayload": subscribed})
    response = await client.post("/webhooks/app-store", json={"signedPayload": disabled})

    assert response.status_code == 200, response.text
    row = await _fetch_entitlement(tenant_id)
    assert row.status == "active"
    assert row.auto_renew_enabled is False
    assert row.canceled_at is None
    assert row.expires_at == datetime.fromtimestamp(1_802_592_100, UTC).replace(tzinfo=None)
    assert entitlement_is_active(row)


async def test_app_store_auto_renew_on_accepts_string_flag(
    client: AsyncClient,
    apple_signing: ec.EllipticCurvePrivateKey,
) -> None:
    tenant_id = await _create_tenant()
    enabled = _signed_app_store_notification(
        apple_signing,
        tenant_id,
        notification_type="DID_CHANGE_RENEWAL_STATUS",
        subtype="AUTO_RENEW_ENABLED",
        auto_renew_status="1",
    )

    response = await client.post("/webhooks/app-store", json={"signedPayload": enabled})

    assert response.status_code == 200, response.text
    row = await _fetch_entitlement(tenant_id)
    assert row.status == "active"
    assert row.auto_renew_enabled is True


async def test_app_store_expiry_revokes_access(
    client: AsyncClient,
    apple_signing: ec.EllipticCurvePrivateKey,
) -> None:
    tenant_id = await _create_tenant()
    expired = _signed_app_store_notification(
        apple_signing,
        tenant_id,
        notification_type="EXPIRED",
        auto_renew_status=0,
    )

    response = await client.post("/webhooks/app-store", json={"signedPayload": expired})

    assert response.status_code == 200, response.text
    row = await _fetch_entitlement(tenant_id)
    assert row.status == "expired"
    assert not entitlement_is_active(row)


async def test_app_store_out_of_order_renewal_is_stale(
    client: AsyncClient,
    apple_signing: ec.EllipticCurvePrivateKey,
) -> None:
    tenant_id = await _create_tenant()
    current_event_id = str(uuid4())
    current = _signed_app_store_notification(
        apple_signing,
        tenant_id,
        event_id=current_event_id,
        signed_date=1_800_000_100_000,
    )
    stale = _signed_app_store_notification(
        apple_signing,
        tenant_id,
        notification_type="DID_RENEW",
        signed_date=1_800_000_000_000,
    )

    await client.post("/webhooks/app-store", json={"signedPayload": current})
    response = await client.post("/webhooks/app-store", json={"signedPayload": stale})

    assert response.status_code == 200
    assert response.json()["status"] == "stale"
    row = await _fetch_entitlement(tenant_id)
    assert row.event_id == current_event_id
    assert row.event_occurred_at == datetime.fromtimestamp(1_800_000_100, UTC).replace(tzinfo=None)
    assert row.status == "active"


async def test_app_store_equal_timestamps_use_event_id_as_tie_breaker(
    client: AsyncClient,
    apple_signing: ec.EllipticCurvePrivateKey,
) -> None:
    tenant_id = await _create_tenant()
    current = _signed_app_store_notification(
        apple_signing,
        tenant_id,
        event_id="evt-b",
    )
    lower = _signed_app_store_notification(
        apple_signing,
        tenant_id,
        notification_type="REFUND",
        event_id="evt-a",
        auto_renew_status=0,
    )
    higher = _signed_app_store_notification(
        apple_signing,
        tenant_id,
        notification_type="REFUND",
        event_id="evt-c",
        auto_renew_status=0,
    )

    await client.post("/webhooks/app-store", json={"signedPayload": current})
    lower_response = await client.post("/webhooks/app-store", json={"signedPayload": lower})
    assert lower_response.json()["status"] == "stale"
    assert (await _fetch_entitlement(tenant_id)).status == "active"

    higher_response = await client.post("/webhooks/app-store", json={"signedPayload": higher})
    assert higher_response.json()["status"] == "applied"
    row = await _fetch_entitlement(tenant_id)
    assert row.event_id == "evt-c"
    assert row.status == "refunded"


async def test_app_store_refund_revokes_access(
    client: AsyncClient,
    apple_signing: ec.EllipticCurvePrivateKey,
) -> None:
    tenant_id = await _create_tenant()
    subscribed = _signed_app_store_notification(apple_signing, tenant_id)
    refund = _signed_app_store_notification(
        apple_signing,
        tenant_id,
        notification_type="REFUND",
        signed_date=1_800_000_100_000,
    )

    await client.post("/webhooks/app-store", json={"signedPayload": subscribed})
    response = await client.post("/webhooks/app-store", json={"signedPayload": refund})

    assert response.status_code == 200
    row = await _fetch_entitlement(tenant_id)
    assert row.status == "refunded"
    assert row.canceled_at is not None
    assert not entitlement_is_active(row)


async def test_cross_channel_state_derives_access_without_overwrites(
    client: AsyncClient,
    apple_signing: ec.EllipticCurvePrivateKey,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tenant_id = await _create_tenant(paddle_subscription=True)
    monkeypatch.setattr(
        "app.paddle_client.settings.paddle_webhook_secret", "whsec_entitlement_test"
    )
    paddle_event = _paddle_event(tenant_id)
    apple_event = _signed_app_store_notification(apple_signing, tenant_id)

    await _post_paddle(client, paddle_event)
    await client.post("/webhooks/app-store", json={"signedPayload": apple_event})

    rows = await _fetch_entitlements(tenant_id)
    assert {row.channel for row in rows} == {"paddle", "app_store"}
    effective = select_effective_entitlement(rows, now=datetime(2026, 12, 25))
    assert effective is not None and effective.channel == "app_store"
    assert entitlement_is_active(effective, now=datetime(2026, 12, 25))

    refund = _signed_app_store_notification(
        apple_signing,
        tenant_id,
        notification_type="REFUND",
        signed_date=1_800_000_100_000,
        auto_renew_status=0,
    )
    await client.post("/webhooks/app-store", json={"signedPayload": refund})
    rows = await _fetch_entitlements(tenant_id)
    effective = select_effective_entitlement(rows, now=datetime(2026, 12, 25))
    assert effective is not None and effective.channel == "paddle"
    assert effective.status == "active"
    assert {row.channel: row.status for row in rows} == {
        "paddle": "active",
        "app_store": "refunded",
    }

    stale = _signed_app_store_notification(
        apple_signing,
        tenant_id,
        notification_type="DID_RENEW",
        signed_date=1_800_000_050_000,
    )
    stale_response = await client.post("/webhooks/app-store", json={"signedPayload": stale})
    assert stale_response.json()["status"] == "stale"

    canceled = _paddle_event(
        tenant_id,
        event_type="subscription.canceled",
        status="canceled",
        occurred_at="2026-12-24T13:00:00Z",
        subscription_id=paddle_event["data"]["id"],
    )
    await _post_paddle(client, canceled)
    rows = await _fetch_entitlements(tenant_id)
    assert {row.channel: row.status for row in rows} == {
        "paddle": "canceled",
        "app_store": "refunded",
    }
    assert not any(entitlement_is_active(row, now=datetime(2026, 12, 25)) for row in rows)


async def test_app_store_grace_then_billing_retry(
    client: AsyncClient,
    apple_signing: ec.EllipticCurvePrivateKey,
) -> None:
    tenant_id = await _create_tenant()
    grace = _signed_app_store_notification(
        apple_signing,
        tenant_id,
        notification_type="DID_FAIL_TO_RENEW",
        subtype="GRACE_PERIOD",
        auto_renew_status=0,
    )
    retry = _signed_app_store_notification(
        apple_signing,
        tenant_id,
        notification_type="DID_FAIL_TO_RENEW",
        signed_date=1_800_000_100_000,
        auto_renew_status=0,
    )

    await client.post("/webhooks/app-store", json={"signedPayload": grace})
    grace_row = await _fetch_entitlement(tenant_id)
    assert grace_row.status == "grace"
    expected_grace_expiry = datetime.fromtimestamp(
        (1_800_000_000_000 + 5_184_000_000) // 1000, UTC
    ).replace(tzinfo=None)
    assert grace_row.expires_at == expected_grace_expiry
    await client.post("/webhooks/app-store", json={"signedPayload": retry})
    assert (await _fetch_entitlement(tenant_id)).status == "billing_retry"


async def test_nested_app_store_jws_uses_each_tokens_own_verification_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.app_store import decode_app_store_notification

    outer_key = ec.generate_private_key(ec.SECP256R1())
    transaction_key = ec.generate_private_key(ec.SECP256R1())
    renewal_key = ec.generate_private_key(ec.SECP256R1())
    tenant_id = uuid4()
    transaction_token = jwt.encode(
        {
            "appAccountToken": str(tenant_id),
            "originalTransactionId": "1000000000000001",
            "productId": "uk.co.mytradeportal.pro",
        },
        transaction_key,
        algorithm="ES256",
    )
    renewal_token = jwt.encode(
        {"originalTransactionId": "1000000000000001", "autoRenewStatus": 1},
        renewal_key,
        algorithm="ES256",
    )
    outer_token = jwt.encode(
        {
            "notificationType": "SUBSCRIBED",
            "notificationUUID": str(uuid4()),
            "data": {
                "bundleId": "uk.co.mytradeportal.app",
                "environment": "Sandbox",
                "signedTransactionInfo": transaction_token,
                "signedRenewalInfo": renewal_token,
            },
        },
        outer_key,
        algorithm="ES256",
    )
    keys = {
        outer_token: outer_key.public_key(),
        transaction_token: transaction_key.public_key(),
        renewal_token: renewal_key.public_key(),
    }
    verified_tokens: list[str] = []

    def key_for_token(token: str) -> ec.EllipticCurvePublicKey:
        verified_tokens.append(token)
        return keys[token]

    monkeypatch.setattr("app.app_store.APP_STORE_NOTIFICATION_PUBLIC_KEY", None)
    monkeypatch.setattr("app.app_store.APP_STORE_BUNDLE_ID", "uk.co.mytradeportal.app")
    monkeypatch.setattr("app.app_store.APP_STORE_ENVIRONMENT", "Sandbox")
    monkeypatch.setattr("app.app_store._x5c_public_key", key_for_token)

    _, transaction, renewal = decode_app_store_notification(outer_token)

    assert transaction["appAccountToken"] == str(tenant_id)
    assert renewal["autoRenewStatus"] == 1
    assert verified_tokens == [outer_token, transaction_token, renewal_token]


async def test_app_store_rejects_invalid_signature(
    client: AsyncClient,
    apple_signing: ec.EllipticCurvePrivateKey,
) -> None:
    tenant_id = await _create_tenant()
    other_key = ec.generate_private_key(ec.SECP256R1())
    forged = _signed_app_store_notification(other_key, tenant_id)

    response = await client.post("/webhooks/app-store", json={"signedPayload": forged})

    assert response.status_code == 401


async def test_app_store_unmatched_account_token_changes_no_entitlement(
    client: AsyncClient,
    apple_signing: ec.EllipticCurvePrivateKey,
) -> None:
    signed_payload = _signed_app_store_notification(apple_signing, uuid4())

    response = await client.post("/webhooks/app-store", json={"signedPayload": signed_payload})

    assert response.status_code == 200
    assert response.json()["status"] == "unmatched"


async def test_entitlement_requires_authentication(client: AsyncClient) -> None:
    response = await client.get("/billing/entitlement")
    assert response.status_code == 401


async def test_entitlement_read_returns_current_plan(
    admin_client: AsyncClient, db: AsyncSession
) -> None:
    tenant_id = UUID(admin_client.headers["X-Tenant-ID"])
    db.add(
        SubscriptionEntitlement(
            tenant_id=tenant_id,
            channel="app_store",
            product_id="uk.co.mytradeportal.pro",
            plan_key="pro",
            subscription_id="1000000000000001",
            status="active",
            expires_at=datetime.utcnow() + timedelta(days=30),
            started_at=datetime.utcnow(),
            event_id=str(uuid4()),
            event_occurred_at=datetime.utcnow(),
            raw_event_json={"fixture": True},
        )
    )
    await db.commit()

    response = await admin_client.get("/billing/entitlement")

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["plan"] == "pro"
    assert body["channel"] == "app_store"
    assert body["status"] == "active"
    assert body["is_active"] is True
    assert body["expires_at"] is not None


async def test_entitlement_read_returns_null_before_first_purchase(
    admin_client: AsyncClient,
) -> None:
    response = await admin_client.get("/billing/entitlement")
    assert response.status_code == 200
    assert response.json() is None


@pytest.mark.parametrize(
    ("tier", "expected_seats"),
    [("sole_trader", 1), ("pro", 5), ("team", 15)],
)
async def test_app_store_entitlement_unlocks_staff_api_and_effective_plan(
    uncomped_admin_client: AsyncClient,
    db: AsyncSession,
    tier: str,
    expected_seats: int,
) -> None:
    admin_client = uncomped_admin_client
    tenant_id = UUID(admin_client.headers["X-Tenant-ID"])
    db.add(
        Subscription(
            tenant_id=tenant_id,
            plan_key="sole_trader",
            status="trial_expired",
            trial_ends_at=datetime.utcnow() - timedelta(days=1),
        )
    )
    db.add(
        SubscriptionEntitlement(
            tenant_id=tenant_id,
            channel="app_store",
            product_id=f"com.mytradeportal.launch.{tier.replace('sole_trader', 'sole')}_monthly",
            plan_key=tier,
            subscription_id=f"apple-{tier}",
            status="active",
            expires_at=datetime.utcnow() + timedelta(days=30),
            started_at=datetime.utcnow(),
            event_id=str(uuid4()),
            event_occurred_at=datetime.utcnow(),
            raw_event_json={"fixture": True},
        )
    )
    await db.commit()

    contacts = await admin_client.get("/contacts")
    status = await admin_client.get("/auth/tenant-status")
    subscription = await admin_client.get("/billing/subscription")

    assert contacts.status_code == 200, contacts.text
    assert status.json()["access"] == "active"
    assert subscription.status_code == 200, subscription.text
    assert subscription.json()["plan_key"] == tier
    assert subscription.json()["seats"] == expected_seats


async def test_unknown_active_entitlement_plan_falls_back_to_legacy_tier(
    uncomped_admin_client: AsyncClient, db: AsyncSession
) -> None:
    tenant_id = UUID(uncomped_admin_client.headers["X-Tenant-ID"])
    db.add(Subscription(tenant_id=tenant_id, plan_key="team", status="active"))
    db.add(
        SubscriptionEntitlement(
            tenant_id=tenant_id,
            channel="app_store",
            product_id="com.mytradeportal.launch.unknown",
            plan_key="unknown",
            subscription_id="apple-unknown",
            status="active",
            expires_at=datetime.utcnow() + timedelta(days=30),
            event_id=str(uuid4()),
            event_occurred_at=datetime.utcnow(),
            raw_event_json={"fixture": True},
        )
    )
    await db.commit()

    response = await uncomped_admin_client.get("/billing/subscription")

    assert response.status_code == 200, response.text
    assert response.json()["plan_key"] == "team"
    assert response.json()["seats"] == 15


async def test_expired_app_store_entitlement_does_not_unlock_staff_api(
    uncomped_admin_client: AsyncClient, db: AsyncSession
) -> None:
    admin_client = uncomped_admin_client
    tenant_id = UUID(admin_client.headers["X-Tenant-ID"])
    db.add(
        Subscription(
            tenant_id=tenant_id,
            plan_key="sole_trader",
            status="trial_expired",
            trial_ends_at=datetime.utcnow() - timedelta(days=1),
        )
    )
    db.add(
        SubscriptionEntitlement(
            tenant_id=tenant_id,
            channel="app_store",
            product_id="com.mytradeportal.launch.pro_monthly",
            plan_key="pro",
            subscription_id="apple-expired",
            status="expired",
            expires_at=datetime.utcnow() - timedelta(days=1),
            event_id=str(uuid4()),
            event_occurred_at=datetime.utcnow(),
            raw_event_json={"fixture": True},
        )
    )
    await db.commit()

    response = await admin_client.get("/contacts")

    assert response.status_code == 402
    assert response.json()["detail"] == "subscription_required"


@pytest.mark.parametrize(
    ("product_id", "expected_plan"),
    [
        ("com.mytradeportal.launch.sole_monthly", "sole_trader"),
        ("com.mytradeportal.launch.sole_annual", "sole_trader"),
        ("com.mytradeportal.launch.pro_monthly", "pro"),
        ("com.mytradeportal.launch.pro_annual", "pro"),
        ("com.mytradeportal.launch.team_monthly", "team"),
        ("com.mytradeportal.launch.team_annual", "team"),
    ],
)
def test_every_storekit_product_maps_to_its_tier(
    monkeypatch: pytest.MonkeyPatch, product_id: str, expected_plan: str
) -> None:
    monkeypatch.setattr(
        "app.entitlements.APP_STORE_PRODUCT_PLAN_MAP",
        json.dumps({product_id: expected_plan}),
    )

    assert app_store_plan_key(product_id) == expected_plan


# --- Flat-plan catalog and capability gates (existing coverage) --------------


@pytest_asyncio.fixture(loop_scope="function")
async def tenant(db: AsyncSession) -> Tenant:
    """A fresh tenant with its RLS context set on the shared session."""
    tenant = Tenant(slug=f"ent-{uuid4().hex[:8]}", name="Entitlements Test")
    db.add(tenant)
    await db.flush()
    await set_tenant_in_session(db, tenant.id)
    return tenant


async def _seed_ai_events(
    db: AsyncSession, tenant: Tenant, count: int, *, at: datetime | None = None
) -> None:
    created = at or datetime.utcnow()
    for _ in range(count):
        db.add(AiCallEvent(tenant_id=tenant.id, feature="quote_draft", created_at=created))
    await db.flush()


def test_plan_catalog_matches_flat_pricing() -> None:
    by_key = {plan.key: plan for plan in PLAN_CATALOG}
    assert set(by_key) == {"sole_trader", "pro", "team"}

    assert (by_key["sole_trader"].monthly_price_gbp, by_key["sole_trader"].annual_price_gbp) == (
        39,
        390,
    )
    assert (by_key["pro"].monthly_price_gbp, by_key["pro"].annual_price_gbp) == (59, 590)
    assert (by_key["team"].monthly_price_gbp, by_key["team"].annual_price_gbp) == (119, 1190)
    assert by_key["pro"].featured is True

    for plan in PLAN_CATALOG:
        assert plan.monthly_price_env.startswith("PADDLE_PRICE_ID_")
        assert plan.annual_price_env.startswith("PADDLE_PRICE_ID_")
        assert "pri_" not in plan.monthly_price_env


def test_plan_catalog_tiers_differ_by_capability_only() -> None:
    sole, pro, team = (get_plan(key) for key in ("sole_trader", "pro", "team"))

    base = {
        "portal",
        "ai_quote_draft",
        "chase_sequences",
        "online_payments",
        "data_export",
        "customer_portal",
        "intake_brief",
        "sms_reminders",
    }
    assert sole.features == frozenset(base)
    assert pro.features == frozenset(
        base
        | {
            "drawing_analysis",
            "customer_chat_assistant",
            "certificates",
            "multi_user_scheduling",
        }
    )
    assert team.features == frozenset(pro.features | {"roles_permissions", "team_reporting"})

    for plan in PLAN_CATALOG:
        assert not hasattr(plan, "ai_allowance_monthly")
        assert not hasattr(plan, "overage_behavior")
        assert not hasattr(plan, "min_seats")
        assert not hasattr(plan, "pooled_allowance")


def test_legacy_plan_key_mapping() -> None:
    assert resolve_plan_key("starter") == "sole_trader"
    assert resolve_plan_key("pro") == "pro"
    assert resolve_plan_key("business") == "team"
    assert get_plan("starter").key == "sole_trader"
    assert get_plan("business").key == "team"
    with pytest.raises(KeyError):
        get_plan("enterprise")


def test_lowest_plan_with_feature_powers_upgrade_hints() -> None:
    assert lowest_plan_with_feature("portal").key == "sole_trader"  # type: ignore[union-attr]
    assert lowest_plan_with_feature("drawing_analysis").key == "pro"  # type: ignore[union-attr]
    assert lowest_plan_with_feature("roles_permissions").key == "team"  # type: ignore[union-attr]
    assert lowest_plan_with_feature("not_a_feature") is None


async def test_tier_feature_gate_allows_pro_capability_on_pro(
    db: AsyncSession, tenant: Tenant
) -> None:
    db.add(Subscription(tenant_id=tenant.id, plan_key="pro", status="active"))
    await db.flush()

    gate = require_tier_feature("drawing_analysis")
    assert await gate(tenant, db) is tenant


async def test_tier_feature_gate_403_for_sole_trader_on_pro_capability(
    db: AsyncSession, tenant: Tenant
) -> None:
    db.add(Subscription(tenant_id=tenant.id, plan_key="sole_trader", status="active"))
    await db.flush()

    gate = require_tier_feature("drawing_analysis")
    with pytest.raises(HTTPException) as exc_info:
        await gate(tenant, db)
    assert exc_info.value.status_code == 403
    detail = exc_info.value.detail
    assert isinstance(detail, dict)
    assert detail["detail"] == "feature_not_in_plan"
    assert detail["feature"] == "drawing_analysis"
    assert detail["current_plan"] == "sole_trader"
    assert "Pro" in detail["upgrade_hint"]


async def test_tier_feature_gate_defaults_to_sole_trader_without_subscription(
    db: AsyncSession, tenant: Tenant
) -> None:
    gate = require_tier_feature("multi_user_scheduling")
    with pytest.raises(HTTPException) as exc_info:
        await gate(tenant, db)
    assert exc_info.value.status_code == 403
    detail = exc_info.value.detail
    assert isinstance(detail, dict)
    assert "Pro" in detail["upgrade_hint"]

    base_gate = require_tier_feature("ai_quote_draft")
    assert await base_gate(tenant, db) is tenant


async def test_tier_feature_gate_resolves_legacy_plan_keys(
    db: AsyncSession, tenant: Tenant
) -> None:
    db.add(Subscription(tenant_id=tenant.id, plan_key="business", status="active"))
    await db.flush()

    gate = require_tier_feature("team_reporting")
    assert await gate(tenant, db) is tenant


async def test_fair_use_burst_limit_returns_429_with_retry_after(
    db: AsyncSession, tenant: Tenant, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(app_config, "AI_BURST_LIMIT_PER_HOUR", 3)
    await _seed_ai_events(db, tenant, 3)

    with pytest.raises(HTTPException) as exc_info:
        await fair_use_guard(tenant, db)
    assert exc_info.value.status_code == 429
    headers = exc_info.value.headers
    assert headers is not None
    retry_after = int(headers["Retry-After"])
    assert 0 < retry_after <= 3600

    other = Tenant(slug=f"ent-{uuid4().hex[:8]}", name="Other")
    db.add(other)
    await db.flush()
    await _seed_ai_events(db, other, 2)
    await fair_use_guard(other, db)


async def test_fair_use_burst_limit_ignores_last_hours_events(
    db: AsyncSession, tenant: Tenant, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(app_config, "AI_BURST_LIMIT_PER_HOUR", 2)
    await _seed_ai_events(db, tenant, 5, at=datetime.utcnow() - timedelta(hours=2))

    await fair_use_guard(tenant, db)


async def test_fair_use_threshold_sets_cheap_route_and_alerts_once(
    db: AsyncSession, tenant: Tenant, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(app_config, "AI_FAIR_USE_MONTHLY_THRESHOLD", 5)
    monkeypatch.setattr(app_config, "AI_BURST_LIMIT_PER_HOUR", 10_000)
    await _seed_ai_events(db, tenant, 5)

    alerts: list[tuple[str, str]] = []

    async def fake_send_alert(subject: str, text: str) -> dict[str, bool]:
        alerts.append((subject, text))
        return {"email": True}

    monkeypatch.setattr("app.dependencies.send_alert", fake_send_alert)

    await fair_use_guard(tenant, db)
    assert tenant.settings["ai_cheap_route"] is True
    assert len(alerts) == 1
    assert tenant.slug in alerts[0][0]

    rows = (
        (
            await db.execute(
                select(AiAlertState).where(
                    AiAlertState.period == current_period(),
                    AiAlertState.threshold == f"fair_use:{tenant.id}",
                )
            )
        )
        .scalars()
        .all()
    )
    assert len(rows) == 1

    await _seed_ai_events(db, tenant, 5)
    await fair_use_guard(tenant, db)
    assert len(alerts) == 1


async def test_fair_use_below_threshold_is_quiet(
    db: AsyncSession, tenant: Tenant, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(app_config, "AI_FAIR_USE_MONTHLY_THRESHOLD", 100)
    monkeypatch.setattr(app_config, "AI_BURST_LIMIT_PER_HOUR", 10_000)
    await _seed_ai_events(db, tenant, 3)

    async def fail_alert(subject: str, text: str) -> dict[str, bool]:
        raise AssertionError("alert must not fire below the threshold")

    monkeypatch.setattr("app.dependencies.send_alert", fail_alert)

    await fair_use_guard(tenant, db)
    assert "ai_cheap_route" not in tenant.settings


async def test_plans_endpoint_returns_flat_tier_catalog(client: AsyncClient) -> None:
    response = await client.get("/billing/plans")
    assert response.status_code == 200, response.text
    plans = response.json()
    assert [p["key"] for p in plans] == ["sole_trader", "pro", "team"]

    for plan in plans:
        assert plan["monthly_price_env"].startswith("PADDLE_PRICE_ID_")
        assert plan["annual_price_env"].startswith("PADDLE_PRICE_ID_")
        assert plan["trial_days"] == 14
        assert plan["trial_extension_days"] == 30
        assert plan["trial_extension_sent_ai_quotes"] == 3
        assert isinstance(plan["features"], list) and plan["features"]
        for key in plan:
            assert "allowance" not in key
            assert "overage" not in key

    by_key = {p["key"]: p for p in plans}
    assert by_key["sole_trader"]["seats"] == 1
    assert by_key["pro"]["seats"] == 5
    assert by_key["team"]["seats"] == 15
    assert by_key["sole_trader"]["monthly_price_gbp"] == 39
    assert by_key["sole_trader"]["annual_price_gbp"] == 390
    assert by_key["pro"]["monthly_price_gbp"] == 59
    assert by_key["pro"]["annual_price_gbp"] == 590
    assert by_key["team"]["monthly_price_gbp"] == 119
    assert by_key["team"]["annual_price_gbp"] == 1190
    assert by_key["pro"]["featured"] is True
    assert "drawing_analysis" in by_key["pro"]["features"]
    assert "drawing_analysis" not in by_key["sole_trader"]["features"]
    assert "multi_user_scheduling" in by_key["team"]["features"]
