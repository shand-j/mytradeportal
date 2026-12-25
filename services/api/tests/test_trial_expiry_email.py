"""Delivery and concurrency tests for trial-expiry upgrade notices."""

import asyncio
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest
from app.models import Reminder, Subscription, Tenant, User
from app.rls import set_tenant_in_session
from app.trial import send_pending_trial_expiry_emails
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

pytestmark = pytest.mark.asyncio


async def _expired_subscription(
    db: AsyncSession,
    *,
    tenant_active: bool = True,
    beta_comped: bool = False,
) -> tuple[Tenant, User, Subscription]:
    suffix = uuid4().hex[:10]
    tenant = Tenant(
        slug=f"expired-{suffix}",
        name=f"Expired {suffix} Ltd",
        is_active=tenant_active,
        settings={"beta_comped": True} if beta_comped else {},
    )
    db.add(tenant)
    await db.flush()
    await set_tenant_in_session(db, tenant.id)
    admin = User(
        tenant_id=tenant.id,
        email=f"admin-{suffix}@example.com",
        full_name="Trial Admin",
        role="admin",
        is_active=True,
    )
    subscription = Subscription(
        tenant_id=tenant.id,
        plan_key="pro",
        status="trial_expired",
        trial_ends_at=datetime.utcnow() - timedelta(hours=2),
    )
    db.add_all([admin, subscription])
    await db.flush()
    return tenant, admin, subscription


async def test_expiry_email_is_idempotent_and_records_delivery(db: AsyncSession) -> None:
    tenant, admin, subscription = await _expired_subscription(db)
    sent = AsyncMock(return_value=True)

    with patch("app.trial.send_event_email", new=sent):
        first = await send_pending_trial_expiry_emails(db)
        second = await send_pending_trial_expiry_emails(db)

    assert first == {"trial_expiry_emails": 1, "trial_expiry_email_failures": 0}
    assert second == {"trial_expiry_emails": 0, "trial_expiry_email_failures": 0}
    assert sent.await_count == 1
    assert sent.await_args is not None
    kwargs = sent.await_args.kwargs
    assert kwargs["to_email"] == admin.email
    assert kwargs["idempotency_key"] == subscription.trial_expiry_email_key
    assert kwargs["idempotency_key"].startswith(f"trial-expiry/{subscription.id}/")
    assert "https://www.mytradeportal.co.uk/subscribe" in kwargs["text_body"]
    assert subscription.trial_expiry_email_sent_at is not None
    assert subscription.trial_expiry_email_attempts == 1
    reminder = await db.scalar(
        select(Reminder).where(
            Reminder.entity_id == subscription.id,
            Reminder.entity_type == "subscription",
        )
    )
    assert reminder is not None
    assert reminder.payload["kind"] == "trial_expiry"
    assert reminder.tenant_id == tenant.id


async def test_failed_delivery_retries_without_duplicate_success(db: AsyncSession) -> None:
    _, _, subscription = await _expired_subscription(db)
    sent = AsyncMock(side_effect=[False, True, True])

    with patch("app.trial.send_event_email", new=sent):
        failed = await send_pending_trial_expiry_emails(db)
        assert subscription.trial_expiry_email_sent_at is None
        assert subscription.trial_expiry_email_last_error == "delivery_failed"
        retried = await send_pending_trial_expiry_emails(db)
        repeated = await send_pending_trial_expiry_emails(db)

    assert failed["trial_expiry_email_failures"] == 1
    assert retried["trial_expiry_emails"] == 1
    assert repeated["trial_expiry_emails"] == 0
    assert sent.await_count == 2
    assert subscription.trial_expiry_email_attempts == 2
    first_key = sent.await_args_list[0].kwargs["idempotency_key"]
    assert sent.await_args_list[1].kwargs["idempotency_key"] == first_key


@pytest.mark.parametrize("tenant_active,beta_comped", [(False, False), (True, True)])
async def test_expiry_email_skips_inactive_and_comped_tenants(
    db: AsyncSession, tenant_active: bool, beta_comped: bool
) -> None:
    _, _, subscription = await _expired_subscription(
        db, tenant_active=tenant_active, beta_comped=beta_comped
    )
    sent = AsyncMock(return_value=True)

    with patch("app.trial.send_event_email", new=sent):
        result = await send_pending_trial_expiry_emails(db)

    assert result == {"trial_expiry_emails": 0, "trial_expiry_email_failures": 0}
    sent.assert_not_awaited()
    assert subscription.trial_expiry_email_sent_at is None
    assert subscription.trial_expiry_email_attempts == 0


async def test_scheduler_expires_trial_and_sends_upgrade_email(db: AsyncSession) -> None:
    from app.scheduler import run_reminder_tick

    _, _, subscription = await _expired_subscription(db)
    subscription.status = "trialing"
    sent = AsyncMock(return_value=True)

    with (
        patch("app.trial.send_event_email", new=sent),
        patch("app.scheduler._run_tick", new=AsyncMock(return_value={})),
    ):
        summary = await run_reminder_tick(db)

    assert subscription.status == "trial_expired"
    assert summary["trials_expired"] >= 1
    assert summary["trial_expiry_emails"] == 1
    assert summary["trial_expiry_email_failures"] == 0
    assert sent.await_count == 1


async def test_concurrent_workers_send_only_one_expiry_email() -> None:
    from app.database import AsyncSessionLocal

    async with AsyncSessionLocal() as session:
        tenant, admin, subscription = await _expired_subscription(session)
        await session.commit()
        tenant_id = tenant.id
        admin_id = admin.id
        subscription_id = subscription.id

    async def slow_success(**_: object) -> bool:
        await asyncio.sleep(0.05)
        return True

    async def worker() -> dict[str, int]:
        async with AsyncSessionLocal() as session:
            await set_tenant_in_session(session, tenant_id)
            result = await send_pending_trial_expiry_emails(session)
            await session.commit()
            return result

    try:
        with patch("app.trial.send_event_email", new=AsyncMock(side_effect=slow_success)) as sent:
            results = await asyncio.gather(worker(), worker())
        assert sum(result["trial_expiry_emails"] for result in results) == 1
        assert sent.await_count == 1
    finally:
        async with AsyncSessionLocal() as session:
            await set_tenant_in_session(session, tenant_id)
            await session.execute(delete(Reminder).where(Reminder.tenant_id == tenant_id))
            await session.execute(delete(Subscription).where(Subscription.id == subscription_id))
            await session.execute(delete(User).where(User.id == admin_id))
            await session.execute(delete(Tenant).where(Tenant.id == tenant_id))
            await session.commit()
