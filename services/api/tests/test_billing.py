"""Tests for the tenant-subscription billing endpoints."""

import hashlib
import hmac
import json
from datetime import datetime, timedelta
from typing import Any
from unittest.mock import AsyncMock, patch
from uuid import UUID

import httpx
import pytest
from app.models import Subscription, SubscriptionEntitlement, Tenant, User
from fastapi import HTTPException
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

pytestmark = pytest.mark.asyncio


@pytest.fixture
def admin_client(uncomped_admin_client: AsyncClient) -> AsyncClient:
    return uncomped_admin_client


def _disable_paddle_billing(monkeypatch: pytest.MonkeyPatch) -> None:
    async def _disabled() -> bool:
        return False

    monkeypatch.setattr("app.feature_flags.paddle_billing_enabled", _disabled)
    monkeypatch.setattr("app.routers.billing.paddle_billing_enabled", _disabled)


@pytest.fixture
def paddle_customer(monkeypatch: pytest.MonkeyPatch) -> AsyncMock:
    """Stub Paddle customer binding; returns the mock for call assertions."""
    fake = AsyncMock(return_value="ctm_test_1")
    monkeypatch.setattr("app.routers.billing.get_or_create_customer", fake)
    return fake


@pytest.fixture(autouse=True)
def paddle_price(monkeypatch: pytest.MonkeyPatch) -> AsyncMock:
    """Default Paddle price lookup: a card-REQUIRED trial price, so checkout
    tests exercise the standard rendered-checkout path unless a test overrides
    the return value with a cardless-trial price."""
    fake = AsyncMock(
        return_value={"id": "pri_test", "trial_period": {"requires_payment_method": True}}
    )
    monkeypatch.setattr("app.routers.billing.get_price", fake)
    return fake


async def test_checkout_returns_paddle_url(
    admin_client: AsyncClient,
    db: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
    paddle_customer: AsyncMock,
) -> None:
    """POST /billing/checkout hands back a Paddle-hosted URL for the plan."""
    monkeypatch.setattr("app.routers.billing.settings.paddle_price_id_pro", "pri_test_pro")

    fake = AsyncMock(
        return_value={"transaction_id": "txn_test_1", "checkout_url": "https://pay.paddle.com/x"}
    )

    with patch("app.routers.billing.create_subscription_transaction", new=fake):
        response = await admin_client.post("/billing/checkout", json={"plan_key": "pro"})

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["transaction_id"] == "txn_test_1"
    assert body["checkout_url"].startswith("https://")

    # Checkout pre-creates an incomplete row so the webhook can hydrate it.
    tenant_id = admin_client.headers["X-Tenant-ID"]
    sub = await db.scalar(select(Subscription).where(Subscription.tenant_id == tenant_id))
    assert sub is not None
    assert sub.plan_key == "pro"
    assert sub.status == "incomplete"
    assert sub.paddle_transaction_id == "txn_test_1"
    assert sub.paddle_price_id == "pri_test_pro"

    # The Paddle client was called with the tenant_id in custom_data so the
    # webhook can key back on it. Legacy environment discounts are ignored.
    _, kwargs = fake.call_args
    assert kwargs["plan_key"] == "pro"
    assert kwargs["tenant_id"] == tenant_id
    assert kwargs["price_id"] == "pri_test_pro"
    assert "discount_id" not in kwargs
    # The checkout is bound to the account's Paddle customer so the hosted
    # page prefills the email and keeps it non-editable.
    assert kwargs["customer_id"] == "ctm_test_1"
    assert paddle_customer.call_args.args[0] == "admin@test.local"


async def test_checkout_uses_new_per_interval_price_env_var(
    admin_client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
    paddle_customer: AsyncMock,
) -> None:
    """The six Paddle price IDs are env-driven, not hard-coded.

    POST /billing/checkout reads ``PADDLE_PRICE_ID_{TIER}_{MONTH,YEAR}`` from
    the process environment and passes the resolved price id to Paddle. This
    test exercises the annual Team variant; the catalog in ``app.plans``
    documents the full set of six env var names.
    """
    monkeypatch.setenv("PADDLE_PRICE_ID_TEAM_YEAR", "pri_team_year_env")

    fake = AsyncMock(
        return_value={"transaction_id": "txn_1", "checkout_url": "https://pay.paddle.com/x"}
    )
    with patch("app.routers.billing.create_subscription_transaction", new=fake):
        response = await admin_client.post(
            "/billing/checkout", json={"plan_key": "team", "interval": "year"}
        )

    assert response.status_code == 200, response.text
    _, kwargs = fake.call_args
    assert kwargs["price_id"] == "pri_team_year_env"
    assert kwargs["plan_key"] == "team"


async def test_checkout_rejects_unknown_plan(admin_client: AsyncClient) -> None:
    """Unknown plan keys 400 before any Paddle round-trip."""
    response = await admin_client.post("/billing/checkout", json={"plan_key": "enterprise"})
    assert response.status_code == 400
    assert "Unknown" in response.json()["detail"] or "unconfigured" in response.json()["detail"]


async def test_checkout_rejects_unconfigured_plan(
    admin_client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A known plan with no price id in settings 400s."""
    monkeypatch.setattr("app.routers.billing.settings.paddle_price_id_starter", "")
    response = await admin_client.post("/billing/checkout", json={"plan_key": "starter"})
    assert response.status_code == 400


async def test_checkout_bubbles_paddle_failure_as_502(
    admin_client: AsyncClient, monkeypatch: pytest.MonkeyPatch, paddle_customer: AsyncMock
) -> None:
    """Paddle client raising surfaces as 502 (Bad Gateway)."""
    monkeypatch.setattr("app.routers.billing.settings.paddle_price_id_pro", "pri_test_pro")

    fake = AsyncMock(side_effect=RuntimeError("paddle 500"))
    with patch("app.routers.billing.create_subscription_transaction", new=fake):
        response = await admin_client.post("/billing/checkout", json={"plan_key": "pro"})

    assert response.status_code == 502


_CARDLESS_PRICE = {"id": "pri_test_pro", "trial_period": {"requires_payment_method": False}}


async def test_checkout_cardless_trial_with_existing_subscription_uses_payment_method_update(
    admin_client: AsyncClient,
    db: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
    paddle_customer: AsyncMock,
    paddle_price: AsyncMock,
) -> None:
    """Regression (beta-blocker): a trialing Paddle subscription on a
    cardless-trial price must NOT get a fresh signup transaction (Paddle
    rejects it at render: "Cardless trial transaction is not linked to a
    subscription"). The returned checkout is the subscription-linked
    payment-method-update transaction, opened one-page by the checkout page."""
    monkeypatch.setattr("app.routers.billing.settings.paddle_price_id_pro", "pri_test_pro")
    paddle_price.return_value = _CARDLESS_PRICE

    tenant_id = admin_client.headers["X-Tenant-ID"]
    db.add(
        Subscription(
            tenant_id=tenant_id,
            plan_key="pro",
            status="trialing",
            paddle_subscription_id="sub_trialing",
        )
    )
    await db.commit()

    payment_method_txn = AsyncMock(
        return_value={"transaction_id": "txn_pm", "checkout_url": "https://pay.paddle.com/pm"}
    )
    with (
        patch(
            "app.routers.billing.get_payment_method_update_transaction", new=payment_method_txn
        ) as pm_mock,
        patch("app.routers.billing.create_subscription_transaction") as standard_mock,
        patch("app.routers.billing.create_cardless_trial_transaction") as trial_mock,
    ):
        response = await admin_client.post("/billing/checkout", json={"plan_key": "pro"})

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["transaction_id"] == "txn_pm"
    assert body["checkout_url"] == "https://pay.paddle.com/pm"
    # The payment-method checkout is bound to the EXISTING subscription.
    pm_mock.assert_awaited_once_with("sub_trialing")
    standard_mock.assert_not_awaited()
    trial_mock.assert_not_awaited()


async def test_checkout_cardless_trial_creates_subscription_then_payment_method_checkout(
    admin_client: AsyncClient,
    db: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
    paddle_customer: AsyncMock,
    paddle_price: AsyncMock,
) -> None:
    """Regression (beta-blocker): a tenant on a cardless trial with NO Paddle
    subscription yet (local trial only) gets the subscription created
    server-side (billed transaction -> Paddle creates the trialing
    subscription), stamped with tenant custom_data, and then a
    payment-method-update checkout to add their card."""
    monkeypatch.setattr("app.routers.billing.settings.paddle_price_id_pro", "pri_test_pro")
    paddle_price.return_value = _CARDLESS_PRICE

    create_address = AsyncMock(return_value="add_1")
    create_trial_txn = AsyncMock(return_value="txn_trial_1")
    await_subscription = AsyncMock(return_value="sub_new")
    stamp_custom_data = AsyncMock()
    payment_method_txn = AsyncMock(
        return_value={"transaction_id": "txn_pm", "checkout_url": "https://pay.paddle.com/pm"}
    )

    tenant_id = admin_client.headers["X-Tenant-ID"]
    with (
        patch("app.routers.billing.create_customer_address", new=create_address),
        patch(
            "app.routers.billing.create_cardless_trial_transaction", new=create_trial_txn
        ) as trial_mock,
        patch("app.routers.billing.await_transaction_subscription_id", new=await_subscription),
        patch("app.routers.billing.update_subscription_custom_data", new=stamp_custom_data),
        patch("app.routers.billing.get_payment_method_update_transaction", new=payment_method_txn),
        patch("app.routers.billing.create_subscription_transaction") as standard_mock,
    ):
        response = await admin_client.post(
            "/billing/checkout", json={"plan_key": "pro", "postcode": "SW1A 1AA"}
        )

    assert response.status_code == 200, response.text
    assert response.json()["transaction_id"] == "txn_pm"
    standard_mock.assert_not_awaited()

    # The subscription is created server-side, bound to customer + address.
    _, trial_kwargs = trial_mock.call_args
    assert trial_kwargs["price_id"] == "pri_test_pro"
    assert trial_kwargs["customer_id"] == "ctm_test_1"
    assert trial_kwargs["address_id"] == "add_1"
    assert trial_kwargs["tenant_id"] == tenant_id
    await_subscription.assert_awaited_once_with("txn_trial_1")
    payment_method_txn.assert_awaited_once_with("sub_new")

    # Paddle requires postal_code for GB addresses — the postcode sent with
    # the checkout request feeds the address create and is persisted into the
    # tenant settings so later checkouts don't ask again.
    create_address.assert_awaited_once_with("ctm_test_1", postal_code="SW1A 1AA")
    tenant_row = await db.get(Tenant, UUID(tenant_id))
    assert tenant_row is not None
    assert (tenant_row.settings or {}).get("postcode") == "SW1A 1AA"

    # Webhook events key on custom_data.tenant_id — stamped onto the
    # subscription at creation, and mirrored onto our local row.
    stamp_args, _ = stamp_custom_data.call_args
    assert stamp_args[0] == "sub_new"
    assert stamp_args[1] == {"tenant_id": tenant_id, "plan_key": "pro"}
    tenant_sub = await db.scalar(select(Subscription).where(Subscription.tenant_id == tenant_id))
    assert tenant_sub is not None
    assert tenant_sub.paddle_subscription_id == "sub_new"
    assert tenant_sub.paddle_customer_id == "ctm_test_1"
    assert tenant_sub.paddle_transaction_id == "txn_pm"


async def test_checkout_cardless_trial_without_postcode_returns_400(
    admin_client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
    paddle_customer: AsyncMock,
    paddle_price: AsyncMock,
) -> None:
    """DEFECT-015: a tenant with no postcode on file and none in the request
    gets a clear 400 (Paddle requires postal_code for GB addresses) instead of
    a 502 retry loop; no Paddle address create is attempted."""
    monkeypatch.setattr("app.routers.billing.settings.paddle_price_id_pro", "pri_test_pro")
    paddle_price.return_value = _CARDLESS_PRICE

    create_address = AsyncMock(return_value="add_1")
    with patch("app.routers.billing.create_customer_address", new=create_address):
        response = await admin_client.post("/billing/checkout", json={"plan_key": "pro"})

    assert response.status_code == 400, response.text
    assert response.json()["detail"] == "postcode_required"
    create_address.assert_not_awaited()


async def test_checkout_cardless_trial_uses_stored_tenant_postcode(
    admin_client: AsyncClient,
    db: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
    paddle_customer: AsyncMock,
    paddle_price: AsyncMock,
) -> None:
    """A postcode already on the tenant profile (set via PATCH /tenants/me or
    an earlier checkout) is used for the Paddle address — no need to resend."""
    monkeypatch.setattr("app.routers.billing.settings.paddle_price_id_pro", "pri_test_pro")
    paddle_price.return_value = _CARDLESS_PRICE

    tenant_id = UUID(admin_client.headers["X-Tenant-ID"])
    tenant_row = await db.get(Tenant, tenant_id)
    assert tenant_row is not None
    tenant_row.settings = {**(tenant_row.settings or {}), "postcode": "E1 6AN"}
    await db.commit()

    create_address = AsyncMock(return_value="add_1")
    with (
        patch("app.routers.billing.create_customer_address", new=create_address),
        patch(
            "app.routers.billing.create_cardless_trial_transaction",
            new=AsyncMock(return_value="txn_trial_1"),
        ),
        patch(
            "app.routers.billing.await_transaction_subscription_id",
            new=AsyncMock(return_value="sub_new"),
        ),
        patch("app.routers.billing.update_subscription_custom_data", new=AsyncMock()),
        patch(
            "app.routers.billing.get_payment_method_update_transaction",
            new=AsyncMock(
                return_value={
                    "transaction_id": "txn_pm",
                    "checkout_url": "https://pay.paddle.com/pm",
                }
            ),
        ),
    ):
        response = await admin_client.post("/billing/checkout", json={"plan_key": "pro"})

    assert response.status_code == 200, response.text
    create_address.assert_awaited_once_with("ctm_test_1", postal_code="E1 6AN")


async def test_checkout_cardless_trial_paddle_postcode_rejection_returns_400(
    admin_client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
    paddle_customer: AsyncMock,
    paddle_price: AsyncMock,
) -> None:
    """DEFECT-015: Paddle rejecting the postcode (400 on the address create)
    is a client-fixable input problem — surface 400, not a 502 outage."""
    monkeypatch.setattr("app.routers.billing.settings.paddle_price_id_pro", "pri_test_pro")
    paddle_price.return_value = _CARDLESS_PRICE

    request = httpx.Request("POST", "https://sandbox-api.paddle.com/customers/ctm_test_1/addresses")
    paddle_response = httpx.Response(
        400,
        request=request,
        json={"error": {"detail": "postal_code is required for the selected country"}},
    )
    create_address = AsyncMock(
        side_effect=httpx.HTTPStatusError("400", request=request, response=paddle_response)
    )
    with patch("app.routers.billing.create_customer_address", new=create_address):
        response = await admin_client.post(
            "/billing/checkout", json={"plan_key": "pro", "postcode": "ZZ9 9ZZ"}
        )

    assert response.status_code == 400, response.text
    assert response.json()["detail"] == "postcode_invalid"


async def test_get_subscription_returns_none_when_missing(admin_client: AsyncClient) -> None:
    """New tenants with no sub row see ``null`` — a legitimate state."""
    response = await admin_client.get("/billing/subscription")
    assert response.status_code == 200
    assert response.json() is None


async def test_checkout_page_forces_one_page_variant(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """DEFECT-016 regression: paddle.js auto-opens a checkout for the ``_ptxn``
    query parameter with DEFAULT settings (variant multi-page), which Paddle
    rejects for cardless-trial payment-method transactions. The hosted page
    must strip ``_ptxn`` before Initialize (so only the explicit open fires)
    and declare the one-page variant as the Initialize-level default."""
    monkeypatch.setattr("app.routers.billing.settings.paddle_client_token", "test_client_token")
    response = await client.get("/billing/checkout-page")
    assert response.status_code == 200
    html = response.text
    assert 'params.delete("_ptxn")' in html
    assert 'checkout: { settings: { variant: "one-page" } }' in html
    assert 'Paddle.Checkout.open({ transactionId: txn, settings: { variant: "one-page" } })' in html


async def test_checkout_page_disabled_when_paddle_billing_flag_off(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _disable_paddle_billing(monkeypatch)
    monkeypatch.setattr("app.routers.billing.settings.paddle_client_token", "test_client_token")

    response = await client.get("/billing/checkout-page")

    assert response.status_code == 503
    assert response.json()["detail"] == "paddle_billing_disabled"


async def test_checkout_disabled_when_paddle_billing_flag_off(
    admin_client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _disable_paddle_billing(monkeypatch)
    create_txn = AsyncMock()
    monkeypatch.setattr("app.routers.billing.create_subscription_transaction", create_txn)

    response = await admin_client.post("/billing/checkout", json={"plan_key": "pro"})

    assert response.status_code == 503
    assert response.json()["detail"] == "paddle_billing_disabled"
    create_txn.assert_not_awaited()


async def test_plan_change_disabled_when_paddle_billing_flag_off(
    admin_client: AsyncClient,
    db: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _disable_paddle_billing(monkeypatch)
    tenant_id = UUID(admin_client.headers["X-Tenant-ID"])
    db.add(
        Subscription(
            tenant_id=tenant_id,
            plan_key="pro",
            status="active",
            paddle_subscription_id="sub_live_1",
        )
    )
    await db.commit()
    update = AsyncMock()
    monkeypatch.setattr("app.routers.billing.update_subscription", update)

    response = await admin_client.post("/billing/plan-change", json={"plan_key": "team"})

    assert response.status_code == 503
    assert response.json()["detail"] == "paddle_billing_disabled"
    update.assert_not_awaited()


async def test_portal_session_disabled_when_paddle_billing_flag_off(
    admin_client: AsyncClient,
    db: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _disable_paddle_billing(monkeypatch)
    tenant_id = UUID(admin_client.headers["X-Tenant-ID"])
    db.add(
        Subscription(
            tenant_id=tenant_id,
            plan_key="pro",
            status="active",
            paddle_customer_id="ctm_live_1",
        )
    )
    await db.commit()
    create_portal = AsyncMock()
    monkeypatch.setattr("app.routers.billing.create_customer_portal_session", create_portal)

    response = await admin_client.post("/billing/portal-session")

    assert response.status_code == 503
    assert response.json()["detail"] == "paddle_billing_disabled"
    create_portal.assert_not_awaited()


async def test_get_subscription_returns_state_when_present(
    admin_client: AsyncClient, db: AsyncSession
) -> None:
    """After a checkout + webhook has hydrated the row, GET returns it."""
    tenant_id = admin_client.headers["X-Tenant-ID"]
    from datetime import datetime, timedelta
    from uuid import UUID

    from app.rls import set_tenant_in_session

    await set_tenant_in_session(db, UUID(tenant_id))
    sub = Subscription(
        tenant_id=UUID(tenant_id),
        plan_key="pro",
        status="trialing",
        paddle_subscription_id="sub_test_1",
        paddle_customer_id="ctm_test_1",
        trial_ends_at=datetime.utcnow() + timedelta(days=14),
    )
    db.add(sub)
    await db.commit()

    response = await admin_client.get("/billing/subscription")
    assert response.status_code == 200
    body: dict[str, Any] = response.json()
    assert body["plan_key"] == "pro"
    assert body["status"] == "trialing"
    assert body["paddle_subscription_id"] == "sub_test_1"


async def test_checkout_and_activated_webhook_grant_entitlement_and_confirmation(
    admin_client: AsyncClient,
    db: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
    paddle_customer: AsyncMock,
) -> None:
    """Sandbox money-path proof: checkout creates an incomplete row; a forged
    Paddle ``subscription.activated`` webhook (the shape the sandbox sends after
    a successful checkout) hydrates the subscription, creates the entitlement,
    and triggers the confirmation email once.

    No Paddle console access or live keys are needed: the Paddle API call is
    mocked, and the webhook is signed locally with a test secret.
    """
    monkeypatch.setenv("PADDLE_PRICE_ID_PRO_MONTH", "pri_sandbox_pro_m")
    monkeypatch.setattr("app.paddle_client.settings.paddle_webhook_secret", "whsec_sandbox_proof")

    fake = AsyncMock(
        return_value={
            "transaction_id": "txn_sandbox_1",
            "checkout_url": "https://sandbox-checkout.paddle.com/x",
        }
    )
    with patch("app.routers.billing.create_subscription_transaction", new=fake):
        response = await admin_client.post("/billing/checkout", json={"plan_key": "pro"})

    assert response.status_code == 200, response.text
    checkout = response.json()
    assert checkout["transaction_id"] == "txn_sandbox_1"

    tenant_id = admin_client.headers["X-Tenant-ID"]
    sub_before = await db.scalar(select(Subscription).where(Subscription.tenant_id == tenant_id))
    assert sub_before is not None
    assert sub_before.status == "incomplete"
    assert sub_before.paddle_transaction_id == "txn_sandbox_1"

    send_email = AsyncMock(return_value=True)
    monkeypatch.setattr("app.subscription_notifications.send_event_email", send_email)

    # The webhook handler normally opens a fresh DB session from the module
    # engine. In this transaction-isolated test the checkout row lives in the
    # test session, so route the webhook into the same session so it can find
    # and hydrate the pre-created subscription.
    class _SameSession:
        def __init__(self, session: AsyncSession) -> None:
            self._session = session

        async def __aenter__(self) -> AsyncSession:
            return self._session

        async def __aexit__(self, *args: object) -> None:
            return None

    monkeypatch.setattr("app.routers.webhooks.AsyncSession", lambda _engine: _SameSession(db))

    payload = {
        "event_id": "evt_sandbox_activated_1",
        "event_type": "subscription.activated",
        "occurred_at": "2026-12-30T10:00:00.000000Z",
        "data": {
            "id": "sub_sandbox_1",
            "status": "active",
            "customer_id": "ctm_sandbox_1",
            "custom_data": {"tenant_id": tenant_id, "plan_key": "pro"},
            "items": [
                {
                    "price": {"id": "pri_sandbox_pro_m", "product_id": "pro_sandbox_pro"},
                    "product": {"id": "pro_sandbox_pro"},
                }
            ],
            "current_billing_period": {
                "starts_at": "2026-12-30T10:00:00.000000Z",
                "ends_at": "2027-01-30T10:00:00.000000Z",
            },
        },
    }
    body = json.dumps(payload).encode()
    signature = hmac.new(b"whsec_sandbox_proof", b"1234567890:" + body, hashlib.sha256).hexdigest()

    response = await admin_client.post(
        "/webhooks/paddle",
        content=body,
        headers={
            "Paddle-Signature": f"ts=1234567890;h1={signature}",
            "Content-Type": "application/json",
        },
    )
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "ok"

    sub_after = await db.scalar(select(Subscription).where(Subscription.tenant_id == tenant_id))
    assert sub_after is not None
    assert sub_after.status == "active"
    assert sub_after.plan_key == "pro"
    assert sub_after.paddle_subscription_id == "sub_sandbox_1"
    assert sub_after.paddle_price_id == "pri_sandbox_pro_m"
    assert sub_after.paddle_customer_id == "ctm_sandbox_1"

    entitlement = await db.scalar(
        select(SubscriptionEntitlement).where(SubscriptionEntitlement.tenant_id == tenant_id)
    )
    assert entitlement is not None
    assert entitlement.channel == "paddle"
    assert entitlement.status == "active"
    assert entitlement.plan_key == "pro"
    assert entitlement.subscription_id == "sub_sandbox_1"

    assert send_email.await_count == 1
    assert send_email.await_args is not None
    email = send_email.await_args.kwargs
    assert email["template"] == "subscription_confirmed"
    assert email["to_email"] == "admin@test.local"


async def test_subscription_confirmation_has_app_store_link_and_dedupes(
    admin_client: AsyncClient, db: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.subscription_notifications import maybe_send_subscription_confirmation

    tenant_id = UUID(admin_client.headers["X-Tenant-ID"])
    subscription = Subscription(tenant_id=tenant_id, plan_key="pro", status="active")
    db.add(subscription)
    await db.commit()

    send = AsyncMock(return_value=True)
    monkeypatch.setattr("app.subscription_notifications.send_event_email", send)

    assert await maybe_send_subscription_confirmation(
        db,
        tenant_id=tenant_id,
        provider_subscription_id=subscription.id,
        plan_key="pro",
        channel="paddle",
    )
    assert await maybe_send_subscription_confirmation(
        db,
        tenant_id=tenant_id,
        provider_subscription_id=subscription.id,
        plan_key="pro",
        channel="paddle",
    )

    assert send.await_count == 1
    assert send.await_args is not None
    email = send.await_args.kwargs
    assert email["to_email"] == "admin@test.local"
    assert email["template"] == "subscription_confirmed"
    assert "https://apps.apple.com/gb/app/id6809771299" in email["html_body"]
    assert "https://apps.apple.com/gb/app/id6809771299" in email["text_body"]
    assert "Pro" in email["html_body"]


async def test_repeat_checkout_reuses_subscription_row(
    admin_client: AsyncClient,
    db: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
    paddle_customer: AsyncMock,
) -> None:
    """Second /billing/checkout call updates the same row (no duplicates)."""
    monkeypatch.setattr("app.routers.billing.settings.paddle_price_id_starter", "pri_test_starter")
    monkeypatch.setattr("app.routers.billing.settings.paddle_price_id_pro", "pri_test_pro")

    fake = AsyncMock(
        return_value={"transaction_id": "txn_1", "checkout_url": "https://pay.paddle.com/a"}
    )
    with patch("app.routers.billing.create_subscription_transaction", new=fake):
        await admin_client.post("/billing/checkout", json={"plan_key": "starter"})
        await admin_client.post("/billing/checkout", json={"plan_key": "pro"})

    tenant_id = admin_client.headers["X-Tenant-ID"]
    rows = (
        (await db.execute(select(Subscription).where(Subscription.tenant_id == tenant_id)))
        .scalars()
        .all()
    )
    assert len(rows) == 1
    assert rows[0].plan_key == "pro"


async def test_paywall_blocks_gated_endpoints_on_incomplete_subscription(
    admin_client: AsyncClient, db: AsyncSession
) -> None:
    """A tenant with a subscription row in a non-live state gets 402 on staff
    endpoints, while auth and billing escape hatches stay open."""
    tenant_id = admin_client.headers["X-Tenant-ID"]
    db.add(Subscription(tenant_id=tenant_id, plan_key="pro", status="incomplete"))
    await db.commit()

    blocked = await admin_client.get("/quotes")
    assert blocked.status_code == 402
    assert blocked.json()["detail"] == "subscription_required"

    # Escape hatches stay open: session bootstrap and billing endpoints.
    assert (await admin_client.get("/auth/me")).status_code == 200
    assert (await admin_client.get("/billing/subscription")).status_code == 200

    sub = await db.scalar(select(Subscription).where(Subscription.tenant_id == tenant_id))
    assert sub is not None
    sub.status = "trialing"
    await db.commit()

    assert (await admin_client.get("/quotes")).status_code == 200


async def test_paywall_blocks_tenant_without_subscription_row(admin_client: AsyncClient) -> None:
    """A missing subscription does not imply free access."""
    response = await admin_client.get("/quotes")
    assert response.status_code == 402
    assert response.json()["detail"] == "subscription_required"


async def test_paywall_blocks_incomplete_subscription_when_paddle_billing_off(
    admin_client: AsyncClient, db: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The Paddle checkout kill switch does not disable entitlement checks."""
    _disable_paddle_billing(monkeypatch)
    tenant_id = admin_client.headers["X-Tenant-ID"]
    db.add(Subscription(tenant_id=tenant_id, plan_key="pro", status="incomplete"))
    await db.commit()

    response = await admin_client.get("/quotes")
    assert response.status_code == 402
    assert response.json()["detail"] == "subscription_required"


async def test_paywall_allows_beta_comped_tenant_with_lapsed_subscription(
    admin_client: AsyncClient, db: AsyncSession
) -> None:
    """A beta_comped tenant keeps app access even after its trialing row lapses.

    Regression: the C22 gate must honor the same beta_comped override that
    GET /auth/tenant-status reports, otherwise comped TestFlight/demo accounts
    see an "expired trial" paywall as soon as the lapsed-trial sweep flips
    their row to ``trial_expired``.
    """
    tenant_id = UUID(admin_client.headers["X-Tenant-ID"])
    tenant = await db.get(Tenant, tenant_id)
    assert tenant is not None
    tenant.settings = {**tenant.settings, "beta_comped": True}
    db.add(
        Subscription(
            tenant_id=tenant_id,
            plan_key="pro",
            status="trialing",
            trial_ends_at=datetime.utcnow() - timedelta(days=1),
        )
    )
    await db.commit()

    response = await admin_client.get("/quotes")
    assert response.status_code == 200


# --- Flat pricing: per-interval env vars, legacy fallback, no seats ----------

_NEW_PRICE_ENV_VARS = (
    "PADDLE_PRICE_ID_SOLE_TRADER_MONTH",
    "PADDLE_PRICE_ID_SOLE_TRADER_YEAR",
    "PADDLE_PRICE_ID_PRO_MONTH",
    "PADDLE_PRICE_ID_PRO_YEAR",
    "PADDLE_PRICE_ID_TEAM_MONTH",
    "PADDLE_PRICE_ID_TEAM_YEAR",
)


@pytest.fixture
def clean_price_env(monkeypatch: pytest.MonkeyPatch) -> pytest.MonkeyPatch:
    """Clear the new per-interval price env vars so each test controls them."""
    for name in _NEW_PRICE_ENV_VARS:
        monkeypatch.delenv(name, raising=False)
    return monkeypatch


async def test_price_id_prefers_new_env_over_legacy(
    clean_price_env: pytest.MonkeyPatch,
) -> None:
    from app.routers.billing import _price_id_for_plan

    clean_price_env.setenv("PADDLE_PRICE_ID_PRO_MONTH", "pri_new_pro_m")
    clean_price_env.setattr("app.routers.billing.settings.paddle_price_id_pro", "pri_legacy_pro")

    assert _price_id_for_plan("pro") == "pri_new_pro_m"


async def test_price_id_reads_annual_interval(clean_price_env: pytest.MonkeyPatch) -> None:
    from app.routers.billing import _price_id_for_plan

    clean_price_env.setenv("PADDLE_PRICE_ID_PRO_MONTH", "pri_new_pro_m")
    clean_price_env.setenv("PADDLE_PRICE_ID_PRO_YEAR", "pri_new_pro_y")

    assert _price_id_for_plan("pro", "month") == "pri_new_pro_m"
    assert _price_id_for_plan("pro", "year") == "pri_new_pro_y"


async def test_price_id_resolves_legacy_plan_keys_to_new_env(
    clean_price_env: pytest.MonkeyPatch,
) -> None:
    from app.routers.billing import _price_id_for_plan

    clean_price_env.setenv("PADDLE_PRICE_ID_SOLE_TRADER_MONTH", "pri_new_st_m")
    clean_price_env.setenv("PADDLE_PRICE_ID_TEAM_MONTH", "pri_new_team_m")

    assert _price_id_for_plan("starter") == "pri_new_st_m"
    assert _price_id_for_plan("business") == "pri_new_team_m"


async def test_price_id_falls_back_to_legacy_vars(clean_price_env: pytest.MonkeyPatch) -> None:
    from app.routers.billing import _price_id_for_plan

    clean_price_env.setattr(
        "app.routers.billing.settings.paddle_price_id_starter", "pri_legacy_starter"
    )
    clean_price_env.setattr("app.routers.billing.settings.paddle_price_id_pro", "pri_legacy_pro")
    clean_price_env.setattr(
        "app.routers.billing.settings.paddle_price_id_business", "pri_legacy_business"
    )

    assert _price_id_for_plan("starter") == "pri_legacy_starter"
    assert _price_id_for_plan("sole_trader") == "pri_legacy_starter"
    assert _price_id_for_plan("pro") == "pri_legacy_pro"
    assert _price_id_for_plan("team") == "pri_legacy_business"
    # Annual checkout must never substitute a monthly legacy price.
    with pytest.raises(HTTPException) as excinfo:
        _price_id_for_plan("pro", "year")
    assert excinfo.value.status_code == 400


async def test_price_id_rejects_unconfigured_plan(clean_price_env: pytest.MonkeyPatch) -> None:
    from app.routers.billing import _price_id_for_plan

    clean_price_env.setattr("app.routers.billing.settings.paddle_price_id_pro", "")

    with pytest.raises(HTTPException) as excinfo:
        _price_id_for_plan("pro")
    assert excinfo.value.status_code == 400


async def test_price_id_rejects_unknown_plan(clean_price_env: pytest.MonkeyPatch) -> None:
    from app.routers.billing import _price_id_for_plan

    with pytest.raises(HTTPException) as excinfo:
        _price_id_for_plan("enterprise")
    assert excinfo.value.status_code == 400


async def test_checkout_ignores_seats_and_sends_flat_subscription(
    admin_client: AsyncClient,
    clean_price_env: pytest.MonkeyPatch,
    paddle_customer: AsyncMock,
) -> None:
    """Flat pricing: one subscription per business with the plan's seat cap. A stale
    client may still POST ``seats`` (the schema field lingers) — it must be
    accepted and ignored, with no quantity reaching the Paddle client."""
    clean_price_env.setenv("PADDLE_PRICE_ID_TEAM_MONTH", "pri_new_team_m")

    fake = AsyncMock(
        return_value={"transaction_id": "txn_team", "checkout_url": "https://pay.paddle.com/t"}
    )
    with patch("app.routers.billing.create_subscription_transaction", new=fake):
        response = await admin_client.post(
            "/billing/checkout", json={"plan_key": "team", "seats": 1}
        )

    assert response.status_code == 200, response.text
    _, kwargs = fake.call_args
    assert kwargs["price_id"] == "pri_new_team_m"
    assert "quantity" not in kwargs


async def test_checkout_annual_interval_uses_year_price(
    admin_client: AsyncClient,
    clean_price_env: pytest.MonkeyPatch,
    paddle_customer: AsyncMock,
) -> None:
    clean_price_env.setenv("PADDLE_PRICE_ID_PRO_MONTH", "pri_new_pro_m")
    clean_price_env.setenv("PADDLE_PRICE_ID_PRO_YEAR", "pri_new_pro_y")

    fake = AsyncMock(
        return_value={"transaction_id": "txn_year", "checkout_url": "https://pay.paddle.com/y"}
    )
    with patch("app.routers.billing.create_subscription_transaction", new=fake):
        response = await admin_client.post(
            "/billing/checkout", json={"plan_key": "pro", "interval": "year"}
        )

    assert response.status_code == 200, response.text
    _, kwargs = fake.call_args
    assert kwargs["price_id"] == "pri_new_pro_y"
    assert "quantity" not in kwargs


@pytest.mark.parametrize("plan_key", ["sole_trader", "pro", "team"])
@pytest.mark.parametrize("interval", ["month", "year"])
async def test_checkout_never_sends_quantity_for_any_tier_or_interval(
    admin_client: AsyncClient,
    db: AsyncSession,
    clean_price_env: pytest.MonkeyPatch,
    paddle_customer: AsyncMock,
    plan_key: str,
    interval: str,
) -> None:
    """Regression: flat pricing means one subscription per business — the
    Paddle client must never receive a ``quantity`` kwarg, and a stale
    ``seats`` field in the request body is accepted and ignored."""
    clean_price_env.setenv("PADDLE_PRICE_ID_TEAM_YEAR", "pri_matrix_team_y")
    clean_price_env.setenv("PADDLE_PRICE_ID_TEAM_MONTH", "pri_matrix_team_m")
    clean_price_env.setenv("PADDLE_PRICE_ID_PRO_YEAR", "pri_matrix_pro_y")
    clean_price_env.setenv("PADDLE_PRICE_ID_PRO_MONTH", "pri_matrix_pro_m")
    clean_price_env.setenv("PADDLE_PRICE_ID_SOLE_TRADER_YEAR", "pri_matrix_st_y")
    clean_price_env.setenv("PADDLE_PRICE_ID_SOLE_TRADER_MONTH", "pri_matrix_st_m")

    fake = AsyncMock(
        return_value={"transaction_id": f"txn_{plan_key}_{interval}", "checkout_url": "https://x"}
    )
    with patch("app.routers.billing.create_subscription_transaction", new=fake):
        response = await admin_client.post(
            "/billing/checkout",
            json={"plan_key": plan_key, "interval": interval, "seats": 5},
        )

    assert response.status_code == 200, response.text
    _, kwargs = fake.call_args
    assert "quantity" not in kwargs
    assert "seats" not in kwargs


# Metered-billing vocabulary that must never leak into the public plans
# payload. ``seats`` is deliberately NOT banned: since the team-invites work
# a seat count is an advertised tier property (a hard cap on staff users),
# not a usage meter.
_BANNED_PLAN_VOCABULARY = ("allowance", "overage", "quota", "credit", "usage", "meter")


def _walk_strings(node: Any) -> "list[str]":
    """Every key and string value in a nested JSON structure, flattened."""
    found: list[str] = []
    if isinstance(node, dict):
        for key, value in node.items():
            found.append(str(key))
            found.extend(_walk_strings(value))
    elif isinstance(node, list):
        for item in node:
            found.extend(_walk_strings(item))
    elif isinstance(node, str):
        found.append(node)
    return found


async def test_plans_payload_contains_no_quota_vocabulary_anywhere(
    client: AsyncClient,
) -> None:
    """Deep scan: no allowance/overage/quota/credit/usage/meter token in
    any key or string value of GET /billing/plans, at any nesting depth, for
    every tier."""
    response = await client.get("/billing/plans")
    assert response.status_code == 200, response.text
    plans = response.json()
    assert [p["key"] for p in plans] == ["sole_trader", "pro", "team"]

    for plan in plans:
        for token in _walk_strings(plan):
            lowered = token.lower()
            for banned in _BANNED_PLAN_VOCABULARY:
                assert banned not in lowered, f"{banned!r} leaked into plans payload: {token!r}"

    by_key = {p["key"]: p for p in plans}
    assert by_key["sole_trader"]["monthly_price_gbp"] == 39
    assert by_key["sole_trader"]["annual_price_gbp"] == 390
    assert by_key["pro"]["monthly_price_gbp"] == 59
    assert by_key["pro"]["annual_price_gbp"] == 590
    assert by_key["team"]["monthly_price_gbp"] == 119
    assert by_key["team"]["annual_price_gbp"] == 1190


async def test_portal_session_returns_paddle_portal_url(
    admin_client: AsyncClient, db: AsyncSession
) -> None:
    """POST /billing/portal-session mints a customer-portal URL for a
    subscription that has a Paddle customer linked."""
    from uuid import UUID

    tenant_id = UUID(admin_client.headers["X-Tenant-ID"])
    db.add(
        Subscription(
            tenant_id=tenant_id,
            plan_key="pro",
            status="active",
            paddle_subscription_id="sub_test_1",
            paddle_customer_id="ctm_test_1",
        )
    )
    await db.commit()

    fake = AsyncMock(return_value="https://customer-portal.paddle.com/session_test_1")
    with patch("app.routers.billing.create_customer_portal_session", new=fake):
        response = await admin_client.post("/billing/portal-session")

    assert response.status_code == 200, response.text
    assert response.json() == {"portal_url": "https://customer-portal.paddle.com/session_test_1"}
    fake.assert_awaited_once_with("ctm_test_1")


async def test_portal_session_404_without_paddle_customer(
    admin_client: AsyncClient, db: AsyncSession
) -> None:
    """Signup-trial subscriptions have no Paddle customer yet → 404."""
    from uuid import UUID

    tenant_id = UUID(admin_client.headers["X-Tenant-ID"])
    db.add(Subscription(tenant_id=tenant_id, plan_key="pro", status="trialing"))
    await db.commit()

    response = await admin_client.post("/billing/portal-session")
    assert response.status_code == 404


async def test_portal_session_404_without_subscription(admin_client: AsyncClient) -> None:
    response = await admin_client.post("/billing/portal-session")
    assert response.status_code == 404


async def test_portal_session_bubbles_paddle_failure_as_502(
    admin_client: AsyncClient, db: AsyncSession
) -> None:
    from uuid import UUID

    tenant_id = UUID(admin_client.headers["X-Tenant-ID"])
    db.add(
        Subscription(
            tenant_id=tenant_id,
            plan_key="pro",
            status="active",
            paddle_customer_id="ctm_test_1",
        )
    )
    await db.commit()

    fake = AsyncMock(side_effect=RuntimeError("paddle 500"))
    with patch("app.routers.billing.create_customer_portal_session", new=fake):
        response = await admin_client.post("/billing/portal-session")
    assert response.status_code == 502


# --- Cancel at period end -----------------------------------------------------


async def test_cancel_at_period_end_schedules_and_mirrors(
    admin_client: AsyncClient,
    db: AsyncSession,
) -> None:
    from uuid import UUID

    tenant_id = UUID(admin_client.headers["X-Tenant-ID"])
    db.add(
        Subscription(
            tenant_id=tenant_id,
            plan_key="pro",
            status="active",
            paddle_subscription_id="sub_cancel_1",
            paddle_customer_id="ctm_test_1",
        )
    )
    await db.commit()

    scheduled = _paddle_subscription_entity(
        subscription_id="sub_cancel_1",
        tenant_id=str(tenant_id),
        price_id="pri_pro_month",
    )
    scheduled["scheduled_change"] = {
        "action": "cancel",
        "effective_at": "2026-10-01T00:00:00Z",
    }

    async def fake_upsert(event_type: str, event_data: dict[str, Any]) -> None:
        row = await db.scalar(select(Subscription).where(Subscription.tenant_id == tenant_id))
        assert row is not None
        row.status = event_data["status"]
        row.scheduled_change_action = "cancel"
        row.scheduled_change_at = datetime(2026, 10, 1)
        await db.commit()

    fake = AsyncMock(return_value=scheduled)
    with (
        patch("app.routers.billing.schedule_subscription_cancellation", new=fake),
        patch("app.routers.billing._upsert_subscription", new=fake_upsert),
        patch("app.routers.billing.paddle_billing_enabled", new=AsyncMock(return_value=False)),
    ):
        response = await admin_client.post("/billing/cancel-at-period-end")

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["scheduled_change_action"] == "cancel"
    assert body["scheduled_change_at"].startswith("2026-10-01")
    fake.assert_awaited_once_with("sub_cancel_1")


async def test_cancel_at_period_end_404_without_subscription(
    admin_client: AsyncClient,
) -> None:
    response = await admin_client.post("/billing/cancel")
    assert response.status_code == 404


async def test_cancel_at_period_end_bubbles_paddle_failure(
    admin_client: AsyncClient,
    db: AsyncSession,
) -> None:
    from uuid import UUID

    tenant_id = UUID(admin_client.headers["X-Tenant-ID"])
    db.add(
        Subscription(
            tenant_id=tenant_id,
            plan_key="pro",
            status="active",
            paddle_subscription_id="sub_cancel_2",
        )
    )
    await db.commit()

    fake = AsyncMock(side_effect=RuntimeError("paddle 500"))
    with patch("app.routers.billing.schedule_subscription_cancellation", new=fake):
        response = await admin_client.post("/billing/cancel")

    assert response.status_code == 502


# --- Mid-cycle plan change with proration (#82) -------------------------------


def _paddle_subscription_entity(
    *,
    subscription_id: str,
    tenant_id: str,
    price_id: str,
    product_id: str = "pro_test",
    status: str = "active",
) -> dict[str, Any]:
    """Subscription entity in the shape Paddle's update-subscription API returns."""
    return {
        "id": subscription_id,
        "status": status,
        "customer_id": "ctm_test_1",
        "custom_data": {"tenant_id": tenant_id},
        "items": [{"price": {"id": price_id, "product_id": product_id}, "quantity": 1}],
        "current_billing_period": {
            "starts_at": "2026-09-01T00:00:00Z",
            "ends_at": "2026-10-01T00:00:00Z",
        },
    }


async def test_plan_change_prorates_and_mirrors_new_plan(
    admin_client: AsyncClient,
    db: AsyncSession,
    clean_price_env: pytest.MonkeyPatch,
) -> None:
    """POST /billing/plan-change calls Paddle with the new tier price and
    mirrors the response through the webhook upsert path, so the tenant's
    plan/tier re-derive immediately."""
    clean_price_env.setenv("PADDLE_PRICE_ID_TEAM_MONTH", "pri_new_team_m")

    from uuid import UUID

    tenant_id = UUID(admin_client.headers["X-Tenant-ID"])
    db.add(
        Subscription(
            tenant_id=tenant_id,
            plan_key="pro",
            status="active",
            paddle_subscription_id="sub_plan_1",
            paddle_customer_id="ctm_test_1",
        )
    )
    await db.commit()

    fake = AsyncMock(
        return_value=_paddle_subscription_entity(
            subscription_id="sub_plan_1",
            tenant_id=str(tenant_id),
            price_id="pri_new_team_m",
            product_id="pro_team",
        )
    )

    # The real mirror upsert runs on its own engine session, which cannot see
    # this test's uncommitted rows; apply the same mirror inline. The real
    # upsert against this exact Paddle response shape is covered in
    # test_webhooks.py::test_plan_change_response_shape_upserts_plan.
    async def fake_upsert(event_type: str, event_data: dict[str, Any]) -> None:
        assert event_type == "subscription.updated"
        row = await db.scalar(select(Subscription).where(Subscription.tenant_id == tenant_id))
        assert row is not None
        row.paddle_price_id = event_data["items"][0]["price"]["id"]
        row.plan_key = "team"
        await db.commit()

    with (
        patch("app.routers.billing.update_subscription", new=fake),
        patch("app.routers.billing._upsert_subscription", new=fake_upsert),
    ):
        response = await admin_client.post("/billing/plan-change", json={"plan_key": "team"})

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["plan_key"] == "team"  # re-derived from the mirrored price id
    assert body["status"] == "active"
    # The Paddle call carries the resolved price for the requested tier.
    fake.assert_awaited_once_with("sub_plan_1", "pri_new_team_m")

    # The local mirror agrees (read model used by the paywall / entitlements).
    sub = await db.scalar(select(Subscription).where(Subscription.tenant_id == tenant_id))
    assert sub is not None
    assert sub.plan_key == "team"
    assert sub.paddle_price_id == "pri_new_team_m"


async def test_downgrade_preserves_staff_but_blocks_new_invites_above_cap(
    admin_client: AsyncClient,
    db: AsyncSession,
    clean_price_env: pytest.MonkeyPatch,
) -> None:
    clean_price_env.setenv("PADDLE_PRICE_ID_PRO_MONTH", "pri_new_pro_m")
    tenant_id = UUID(admin_client.headers["X-Tenant-ID"])
    db.add(
        Subscription(
            tenant_id=tenant_id,
            plan_key="team",
            status="active",
            paddle_subscription_id="sub_downgrade_1",
            paddle_customer_id="ctm_test_1",
        )
    )
    for index in range(5):
        db.add(
            User(
                tenant_id=tenant_id,
                email=f"existing-{index}@test.local",
                full_name=f"Existing Staff {index}",
                role="engineer",
                is_active=True,
            )
        )
    await db.commit()

    fake = AsyncMock(
        return_value=_paddle_subscription_entity(
            subscription_id="sub_downgrade_1",
            tenant_id=str(tenant_id),
            price_id="pri_new_pro_m",
            product_id="pro_mtp_pro",
        )
    )

    async def fake_upsert(event_type: str, event_data: dict[str, Any]) -> None:
        assert event_type == "subscription.updated"
        row = await db.scalar(select(Subscription).where(Subscription.tenant_id == tenant_id))
        assert row is not None
        row.paddle_price_id = event_data["items"][0]["price"]["id"]
        row.plan_key = "pro"
        await db.commit()

    with (
        patch("app.routers.billing.update_subscription", new=fake),
        patch("app.routers.billing._upsert_subscription", new=fake_upsert),
    ):
        response = await admin_client.post("/billing/plan-change", json={"plan_key": "pro"})

    assert response.status_code == 200, response.text
    assert response.json()["seats"] == 5
    assert response.json()["seats_in_use"] == 6
    users = await admin_client.get("/users")
    assert users.status_code == 200
    assert len([user for user in users.json() if not user["invite_pending"]]) == 6

    invited = await admin_client.post(
        "/users/invite",
        json={"email": "after-downgrade@test.local", "full_name": "After Downgrade"},
    )
    assert invited.status_code == 403
    assert invited.json()["detail"]["detail"] == "seat_limit_reached"


async def test_plan_change_404_without_subscription(admin_client: AsyncClient) -> None:
    response = await admin_client.post("/billing/plan-change", json={"plan_key": "pro"})
    assert response.status_code == 404


async def test_plan_change_404_without_paddle_subscription(
    admin_client: AsyncClient, db: AsyncSession
) -> None:
    """A trial/incomplete row that never checked out has nothing to update."""
    from uuid import UUID

    tenant_id = UUID(admin_client.headers["X-Tenant-ID"])
    db.add(Subscription(tenant_id=tenant_id, plan_key="pro", status="trialing"))
    await db.commit()

    response = await admin_client.post("/billing/plan-change", json={"plan_key": "team"})
    assert response.status_code == 404


async def test_plan_change_bubbles_paddle_failure_as_502(
    admin_client: AsyncClient,
    db: AsyncSession,
    clean_price_env: pytest.MonkeyPatch,
) -> None:
    """A declined proration charge (Paddle prevent_change) surfaces as 502 and
    the stored plan is untouched."""
    clean_price_env.setenv("PADDLE_PRICE_ID_TEAM_MONTH", "pri_new_team_m")

    from uuid import UUID

    tenant_id = UUID(admin_client.headers["X-Tenant-ID"])
    db.add(
        Subscription(
            tenant_id=tenant_id,
            plan_key="pro",
            status="active",
            paddle_subscription_id="sub_plan_2",
        )
    )
    await db.commit()

    fake = AsyncMock(side_effect=RuntimeError("paddle 402 payment_failed"))
    with patch("app.routers.billing.update_subscription", new=fake):
        response = await admin_client.post("/billing/plan-change", json={"plan_key": "team"})

    assert response.status_code == 502
    sub = await db.scalar(select(Subscription).where(Subscription.tenant_id == tenant_id))
    assert sub is not None
    assert sub.plan_key == "pro"


async def test_plan_change_rejects_unknown_plan(
    admin_client: AsyncClient, db: AsyncSession
) -> None:
    from uuid import UUID

    tenant_id = UUID(admin_client.headers["X-Tenant-ID"])
    db.add(
        Subscription(
            tenant_id=tenant_id,
            plan_key="pro",
            status="active",
            paddle_subscription_id="sub_plan_3",
        )
    )
    await db.commit()

    response = await admin_client.post("/billing/plan-change", json={"plan_key": "enterprise"})
    assert response.status_code == 400


# --- Past-due grace: bounded window before the C22 paywall re-engages (#84) ---


async def test_past_due_within_grace_passes_paywall(
    admin_client: AsyncClient, db: AsyncSession
) -> None:
    """A recent past-due (inside the grace window) still gets app access."""
    from datetime import datetime, timedelta
    from uuid import UUID

    tenant_id = UUID(admin_client.headers["X-Tenant-ID"])
    db.add(
        Subscription(
            tenant_id=tenant_id,
            plan_key="pro",
            status="past_due",
            current_period_end=datetime.utcnow() - timedelta(days=5),
        )
    )
    await db.commit()

    assert (await admin_client.get("/quotes")).status_code == 200


async def test_past_due_past_grace_hits_paywall(
    admin_client: AsyncClient, db: AsyncSession
) -> None:
    """Past the grace window the C22 paywall re-engages (402)."""
    from datetime import datetime, timedelta
    from uuid import UUID

    tenant_id = UUID(admin_client.headers["X-Tenant-ID"])
    db.add(
        Subscription(
            tenant_id=tenant_id,
            plan_key="pro",
            status="past_due",
            current_period_end=datetime.utcnow() - timedelta(days=10),
        )
    )
    await db.commit()

    response = await admin_client.get("/quotes")
    assert response.status_code == 402
    assert response.json()["detail"] == "subscription_required"


async def test_past_due_without_period_end_keeps_access(
    admin_client: AsyncClient, db: AsyncSession
) -> None:
    """No known period end → permissive default (C22 past_due passes)."""
    from uuid import UUID

    tenant_id = UUID(admin_client.headers["X-Tenant-ID"])
    db.add(Subscription(tenant_id=tenant_id, plan_key="pro", status="past_due"))
    await db.commit()

    assert (await admin_client.get("/quotes")).status_code == 200
