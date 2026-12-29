"""Stripe webhook endpoint (customer → tradie card payments, ADR-003).

Separate from the Paddle webhook router (``app.routers.webhooks``) — Stripe
settles tradie receivables, Paddle only ever bills OUR subscription.

Stripe delivers at-least-once with per-attempt signatures. The handler
verifies ``Stripe-Signature``, dedupes on the event id via the shared
``processed_webhooks`` ledger (``provider="stripe"``), and routes to
type-specific handlers. Non-2xx responses are retried by Stripe, so a bad
signature returns 400 and an unconfigured secret returns 503 (loud, and the
event replays once the secret is set).
"""

import contextlib
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, cast
from uuid import UUID

import structlog
from fastapi import APIRouter, Header, HTTPException, Request, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app import payment_margin
from app.ai_telemetry import record_quote_outcome
from app.alerting import send_alert
from app.analytics import track
from app.database import engine
from app.models import Invoice, Payment, PaymentRefund, ProcessedWebhook, Quote, StripeAccount
from app.payment_margin import (
    flat_provider_cost_delta_pence,
    provider_cost_delta_percent_for_payment_method,
)
from app.payment_notifications import send_payment_received_email
from app.push import notify_staff
from app.rls import bypass_rls_for_transaction, set_tenant_in_session
from app.stripe_client import (
    PaymentsNotConfiguredError,
    capture_payment_intent,
    construct_event,
    retrieve_balance_transaction,
    retrieve_charge,
    retrieve_payment_method,
    update_payment_intent,
)

router = APIRouter(prefix="/webhooks", tags=["Webhooks"])
logger = structlog.get_logger("api.stripe_webhooks")


def _metadata_invoice_tenant(event_data: dict[str, Any]) -> tuple[UUID | None, UUID | None]:
    metadata = event_data.get("metadata") or {}
    invoice_id = metadata.get("invoice_id")
    tenant_id_raw = metadata.get("tenant_id")
    invoice_uuid: UUID | None = None
    tenant_uuid: UUID | None = None
    if invoice_id:
        with contextlib.suppress(ValueError):
            invoice_uuid = UUID(str(invoice_id))
    if tenant_id_raw:
        with contextlib.suppress(ValueError):
            tenant_uuid = UUID(str(tenant_id_raw))
    return invoice_uuid, tenant_uuid


def _intent_amount_pence(event_data: dict[str, Any]) -> int:
    return int(event_data.get("amount_received") or event_data.get("amount") or 0)


def _record_margin_metadata(payment: Payment, metadata: dict[str, Any], livemode: bool) -> None:
    """Mirror versioned fee metadata from the PaymentIntent onto the Payment row.

    If the PaymentIntent was created with a fee ledger, we record it regardless
    of whether the current kill-switch state has changed since creation. The
    presence of ``application_fee_amount_pence`` in the metadata is the signal.
    """
    fee_meta = metadata.get("application_fee_amount_pence")
    if fee_meta is not None:
        with contextlib.suppress(TypeError, ValueError):
            payment.application_fee_amount_pence = int(fee_meta)
    # Only record schedule/tier metadata when a fee ledger actually applied.
    if payment.application_fee_amount_pence is not None:
        payment.margin_schedule_version = metadata.get("margin_schedule_version")
        with contextlib.suppress(Exception):
            payment.margin_tier_rate_percent = Decimal(metadata.get("margin_tier_rate_percent", ""))
        with contextlib.suppress(TypeError, ValueError):
            payment.margin_tier_fixed_pence = int(metadata.get("margin_tier_fixed_pence", ""))


async def _record_stripe_cost_and_margin(session: AsyncSession, payment: Payment) -> None:
    """Fetch the balance transaction and compute gross margin; alert on negatives.

    Modern Basil PaymentIntent payloads carry ``latest_charge`` only. If no
    embedded ``charges.data`` list includes the balance transaction, we fetch
    the charge directly.
    """
    if payment.provider != "stripe" or payment.status != "completed":
        return

    payload = payment.provider_payload or {}
    latest_charge = payload.get("latest_charge")
    if not latest_charge:
        # Fallback to legacy embedded charges list.
        charges = cast("dict[str, Any] | None", payload.get("charges"))
        if isinstance(charges, dict):
            charge_data: list[Any] = charges.get("data") or []
            empty_charge: dict[str, Any] = {}
            latest_charge = next(iter(charge_data), empty_charge).get("id")
    if not latest_charge:
        return

    balance_txn_id: str | None = None
    charges = cast("dict[str, Any] | None", payload.get("charges"))
    if isinstance(charges, dict):
        for charge in charges.get("data", []):
            if charge.get("id") == latest_charge:
                balance_txn_id = charge.get("balance_transaction")
                break

    if not balance_txn_id:
        try:
            charge = await retrieve_charge(str(latest_charge))
            balance_txn_id = charge.get("balance_transaction")
        except Exception as exc:
            logger.warning(
                "stripe_charge_retrieve_failed",
                payment_id=str(payment.id),
                charge_id=str(latest_charge),
                error=str(exc),
            )
            return

    if not balance_txn_id:
        return

    try:
        bt = await retrieve_balance_transaction(balance_txn_id)
    except Exception as exc:
        logger.warning(
            "stripe_balance_transaction_failed",
            payment_id=str(payment.id),
            balance_transaction_id=balance_txn_id,
            error=str(exc),
        )
        return

    payment.stripe_cost_amount_pence = bt["fee"]
    if payment.application_fee_amount_pence is not None:
        payment.margin_amount_pence = (
            payment.application_fee_amount_pence - payment.stripe_cost_amount_pence
        )
    session.add(payment)

    if (
        payment.margin_amount_pence is not None
        and payment.margin_amount_pence < 0
        and payment.negative_margin_alert_sent_at is None
        and payment.application_fee_amount_pence is not None
        and payment.stripe_cost_amount_pence is not None
    ):
        await send_alert(
            "Negative payment margin",
            (
                f"Payment {payment.provider_transaction_id} for tenant "
                f"{payment.tenant_id} has a negative margin of "
                f"£{abs(payment.margin_amount_pence) / 100:.2f} "
                f"(fee £{payment.application_fee_amount_pence / 100:.2f}, "
                f"Stripe cost £{payment.stripe_cost_amount_pence / 100:.2f})."
            ),
        )
        payment.negative_margin_alert_sent_at = datetime.utcnow()
        session.add(payment)


async def _link_orphan_refunds_to_payment(
    session: AsyncSession, payment: Payment, intent_id: str
) -> None:
    """Refund webhooks that arrived before the succeeded webhook can now be linked."""
    orphan_refunds = await session.scalars(
        select(PaymentRefund).where(
            PaymentRefund.payment_id.is_(None),
            PaymentRefund.invoice_id == payment.invoice_id,
        )
    )
    for refund in orphan_refunds:
        refund.payment_id = payment.id
        await _reconcile_refund_fee(session, payment, refund)
        session.add(refund)


async def _handle_payment_intent_succeeded(
    session: AsyncSession, event_data: dict[str, Any]
) -> None:
    """Mark the linked invoice paid (idempotently), record cost/margin, notify staff."""
    metadata = event_data.get("metadata") or {}
    invoice_id, tenant_id = _metadata_invoice_tenant(event_data)
    if invoice_id is None:
        logger.warning("stripe_intent_without_invoice", intent_id=event_data.get("id"))
        return

    await bypass_rls_for_transaction(session)
    if tenant_id:
        await set_tenant_in_session(session, tenant_id)

    invoice = await session.scalar(select(Invoice).where(Invoice.id == invoice_id))
    if invoice is None:
        logger.warning("stripe_intent_orphan", invoice_id=str(invoice_id))
        return

    already_refunded = invoice.status == "refunded"
    if invoice.status == "paid":
        logger.info("stripe_invoice_already_paid", invoice_id=str(invoice.id))
        return

    intent_id = str(event_data.get("id") or "")
    amount_pence = _intent_amount_pence(event_data)
    if not already_refunded:
        invoice.status = "paid"
        invoice.paid_at = datetime.utcnow()
        invoice.paid_via = "stripe"
        if intent_id:
            invoice.stripe_payment_intent_id = intent_id
        session.add(invoice)

    payment_amount = Decimal(amount_pence) / Decimal("100")
    # If a refund already arrived, net_volume starts at zero because the funds
    # were already returned; the orphan-refund linkage below will reconcile.
    initial_net_volume = Decimal("0") if already_refunded else payment_amount
    payment = Payment(
        tenant_id=invoice.tenant_id,
        invoice_id=invoice.id,
        amount=payment_amount,
        net_volume=initial_net_volume,
        currency_code=str(event_data.get("currency") or "gbp").upper(),
        status="completed",
        provider="stripe",
        provider_transaction_id=intent_id,
        provider_payload=event_data,
        paid_at=datetime.utcnow(),
        payment_method_type=metadata.get("payment_method_type") or "card",
    )
    _record_margin_metadata(payment, metadata, bool(event_data.get("livemode", False)))
    session.add(payment)
    await session.flush()

    await _record_stripe_cost_and_margin(session, payment)
    await _link_orphan_refunds_to_payment(session, payment, intent_id)

    if already_refunded:
        logger.info(
            "stripe_payment_recorded_after_refund",
            invoice_id=str(invoice.id),
            payment_id=str(payment.id),
        )
        return

    await notify_staff(
        session,
        invoice.tenant_id,
        kind="invoice_paid",
        title="Invoice paid",
        body=(
            f"Invoice {invoice.invoice_number} for £{invoice.total} has been paid online by card."
        ),
        link=f"/invoices/{invoice.id}",
    )
    if invoice.quote_id is not None:
        source_quote = await session.get(Quote, invoice.quote_id)
        if source_quote is not None:
            await record_quote_outcome(
                session,
                outcome="invoice_paid",
                tenant_id=invoice.tenant_id,
                quote=source_quote,
                extra_payload={
                    "invoice_id": str(invoice.id),
                    "actor": "stripe_webhook",
                    "provider_transaction_id": intent_id,
                },
            )
    await track(
        "invoice_paid",
        tenant_id=invoice.tenant_id,
        db=session,
        entity_type="invoice",
        entity_id=invoice.id,
        source="stripe",
    )
    await send_payment_received_email(session, invoice, card_payment=True)
    logger.info("stripe_invoice_paid", invoice_id=str(invoice.id))


async def _handle_payment_intent_requires_capture(
    session: AsyncSession, event_data: dict[str, Any]
) -> None:
    """Manual-capture flow: apply BNPL or card-brand fee and capture.

    The PaymentIntent was created with ``capture_method="manual"`` so the fee
    can depend on the payment method selected during confirmation (card brand,
    Klarna, Clearpay). We fetch the payment method, compute the correct fee,
    update the intent, and capture. If anything fails we log and leave the
    intent in requires_capture; a retry or staff refund will handle it.

    An in-flight intent is recognised by the invoice metadata stored at
    creation. We complete capture for margin/BNPL intents even if the current
    env kill-switch flipped after creation, but we never newly enable fees for
    an intent that was created without fee metadata.
    """
    intent_id = str(event_data.get("id") or "")
    if not intent_id:
        return

    metadata = event_data.get("metadata") or {}
    invoice_id, tenant_id = _metadata_invoice_tenant(event_data)
    if invoice_id is None:
        logger.warning("stripe_requires_capture_without_invoice", intent_id=intent_id)
        return

    # Only reconcile in-flight margin/BNPL intents; do not newly enable fees.
    fee_meta = metadata.get("application_fee_amount_pence")
    bnpl_offered = str(metadata.get("bnpl_offered")).lower() == "true"
    if fee_meta is None and not bnpl_offered:
        logger.info("stripe_requires_capture_no_fee_metadata", intent_id=intent_id)
        return

    await bypass_rls_for_transaction(session)
    if tenant_id:
        await set_tenant_in_session(session, tenant_id)

    amount_pence = int(event_data.get("amount") or 0)
    payment_method_id = event_data.get("payment_method")
    payment_method: dict[str, Any] | None = None
    if payment_method_id:
        try:
            payment_method = await retrieve_payment_method(str(payment_method_id))
        except Exception as exc:
            logger.warning(
                "stripe_payment_method_retrieve_failed",
                intent_id=intent_id,
                payment_method_id=payment_method_id,
                error=str(exc),
            )

    method_type = str(payment_method.get("type") or "card") if payment_method else "card"
    updated_fee: int | None = None
    updated_metadata: dict[str, str] | None = None

    if bnpl_offered and method_type in payment_margin.BNPL_RATES:
        bnpl_fee = payment_margin.calculate_bnpl_application_fee(amount_pence, method_type)
        updated_fee = bnpl_fee.fee_pence
        updated_metadata = {
            "payment_method_type": method_type,
            "application_fee_amount_pence": str(bnpl_fee.fee_pence),
            "bnpl_provider": method_type,
            "margin_schedule_version": bnpl_fee.schedule_version,
            "margin_tier_rate_percent": str(bnpl_fee.rate_percent),
            "margin_tier_fixed_pence": str(bnpl_fee.fixed_pence),
        }
    elif method_type == "card":
        delta_percent = provider_cost_delta_percent_for_payment_method(payment_method)
        flat_delta = flat_provider_cost_delta_pence(amount_pence, payment_method)
        if flat_delta > 0:
            current_fee: int | None = None
            with contextlib.suppress(TypeError, ValueError):
                current_fee = int(metadata.get("application_fee_amount_pence", ""))
            if current_fee is not None:
                updated_fee = current_fee + flat_delta
                updated_metadata = {"payment_method_type": method_type}
                logger.info(
                    "stripe_payment_intent_fee_updated",
                    intent_id=intent_id,
                    delta_percent=str(delta_percent),
                    flat_delta_pence=flat_delta,
                )

    if updated_fee is not None:
        new_metadata = dict(metadata)
        if updated_metadata:
            new_metadata.update(updated_metadata)
        try:
            await update_payment_intent(
                intent_id,
                application_fee_amount_pence=updated_fee,
                metadata=new_metadata,
            )
        except Exception as exc:
            logger.warning(
                "stripe_payment_intent_update_failed",
                intent_id=intent_id,
                error=str(exc),
            )
            return

    try:
        await capture_payment_intent(intent_id)
        logger.info("stripe_payment_intent_captured", intent_id=intent_id)
    except Exception as exc:
        logger.warning("stripe_payment_intent_capture_failed", intent_id=intent_id, error=str(exc))


def _cumulative_reversed_fee_target(
    original_fee_pence: int,
    original_pence: int,
    cumulative_refunded_pence: int,
) -> int:
    """Target total fee to reverse after a refund, rounded to whole pence."""
    if original_pence <= 0 or original_fee_pence <= 0:
        return 0
    ratio = min(Decimal(cumulative_refunded_pence) / Decimal(original_pence), Decimal("1"))
    return int((Decimal(original_fee_pence) * ratio).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


async def _reconcile_refund_fee(
    session: AsyncSession,
    payment: Payment,
    refund: PaymentRefund,
) -> None:
    """Compute the incremental fee reversal for a refund using cumulative rounding.

    BNPL fees are non-refundable per the merchant terms; refunds of BNPL
    payments record ``reversed_fee_amount_pence=0``.
    """
    if payment.application_fee_amount_pence is None:
        refund.reversed_fee_amount_pence = None
        return
    if payment.payment_method_type in payment_margin.BNPL_RATES:
        refund.reversed_fee_amount_pence = 0
        return

    original_pence = int(payment.amount * Decimal("100"))
    if original_pence <= 0:
        refund.reversed_fee_amount_pence = None
        return

    refund_pence = int(refund.amount * Decimal("100"))
    already_reversed_result = await session.scalar(
        select(func.coalesce(func.sum(PaymentRefund.reversed_fee_amount_pence), 0)).where(
            PaymentRefund.payment_id == payment.id,
            PaymentRefund.id != refund.id,
        )
    )
    already_reversed_pence = int(already_reversed_result or 0)
    cumulative_refunded_pence = (
        int((payment.refunded_amount or Decimal("0")) * Decimal("100")) + refund_pence
    )

    target = _cumulative_reversed_fee_target(
        payment.application_fee_amount_pence,
        original_pence,
        cumulative_refunded_pence,
    )
    refund.reversed_fee_amount_pence = max(0, target - already_reversed_pence)


async def _record_refund_rows(
    session: AsyncSession,
    invoice: Invoice,
    payment: Payment | None,
    refund_rows: list[Any],
    currency: str,
) -> int:
    """Persist new refund rows, reconcile fees, and update invoice/payment totals.

    Returns the total pence of newly recorded refunds.
    """
    new_refund_pence = 0
    for refund_obj in refund_rows:
        if not isinstance(refund_obj, dict):
            continue
        refund_id = refund_obj.get("id")
        refund_pence = int(refund_obj.get("amount") or 0)
        if not refund_id or refund_pence <= 0:
            continue
        existing = await session.scalar(
            select(PaymentRefund).where(
                PaymentRefund.provider_refund_id == str(refund_id),
                PaymentRefund.tenant_id == invoice.tenant_id,
            )
        )
        if existing is not None:
            continue

        new_refund_pence += refund_pence
        refund_amount = Decimal(refund_pence) / Decimal("100")
        refund = PaymentRefund(
            tenant_id=invoice.tenant_id,
            payment_id=payment.id if payment else None,
            invoice_id=invoice.id,
            provider_refund_id=str(refund_id),
            amount=refund_amount,
            currency_code=currency.upper(),
            status=str(refund_obj.get("status") or "succeeded"),
            provider_payload=refund_obj,
        )
        if payment is not None:
            await _reconcile_refund_fee(session, payment, refund)
            payment.refunded_amount = (payment.refunded_amount or Decimal("0")) + refund_amount
            payment.net_volume = max(
                Decimal("0"),
                (payment.net_volume or Decimal("0")) - refund_amount,
            )
            session.add(payment)
        session.add(refund)

    return new_refund_pence


async def _handle_charge_refunded(session: AsyncSession, event_data: dict[str, Any]) -> None:
    """Record a refund and reverse the proportional application fee cumulatively.

    Supports both full and partial refunds, out-of-order delivery (refund before
    payment succeeded), and repeated at-least-once delivery. The invoice stays
    ``paid`` until the cumulative refunded amount reaches the invoice total.
    """
    intent_id = event_data.get("payment_intent")
    if not intent_id:
        return

    refunds = event_data.get("refunds")
    refund_rows: list[Any] = []
    if isinstance(refunds, dict):
        refund_rows = refunds.get("data", [])
    if not refund_rows:
        logger.info("stripe_refund_no_rows", payment_intent_id=str(intent_id))
        return

    await bypass_rls_for_transaction(session)
    invoice = await session.scalar(
        select(Invoice).where(Invoice.stripe_payment_intent_id == str(intent_id))
    )
    if invoice is None:
        logger.warning("stripe_refund_orphan", payment_intent_id=intent_id)
        return
    await set_tenant_in_session(session, invoice.tenant_id)

    payment = await session.scalar(
        select(Payment).where(
            Payment.provider_transaction_id == str(intent_id),
            Payment.provider == "stripe",
            Payment.status == "completed",
        )
    )

    currency = str(event_data.get("currency") or "gbp")
    new_refund_pence = await _record_refund_rows(session, invoice, payment, refund_rows, currency)

    if new_refund_pence > 0:
        invoice.refunded_amount = (invoice.refunded_amount or Decimal("0")) + Decimal(
            new_refund_pence
        ) / Decimal("100")
        if invoice.status != "refunded" and invoice.refunded_amount >= invoice.total:
            invoice.status = "refunded"
        session.add(invoice)
        logger.info(
            "stripe_invoice_refund_recorded",
            invoice_id=str(invoice.id),
            refunded_amount=str(invoice.refunded_amount),
        )


async def _handle_dispute_created(event_data: dict[str, Any]) -> None:
    """Page ops: a cardholder disputed a tradie payment."""
    intent_id = event_data.get("payment_intent") or "unknown"
    amount = event_data.get("amount") or 0
    reason = event_data.get("reason") or "unspecified"
    await send_alert(
        "Stripe dispute opened",
        (
            f"Dispute on payment {intent_id}: £{int(amount) / 100:.2f} "
            f"(reason: {reason}). Review in the Stripe dashboard."
        ),
    )
    logger.warning("stripe_dispute_created", payment_intent_id=intent_id, reason=reason)


async def _handle_account_updated(session: AsyncSession, event_data: dict[str, Any]) -> None:
    """Mirror Stripe's capability flags onto our StripeAccount row."""
    account_id = event_data.get("id")
    if not account_id:
        return
    await bypass_rls_for_transaction(session)
    account = await session.scalar(
        select(StripeAccount).where(StripeAccount.stripe_account_id == str(account_id))
    )
    if account is None:
        logger.warning("stripe_account_orphan", stripe_account_id=account_id)
        return
    await set_tenant_in_session(session, account.tenant_id)
    account.details_submitted = bool(event_data.get("details_submitted", False))
    account.charges_enabled = bool(event_data.get("charges_enabled", False))
    account.payouts_enabled = bool(event_data.get("payouts_enabled", False))
    account.onboarding_complete = account.charges_enabled and account.payouts_enabled
    session.add(account)


@router.post("/stripe")
async def stripe_webhook(
    request: Request,
    stripe_signature: str = Header(..., alias="Stripe-Signature"),
) -> dict[str, str]:
    """Receive and verify Stripe webhook events."""
    body = await request.body()

    try:
        event = construct_event(body, stripe_signature)
    except PaymentsNotConfiguredError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="payments_not_configured",
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid webhook signature",
        ) from exc

    event_type = str(event.get("type") or "")
    event_id = str(event.get("id") or "")
    raw_data = (event.get("data") or {}).get("object")
    event_data: dict[str, Any] = raw_data if isinstance(raw_data, dict) else {}

    async with AsyncSession(engine) as session:
        if event_id:
            session.add(
                ProcessedWebhook(provider="stripe", event_id=event_id, event_type=event_type)
            )
            try:
                await session.flush()
            except IntegrityError:
                await session.rollback()
                return {"status": "duplicate"}

        if event_type == "payment_intent.succeeded":
            await _handle_payment_intent_succeeded(session, event_data)
        elif event_type == "payment_intent.requires_capture":
            await _handle_payment_intent_requires_capture(session, event_data)
        elif event_type == "charge.refunded":
            await _handle_charge_refunded(session, event_data)
        elif event_type == "charge.dispute.created":
            await _handle_dispute_created(event_data)
        elif event_type == "account.updated":
            await _handle_account_updated(session, event_data)
        elif event_type == "payout.paid":
            logger.info("stripe_payout_paid", payout_id=event_data.get("id"))

        await session.commit()

    return {"status": "ok"}
