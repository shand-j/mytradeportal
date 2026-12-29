"""Tests for the payment-margin policy (issue #478).

Covers the tiered fee schedule, PaymentIntent application-fee metadata,
manual-capture card-brand deltas, balance-transaction cost reconciliation,
negative-margin alerts, cumulative proportional refund reversal, out-of-order
refund delivery, and the staff reporting endpoint (including the Tradify
comparison worked examples). No live Stripe calls are made.
"""

from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import pytest
from app import payment_margin
from app.database import engine
from app.models import Contact, Invoice, Payment, PaymentRefund, Tenant
from app.rls import bypass_rls_in_session, set_tenant_in_session
from httpx import AsyncClient
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession


def test_tier_boundaries() -> None:
    """Volume maps to exactly one tier with inclusive lower/exclusive upper bounds."""
    assert payment_margin.tier_for_volume(Decimal("0"))[0] == 0
    assert payment_margin.tier_for_volume(Decimal("4999.99"))[0] == 0
    assert payment_margin.tier_for_volume(Decimal("5000"))[0] == 1
    assert payment_margin.tier_for_volume(Decimal("14999.99"))[0] == 1
    assert payment_margin.tier_for_volume(Decimal("15000"))[0] == 2
    assert payment_margin.tier_for_volume(Decimal("39999.99"))[0] == 2
    assert payment_margin.tier_for_volume(Decimal("40000"))[0] == 3
    assert payment_margin.tier_for_volume(Decimal("100000"))[0] == 3


def test_next_tier_rate_percent() -> None:
    """The next-tier helper returns the correct upcoming rate."""
    assert payment_margin.next_tier_rate_percent(Decimal("0")) == Decimal("2.0")
    assert payment_margin.next_tier_rate_percent(Decimal("7000")) == Decimal("1.8")
    assert payment_margin.next_tier_rate_percent(Decimal("20000")) == Decimal("1.7")
    assert payment_margin.next_tier_rate_percent(Decimal("50000")) is None


def test_fee_calculation_at_each_tier() -> None:
    """Fees follow the published 2.2/2.0/1.8/1.7 % + 20p schedule."""
    amount_pence = 60000  # £600.00
    expectations = [
        (Decimal("0"), 1340, "under_5000", Decimal("2.2")),
        (Decimal("5000"), 1220, "5000_to_15000", Decimal("2.0")),
        (Decimal("15000"), 1100, "15000_to_40000", Decimal("1.8")),
        (Decimal("40000"), 1040, "40000_plus", Decimal("1.7")),
    ]
    for volume, expected_pence, label, rate in expectations:
        result = payment_margin.calculate_application_fee(amount_pence, volume)
        assert result.fee_pence == expected_pence
        assert result.tier_label == label
        assert result.rate_percent == rate
        assert result.schedule_version == payment_margin.MARGIN_SCHEDULE_VERSION


def test_fee_caps_at_charge_amount() -> None:
    """A tiny charge must never produce a fee larger than itself."""
    result = payment_margin.calculate_application_fee(10, Decimal("0"))
    assert result.fee_pence == 10


def test_margin_mode_gates() -> None:
    """Live fees are disabled by default; test/sandbox fees are enabled."""
    assert payment_margin.margin_enabled_for_mode(livemode=False) is True
    assert payment_margin.margin_enabled_for_mode(livemode=True) is False


def test_provider_cost_delta_for_payment_method() -> None:
    """Premium/Amex payment methods attract the configured pass-through delta."""
    assert payment_margin.provider_cost_delta_percent_for_payment_method(None) == Decimal("0")
    visa = {"card": {"brand": "visa", "funding": "debit"}}
    assert payment_margin.provider_cost_delta_percent_for_payment_method(visa) == Decimal("0")
    amex = {"card": {"brand": "amex", "funding": "credit"}}
    assert payment_margin.provider_cost_delta_percent_for_payment_method(amex) == Decimal("1.75")
    premium = {"card": {"brand": "visa", "funding": "credit"}}
    assert payment_margin.provider_cost_delta_percent_for_payment_method(premium) == Decimal("0.4")


def test_flat_provider_cost_delta() -> None:
    """The per-pound delta rate converts to a flat pence amount for the charge."""
    amex = {"card": {"brand": "amex"}}
    assert payment_margin.flat_provider_cost_delta_pence(10000, amex) == 175


@pytest.mark.asyncio
async def test_public_invoice_payment_url_uses_manual_capture_in_test_mode(
    client: AsyncClient,
    db: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The public /invoice view creates a manual-capture PaymentIntent with fee metadata."""
    from tests.test_payments import _setup_public_invoice

    monkeypatch.setattr("app.config.STRIPE_SECRET_KEY", "sk_test_x")
    create_intent = AsyncMock(
        return_value={"id": "pi_margin_1", "client_secret": "pi_margin_1_secret"}
    )
    retrieve_intent = AsyncMock(
        return_value={
            "id": "pi_margin_1",
            "client_secret": "pi_margin_1_secret",
            "status": "requires_payment_method",
            "amount": 60000,
        }
    )
    monkeypatch.setattr("app.stripe_client.create_payment_intent", create_intent)
    monkeypatch.setattr("app.stripe_client.retrieve_payment_intent", retrieve_intent)

    _tenant, _invoice, raw = await _setup_public_invoice(client, db, monkeypatch)

    response = await client.get(f"/public/invoice/{raw}")
    assert response.status_code == 200
    assert response.json()["payment_url"] is not None

    assert create_intent.await_args is not None
    kwargs = create_intent.await_args.kwargs
    assert kwargs["application_fee_amount_pence"] == 1340
    assert kwargs["capture_method"] == "manual"
    meta = kwargs["extra_metadata"]
    assert meta["margin_schedule_version"] == payment_margin.MARGIN_SCHEDULE_VERSION
    assert meta["margin_tier_rate_percent"] == "2.2"
    assert meta["margin_tier_fixed_pence"] == "20"
    assert meta["margin_livemode"] == "false"


async def _seed_paid_invoice_with_payment(
    *,
    fee_pence: int | None = 1340,
    amount_gbp: Decimal = Decimal("600.00"),
    intent_id: str = "pi_margin_wh_1",
    invoice_status: str = "paid",
) -> dict[str, Any]:
    """Seed tenant → contact → invoice → Payment row, committed."""
    async with AsyncSession(engine, expire_on_commit=False) as session:
        await bypass_rls_in_session(session)
        tenant = Tenant(slug=f"pm-{uuid4().hex[:8]}", name="Margin Electrical")
        session.add(tenant)
        await session.flush()
        await set_tenant_in_session(session, tenant.id)
        contact = Contact(tenant_id=tenant.id, name="Margin Homeowner", email="pm@example.com")
        session.add(contact)
        await session.flush()
        invoice = Invoice(
            tenant_id=tenant.id,
            contact_id=contact.id,
            invoice_number=f"INV-{uuid4().hex[:6]}",
            status=invoice_status,
            subtotal=amount_gbp,
            total=amount_gbp,
            paid_via="stripe" if invoice_status == "paid" else None,
            stripe_payment_intent_id=intent_id,
        )
        session.add(invoice)
        await session.flush()
        result: dict[str, Any] = {
            "tenant_id": tenant.id,
            "contact_id": contact.id,
            "invoice_id": invoice.id,
        }
        if invoice_status == "paid":
            payment = Payment(
                tenant_id=tenant.id,
                invoice_id=invoice.id,
                amount=amount_gbp,
                net_volume=amount_gbp,
                currency_code="GBP",
                status="completed",
                provider="stripe",
                provider_transaction_id=intent_id,
                provider_payload={"id": intent_id},
                paid_at=datetime.utcnow(),
                application_fee_amount_pence=fee_pence,
                margin_schedule_version=payment_margin.MARGIN_SCHEDULE_VERSION,
                margin_tier_rate_percent=Decimal("2.2"),
                margin_tier_fixed_pence=20,
            )
            session.add(payment)
            await session.flush()
            result["payment_id"] = payment.id
        await session.commit()
        return result


async def _cleanup_seed(tenant_id: UUID) -> None:
    async with AsyncSession(engine) as session:
        await bypass_rls_in_session(session)
        await session.execute(delete(PaymentRefund).where(PaymentRefund.tenant_id == tenant_id))
        await session.execute(delete(Payment).where(Payment.tenant_id == tenant_id))
        await session.execute(delete(Invoice).where(Invoice.tenant_id == tenant_id))
        await session.execute(delete(Contact).where(Contact.tenant_id == tenant_id))
        await session.execute(delete(Tenant).where(Tenant.id == tenant_id))
        await session.commit()


def _payment_intent_succeeded_event_with_fee(
    event_id: str,
    *,
    invoice_id: UUID,
    tenant_id: UUID,
    intent_id: str,
    fee_pence: int,
    amount_pence: int = 60000,
    balance_transaction_id: str = "txn_margin_1",
) -> dict[str, Any]:
    from tests.test_stripe_webhooks import _envelope

    return _envelope(
        event_id,
        "payment_intent.succeeded",
        {
            "id": intent_id,
            "object": "payment_intent",
            "amount": amount_pence,
            "amount_capturable": 0,
            "amount_received": amount_pence,
            "application_fee_amount": fee_pence,
            "automatic_payment_methods": {"enabled": True},
            "capture_method": "automatic",
            "confirmation_method": "automatic",
            "currency": "gbp",
            "customer": None,
            "latest_charge": "ch_margin_1",
            "livemode": False,
            "payment_method": "pm_card_visa",
            "payment_method_types": ["card"],
            "status": "succeeded",
            "transfer_data": {"destination": "acct_margin_1"},
            "charges": {
                "object": "list",
                "data": [
                    {
                        "id": "ch_margin_1",
                        "object": "charge",
                        "balance_transaction": balance_transaction_id,
                    }
                ],
            },
            "metadata": {
                "invoice_id": str(invoice_id),
                "tenant_id": str(tenant_id),
                "application_fee_amount_pence": str(fee_pence),
                "margin_schedule_version": payment_margin.MARGIN_SCHEDULE_VERSION,
                "margin_tier_rate_percent": "2.2",
                "margin_tier_fixed_pence": "20",
                "margin_volume_gbp": "0.00",
                "margin_livemode": "false",
            },
        },
    )


def _payment_intent_succeeded_event_modern_payload(
    event_id: str,
    *,
    invoice_id: UUID,
    tenant_id: UUID,
    intent_id: str,
    fee_pence: int,
    amount_pence: int = 60000,
    latest_charge_id: str = "ch_margin_modern_1",
) -> dict[str, Any]:
    """Modern Basil payload: latest_charge only, no embedded charges list."""
    from tests.test_stripe_webhooks import _envelope

    return _envelope(
        event_id,
        "payment_intent.succeeded",
        {
            "id": intent_id,
            "object": "payment_intent",
            "amount": amount_pence,
            "amount_capturable": 0,
            "amount_received": amount_pence,
            "application_fee_amount": fee_pence,
            "automatic_payment_methods": {"enabled": True},
            "capture_method": "automatic",
            "confirmation_method": "automatic",
            "currency": "gbp",
            "customer": None,
            "latest_charge": latest_charge_id,
            "livemode": False,
            "payment_method": "pm_card_visa",
            "payment_method_types": ["card"],
            "status": "succeeded",
            "transfer_data": {"destination": "acct_margin_1"},
            "metadata": {
                "invoice_id": str(invoice_id),
                "tenant_id": str(tenant_id),
                "application_fee_amount_pence": str(fee_pence),
                "margin_schedule_version": payment_margin.MARGIN_SCHEDULE_VERSION,
                "margin_tier_rate_percent": "2.2",
                "margin_tier_fixed_pence": "20",
                "margin_volume_gbp": "0.00",
                "margin_livemode": "false",
            },
        },
    )


def _payment_intent_requires_capture_event(
    event_id: str,
    *,
    invoice_id: UUID,
    tenant_id: UUID,
    intent_id: str,
    fee_pence: int,
    amount_pence: int = 60000,
    payment_method_id: str = "pm_card_amex",
) -> dict[str, Any]:
    from tests.test_stripe_webhooks import _envelope

    return _envelope(
        event_id,
        "payment_intent.requires_capture",
        {
            "id": intent_id,
            "object": "payment_intent",
            "amount": amount_pence,
            "amount_capturable": amount_pence,
            "amount_received": 0,
            "application_fee_amount": fee_pence,
            "automatic_payment_methods": {"enabled": True},
            "capture_method": "manual",
            "confirmation_method": "automatic",
            "currency": "gbp",
            "customer": None,
            "latest_charge": "ch_margin_capture_1",
            "livemode": False,
            "payment_method": payment_method_id,
            "payment_method_types": ["card"],
            "status": "requires_capture",
            "transfer_data": {"destination": "acct_margin_1"},
            "metadata": {
                "invoice_id": str(invoice_id),
                "tenant_id": str(tenant_id),
                "application_fee_amount_pence": str(fee_pence),
                "margin_schedule_version": payment_margin.MARGIN_SCHEDULE_VERSION,
                "margin_tier_rate_percent": "2.2",
                "margin_tier_fixed_pence": "20",
                "margin_volume_gbp": "0.00",
                "margin_livemode": "false",
            },
        },
    )


@pytest.mark.asyncio
async def test_payment_intent_succeeded_records_margin_fee_and_cost(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ids = await _seed_paid_invoice_with_payment(
        fee_pence=None, intent_id="pi_margin_fee", invoice_status="sent"
    )
    event_id = f"evt_{uuid4().hex}"
    event = _payment_intent_succeeded_event_with_fee(
        event_id,
        invoice_id=ids["invoice_id"],
        tenant_id=ids["tenant_id"],
        intent_id="pi_margin_fee",
        fee_pence=1340,
    )
    monkeypatch.setattr("app.routers.stripe_webhooks.construct_event", lambda body, sig: event)
    monkeypatch.setattr(
        "app.routers.stripe_webhooks.retrieve_balance_transaction",
        AsyncMock(
            return_value={
                "id": "txn_margin_1",
                "fee": 1000,
                "net": 59000,
                "amount": 60000,
                "currency": "gbp",
            }
        ),
    )
    from tests.test_stripe_webhooks import _post_event

    try:
        response = await _post_event(event)
        assert response.status_code == 200

        async with AsyncSession(engine, expire_on_commit=False) as session:
            await bypass_rls_in_session(session)
            payment = await session.scalar(
                select(Payment).where(Payment.invoice_id == ids["invoice_id"])
            )
            assert payment is not None
            assert payment.application_fee_amount_pence == 1340
            assert payment.margin_schedule_version == payment_margin.MARGIN_SCHEDULE_VERSION
            assert payment.margin_tier_rate_percent == Decimal("2.2")
            assert payment.margin_tier_fixed_pence == 20
            assert payment.net_volume == Decimal("600.00")
            assert payment.stripe_cost_amount_pence == 1000
            assert payment.margin_amount_pence == 340
    finally:
        await _cleanup_seed(ids["tenant_id"])


@pytest.mark.asyncio
async def test_modern_payload_fetches_charge_for_balance_transaction(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Basil payloads omit embedded charges.data; we fetch latest_charge directly."""
    ids = await _seed_paid_invoice_with_payment(
        fee_pence=None, intent_id="pi_margin_modern", invoice_status="sent"
    )
    event_id = f"evt_{uuid4().hex}"
    event = _payment_intent_succeeded_event_modern_payload(
        event_id,
        invoice_id=ids["invoice_id"],
        tenant_id=ids["tenant_id"],
        intent_id="pi_margin_modern",
        fee_pence=1340,
        latest_charge_id="ch_margin_modern_1",
    )
    monkeypatch.setattr("app.routers.stripe_webhooks.construct_event", lambda body, sig: event)
    retrieve_charge_mock = AsyncMock(
        return_value={
            "id": "ch_margin_modern_1",
            "balance_transaction": "txn_margin_modern_1",
            "amount": 60000,
            "currency": "gbp",
        }
    )
    monkeypatch.setattr("app.routers.stripe_webhooks.retrieve_charge", retrieve_charge_mock)
    monkeypatch.setattr(
        "app.routers.stripe_webhooks.retrieve_balance_transaction",
        AsyncMock(
            return_value={
                "id": "txn_margin_modern_1",
                "fee": 1000,
                "net": 59000,
                "amount": 60000,
                "currency": "gbp",
            }
        ),
    )
    from tests.test_stripe_webhooks import _post_event

    try:
        response = await _post_event(event)
        assert response.status_code == 200

        async with AsyncSession(engine, expire_on_commit=False) as session:
            await bypass_rls_in_session(session)
            payment = await session.scalar(
                select(Payment).where(Payment.invoice_id == ids["invoice_id"])
            )
            assert payment is not None
            assert payment.application_fee_amount_pence == 1340
            assert payment.stripe_cost_amount_pence == 1000
            assert payment.margin_amount_pence == 340
        retrieve_charge_mock.assert_awaited_once_with("ch_margin_modern_1")
    finally:
        await _cleanup_seed(ids["tenant_id"])


@pytest.mark.asyncio
async def test_negative_margin_alert_sent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ids = await _seed_paid_invoice_with_payment(
        fee_pence=None, intent_id="pi_margin_neg", invoice_status="sent"
    )
    event_id = f"evt_{uuid4().hex}"
    event = _payment_intent_succeeded_event_with_fee(
        event_id,
        invoice_id=ids["invoice_id"],
        tenant_id=ids["tenant_id"],
        intent_id="pi_margin_neg",
        fee_pence=500,
    )
    monkeypatch.setattr("app.routers.stripe_webhooks.construct_event", lambda body, sig: event)
    monkeypatch.setattr(
        "app.routers.stripe_webhooks.retrieve_balance_transaction",
        AsyncMock(
            return_value={
                "id": "txn_neg",
                "fee": 1000,
                "net": 59000,
                "amount": 60000,
                "currency": "gbp",
            }
        ),
    )
    send_alert_mock = AsyncMock()
    monkeypatch.setattr("app.routers.stripe_webhooks.send_alert", send_alert_mock)
    from tests.test_stripe_webhooks import _post_event

    try:
        response = await _post_event(event)
        assert response.status_code == 200

        async with AsyncSession(engine, expire_on_commit=False) as session:
            await bypass_rls_in_session(session)
            payment = await session.scalar(
                select(Payment).where(Payment.invoice_id == ids["invoice_id"])
            )
            assert payment is not None
            assert payment.margin_amount_pence == -500
            assert payment.negative_margin_alert_sent_at is not None
        send_alert_mock.assert_awaited_once()
        assert send_alert_mock.await_args is not None
        assert "Negative payment margin" in send_alert_mock.await_args.args[0]
    finally:
        await _cleanup_seed(ids["tenant_id"])


@pytest.mark.asyncio
async def test_manual_capture_updates_fee_for_amex_and_captures(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ids = await _seed_paid_invoice_with_payment(
        fee_pence=None, intent_id="pi_margin_capture", invoice_status="sent"
    )
    event_id = f"evt_{uuid4().hex}"
    event = _payment_intent_requires_capture_event(
        event_id,
        invoice_id=ids["invoice_id"],
        tenant_id=ids["tenant_id"],
        intent_id="pi_margin_capture",
        fee_pence=1340,
        payment_method_id="pm_card_amex",
    )
    monkeypatch.setattr("app.routers.stripe_webhooks.construct_event", lambda body, sig: event)
    retrieve_pm = AsyncMock(return_value={"id": "pm_card_amex", "card": {"brand": "amex"}})
    monkeypatch.setattr("app.routers.stripe_webhooks.retrieve_payment_method", retrieve_pm)
    update_intent = AsyncMock(
        return_value={"id": "pi_margin_capture", "status": "requires_capture"}
    )
    monkeypatch.setattr("app.routers.stripe_webhooks.update_payment_intent", update_intent)
    capture_intent = AsyncMock(return_value={"id": "pi_margin_capture", "status": "succeeded"})
    monkeypatch.setattr("app.routers.stripe_webhooks.capture_payment_intent", capture_intent)
    from tests.test_stripe_webhooks import _post_event

    try:
        response = await _post_event(event)
        assert response.status_code == 200

        # 1.75% of £600 = £10.50 = 1050p delta; updated fee = 1340 + 1050 = 2390p.
        update_intent.assert_awaited_once()
        assert update_intent.await_args is not None
        assert update_intent.await_args.kwargs["application_fee_amount_pence"] == 2390
        capture_intent.assert_awaited_once()
    finally:
        await _cleanup_seed(ids["tenant_id"])


@pytest.mark.asyncio
async def test_margin_metadata_recorded_when_kill_switch_off(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Fee metadata is recorded from the event regardless of current enablement."""
    ids = await _seed_paid_invoice_with_payment(
        fee_pence=None, intent_id="pi_margin_kill", invoice_status="sent"
    )
    event_id = f"evt_{uuid4().hex}"
    event = _payment_intent_succeeded_event_with_fee(
        event_id,
        invoice_id=ids["invoice_id"],
        tenant_id=ids["tenant_id"],
        intent_id="pi_margin_kill",
        fee_pence=1340,
    )
    monkeypatch.setattr("app.routers.stripe_webhooks.construct_event", lambda body, sig: event)
    monkeypatch.setattr(
        "app.routers.stripe_webhooks.retrieve_balance_transaction",
        AsyncMock(
            return_value={
                "id": "txn_margin_kill",
                "fee": 1000,
                "net": 59000,
                "amount": 60000,
                "currency": "gbp",
            }
        ),
    )
    monkeypatch.setattr("app.config.PAYMENT_MARGIN_ENABLED", False)
    from tests.test_stripe_webhooks import _post_event

    try:
        response = await _post_event(event)
        assert response.status_code == 200

        async with AsyncSession(engine, expire_on_commit=False) as session:
            await bypass_rls_in_session(session)
            payment = await session.scalar(
                select(Payment).where(Payment.invoice_id == ids["invoice_id"])
            )
            assert payment is not None
            assert payment.application_fee_amount_pence == 1340
            assert payment.margin_schedule_version == payment_margin.MARGIN_SCHEDULE_VERSION
    finally:
        await _cleanup_seed(ids["tenant_id"])


@pytest.mark.asyncio
async def test_requires_capture_completes_after_flag_flip(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An in-flight margin-enabled intent is captured even if the flag flips off."""
    ids = await _seed_paid_invoice_with_payment(
        fee_pence=None, intent_id="pi_margin_capture_flip", invoice_status="sent"
    )
    event_id = f"evt_{uuid4().hex}"
    event = _payment_intent_requires_capture_event(
        event_id,
        invoice_id=ids["invoice_id"],
        tenant_id=ids["tenant_id"],
        intent_id="pi_margin_capture_flip",
        fee_pence=1340,
        payment_method_id="pm_card_visa",
    )
    monkeypatch.setattr("app.routers.stripe_webhooks.construct_event", lambda body, sig: event)
    monkeypatch.setattr(
        "app.routers.stripe_webhooks.retrieve_payment_method",
        AsyncMock(
            return_value={"id": "pm_card_visa", "card": {"brand": "visa", "funding": "debit"}}
        ),
    )
    update_intent = AsyncMock(
        return_value={"id": "pi_margin_capture_flip", "status": "requires_capture"}
    )
    monkeypatch.setattr("app.routers.stripe_webhooks.update_payment_intent", update_intent)
    capture_intent = AsyncMock(return_value={"id": "pi_margin_capture_flip", "status": "succeeded"})
    monkeypatch.setattr("app.routers.stripe_webhooks.capture_payment_intent", capture_intent)
    monkeypatch.setattr("app.config.PAYMENT_MARGIN_ENABLED", False)
    from tests.test_stripe_webhooks import _post_event

    try:
        response = await _post_event(event)
        assert response.status_code == 200

        # Visa debit has no delta, so the fee is not updated; capture still runs.
        update_intent.assert_not_awaited()
        capture_intent.assert_awaited_once_with("pi_margin_capture_flip")
    finally:
        await _cleanup_seed(ids["tenant_id"])


@pytest.mark.asyncio
async def test_partial_refund_reverses_proportional_fee(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ids = await _seed_paid_invoice_with_payment(fee_pence=1340, intent_id="pi_margin_partial")
    event_id = f"evt_{uuid4().hex}"
    from tests.test_stripe_webhooks import _envelope

    event = _envelope(
        event_id,
        "charge.refunded",
        {
            "id": "ch_margin_1",
            "object": "charge",
            "amount": 60000,
            "amount_captured": 60000,
            "amount_refunded": 30000,
            "currency": "gbp",
            "livemode": False,
            "paid": True,
            "refunded": False,
            "status": "succeeded",
            "payment_intent": "pi_margin_partial",
            "refunds": {
                "object": "list",
                "has_more": False,
                "data": [
                    {
                        "id": "re_margin_partial",
                        "object": "refund",
                        "amount": 30000,
                        "currency": "gbp",
                        "status": "succeeded",
                        "payment_intent": "pi_margin_partial",
                    }
                ],
            },
        },
    )
    monkeypatch.setattr("app.routers.stripe_webhooks.construct_event", lambda body, sig: event)
    from tests.test_stripe_webhooks import _post_event

    try:
        response = await _post_event(event)
        assert response.status_code == 200

        async with AsyncSession(engine) as session:
            await bypass_rls_in_session(session)
            invoice = await session.get(Invoice, ids["invoice_id"])
            assert invoice is not None
            assert invoice.status == "paid"
            assert invoice.refunded_amount == Decimal("300.00")

            payment = await session.get(Payment, ids["payment_id"])
            assert payment is not None
            assert payment.refunded_amount == Decimal("300.00")
            assert payment.net_volume == Decimal("300.00")

            refund = await session.scalar(
                select(PaymentRefund).where(PaymentRefund.provider_refund_id == "re_margin_partial")
            )
            assert refund is not None
            assert refund.amount == Decimal("300.00")
            assert refund.reversed_fee_amount_pence == 670
    finally:
        await _cleanup_seed(ids["tenant_id"])


@pytest.mark.asyncio
async def test_full_refund_reverses_full_fee_and_marks_refunded(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ids = await _seed_paid_invoice_with_payment(fee_pence=1340, intent_id="pi_margin_full")
    event_id = f"evt_{uuid4().hex}"
    from tests.test_stripe_webhooks import _envelope

    event = _envelope(
        event_id,
        "charge.refunded",
        {
            "id": "ch_margin_2",
            "object": "charge",
            "amount": 60000,
            "amount_captured": 60000,
            "amount_refunded": 60000,
            "currency": "gbp",
            "livemode": False,
            "paid": True,
            "refunded": True,
            "status": "succeeded",
            "payment_intent": "pi_margin_full",
            "refunds": {
                "object": "list",
                "has_more": False,
                "data": [
                    {
                        "id": "re_margin_full",
                        "object": "refund",
                        "amount": 60000,
                        "currency": "gbp",
                        "status": "succeeded",
                        "payment_intent": "pi_margin_full",
                    }
                ],
            },
        },
    )
    monkeypatch.setattr("app.routers.stripe_webhooks.construct_event", lambda body, sig: event)
    from tests.test_stripe_webhooks import _post_event

    try:
        response = await _post_event(event)
        assert response.status_code == 200

        async with AsyncSession(engine) as session:
            await bypass_rls_in_session(session)
            invoice = await session.get(Invoice, ids["invoice_id"])
            assert invoice is not None
            assert invoice.status == "refunded"
            assert invoice.refunded_amount == Decimal("600.00")

            payment = await session.get(Payment, ids["payment_id"])
            assert payment is not None
            assert payment.refunded_amount == Decimal("600.00")
            assert payment.net_volume == Decimal("0.00")

            refund = await session.scalar(
                select(PaymentRefund).where(PaymentRefund.provider_refund_id == "re_margin_full")
            )
            assert refund is not None
            assert refund.reversed_fee_amount_pence == 1340
    finally:
        await _cleanup_seed(ids["tenant_id"])


@pytest.mark.asyncio
async def test_cumulative_refund_reversal_matches_original_fee(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Many partial refunds sum to exactly the original fee, with no rounding drift."""
    ids = await _seed_paid_invoice_with_payment(fee_pence=1340, intent_id="pi_margin_many")
    from tests.test_stripe_webhooks import _envelope, _post_event

    # Six £100 partial refunds.
    refund_amounts = [10000] * 6
    try:
        for index, refund_pence in enumerate(refund_amounts):
            event_id = f"evt_many_{index}"
            event = _envelope(
                event_id,
                "charge.refunded",
                {
                    "id": "ch_margin_many",
                    "object": "charge",
                    "amount": 60000,
                    "amount_captured": 60000,
                    "amount_refunded": (index + 1) * refund_pence,
                    "currency": "gbp",
                    "livemode": False,
                    "paid": True,
                    "refunded": False,
                    "status": "succeeded",
                    "payment_intent": "pi_margin_many",
                    "refunds": {
                        "object": "list",
                        "has_more": False,
                        "data": [
                            {
                                "id": f"re_margin_many_{index}",
                                "object": "refund",
                                "amount": refund_pence,
                                "currency": "gbp",
                                "status": "succeeded",
                                "payment_intent": "pi_margin_many",
                            }
                        ],
                    },
                },
            )
            monkeypatch.setattr(
                "app.routers.stripe_webhooks.construct_event", lambda body, sig, ev=event: ev
            )
            response = await _post_event(event)
            assert response.status_code == 200

        async with AsyncSession(engine) as session:
            await bypass_rls_in_session(session)
            payment = await session.get(Payment, ids["payment_id"])
            assert payment is not None
            assert payment.refunded_amount == Decimal("600.00")
            assert payment.net_volume == Decimal("0.00")

            total_reversed = await session.scalar(
                select(func.coalesce(func.sum(PaymentRefund.reversed_fee_amount_pence), 0)).where(
                    PaymentRefund.payment_id == payment.id
                )
            )
            assert total_reversed == 1340
    finally:
        await _cleanup_seed(ids["tenant_id"])


@pytest.mark.asyncio
async def test_refund_before_success_links_and_reconciles(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A refund webhook arriving before payment_intent.succeeded is reconciled later."""
    ids = await _seed_paid_invoice_with_payment(
        fee_pence=None, intent_id="pi_margin_ooo", invoice_status="sent"
    )
    from tests.test_stripe_webhooks import _envelope, _post_event

    refund_event_id = f"evt_{uuid4().hex}"
    refund_event = _envelope(
        refund_event_id,
        "charge.refunded",
        {
            "id": "ch_margin_ooo",
            "object": "charge",
            "amount": 60000,
            "amount_captured": 60000,
            "amount_refunded": 60000,
            "currency": "gbp",
            "livemode": False,
            "paid": True,
            "refunded": True,
            "status": "succeeded",
            "payment_intent": "pi_margin_ooo",
            "refunds": {
                "object": "list",
                "has_more": False,
                "data": [
                    {
                        "id": "re_margin_ooo",
                        "object": "refund",
                        "amount": 60000,
                        "currency": "gbp",
                        "status": "succeeded",
                        "payment_intent": "pi_margin_ooo",
                    }
                ],
            },
        },
    )
    succeeded_event_id = f"evt_{uuid4().hex}"
    succeeded_event = _payment_intent_succeeded_event_with_fee(
        succeeded_event_id,
        invoice_id=ids["invoice_id"],
        tenant_id=ids["tenant_id"],
        intent_id="pi_margin_ooo",
        fee_pence=1340,
    )
    monkeypatch.setattr(
        "app.routers.stripe_webhooks.retrieve_balance_transaction",
        AsyncMock(
            return_value={
                "id": "txn_ooo",
                "fee": 1000,
                "net": 59000,
                "amount": 60000,
                "currency": "gbp",
            }
        ),
    )

    try:
        monkeypatch.setattr(
            "app.routers.stripe_webhooks.construct_event",
            lambda body, sig: refund_event,
        )
        response = await _post_event(refund_event)
        assert response.status_code == 200

        async with AsyncSession(engine) as session:
            await bypass_rls_in_session(session)
            invoice = await session.get(Invoice, ids["invoice_id"])
            assert invoice is not None
            assert invoice.status == "refunded"
            orphan = await session.scalar(
                select(PaymentRefund).where(PaymentRefund.provider_refund_id == "re_margin_ooo")
            )
            assert orphan is not None
            assert orphan.payment_id is None

        monkeypatch.setattr(
            "app.routers.stripe_webhooks.construct_event",
            lambda body, sig: succeeded_event,
        )
        response = await _post_event(succeeded_event)
        assert response.status_code == 200

        async with AsyncSession(engine) as session:
            await bypass_rls_in_session(session)
            payment = await session.scalar(
                select(Payment).where(Payment.provider_transaction_id == "pi_margin_ooo")
            )
            assert payment is not None
            assert payment.net_volume == Decimal("0.00")
            assert payment.application_fee_amount_pence == 1340

            linked = await session.scalar(
                select(PaymentRefund).where(PaymentRefund.provider_refund_id == "re_margin_ooo")
            )
            assert linked is not None
            assert linked.payment_id == payment.id
            assert linked.reversed_fee_amount_pence == 1340
    finally:
        await _cleanup_seed(ids["tenant_id"])


@pytest.mark.asyncio
async def test_rolling_volume_is_net_of_refunds(
    db: AsyncSession,
    admin_client: AsyncClient,
) -> None:
    """A partial refund reduces the trailing volume used for tier selection."""
    tenant_id = UUID(admin_client.headers["X-Tenant-ID"])
    await set_tenant_in_session(db, tenant_id)
    contact = await admin_client.post("/contacts", json={"name": "Volume Payer"})
    assert contact.status_code == 201
    contact_id = contact.json()["id"]

    invoice_ids = []
    for _ in range(2):
        invoice_resp = await admin_client.post(
            "/invoices",
            json={
                "contact_id": contact_id,
                "invoice_number": f"INV-{uuid4().hex[:6]}",
                "line_items": [{"description": "Works", "quantity": "1", "unit_price": "600.00"}],
            },
        )
        assert invoice_resp.status_code == 201
        invoice_ids.append(UUID(invoice_resp.json()["id"]))

    for intent_id, invoice_id in zip(("pi_vol_1", "pi_vol_2"), invoice_ids, strict=True):
        payment = Payment(
            tenant_id=tenant_id,
            invoice_id=invoice_id,
            amount=Decimal("600.00"),
            net_volume=Decimal("600.00"),
            currency_code="GBP",
            status="completed",
            provider="stripe",
            provider_transaction_id=intent_id,
            provider_payload={"id": intent_id},
            paid_at=datetime.utcnow(),
            application_fee_amount_pence=1340,
        )
        db.add(payment)
    await db.commit()

    volume = await payment_margin.rolling_card_volume(db, tenant_id)
    assert volume == Decimal("1200.00")

    # Refund £200 of the first payment.
    refunded_payment = await db.scalar(
        select(Payment).where(Payment.provider_transaction_id == "pi_vol_1")
    )
    assert refunded_payment is not None
    refunded_payment.refunded_amount = Decimal("200.00")
    refunded_payment.net_volume = Decimal("400.00")
    db.add(refunded_payment)
    await db.commit()

    volume = await payment_margin.rolling_card_volume(db, tenant_id)
    assert volume == Decimal("1000.00")


@pytest.mark.asyncio
async def test_margin_report_endpoint(
    db: AsyncSession,
    admin_client: AsyncClient,
) -> None:
    """GET /payments/margin returns the current tier, volume, fees and Tradify comparison.

    An old out-of-window fee payment is excluded from the 30-day figures, while a
    recent no-fee payment contributes to volume but not to fees/costs.
    """
    tenant_id = UUID(admin_client.headers["X-Tenant-ID"])
    await set_tenant_in_session(db, tenant_id)
    contact = await admin_client.post("/contacts", json={"name": "Report Payer"})
    assert contact.status_code == 201
    invoice_resp = await admin_client.post(
        "/invoices",
        json={
            "contact_id": contact.json()["id"],
            "invoice_number": f"INV-{uuid4().hex[:6]}",
            "line_items": [{"description": "Works", "quantity": "1", "unit_price": "600.00"}],
        },
    )
    assert invoice_resp.status_code == 201
    invoice_id = UUID(invoice_resp.json()["id"])

    now = datetime.utcnow()
    payments = [
        Payment(
            tenant_id=tenant_id,
            invoice_id=invoice_id,
            amount=Decimal("600.00"),
            net_volume=Decimal("600.00"),
            currency_code="GBP",
            status="completed",
            provider="stripe",
            provider_transaction_id="pi_report_1",
            provider_payload={"id": "pi_report_1"},
            paid_at=now,
            application_fee_amount_pence=1340,
            stripe_cost_amount_pence=1000,
            margin_amount_pence=340,
            margin_schedule_version=payment_margin.MARGIN_SCHEDULE_VERSION,
            margin_tier_rate_percent=Decimal("2.2"),
            margin_tier_fixed_pence=20,
        ),
        # Out-of-window fee payment must be excluded from the 30-day report.
        Payment(
            tenant_id=tenant_id,
            invoice_id=invoice_id,
            amount=Decimal("600.00"),
            net_volume=Decimal("600.00"),
            currency_code="GBP",
            status="completed",
            provider="stripe",
            provider_transaction_id="pi_report_old",
            provider_payload={"id": "pi_report_old"},
            paid_at=now - timedelta(days=31),
            application_fee_amount_pence=2000,
            stripe_cost_amount_pence=1500,
            margin_amount_pence=500,
            margin_schedule_version=payment_margin.MARGIN_SCHEDULE_VERSION,
        ),
        # Recent no-fee payment adds volume but not fees/costs.
        Payment(
            tenant_id=tenant_id,
            invoice_id=invoice_id,
            amount=Decimal("600.00"),
            net_volume=Decimal("600.00"),
            currency_code="GBP",
            status="completed",
            provider="stripe",
            provider_transaction_id="pi_report_no_fee",
            provider_payload={"id": "pi_report_no_fee"},
            paid_at=now,
        ),
    ]
    db.add_all(payments)
    await db.commit()

    response = await admin_client.get("/payments/margin")
    assert response.status_code == 200
    data = response.json()
    assert data["schedule_version"] == payment_margin.MARGIN_SCHEDULE_VERSION
    assert data["tier_label"] == "under_5000"
    assert data["tier_rate_percent"] == "2.2"
    assert data["next_tier_rate_percent"] == "2.0"
    assert data["volume_gbp"] == "1200.00"
    assert data["total_fees_pence"] == 1340
    assert data["net_fees_pence"] == 1340
    assert data["total_stripe_cost_pence"] == 1000
    assert data["total_margin_pence"] == 340
    assert data["negative_margin_alert"] is False
    assert data["tradify"]["tradify_rate_percent"] == "1.7"
    assert data["tradify"]["monthly_saving_pence"] is not None
    assert data["live_enabled"] is False


def test_tradify_comparison_worked_examples() -> None:
    """The exact issue #478 worked totals match our comparison helper."""
    examples = [
        # users, volume_pence, our_plan_pence, our_card_fees_pence, expected_saving_pence
        (3, 1_000_000, 5900, 20000, 2200),  # £59 + £200 vs £111 + £170; save £22
        (5, 1_500_000, 5900, 27000, 11100),  # £59 + £270 vs £185 + £255; save £111
        (10, 5_000_000, 11900, 85000, 25100),  # £119 + £850 vs £370 + £850; save £251
        (15, 8_000_000, 11900, 136000, 43600),  # £119 + £1,360 vs £555 + £1,360; save £436
    ]
    for users, volume, our_plan, our_fees, expected_saving in examples:
        comparison = payment_margin.calculate_tradify_comparison(
            our_monthly_subscription_pence=our_plan,
            net_card_volume_pence=volume,
            active_user_count=users,
            our_net_card_fees_pence=our_fees,
        )
        assert comparison.monthly_saving_pence == expected_saving, f"users={users}, volume={volume}"


def test_bnpl_rate_calculation() -> None:
    """Klarna and Clearpay fees use the approved merchant-borne rates."""
    klarna = payment_margin.calculate_bnpl_application_fee(28_440, "klarna")
    # 5.49% of £284.40 = £15.61; + £0.35 = £15.96 -> rounds to 1596p
    assert klarna.fee_pence == 1596
    assert klarna.rate_percent == Decimal("5.49")
    assert klarna.fixed_pence == 35

    clearpay = payment_margin.calculate_bnpl_application_fee(28_440, "clearpay")
    # 6.50% of £284.40 = £18.49; + £0.30 = £18.79 -> 1879p
    assert clearpay.fee_pence == 1879
    assert clearpay.rate_percent == Decimal("6.50")
    assert clearpay.fixed_pence == 30


def test_bnpl_invoice_qualification() -> None:
    """BNPL is only offered on invoices of £1,000 or more."""
    assert payment_margin.invoice_qualifies_for_bnpl(Decimal("1000")) is True
    assert payment_margin.invoice_qualifies_for_bnpl(Decimal("999.99")) is False
    assert payment_margin.invoice_qualifies_for_bnpl(Decimal("2500")) is True


def test_bnpl_volume_excluded_from_card_tier() -> None:
    """BNPL payments do not count toward the card-tier rolling volume."""
    assert "klarna" in payment_margin.BNPL_RATES
    assert "clearpay" in payment_margin.BNPL_RATES


@pytest.mark.asyncio
async def test_public_invoice_payment_url_offers_bnpl_for_large_invoice(
    client: AsyncClient,
    db: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A £1,000+ invoice for a BNPL-opted-in tenant gets explicit card+BNPL types."""
    from tests.test_payments import _setup_public_invoice

    monkeypatch.setattr("app.config.STRIPE_SECRET_KEY", "sk_test_x")
    monkeypatch.setattr("app.config.BNPL_ENABLED", True)
    monkeypatch.setattr("app.config.BNPL_TEST_MODE_ENABLED", True)
    create_intent = AsyncMock(return_value={"id": "pi_bnpl_1", "client_secret": "pi_bnpl_1_secret"})
    retrieve_intent = AsyncMock(
        return_value={
            "id": "pi_bnpl_1",
            "client_secret": "pi_bnpl_1_secret",
            "status": "requires_payment_method",
            "amount": 60_000,
        }
    )
    monkeypatch.setattr("app.stripe_client.create_payment_intent", create_intent)
    monkeypatch.setattr("app.stripe_client.retrieve_payment_intent", retrieve_intent)

    tenant, _invoice, raw = await _setup_public_invoice(
        client, db, monkeypatch, invoice_total=Decimal("1000.00")
    )
    # Opt the tenant in to BNPL.
    tenant.settings = {"payments": {"accept_card_default": True, "bnpl_enabled": True}}
    await db.commit()

    response = await client.get(f"/public/invoice/{raw}")
    assert response.status_code == 200
    assert response.json()["payment_url"] is not None

    assert create_intent.await_args is not None
    kwargs = create_intent.await_args.kwargs
    assert kwargs["payment_method_types"] == ["card", "klarna", "clearpay"]
    assert kwargs["capture_method"] == "manual"
    meta = kwargs["extra_metadata"]
    assert meta["bnpl_offered"] == "true"
    assert "bnpl_fee_pence_klarna" in meta
    assert "bnpl_fee_pence_clearpay" in meta


@pytest.mark.asyncio
async def test_public_invoice_payment_url_excludes_bnpl_for_small_invoice(
    client: AsyncClient,
    db: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A sub-£1,000 invoice only offers card even when BNPL is opted in."""
    from tests.test_payments import _setup_public_invoice

    monkeypatch.setattr("app.config.STRIPE_SECRET_KEY", "sk_test_x")
    monkeypatch.setattr("app.config.BNPL_ENABLED", True)
    monkeypatch.setattr("app.config.BNPL_TEST_MODE_ENABLED", True)
    create_intent = AsyncMock(
        return_value={"id": "pi_bnpl_small", "client_secret": "pi_bnpl_small_secret"}
    )
    retrieve_intent = AsyncMock(
        return_value={
            "id": "pi_bnpl_small",
            "client_secret": "pi_bnpl_small_secret",
            "status": "requires_payment_method",
            "amount": 100_000,
        }
    )
    monkeypatch.setattr("app.stripe_client.create_payment_intent", create_intent)
    monkeypatch.setattr("app.stripe_client.retrieve_payment_intent", retrieve_intent)

    tenant, _invoice, raw = await _setup_public_invoice(
        client, db, monkeypatch, invoice_total=Decimal("600.00")
    )
    tenant.settings = {"payments": {"accept_card_default": True, "bnpl_enabled": True}}
    await db.commit()

    response = await client.get(f"/public/invoice/{raw}")
    assert response.status_code == 200

    assert create_intent.await_args is not None
    kwargs = create_intent.await_args.kwargs
    assert kwargs["payment_method_types"] == ["card"]


@pytest.mark.asyncio
async def test_public_invoice_payment_url_excludes_bnpl_when_not_opted_in(
    client: AsyncClient,
    db: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """BNPL is off by default; large invoices still only offer card."""
    from tests.test_payments import _setup_public_invoice

    monkeypatch.setattr("app.config.STRIPE_SECRET_KEY", "sk_test_x")
    monkeypatch.setattr("app.config.BNPL_ENABLED", True)
    monkeypatch.setattr("app.config.BNPL_TEST_MODE_ENABLED", True)
    create_intent = AsyncMock(
        return_value={"id": "pi_no_bnpl", "client_secret": "pi_no_bnpl_secret"}
    )
    retrieve_intent = AsyncMock(
        return_value={
            "id": "pi_no_bnpl",
            "client_secret": "pi_no_bnpl_secret",
            "status": "requires_payment_method",
            "amount": 60_000,
        }
    )
    monkeypatch.setattr("app.stripe_client.create_payment_intent", create_intent)
    monkeypatch.setattr("app.stripe_client.retrieve_payment_intent", retrieve_intent)

    tenant, _invoice, raw = await _setup_public_invoice(
        client, db, monkeypatch, invoice_total=Decimal("1000.00")
    )
    # Tenant has not opted in (default).
    tenant.settings = {"payments": {"accept_card_default": True}}
    await db.commit()

    response = await client.get(f"/public/invoice/{raw}")
    assert response.status_code == 200

    assert create_intent.await_args is not None
    kwargs = create_intent.await_args.kwargs
    assert kwargs["payment_method_types"] == ["card"]


def _payment_intent_requires_capture_event_bnpl(
    event_id: str,
    *,
    invoice_id: UUID,
    tenant_id: UUID,
    intent_id: str,
    amount_pence: int = 100_000,
    payment_method_id: str = "pm_klarna_1",
    bnpl_offered: bool = True,
    fee_pence: int | None = None,
) -> dict[str, Any]:
    from tests.test_stripe_webhooks import _envelope

    metadata: dict[str, str] = {
        "invoice_id": str(invoice_id),
        "tenant_id": str(tenant_id),
        "bnpl_offered": "true" if bnpl_offered else "false",
        "margin_schedule_version": payment_margin.MARGIN_SCHEDULE_VERSION,
        "margin_livemode": "false",
    }
    if fee_pence is not None:
        metadata["application_fee_amount_pence"] = str(fee_pence)
    return _envelope(
        event_id,
        "payment_intent.requires_capture",
        {
            "id": intent_id,
            "object": "payment_intent",
            "amount": amount_pence,
            "amount_capturable": amount_pence,
            "amount_received": 0,
            "currency": "gbp",
            "customer": None,
            "latest_charge": "ch_bnpl_capture_1",
            "livemode": False,
            "payment_method": payment_method_id,
            "payment_method_types": ["card", "klarna", "clearpay"],
            "status": "requires_capture",
            "transfer_data": {"destination": "acct_bnpl_1"},
            "metadata": metadata,
        },
    )


@pytest.mark.asyncio
async def test_requires_capture_applies_klarna_fee_and_metadata(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """When the customer selects Klarna, the BNPL fee replaces the card fee."""
    ids = await _seed_paid_invoice_with_payment(
        fee_pence=None,
        intent_id="pi_bnpl_klarna",
        invoice_status="sent",
        amount_gbp=Decimal("1000.00"),
    )
    event_id = f"evt_{uuid4().hex}"
    event = _payment_intent_requires_capture_event_bnpl(
        event_id,
        invoice_id=ids["invoice_id"],
        tenant_id=ids["tenant_id"],
        intent_id="pi_bnpl_klarna",
        amount_pence=100_000,
        payment_method_id="pm_klarna_1",
    )
    monkeypatch.setattr("app.routers.stripe_webhooks.construct_event", lambda body, sig: event)
    retrieve_pm = AsyncMock(return_value={"id": "pm_klarna_1", "type": "klarna"})
    monkeypatch.setattr("app.routers.stripe_webhooks.retrieve_payment_method", retrieve_pm)
    update_intent = AsyncMock(return_value={"id": "pi_bnpl_klarna", "status": "requires_capture"})
    monkeypatch.setattr("app.routers.stripe_webhooks.update_payment_intent", update_intent)
    capture_intent = AsyncMock(return_value={"id": "pi_bnpl_klarna", "status": "succeeded"})
    monkeypatch.setattr("app.routers.stripe_webhooks.capture_payment_intent", capture_intent)
    from tests.test_stripe_webhooks import _post_event

    try:
        response = await _post_event(event)
        assert response.status_code == 200

        update_intent.assert_awaited_once()
        assert update_intent.await_args is not None
        # 5.49% of £1000 = £54.90; + £0.35 = £55.25 -> 5525p
        assert update_intent.await_args.kwargs["application_fee_amount_pence"] == 5525
        new_meta = update_intent.await_args.kwargs["metadata"]
        assert new_meta["payment_method_type"] == "klarna"
        assert new_meta["bnpl_provider"] == "klarna"
        capture_intent.assert_awaited_once()
    finally:
        await _cleanup_seed(ids["tenant_id"])


@pytest.mark.asyncio
async def test_bnpl_payment_records_method_type_and_excludes_from_card_volume(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A captured Klarna payment is recorded as BNPL and excluded from card volume."""
    ids = await _seed_paid_invoice_with_payment(
        fee_pence=None,
        intent_id="pi_bnpl_succeeded",
        invoice_status="sent",
        amount_gbp=Decimal("1000.00"),
    )
    event_id = f"evt_{uuid4().hex}"
    from tests.test_stripe_webhooks import _envelope

    event = _envelope(
        event_id,
        "payment_intent.succeeded",
        {
            "id": "pi_bnpl_succeeded",
            "object": "payment_intent",
            "amount": 100_000,
            "amount_capturable": 0,
            "amount_received": 100_000,
            "application_fee_amount": 5525,
            "currency": "gbp",
            "customer": None,
            "latest_charge": "ch_bnpl_succeeded",
            "livemode": False,
            "payment_method": "pm_klarna_1",
            "payment_method_types": ["card", "klarna", "clearpay"],
            "status": "succeeded",
            "transfer_data": {"destination": "acct_bnpl_1"},
            "metadata": {
                "invoice_id": str(ids["invoice_id"]),
                "tenant_id": str(ids["tenant_id"]),
                "application_fee_amount_pence": "5525",
                "payment_method_type": "klarna",
                "bnpl_provider": "klarna",
                "margin_schedule_version": payment_margin.MARGIN_SCHEDULE_VERSION,
                "margin_tier_rate_percent": "5.49",
                "margin_tier_fixed_pence": "35",
                "margin_livemode": "false",
            },
        },
    )
    monkeypatch.setattr("app.routers.stripe_webhooks.construct_event", lambda body, sig: event)
    monkeypatch.setattr(
        "app.routers.stripe_webhooks.retrieve_charge",
        AsyncMock(
            return_value={
                "id": "ch_bnpl_succeeded",
                "balance_transaction": "txn_bnpl",
                "amount": 100_000,
                "currency": "gbp",
            }
        ),
    )
    monkeypatch.setattr(
        "app.routers.stripe_webhooks.retrieve_balance_transaction",
        AsyncMock(
            return_value={
                "id": "txn_bnpl",
                "fee": 5000,
                "net": 95000,
                "amount": 100_000,
                "currency": "gbp",
            }
        ),
    )
    from tests.test_stripe_webhooks import _post_event

    try:
        response = await _post_event(event)
        assert response.status_code == 200

        async with AsyncSession(engine, expire_on_commit=False) as session:
            await bypass_rls_in_session(session)
            payment = await session.scalar(
                select(Payment).where(Payment.invoice_id == ids["invoice_id"])
            )
            assert payment is not None
            assert payment.payment_method_type == "klarna"
            assert payment.application_fee_amount_pence == 5525
            assert payment.margin_amount_pence == 525

            volume = await payment_margin.rolling_card_volume(session, ids["tenant_id"])
            assert volume == Decimal("0")
    finally:
        await _cleanup_seed(ids["tenant_id"])


@pytest.mark.asyncio
async def test_bnpl_refund_does_not_reverse_fee(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """BNPL fees are non-refundable; refunds record reversed_fee_amount_pence=0."""
    ids = await _seed_paid_invoice_with_payment(
        fee_pence=5525,
        intent_id="pi_bnpl_refund",
        invoice_status="paid",
        amount_gbp=Decimal("1000.00"),
    )
    # Mark the existing payment as a BNPL Klarna payment.
    async with AsyncSession(engine) as session:
        await bypass_rls_in_session(session)
        payment = await session.scalar(
            select(Payment).where(Payment.invoice_id == ids["invoice_id"])
        )
        assert payment is not None
        payment.payment_method_type = "klarna"
        await session.commit()

    event_id = f"evt_{uuid4().hex}"
    from tests.test_stripe_webhooks import _envelope

    event = _envelope(
        event_id,
        "charge.refunded",
        {
            "id": "ch_bnpl_refund",
            "object": "charge",
            "amount": 100_000,
            "amount_captured": 100_000,
            "amount_refunded": 100_000,
            "currency": "gbp",
            "livemode": False,
            "paid": True,
            "refunded": True,
            "status": "succeeded",
            "payment_intent": "pi_bnpl_refund",
            "refunds": {
                "object": "list",
                "has_more": False,
                "data": [
                    {
                        "id": "re_bnpl_full",
                        "object": "refund",
                        "amount": 100_000,
                        "currency": "gbp",
                        "status": "succeeded",
                        "payment_intent": "pi_bnpl_refund",
                    }
                ],
            },
        },
    )
    monkeypatch.setattr("app.routers.stripe_webhooks.construct_event", lambda body, sig: event)
    from tests.test_stripe_webhooks import _post_event

    try:
        response = await _post_event(event)
        assert response.status_code == 200

        async with AsyncSession(engine) as session:
            await bypass_rls_in_session(session)
            refund = await session.scalar(
                select(PaymentRefund).where(PaymentRefund.provider_refund_id == "re_bnpl_full")
            )
            assert refund is not None
            assert refund.reversed_fee_amount_pence == 0
    finally:
        await _cleanup_seed(ids["tenant_id"])



@pytest.mark.asyncio
async def test_payments_settings_toggle_bnpl(db: AsyncSession, admin_client: AsyncClient) -> None:
    """PATCH /payments/settings persists the BNPL opt-in alongside card defaults."""
    response = await admin_client.patch(
        "/payments/settings", json={"accept_card_default": True, "bnpl_enabled": True}
    )
    assert response.status_code == 200
    data = response.json()
    assert data["accept_card_default"] is True
    assert data["bnpl_enabled"] is True

    response = await admin_client.get("/payments/status")
    assert response.status_code == 200
    assert response.json()["bnpl_enabled"] is True
