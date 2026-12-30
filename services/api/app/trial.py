"""No-card trial logic for new tenants.

Model: every tenant created via ``POST /tenants`` gets an internal
``Subscription(status="trialing", trial_ends_at=now + TRIAL_DAYS)`` row with
no Paddle interaction. When the tenant later completes Paddle checkout, the
``_upsert_subscription`` webhook handler (keyed on ``custom_data.tenant_id``)
hydrates THAT SAME row in place — there is never a second row or a unique-key
conflict.

Extension: a trialing tenant that has sent at least
``TRIAL_EXTENSION_SENT_AI_QUOTES`` quotes with AI-generated line items gets
their trial extended to ``TRIAL_EXTENSION_DAYS`` from its original start.

The public trial promise is 30 days in total, not another 30 days from the
extension trigger. The extension never shortens an in-flight trial and fires
exactly once per tenant, marked by ``TRIAL_EXTENDED_SETTINGS_KEY`` in the tenant
``settings`` JSONB. The marker lives on the tenant rather than
``Subscription.provider_payload`` because the webhook handler replaces that
payload wholesale with the Paddle event body.

When the tenant already has a Paddle subscription at extension time
(e.g. a cardless-trial checkout completed before the 3rd AI quote),
``maybe_extend_trial`` also pushes the new trial end to Paddle via
``PATCH /subscriptions/{id}`` so the provider does not charge early. The call
is fail-open: a Paddle outage does not block the quote send, but the error is
logged for ops reconciliation. Webhook handling guards against stale
``trial_dates`` that would otherwise clobber the extended date.

``beta_comped`` tenants are untouched by all of this: the paywall/tenant-status
beta override reads tenant settings, which this module never clears, and the
extension itself is a no-op unless the subscription is still ``trialing``.
"""

import html
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any, cast
from uuid import UUID

import structlog
from sqlalchemy import func, select
from sqlalchemy import update as sa_update

from app.config import PUBLIC_DOCS_BASE_URL
from app.email import send_event_email
from app.feature_flags import paddle_billing_enabled
from app.models import Quote, QuoteLineItem, Reminder, Subscription, Tenant, User
from app.paddle_client import update_subscription_trial_dates
from app.plans import TRIAL_EXTENSION_DAYS, TRIAL_EXTENSION_SENT_AI_QUOTES

if TYPE_CHECKING:
    from sqlalchemy.engine import CursorResult
    from sqlalchemy.ext.asyncio import AsyncSession

logger = structlog.get_logger("api.trial")


def _parse_iso_datetime(value: Any) -> datetime | None:
    """Parse an ISO-8601 string, tolerating trailing 'Z', or return None."""
    if not value or not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).replace(tzinfo=None)
    except (ValueError, TypeError, OSError):
        return None


# Terminal status for a trial whose window passed without a Paddle checkout.
# Distinct from "canceled" (a deliberate user action) so BI and support can
# tell lapsed trials apart; is_subscription_active treats it as inactive
# because it is not in ACTIVE_STATUSES.
TRIAL_EXPIRED_STATUS = "trial_expired"

# Tenant settings key recording when the trial extension fired (ISO timestamp).
TRIAL_EXTENDED_SETTINGS_KEY = "trial_extended_at"

# Quote statuses that count as "sent" for the extension trigger — the same
# funnel stages the analytics module treats as delivered to the customer.
TRIAL_EXTENSION_QUOTE_STATUSES: tuple[str, ...] = ("sent", "approved", "invoiced")


async def count_sent_ai_quotes(db: "AsyncSession", tenant_id: UUID) -> int:
    """Count the tenant's sent quotes containing at least one AI-generated line.

    Uses the same ``ai_generated`` derivation as ``QuoteRead`` (the per-line
    ``ai_generated`` flag on ``quote_line_items``), so the trigger agrees with
    what the UI labels as an AI quote.
    """
    result = await db.scalar(
        select(func.count(func.distinct(Quote.id)))
        .join(QuoteLineItem, QuoteLineItem.quote_id == Quote.id)
        .where(
            Quote.tenant_id == tenant_id,
            Quote.status.in_(TRIAL_EXTENSION_QUOTE_STATUSES),
            QuoteLineItem.ai_generated.is_(True),
        )
    )
    return int(result or 0)


async def maybe_extend_trial(db: "AsyncSession", tenant_id: UUID) -> bool:
    """Extend the tenant's trial to TRIAL_EXTENSION_DAYS in total, at most once.

    Called from the quote-send path after the quote has been flushed, so the
    just-sent quote is included in the count. No-op (returns False) when the
    tenant has no trialing subscription or the extension already fired. The
    caller's transaction commits the change together with the send.

    When the tenant already has a Paddle subscription (cardless-trial checkout
    or card-required trial), the same trial window is pushed to Paddle so the
    provider does not charge before the extended date. Paddle failures are
    logged and swallowed: the local extension still applies so app access is
    not interrupted, but ops are alerted via the error log to reconcile.
    """
    sub = await db.scalar(select(Subscription).where(Subscription.tenant_id == tenant_id))
    if sub is None or sub.status != "trialing":
        return False
    tenant = await db.get(Tenant, tenant_id)
    if tenant is None or tenant.settings.get(TRIAL_EXTENDED_SETTINGS_KEY):
        return False
    sent_ai_quotes = await count_sent_ai_quotes(db, tenant_id)
    if sent_ai_quotes < TRIAL_EXTENSION_SENT_AI_QUOTES:
        return False

    now = datetime.utcnow()
    extended_end = sub.created_at + timedelta(days=TRIAL_EXTENSION_DAYS)
    sub.trial_ends_at = max(sub.trial_ends_at or extended_end, extended_end)
    tenant.settings = {**tenant.settings, TRIAL_EXTENDED_SETTINGS_KEY: now.isoformat()}

    if sub.paddle_subscription_id and await paddle_billing_enabled():
        try:
            updated = await update_subscription_trial_dates(
                sub.paddle_subscription_id,
                starts_at=sub.created_at,
                ends_at=sub.trial_ends_at,
            )
            trial_dates = (updated.get("trial_dates") or {}) if isinstance(updated, dict) else {}
            parsed_end = _parse_iso_datetime(trial_dates.get("ends_at"))
            if parsed_end is not None:
                sub.trial_ends_at = parsed_end
        except Exception as exc:
            logger.error(
                "trial_extension_paddle_reconcile_failed",
                tenant_id=str(tenant_id),
                paddle_subscription_id=sub.paddle_subscription_id,
                error_type=type(exc).__name__,
                error=str(exc)[:300],
            )
    return True


async def expire_lapsed_trials(db: "AsyncSession", now: datetime | None = None) -> int:
    """Flip ``trialing`` rows whose trial window has passed to ``trial_expired``.

    Data hygiene for the paywall gate: ``is_subscription_active`` already
    treats a lapsed trial as inactive, but nothing moved the row's status, so
    the DB (and every client reading it) kept saying "trialing" forever. After
    this sweep the stored status matches the enforced reality. Idempotent, and
    skips ``beta_comped`` tenants so their stored status stays ``trialing``
    (their override still bypasses the gate, but keeping the row label honest
    avoids confusing "trial expired" UI on comped accounts). A later Paddle
    checkout resurrects the same row via the webhook upsert keyed on tenant_id.
    The same UPDATE runs at deploy time in ``scripts/init_db.py`` for
    environments without the scheduler.
    """
    now = now or datetime.utcnow()
    beta_comped_ids = (
        await db.scalars(
            select(Tenant.id).where(Tenant.settings["beta_comped"].as_boolean() == True)  # noqa: E712
        )
    ).all()
    where_clause = [
        Subscription.status == "trialing",
        Subscription.trial_ends_at.is_not(None),
        Subscription.trial_ends_at < now,
    ]
    if beta_comped_ids:
        where_clause.append(Subscription.tenant_id.not_in(beta_comped_ids))
    result = await db.execute(
        sa_update(Subscription).where(*where_clause).values(status=TRIAL_EXPIRED_STATUS)
    )
    count = cast("CursorResult[Any]", result).rowcount
    if count:
        logger.info("trials_expired", count=count)
    return int(count)


async def send_pending_trial_expiry_emails(
    db: "AsyncSession", now: datetime | None = None
) -> dict[str, int]:
    """Send or retry the upgrade notice for expired, non-comped trials.

    Row locks with ``SKIP LOCKED`` make concurrent scheduler workers disjoint.
    The stable Resend idempotency key covers the narrower crash window where
    the provider accepted a message but the database commit did not complete.
    Failed sends remain pending and are retried on a later scheduler tick.
    """
    now = now or datetime.utcnow()
    subscriptions = (
        (
            await db.execute(
                select(Subscription)
                .where(
                    Subscription.status == TRIAL_EXPIRED_STATUS,
                    Subscription.trial_ends_at.is_not(None),
                    Subscription.trial_expiry_email_sent_at.is_(None),
                )
                .with_for_update(skip_locked=True)
            )
        )
        .scalars()
        .all()
    )
    summary = {"trial_expiry_emails": 0, "trial_expiry_email_failures": 0}
    for subscription in subscriptions:
        trial_ends_at = subscription.trial_ends_at
        if trial_ends_at is None:
            continue
        tenant = await db.get(Tenant, subscription.tenant_id)
        if tenant is None or not tenant.is_active or tenant.settings.get("beta_comped") is True:
            continue
        admin = await db.scalar(
            select(User)
            .where(
                User.tenant_id == tenant.id,
                User.role == "admin",
                User.is_active.is_(True),
                User.email.is_not(None),
            )
            .order_by(User.created_at)
            .limit(1)
        )
        subscription.trial_expiry_email_attempts += 1
        subscription.trial_expiry_email_claimed_at = now
        notification_key = subscription.trial_expiry_email_key or (
            f"trial-expiry/{subscription.id}/{trial_ends_at.isoformat()}"
        )
        subscription.trial_expiry_email_key = notification_key
        if admin is None or not admin.email:
            subscription.trial_expiry_email_claimed_at = None
            subscription.trial_expiry_email_last_error = "no_active_admin_email"
            summary["trial_expiry_email_failures"] += 1
            logger.warning("trial_expiry_email_no_admin", tenant_id=str(tenant.id))
            continue

        checkout_url = f"{PUBLIC_DOCS_BASE_URL.rstrip('/')}/subscribe"
        expired_on = trial_ends_at.strftime("%d %B %Y")
        business_name = html.escape(tenant.name)
        delivered = await send_event_email(
            to_email=admin.email,
            subject="Your My Trade Portal trial has ended",
            html_body=f"""<!doctype html>
<html><body style="font-family:-apple-system,Segoe UI,Roboto,sans-serif;color:#0f172a;max-width:560px;margin:0 auto;padding:24px;">
<h1 style="font-size:22px;">Your trial has ended</h1>
<p>The My Trade Portal trial for <strong>{business_name}</strong> ended on {expired_on}.</p>
<p>Choose a plan to continue creating quotes, managing jobs and invoicing customers. Your business data is still here.</p>
<p style="margin:24px 0;"><a href="{checkout_url}" style="background:#0F1E26;color:#FFC107;padding:12px 24px;text-decoration:none;font-weight:700;">Choose a plan</a></p>
<p style="color:#64748b;font-size:13px;">Checkout is handled securely by Paddle. If the button does not work, open <a href="{checkout_url}">{checkout_url}</a>.</p>
<p style="color:#64748b;font-size:13px;margin-top:32px;">My Trade Portal</p>
</body></html>""",
            text_body=(
                f"The My Trade Portal trial for {tenant.name} ended on {expired_on}.\n\n"
                "Choose a plan to continue creating quotes, managing jobs and invoicing "
                f"customers. Your business data is still here.\n\n{checkout_url}\n\n"
                "Checkout is handled securely by Paddle."
            ),
            event="trial_expired",
            template="trial_expired",
            from_name="My Trade Portal",
            context={"tenant_id": str(tenant.id), "subscription_id": str(subscription.id)},
            tags={"mtp_tenant": str(tenant.id), "mtp_purpose": "trial_expiry"},
            idempotency_key=notification_key,
        )
        if not delivered:
            subscription.trial_expiry_email_claimed_at = None
            subscription.trial_expiry_email_last_error = "delivery_failed"
            summary["trial_expiry_email_failures"] += 1
            continue

        subscription.trial_expiry_email_sent_at = now
        subscription.trial_expiry_email_last_error = None
        db.add(
            Reminder(
                tenant_id=tenant.id,
                entity_type="subscription",
                entity_id=subscription.id,
                channel="email",
                sequence=1,
                payload={
                    "kind": "trial_expiry",
                    "notification_key": notification_key,
                    "trial_ends_at": trial_ends_at.isoformat(),
                },
            )
        )
        summary["trial_expiry_emails"] += 1
    await db.flush()
    return summary
