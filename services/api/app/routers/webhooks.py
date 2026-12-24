"""Paddle webhook endpoints.

Paddle delivers at-least-once with per-attempt HMAC signatures. This handler
verifies the signature, dedupes on ``event_id``, and routes the payload to
type-specific upsert handlers. Any non-2xx response is retried by Paddle on
the same budget, so signature failures return 401 and unexpected errors
return 500 — both cause a retry, which is what we want when a secret has
just been rotated or a downstream store blipped.
"""

import os
from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

import structlog
from fastapi import APIRouter, Header, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai_telemetry import record_quote_outcome
from app.analytics import track
from app.config import settings
from app.database import engine
from app.dunning import maybe_start_dunning
from app.feature_flags import paddle_billing_enabled
from app.models import Invoice, Payment, ProcessedWebhook, Quote, Subscription
from app.paddle_client import parse_webhook_event, verify_webhook_signature
from app.plans import PLAN_CATALOG, resolve_plan_key
from app.storekit import (
    StoreKitConfigurationError,
    StoreKitValidationError,
    apply_storekit_transaction,
    verify_storekit_notification,
    verify_storekit_renewal_info,
    verify_storekit_transaction,
)

router = APIRouter(prefix="/webhooks", tags=["Webhooks"])
logger = structlog.get_logger("api.webhooks")


def _parse_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.fromisoformat(value.replace("Z", "+00:00")).replace(tzinfo=None)


def _first_item(event_data: dict[str, Any]) -> dict[str, Any]:
    items = event_data.get("items") or []
    return items[0] if items else {}


def _price_id_plan_map() -> dict[str, str]:
    """Map every configured Paddle price id to its current plan key.

    Covers the per-interval flat-catalog vars (``PADDLE_PRICE_ID_{TIER}_{MONTH,
    YEAR}``, read from the process environment because the settings object
    predates them) and the legacy beta-era single-price vars. Values resolve
    to current catalog keys (``sole_trader``/``pro``/``team``).
    """
    mapping: dict[str, str] = {}
    for plan in PLAN_CATALOG:
        for env_name in (plan.monthly_price_env, plan.annual_price_env):
            price_id = os.environ.get(env_name, "").strip()
            if price_id:
                mapping[price_id] = plan.key
    legacy: tuple[tuple[str, str], ...] = (
        (settings.paddle_price_id_starter, "starter"),
        (settings.paddle_price_id_pro, "pro"),
        (settings.paddle_price_id_business, "business"),
    )
    for price_id, plan_key in legacy:
        if price_id and price_id not in mapping:
            mapping[price_id] = resolve_plan_key(plan_key)
    return mapping


def _plan_key_for_price_id(price_id: str | None) -> str | None:
    """Resolve a Paddle price id to a current plan key, or None if unknown."""
    if not price_id:
        return None
    return _price_id_plan_map().get(price_id)


async def _record_payment_in_session(
    session: AsyncSession, invoice_id: str, event_data: dict[str, Any]
) -> None:
    """Persist a Paddle payment against the matching invoice."""
    result = await session.execute(select(Invoice).where(Invoice.id == invoice_id))
    invoice = result.scalar_one_or_none()
    if invoice is None:
        return

    total = event_data.get("details", {}).get("totals", {}).get("total", "0")
    currency = event_data.get("currency_code", settings.paddle_default_currency_code)
    transaction_id = event_data.get("id")
    checkout_id = event_data.get("checkout", {}).get("id")

    payment = Payment(
        tenant_id=invoice.tenant_id,
        invoice_id=invoice.id,
        amount=Decimal(total) / 100 if isinstance(total, (int, str)) else Decimal("0.00"),
        currency_code=currency,
        status="completed",
        provider_transaction_id=transaction_id,
        provider_checkout_id=checkout_id,
        provider_payload=event_data,
        paid_at=datetime.utcnow(),
    )
    invoice.status = "paid"
    invoice.paid_at = datetime.utcnow()
    invoice.paddle_transaction_id = transaction_id
    session.add(payment)
    session.add(invoice)
    # Close the AI funnel when the paid invoice traces back to an
    # AI-drafted quote (fail-open; committed with this session).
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
                    "actor": "paddle_webhook",
                    "provider_transaction_id": transaction_id,
                },
            )
    await track(
        "invoice_paid",
        tenant_id=invoice.tenant_id,
        db=session,
        entity_type="invoice",
        entity_id=invoice.id,
        source="paddle",
    )


async def _record_payment(invoice_id: str, event_data: dict[str, Any]) -> None:
    """Compatibility wrapper for tests/utilities that call this helper directly."""
    async with AsyncSession(engine) as session:
        await _record_payment_in_session(session, invoice_id, event_data)
        await session.commit()


async def _upsert_subscription_in_session(
    session: AsyncSession, event_type: str, event_data: dict[str, Any]
) -> None:
    """Mirror a Paddle subscription onto our ``subscriptions`` row.

    Keyed on ``custom_data.tenant_id`` (set at checkout) so the initial
    ``subscription.created`` event finds the pre-existing ``incomplete`` row
    written by ``POST /billing/checkout``. Subsequent updates re-key on
    ``paddle_subscription_id`` if custom_data was stripped.
    """
    custom_data = event_data.get("custom_data") or {}
    tenant_id_raw = custom_data.get("tenant_id")
    paddle_subscription_id = event_data.get("id")

    sub: Subscription | None = None
    if tenant_id_raw:
        try:
            tenant_uuid = UUID(tenant_id_raw)
        except ValueError:
            tenant_uuid = None
        if tenant_uuid is not None:
            sub = await session.scalar(
                select(Subscription).where(Subscription.tenant_id == tenant_uuid)
            )
    if sub is None and paddle_subscription_id:
        sub = await session.scalar(
            select(Subscription).where(
                Subscription.paddle_subscription_id == paddle_subscription_id
            )
        )
    if sub is None:
        logger.warning(
            "paddle_subscription_orphan",
            event_type=event_type,
            paddle_subscription_id=paddle_subscription_id,
            tenant_id=tenant_id_raw,
        )
        return

    first_item = _first_item(event_data)
    price = first_item.get("price") or {}
    current_billing_period = event_data.get("current_billing_period") or {}
    scheduled_change = event_data.get("scheduled_change") or {}

    sub.paddle_subscription_id = paddle_subscription_id or sub.paddle_subscription_id
    sub.paddle_customer_id = event_data.get("customer_id") or sub.paddle_customer_id
    sub.paddle_price_id = price.get("id") or sub.paddle_price_id
    sub.paddle_product_id = price.get("product_id") or sub.paddle_product_id
    # The price id is the source of truth for the plan: re-derive on every
    # event so plan changes (upgrades/downgrades, annual switches) and
    # checkout-time drift self-heal. Unknown price ids keep the stored key.
    derived_plan_key = _plan_key_for_price_id(sub.paddle_price_id)
    if derived_plan_key:
        sub.plan_key = derived_plan_key
    sub.status = event_data.get("status") or sub.status
    trial_dates = first_item.get("trial_dates") or {}
    if trial_dates.get("ends_at"):
        sub.trial_ends_at = _parse_dt(trial_dates.get("ends_at"))
    if current_billing_period.get("starts_at"):
        sub.current_period_start = _parse_dt(current_billing_period.get("starts_at"))
    if current_billing_period.get("ends_at"):
        sub.current_period_end = _parse_dt(current_billing_period.get("ends_at"))
    sub.scheduled_change_action = scheduled_change.get("action")
    sub.scheduled_change_at = _parse_dt(scheduled_change.get("effective_at"))
    if event_type == "subscription.canceled":
        sub.canceled_at = _parse_dt(event_data.get("canceled_at")) or datetime.utcnow()
    sub.provider_payload = event_data
    session.add(sub)
    logger.info(
        "paddle_subscription_synced",
        event_type=event_type,
        tenant_id=str(sub.tenant_id),
        status=sub.status,
        plan_key=sub.plan_key,
    )


async def _upsert_subscription(event_type: str, event_data: dict[str, Any]) -> None:
    """Compatibility wrapper for tests/utilities that call this helper directly."""
    async with AsyncSession(engine) as session:
        await _upsert_subscription_in_session(session, event_type, event_data)
        await session.commit()


_SUBSCRIPTION_EVENTS = frozenset(
    {
        "subscription.created",
        "subscription.updated",
        "subscription.canceled",
        "subscription.activated",
        "subscription.paused",
        "subscription.resumed",
        "subscription.past_due",
        "subscription.trialing",
    }
)


@router.post("/paddle")
async def paddle_webhook(
    request: Request,
    paddle_signature: str = Header(..., alias="Paddle-Signature"),
) -> dict[str, str]:
    """Receive and verify Paddle webhook events."""
    body = await request.body()

    if not verify_webhook_signature(body, paddle_signature):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid webhook signature",
        )

    event = parse_webhook_event(body)
    event_type = event.get("event_type") or ""
    event_id = event.get("event_id") or event.get("id") or ""
    raw_data = event.get("data")
    event_data: dict[str, Any] = raw_data if isinstance(raw_data, dict) else {}

    async with AsyncSession(engine) as session:
        if event_id:
            session.add(ProcessedWebhook(event_id=event_id, event_type=event_type))
            try:
                await session.flush()
            except IntegrityError:
                await session.rollback()
                return {"status": "duplicate"}

        if not await paddle_billing_enabled():
            logger.info("paddle_webhook_delayed", event_type=event_type, event_id=event_id or None)
            await session.commit()
            return {"status": "delayed"}

        if event_type in _SUBSCRIPTION_EVENTS:
            await _upsert_subscription_in_session(session, event_type, event_data)
        elif event_type in {"transaction.completed", "transaction.paid"}:
            custom_data = event_data.get("custom_data") or {}
            invoice_id = custom_data.get("invoice_id")
            if invoice_id:
                await _record_payment_in_session(session, invoice_id, event_data)
        # ``transaction.billed`` renewal events need no handler under flat pricing:
        # AI is unmetered, so there is no overage ledger to maintain.
        await session.commit()

    if event_type == "subscription.past_due":
        # Paddle is now dunning this subscription: open the customer-comms
        # episode (idempotent — replays and extra failed retries never
        # double-email).
        await maybe_start_dunning(event_data.get("id"))
    elif event_type == "transaction.payment_failed":
        # Each failed Paddle retry fires this for the subscription's renewal
        # transaction. The episode guard keeps it to one email per episode.
        await maybe_start_dunning(event_data.get("subscription_id"))

    return {"status": "ok"}


@router.post("/appstore")
async def appstore_webhook(request: Request) -> dict[str, str]:
    """Apply App Store Server Notifications V2 after Apple JWS verification."""
    body = await request.json()
    signed_payload = body.get("signedPayload") if isinstance(body, dict) else None
    if not isinstance(signed_payload, str):
        raise HTTPException(status_code=400, detail="signedPayload is required")
    try:
        notification = verify_storekit_notification(signed_payload)
        if notification.data is None or notification.data.signedTransactionInfo is None:
            return {"status": "ignored"}
        transaction = verify_storekit_transaction(notification.data.signedTransactionInfo)
        renewal = (
            verify_storekit_renewal_info(notification.data.signedRenewalInfo)
            if notification.data.signedRenewalInfo
            else None
        )
    except StoreKitConfigurationError as exc:
        logger.error("storekit_notification_not_configured", error=str(exc))
        raise HTTPException(
            status_code=503, detail="App Store verification is not configured"
        ) from exc
    except StoreKitValidationError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc

    async with AsyncSession(engine) as session:
        if notification.notificationUUID:
            session.add(
                ProcessedWebhook(
                    provider="appstore",
                    event_id=notification.notificationUUID,
                    event_type=notification.rawNotificationType,
                )
            )
            try:
                await session.flush()
            except IntegrityError:
                await session.rollback()
                return {"status": "duplicate"}

        subscription = None
        if transaction.originalTransactionId:
            subscription = await session.scalar(
                select(Subscription).where(
                    Subscription.storekit_original_transaction_id
                    == transaction.originalTransactionId
                )
            )
        if subscription is None and transaction.appAccountToken is not None:
            subscription = await session.scalar(
                select(Subscription).where(Subscription.tenant_id == transaction.appAccountToken)
            )
            if subscription is None:
                subscription = Subscription(
                    tenant_id=transaction.appAccountToken,
                    plan_key="pro",
                )
                session.add(subscription)
                await session.flush()
        if subscription is None:
            await session.commit()
            return {"status": "ignored"}

        apply_storekit_transaction(subscription, transaction)
        if renewal is not None and renewal.rawAutoRenewStatus is not None:
            auto_renew = renewal.rawAutoRenewStatus == 1
            subscription.storekit_auto_renew_status = auto_renew
            subscription.scheduled_change_action = None if auto_renew else "cancel"
            subscription.scheduled_change_at = (
                None if auto_renew else subscription.current_period_end
            )
            if renewal.autoRenewProductId:
                from app.storekit import STOREKIT_PRODUCT_PLANS

                next_plan = STOREKIT_PRODUCT_PLANS.get(renewal.autoRenewProductId)
                if next_plan and auto_renew:
                    subscription.provider_payload = {
                        **(subscription.provider_payload or {}),
                        "storekit_next_plan": next_plan,
                    }
        if notification.rawNotificationType == "DID_FAIL_TO_RENEW":
            subscription.status = "past_due"
        elif notification.rawNotificationType in {"EXPIRED", "REFUND", "REVOKE"}:
            subscription.status = "canceled"
            subscription.canceled_at = subscription.canceled_at or datetime.utcnow()
        await session.commit()

    logger.info(
        "storekit_notification_applied",
        notification_type=notification.rawNotificationType,
        notification_uuid=notification.notificationUUID,
        original_transaction_id=transaction.originalTransactionId,
    )
    return {"status": "ok"}
