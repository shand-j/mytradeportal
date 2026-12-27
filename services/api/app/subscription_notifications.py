"""One-time confirmation email for newly activated provider subscriptions."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import select

from app.config import APP_STORE_URL
from app.email import send_event_email
from app.email_templates import subscription_confirmed
from app.models import Reminder, Tenant, User
from app.plans import get_plan
from app.rls import set_tenant_in_session

if TYPE_CHECKING:
    from uuid import UUID

    from sqlalchemy.ext.asyncio import AsyncSession


async def maybe_send_subscription_confirmation(
    db: AsyncSession,
    *,
    tenant_id: UUID,
    provider_subscription_id: UUID,
    plan_key: str | None,
    channel: str,
) -> bool:
    """Send once per provider subscription; leave delivery failures retryable."""
    await set_tenant_in_session(db, tenant_id)
    existing = await db.scalar(
        select(Reminder).where(
            Reminder.tenant_id == tenant_id,
            Reminder.entity_type == "subscription",
            Reminder.entity_id == provider_subscription_id,
            Reminder.sequence == 1,
        )
    )
    if existing is not None:
        return True

    tenant = await db.get(Tenant, tenant_id)
    if tenant is None or not tenant.is_active:
        return False
    recipient = tenant.email or None
    if recipient is None:
        admin = await db.scalar(
            select(User)
            .where(
                User.tenant_id == tenant_id,
                User.role.in_(["admin", "owner"]),
                User.is_active.is_(True),
                User.email.is_not(None),
            )
            .order_by(User.created_at)
            .limit(1)
        )
        recipient = admin.email if admin is not None else None

    try:
        plan_name = get_plan(plan_key).name if plan_key else "My Trade Portal"
    except KeyError:
        plan_name = "My Trade Portal"

    subject, html, text = subscription_confirmed(
        business_name=tenant.name,
        plan_name=plan_name,
        app_store_url=APP_STORE_URL,
    )
    delivered = await send_event_email(
        to_email=recipient,
        subject=subject,
        html_body=html,
        text_body=text,
        event="subscription_confirmed",
        template="subscription_confirmed",
        from_name="My Trade Portal",
        context={
            "tenant_id": str(tenant_id),
            "provider_subscription_id": str(provider_subscription_id),
            "channel": channel,
        },
        tags={"mtp_tenant": str(tenant_id), "mtp_purpose": "subscription_confirmation"},
        idempotency_key=f"subscription-confirmation/{channel}/{provider_subscription_id}",
    )
    if not delivered:
        return False

    db.add(
        Reminder(
            tenant_id=tenant_id,
            entity_type="subscription",
            entity_id=provider_subscription_id,
            channel="email",
            sequence=1,
            payload={"provider": channel, "plan_key": plan_key},
        )
    )
    return True


__all__ = ["maybe_send_subscription_confirmation"]
