"""Cross-channel subscription entitlement mapping and persistence."""

import json
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import APP_STORE_PRODUCT_PLAN_MAP
from app.models import SubscriptionEntitlement
from app.rls import set_tenant_in_session

logger = structlog.get_logger("api.entitlements")

ACTIVE_ENTITLEMENT_STATUSES = frozenset({"active", "grace", "billing_retry"})


def parse_event_datetime(value: Any) -> datetime | None:
    if value is None:
        return None
    try:
        if isinstance(value, (int, float)):
            return datetime.fromtimestamp(value / 1000, UTC).replace(tzinfo=None)
        if isinstance(value, str):
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
            if parsed.tzinfo is not None:
                parsed = parsed.astimezone(UTC)
            return parsed.replace(tzinfo=None)
    except (ValueError, TypeError, OSError):
        return None
    return None


def paddle_entitlement_status(event_type: str, provider_status: str | None) -> str:
    status = (provider_status or "").lower()
    mapped = {
        "active": "active",
        "trialing": "active",
        "canceled": "canceled",
        "past_due": "billing_retry",
        "paused": "canceled",
        "incomplete": "expired",
        "incomplete_expired": "expired",
    }.get(status)
    if mapped is not None:
        return mapped
    if event_type == "subscription.activated":
        return "active"
    if event_type == "subscription.canceled":
        return "canceled"
    if event_type == "subscription.past_due":
        return "billing_retry"
    logger.warning(
        "paddle_entitlement_status_unknown",
        event_type=event_type,
        provider_status=provider_status,
    )
    return "expired"


def parse_auto_renew_status(value: Any) -> bool | None:
    if value in (1, "1"):
        return True
    if value in (0, "0"):
        return False
    return None


def app_store_entitlement_status(
    notification_type: str,
    subtype: str | None,
    auto_renew_status: bool | int | str | None = None,
) -> str:
    if notification_type in {"SUBSCRIBED", "DID_RENEW"}:
        return "active"
    if notification_type == "DID_FAIL_TO_RENEW":
        return "grace" if subtype == "GRACE_PERIOD" else "billing_retry"
    if notification_type in {"EXPIRED", "GRACE_PERIOD_EXPIRED"}:
        return "expired"
    if notification_type in {"REFUND", "REVOKE"}:
        return "refunded"
    if notification_type == "DID_CHANGE_RENEWAL_STATUS":
        return "active"
    logger.warning("app_store_entitlement_status_unknown", notification_type=notification_type)
    return "expired"


def app_store_plan_key(product_id: str) -> str | None:
    if not APP_STORE_PRODUCT_PLAN_MAP:
        return None
    try:
        mapping = json.loads(APP_STORE_PRODUCT_PLAN_MAP)
    except json.JSONDecodeError:
        logger.error("app_store_product_plan_map_invalid")
        return None
    if not isinstance(mapping, dict):
        return None
    plan_key = mapping.get(product_id)
    return str(plan_key) if plan_key else None


def entitlement_is_active(
    entitlement: SubscriptionEntitlement, *, now: datetime | None = None
) -> bool:
    if entitlement.local_access_revoked_at is not None:
        return False
    if entitlement.status not in ACTIVE_ENTITLEMENT_STATUSES:
        return False
    current_time = now or datetime.utcnow()
    return entitlement.expires_at is None or entitlement.expires_at > current_time


def select_effective_entitlement(
    entitlements: list[SubscriptionEntitlement], *, now: datetime | None = None
) -> SubscriptionEntitlement | None:
    if not entitlements:
        return None

    def recency(entitlement: SubscriptionEntitlement) -> tuple[datetime, str]:
        return (
            entitlement.event_occurred_at or entitlement.updated_at or datetime.min,
            entitlement.channel,
        )

    active = [row for row in entitlements if entitlement_is_active(row, now=now)]
    return max(active or entitlements, key=recency)


async def latest_active_entitlement(
    db: AsyncSession, tenant_id: UUID, *, now: datetime | None = None
) -> SubscriptionEntitlement | None:
    """Resolve the latest live provider entitlement for access and plan capabilities."""
    await set_tenant_in_session(db, tenant_id)
    rows = list(
        (
            await db.scalars(
                select(SubscriptionEntitlement).where(
                    SubscriptionEntitlement.tenant_id == tenant_id
                )
            )
        ).all()
    )
    active = [row for row in rows if entitlement_is_active(row, now=now)]
    return select_effective_entitlement(active, now=now)


async def upsert_entitlement(
    db: AsyncSession,
    *,
    tenant_id: UUID,
    channel: str,
    product_id: str,
    plan_key: str | None,
    subscription_id: str,
    status: str,
    expires_at: datetime | None,
    started_at: datetime | None,
    canceled_at: datetime | None,
    event_id: str,
    event_occurred_at: datetime | None,
    raw_event: dict[str, Any],
    auto_renew_enabled: bool | None = None,
) -> tuple[SubscriptionEntitlement, str]:
    await set_tenant_in_session(db, tenant_id)
    entitlement = await db.scalar(
        select(SubscriptionEntitlement)
        .where(
            SubscriptionEntitlement.tenant_id == tenant_id,
            SubscriptionEntitlement.channel == channel,
        )
        .with_for_update()
    )
    if (
        entitlement is not None
        and entitlement.subscription_id == subscription_id
        and entitlement.event_id == event_id
    ):
        return entitlement, "duplicate"
    if (
        entitlement is not None
        and event_occurred_at is not None
        and entitlement.event_occurred_at is not None
        and (event_occurred_at, event_id) <= (entitlement.event_occurred_at, entitlement.event_id)
    ):
        return entitlement, "stale"

    if entitlement is None:
        entitlement = SubscriptionEntitlement(tenant_id=tenant_id)
        db.add(entitlement)

    entitlement.channel = channel
    entitlement.product_id = product_id
    entitlement.plan_key = plan_key
    entitlement.subscription_id = subscription_id
    entitlement.status = status
    if auto_renew_enabled is not None:
        entitlement.auto_renew_enabled = auto_renew_enabled
    entitlement.expires_at = expires_at
    entitlement.started_at = started_at or entitlement.started_at
    entitlement.canceled_at = canceled_at
    if status in {"canceled", "expired", "refunded"}:
        entitlement.cancellation_pending_at = None
        entitlement.provider_error = None
    entitlement.event_id = event_id
    entitlement.event_occurred_at = event_occurred_at
    entitlement.raw_event_json = raw_event
    await db.flush()
    return entitlement, "applied"
