"""Tests for optional AI overage billing above fair-use thresholds."""

from datetime import datetime
from decimal import Decimal
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import pytest
import pytest_asyncio
from app import config as app_config
from app.ai_overage import (
    _compute_blocks,
    charge_monthly_overages,
    evaluate_tenant_overages,
    monthly_ai_actions,
    record_overage_consent,
)
from app.models import AiCallEvent, Subscription, Tenant
from app.plans import current_period
from app.rls import set_tenant_in_session
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

pytestmark = pytest.mark.asyncio


@pytest_asyncio.fixture(loop_scope="function")
async def overage_tenant(db: AsyncSession) -> Tenant:
    """A fresh tenant with overage billing consent already recorded."""
    tenant = Tenant(slug=f"ovg-{uuid4().hex[:8]}", name="Overage Test")
    db.add(tenant)
    await db.flush()
    await set_tenant_in_session(db, tenant.id)
    record_overage_consent(tenant)
    return tenant


async def _seed_ai_events(
    db: AsyncSession,
    tenant: Tenant,
    count: int,
    *,
    feature: str = "quote_draft",
    at: datetime | None = None,
) -> None:
    created = at or datetime.utcnow()
    for _ in range(count):
        db.add(
            AiCallEvent(
                tenant_id=tenant.id,
                feature=feature,
                created_at=created,
            )
        )
    await db.flush()


async def test_monthly_ai_actions_counts_distinct_actions(
    db: AsyncSession, overage_tenant: Tenant
) -> None:
    """Distinct actions exclude outcome/embedding and use the same key as the
    fair-use guard."""
    await _seed_ai_events(db, overage_tenant, 5, feature="quote_draft")
    await _seed_ai_events(db, overage_tenant, 2, feature="embedding")
    await _seed_ai_events(db, overage_tenant, 1, feature="outcome")

    # Two media observations with the same trace_id/attempt_no count as one action.
    trace_id = uuid4().hex
    for _ in range(2):
        db.add(
            AiCallEvent(
                tenant_id=overage_tenant.id,
                feature="media_observation",
                trace_id=trace_id,
                attempt_no=1,
            )
        )
    await db.flush()

    usage = await monthly_ai_actions(db, overage_tenant.id, current_period())
    assert usage == 6  # 5 drafts + 1 grouped media observation


async def test_compute_blocks_uses_250_and_100_blocks() -> None:
    """The approved rate uses a 250-action block and a 100-action block."""
    block_250_gbp = Decimal("10.00")
    block_100_gbp = Decimal("5.00")

    # 1-100 overage units are charged as one 100-block (cost floor).
    b250, b100, covered, charge = _compute_blocks(5, block_250_gbp, block_100_gbp, None)
    assert (b250, b100, covered, charge) == (0, 1, 100, Decimal("5.00"))

    # Above 100 units we jump to a 250-block.
    b250, b100, covered, charge = _compute_blocks(150, block_250_gbp, block_100_gbp, None)
    assert (b250, b100, covered, charge) == (1, 0, 250, Decimal("10.00"))

    # Remainder up to 100 fills with one 100-block.
    b250, b100, covered, charge = _compute_blocks(260, block_250_gbp, block_100_gbp, None)
    assert (b250, b100, covered, charge) == (1, 1, 350, Decimal("15.00"))

    # Remainder 101-200 fills with two 100-blocks.
    b250, b100, covered, charge = _compute_blocks(360, block_250_gbp, block_100_gbp, None)
    assert (b250, b100, covered, charge) == (1, 2, 450, Decimal("20.00"))

    # Remainder 201-249 is cheaper as an extra 250-block.
    b250, b100, covered, charge = _compute_blocks(460, block_250_gbp, block_100_gbp, None)
    assert (b250, b100, covered, charge) == (2, 0, 500, Decimal("20.00"))


async def test_compute_blocks_respects_monthly_cap() -> None:
    """A configured cap reduces block counts so the charge stays under it."""
    block_250_gbp = Decimal("10.00")
    block_100_gbp = Decimal("5.00")
    cap = Decimal("15.00")

    b250, b100, covered, charge = _compute_blocks(500, block_250_gbp, block_100_gbp, cap)
    assert charge <= cap
    assert b250 == 1
    assert b100 == 1
    assert covered == 350


async def test_evaluate_creates_pending_charge_when_billing_disabled(
    db: AsyncSession,
    overage_tenant: Tenant,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """With billing disabled the charge stays pending and ops is alerted."""
    monkeypatch.setattr(app_config, "AI_OVERAGE_BILLING_ENABLED", False)
    monkeypatch.setattr(app_config, "AI_FAIR_USE_MONTHLY_THRESHOLD", 5)
    alerts: list[tuple[str, str]] = []
    send_alert_mock = AsyncMock(
        side_effect=lambda **kwargs: alerts.append((kwargs["subject"], kwargs["text"]))
    )
    monkeypatch.setattr("app.ai_overage.send_alert", send_alert_mock)

    await _seed_ai_events(db, overage_tenant, 10)
    charge = await evaluate_tenant_overages(db, overage_tenant, current_period())

    assert charge is not None
    assert charge.status == "pending_approval"
    assert charge.usage == 10
    assert charge.overage_units == 5
    assert charge.block_250_count == 0
    assert charge.block_100_count == 1
    assert charge.chargeable_units == 100
    assert charge.charge_gbp == Decimal("5.00")
    assert charge.transaction_id is None
    assert any("pending approval" in s for s, _ in alerts)


async def test_evaluate_does_not_charge_without_consent(
    db: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Billing enabled but tenant not consented → pending with error."""
    tenant = Tenant(slug=f"ovg-{uuid4().hex[:8]}", name="No Consent")
    db.add(tenant)
    await db.flush()
    await set_tenant_in_session(db, tenant.id)

    monkeypatch.setattr(app_config, "AI_OVERAGE_BILLING_ENABLED", True)
    monkeypatch.setattr(app_config, "AI_FAIR_USE_MONTHLY_THRESHOLD", 5)
    monkeypatch.setattr(app_config.settings, "paddle_price_id_ai_overage", "pri_overage")
    monkeypatch.setattr(app_config.settings, "paddle_price_id_ai_overage_100", "pri_overage_100")

    await _seed_ai_events(db, tenant, 10)
    charge = await evaluate_tenant_overages(db, tenant, current_period())

    assert charge is not None
    assert charge.status == "pending_approval"
    assert "not consented" in (charge.error or "")


async def test_evaluate_creates_paddle_transaction_when_enabled_and_consented(
    db: AsyncSession,
    overage_tenant: Tenant,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A live-gated, consented tenant gets a one-off Paddle transaction."""
    monkeypatch.setattr(app_config, "AI_OVERAGE_BILLING_ENABLED", True)
    monkeypatch.setattr(app_config, "AI_FAIR_USE_MONTHLY_THRESHOLD", 5)
    monkeypatch.setattr(app_config.settings, "paddle_price_id_ai_overage", "pri_overage")
    monkeypatch.setattr(app_config.settings, "paddle_price_id_ai_overage_100", "pri_overage_100")

    db.add(
        Subscription(
            tenant_id=overage_tenant.id,
            plan_key="sole_trader",
            status="active",
            paddle_subscription_id="sub_1",
            paddle_customer_id="ctm_1",
        )
    )
    await db.flush()

    fake_txn = AsyncMock(return_value="txn_overage_1")
    monkeypatch.setattr("app.ai_overage.create_overage_transaction", fake_txn)

    await _seed_ai_events(db, overage_tenant, 10)
    charge = await evaluate_tenant_overages(db, overage_tenant, current_period())

    assert charge is not None
    assert charge.status == "charged"
    assert charge.transaction_id == "txn_overage_1"
    assert charge.price_250_id == "pri_overage"
    assert charge.price_100_id == "pri_overage_100"
    fake_txn.assert_awaited_once()
    _, kwargs = fake_txn.call_args
    assert kwargs["customer_id"] == "ctm_1"
    assert kwargs["items"] == [{"price_id": "pri_overage_100", "quantity": 1}]


async def test_evaluate_is_idempotent(
    db: AsyncSession,
    overage_tenant: Tenant,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A second evaluation for the same tenant/period returns the existing row."""
    monkeypatch.setattr(app_config, "AI_OVERAGE_BILLING_ENABLED", False)
    monkeypatch.setattr(app_config, "AI_FAIR_USE_MONTHLY_THRESHOLD", 5)

    await _seed_ai_events(db, overage_tenant, 10)
    first = await evaluate_tenant_overages(db, overage_tenant, current_period())
    second = await evaluate_tenant_overages(db, overage_tenant, current_period())

    assert first is not None
    assert second is not None
    assert first.id == second.id


async def test_warning_alert_fires_at_80_percent(
    db: AsyncSession,
    overage_tenant: Tenant,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An internal ops alert fires once per tenant per month at 80% usage."""
    monkeypatch.setattr(app_config, "AI_FAIR_USE_MONTHLY_THRESHOLD", 10)
    monkeypatch.setattr(app_config, "AI_OVERAGE_WARNING_ENABLED", True)
    alerts: list[tuple[str, str]] = []
    send_alert_mock = AsyncMock(
        side_effect=lambda **kwargs: alerts.append((kwargs["subject"], kwargs["text"]))
    )
    monkeypatch.setattr("app.ai_overage.send_alert", send_alert_mock)

    await _seed_ai_events(db, overage_tenant, 8)
    await evaluate_tenant_overages(db, overage_tenant, current_period())

    assert len(alerts) == 1
    assert "overage warning" in alerts[0][0].lower()

    # Repeated evaluation must not double-fire.
    await evaluate_tenant_overages(db, overage_tenant, current_period())
    assert len(alerts) == 1


async def test_get_ai_overage_status_endpoint(
    admin_client: AsyncClient,
    db: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """GET /billing/ai-overage exposes usage and consent state."""
    monkeypatch.setattr(app_config, "AI_FAIR_USE_MONTHLY_THRESHOLD", 5)
    tenant_id = UUID(admin_client.headers["X-Tenant-ID"])
    tenant = await db.get(Tenant, tenant_id)
    assert tenant is not None
    await set_tenant_in_session(db, tenant.id)
    await _seed_ai_events(db, tenant, 12)

    response = await admin_client.get("/billing/ai-overage")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["usage"] == 12
    assert body["overage_units"] == 7
    assert body["chargeable_units"] == 100
    assert body["block_250_count"] == 0
    assert body["block_100_count"] == 1
    assert body["projected_charge_gbp"] == "5.00"
    assert body["consented"] is False

    response = await admin_client.post("/billing/ai-overage/consent", json={})
    assert response.status_code == 200
    assert response.json()["consented"] is True


async def test_consent_endpoint_requires_accepted_terms(
    admin_client: AsyncClient,
) -> None:
    response = await admin_client.post(
        "/billing/ai-overage/consent", json={"accepted_terms": False}
    )
    assert response.status_code == 400
    assert response.json()["detail"] == "terms_not_accepted"


async def test_webhook_marks_overage_charge_charged(
    admin_client: AsyncClient,
    db: AsyncSession,
    overage_tenant: Tenant,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A forged Paddle transaction.completed webhook with overage custom_data
    updates the local charge row."""
    from app.main import app as main_app

    monkeypatch.setattr(app_config, "AI_FAIR_USE_MONTHLY_THRESHOLD", 5)
    monkeypatch.setattr(app_config, "AI_OVERAGE_BILLING_ENABLED", False)

    await _seed_ai_events(db, overage_tenant, 10)
    charge = await evaluate_tenant_overages(db, overage_tenant, current_period())
    assert charge is not None

    monkeypatch.setattr("app.paddle_client.settings.paddle_webhook_secret", "whsec_test")

    payload = {
        "event_id": "evt_overage_1",
        "event_type": "transaction.completed",
        "occurred_at": "2026-12-30T10:00:00.000000Z",
        "data": {
            "id": "txn_webhook_1",
            "custom_data": {
                "tenant_id": str(overage_tenant.id),
                "period": current_period(),
                "overage": True,
            },
        },
    }
    import hashlib
    import hmac
    import json

    body = json.dumps(payload).encode()
    signature = hmac.new(b"whsec_test", b"1234567890:" + body, hashlib.sha256).hexdigest()

    class _SameSession:
        def __init__(self, session: AsyncSession) -> None:
            self._session = session

        async def __aenter__(self) -> AsyncSession:
            return self._session

        async def __aexit__(self, *args: object) -> None:
            return None

    monkeypatch.setattr("app.routers.webhooks.AsyncSession", lambda _engine: _SameSession(db))

    async with AsyncClient(transport=ASGITransport(app=main_app), base_url="http://test") as client:
        response = await client.post(
            "/webhooks/paddle",
            content=body,
            headers={
                "Paddle-Signature": f"ts=1234567890;h1={signature}",
                "Content-Type": "application/json",
            },
        )

    assert response.status_code == 200, response.text
    assert response.json()["status"] == "ok"

    await db.refresh(charge)
    assert charge.status == "charged"
    assert charge.transaction_id == "txn_webhook_1"


async def test_charge_monthly_overages_evaluates_active_subscriptions(
    db: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The scheduler-facing helper charges active subscriptions and skips others."""
    monkeypatch.setattr(app_config, "AI_OVERAGE_BILLING_ENABLED", True)
    monkeypatch.setattr(app_config, "AI_FAIR_USE_MONTHLY_THRESHOLD", 5)
    monkeypatch.setattr(app_config.settings, "paddle_price_id_ai_overage", "pri_overage")
    monkeypatch.setattr(app_config.settings, "paddle_price_id_ai_overage_100", "pri_overage_100")

    tenant = Tenant(slug=f"ovg-{uuid4().hex[:8]}", name="Scheduler Test")
    db.add(tenant)
    await db.flush()
    await set_tenant_in_session(db, tenant.id)
    record_overage_consent(tenant)

    db.add(
        Subscription(
            tenant_id=tenant.id,
            plan_key="sole_trader",
            status="active",
            paddle_subscription_id="sub_sched",
            paddle_customer_id="ctm_sched",
        )
    )
    await _seed_ai_events(db, tenant, 20)
    await db.flush()

    fake_txn = AsyncMock(return_value="txn_sched")
    monkeypatch.setattr("app.ai_overage.create_overage_transaction", fake_txn)

    # Run for the current period.
    now = datetime.utcnow().replace(day=2)
    summary = await charge_monthly_overages(db, now)

    assert summary["tenants_evaluated"] >= 1
    assert str(tenant.id) in summary["charged_or_pending"]
    fake_txn.assert_awaited_once()
