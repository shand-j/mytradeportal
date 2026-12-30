"""In-process quote/invoice/appointment reminder scheduler.

Runs as an asyncio task started from the FastAPI lifespan — no extra infra
(no Celery beat, no APScheduler dependency). A single sweep
(:func:`run_reminder_tick`) walks every active tenant and dispatches:

* **Quote reminders** — for quotes in ``sent`` status the customer has not
  answered. Default 3 reminders, then stop. Count and cadence are
  configurable per tenant via settings keys (see below).
* **Invoice reminders** — for unpaid invoices in ``sent`` status. Recur
  indefinitely until the invoice is paid/cancelled. Cadence is configurable.
* **Subscription dunning follow-ups** — for Paddle subscriptions in
  ``past_due``: a reminder email every few days until payment recovers or
  the subscription is cancelled (see :mod:`app.dunning`).
* **Appointment reminders** — SMS to the customer AND the assigned
  electrician before each appointment (default windows 24 h and 2 h before
  ``start_at``), with email/push fallbacks. Plan-included on every tier with
  an invisible monthly fair-use guardrail that degrades SMS to email/push
  (see :mod:`app.appointment_reminders`).

Dispatch state lives in the ``reminders`` table (:class:`app.models.Reminder`):
one row per dispatched reminder (email, sms or push channel). The row count
per entity is the "how many have gone out" state and the latest row's
timestamp anchors the next interval, so the scheduler is stateless and safe
to restart at any point.

Concurrency: multiple API replicas each run this loop. Each tenant is
processed inside a transaction that first takes a PostgreSQL transaction-level
advisory lock keyed on the tenant, so only one worker ever chases a tenant at
a time; the others skip it for that sweep.

Tenant settings keys (merged via ``PATCH /tenants/me``):

* ``quote_reminders_enabled`` (bool, default true)
* ``quote_reminder_max`` (int, default 3)
* ``quote_reminder_interval_days`` (int, default 3)
* ``invoice_reminders_enabled`` (bool, default true)
* ``invoice_reminder_interval_days`` (int, default 7)
* ``appointment_reminders_enabled`` (bool, default true)

Per-customer overrides (F2) live on ``Contact.reminder_preferences``
(``PATCH /contacts/{id}``, merged key-by-key): ``quote_chase_enabled`` /
``invoice_chase_enabled`` skip that document type for the contact and
``max_reminders`` caps the tenant cadence downward. Reminder emails may carry
an AI-drafted personalised paragraph (``feature="reminder_draft"`` in
``ai_call_events``); the first successful draft per quote/invoice is cached
on the ``Reminder`` row payload (``ai_draft``) and reused for later episodes.
Drafting is fail-open: any LLM failure or sanity-gate rejection falls back
to the static template and the send still happens.
"""

from __future__ import annotations

import asyncio
import math
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import TYPE_CHECKING, Any

import structlog
from sqlalchemy import delete, func, select, text

from app.ai_overage import charge_monthly_overages
from app.alerting import fetch_usd_gbp_rate, send_alert
from app.appointment_reminders import process_appointment_reminders
from app.audit import Actions, write_audit_log
from app.config import (
    AI_MONTHLY_BUDGET_GBP,
    AI_MONTHLY_INVOICE_USD,
    FX_REFRESH_MAX_AGE_DAYS,
    REMINDER_TICK_SECONDS,
    ROLLUP_RUN_HOUR_UTC,
    ROLLUP_RUN_MINUTE_UTC,
    ROLLUP_TICK_SECONDS,
)
from app.database import AsyncSessionLocal
from app.dependencies import ai_action_key, monthly_fair_use_threshold
from app.dunning import run_dunning_followups
from app.email import resolve_customer_magic_link, send_customer_email, tenant_reply_to
from app.email_templates import invoice_reminder as invoice_reminder_template
from app.email_templates import quote_reminder as quote_reminder_template
from app.fx import get_usd_gbp_rate, store_fx_rate
from app.models import (
    AiAlertState,
    AiCallEvent,
    AiRollupFeatureDay,
    AiRollupOrgDay,
    AiRollupUserDay,
    Contact,
    FxRate,
    Invoice,
    Quote,
    Reminder,
    Tenant,
)
from app.payment_details import tenant_payment_details
from app.push import notify_staff
from app.reminder_draft import draft_reminder_message
from app.rls import set_tenant_in_session

if TYPE_CHECKING:
    from uuid import UUID

    from sqlalchemy.ext.asyncio import AsyncSession

logger = structlog.get_logger("api.scheduler")

# Advisory-lock namespace for the reminder scheduler (arbitrary constant so we
# never collide with other advisory-lock users in this database).
_LOCK_NAMESPACE = 727

# Consecutive reminder-tick failures before an ops alert fires (once per
# outage streak; resets on the next successful tick).
_TICK_FAILURE_ALERT_THRESHOLD = 3


def _bool_setting(settings: dict[str, Any], key: str, default: bool) -> bool:
    value = settings.get(key)
    if value is None:
        return default
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "on"}
    return bool(value)


def _int_setting(
    settings: dict[str, Any], key: str, default: int, minimum: int, maximum: int
) -> int:
    try:
        value = int(str(settings.get(key, default)))
    except (TypeError, ValueError):
        return default
    return max(minimum, min(maximum, value))


class _ReminderConfig:
    """Per-tenant reminder cadence resolved from the settings dict."""

    def __init__(self, settings: dict[str, Any] | None) -> None:
        s = settings or {}
        self.quote_enabled = _bool_setting(s, "quote_reminders_enabled", True)
        self.quote_max = _int_setting(s, "quote_reminder_max", 3, 1, 10)
        self.quote_interval_days = _int_setting(s, "quote_reminder_interval_days", 3, 1, 90)
        self.invoice_enabled = _bool_setting(s, "invoice_reminders_enabled", True)
        self.invoice_interval_days = _int_setting(s, "invoice_reminder_interval_days", 7, 1, 90)


async def _reminder_state(
    db: AsyncSession, entity_type: str, entity_id: UUID
) -> tuple[int, datetime | None]:
    """Return (reminders sent so far, timestamp of the most recent one)."""
    count, last_sent = (
        await db.execute(
            select(func.count(Reminder.id), func.max(Reminder.created_at)).where(
                Reminder.entity_type == entity_type,
                Reminder.entity_id == entity_id,
            )
        )
    ).one()
    return count or 0, last_sent


def _chase_preferences(contact: Contact | None) -> dict[str, Any]:
    """The contact's reminder-preference overrides ({} = tenant defaults)."""
    if contact is None or not isinstance(contact.reminder_preferences, dict):
        return {}
    return contact.reminder_preferences


def _chase_enabled(contact: Contact | None, kind: str) -> bool:
    """Per-customer chase switch; missing/None preference = tenant default (on)."""
    value = _chase_preferences(contact).get(f"{kind}_chase_enabled")
    return True if value is None else bool(value)


def _contact_max_reminders(contact: Contact | None) -> int | None:
    """Per-customer cap on reminder count, or None when unset/invalid."""
    value = _chase_preferences(contact).get("max_reminders")
    if value is None:
        return None
    try:
        return max(1, int(str(value)))
    except (TypeError, ValueError):
        return None


async def _reminder_personal_message(
    db: AsyncSession,
    tenant: Tenant,
    contact: Contact | None,
    *,
    kind: str,
    entity_id: UUID,
    document_label: str,
    total: str,
    status_line: str,
) -> str | None:
    """Personalised AI draft for one reminder episode.

    Reuses the first successful draft cached on a prior ``Reminder`` row for
    this entity (payload key ``ai_draft``) so the copy stays consistent across
    the chase sequence and the LLM is never re-paid per episode. Otherwise
    drafts once via :func:`app.reminder_draft.draft_reminder_message`.
    Returns ``None`` whenever drafting is unavailable or rejected — the
    caller then sends the static template (fail-open).
    """
    rows = (
        (
            await db.execute(
                select(Reminder.payload)
                .where(Reminder.entity_type == kind, Reminder.entity_id == entity_id)
                .order_by(Reminder.sequence)
            )
        )
        .scalars()
        .all()
    )
    for payload in rows:
        cached = (payload or {}).get("ai_draft")
        if isinstance(cached, str) and cached.strip():
            return cached
    try:
        return await draft_reminder_message(
            db,
            tenant_id=tenant.id,
            business_name=tenant.name,
            customer_name=contact.name if contact is not None else None,
            kind=kind,
            document_label=document_label,
            total=total,
            status_line=status_line,
        )
    except Exception as exc:
        # Belt and braces: the draft helper is already fail-open, but an
        # unexpected bug there must never hold up the reminder send.
        logger.warning(
            "reminder_draft_unexpected_error",
            entity_type=kind,
            entity_id=str(entity_id),
            error_type=type(exc).__name__,
            error=str(exc)[:300],
        )
        return None


async def _document_view_url(
    db: AsyncSession, kind: str, document_id: UUID, tenant_id: UUID, contact_email: str | None
) -> str:
    """Secure web link for a customer-facing document (mytradeportal.co.uk).

    Mints a fresh DocumentAccessToken per send — tokens are hashed at rest so
    an earlier link can't be recovered; minting revokes prior links for the
    document ("newest link wins", same as the send_quote/send_invoice flow).
    """
    from app.routers.public_docs import issue_document_token, public_document_url

    raw = await issue_document_token(
        db,
        kind=kind,  # type: ignore[arg-type]
        document_id=document_id,
        tenant_id=tenant_id,
        contact_email=contact_email,
    )
    return public_document_url(kind, raw)  # type: ignore[arg-type]


async def _process_quote_reminders(
    db: AsyncSession, tenant: Tenant, config: _ReminderConfig, now: datetime
) -> int:
    """Send due quote reminders for one tenant. Returns the number sent."""
    if not config.quote_enabled:
        return 0
    sent = 0
    interval = timedelta(days=config.quote_interval_days)
    quotes = (
        (
            await db.execute(
                select(Quote).where(
                    Quote.tenant_id == tenant.id,
                    Quote.status == "sent",
                    Quote.sent_at.isnot(None),
                )
            )
        )
        .scalars()
        .all()
    )
    for quote in quotes:
        # An expired quote should not be chased further.
        if quote.valid_until is not None and quote.valid_until < now:
            continue

        contact = await db.get(Contact, quote.contact_id)
        # Per-customer overrides (F2): a contact can opt out of quote chases
        # and/or cap the number of reminders below the tenant cadence.
        if not _chase_enabled(contact, "quote"):
            continue
        effective_max = config.quote_max
        contact_max = _contact_max_reminders(contact)
        if contact_max is not None:
            effective_max = min(effective_max, contact_max)

        count, last_sent = await _reminder_state(db, "quote", quote.id)
        if count >= effective_max:
            continue
        anchor = last_sent or quote.sent_at
        if anchor is None or now - anchor < interval:
            continue

        # Magic portal link when the contact has a customer account. When one
        # is sent we skip minting a fresh document token — minting revokes the
        # view link emailed at send time for no benefit.
        portal_url = await resolve_customer_magic_link(db, tenant, contact, f"/quotes/{quote.id}")
        view_url = (
            None
            if portal_url is not None
            else await _document_view_url(
                db, "quote", quote.id, tenant.id, contact.email if contact else None
            )
        )
        sent_days = (now - quote.sent_at).days if quote.sent_at is not None else 0
        personal_message = await _reminder_personal_message(
            db,
            tenant,
            contact,
            kind="quote",
            entity_id=quote.id,
            document_label=quote.title,
            total=f"£{quote.total}",
            status_line=f"sent {sent_days} day(s) ago and not yet accepted",
        )
        subject, html, text = quote_reminder_template(
            customer_name=contact.name.split()[0]
            if contact is not None and contact.name
            else "there",
            business_name=tenant.name,
            quote_title=quote.title,
            quote_total=f"£{quote.total}",
            view_url=view_url,
            portal_url=portal_url,
            personal_message=personal_message,
            brand_color=tenant.primary_color,
        )
        delivered = await send_customer_email(
            db,
            tenant_id=tenant.id,
            contact_id=contact.id if contact is not None else None,
            purpose="quote reminder",
            to_email=contact.email if contact is not None else None,
            subject=subject,
            html_body=html,
            text_body=text,
            event="quote_reminder",
            template="quote_reminder",
            from_name=tenant.name,
            reply_to=tenant_reply_to(tenant, quote_id=str(quote.id)),
            context={"quote_id": str(quote.id), "tenant_id": str(tenant.id)},
        )
        if not delivered:
            # Not recorded as a reminder: a customer we could not reach must
            # not burn one of their chase slots. send_customer_email already
            # logged the skip/failure loudly.
            continue

        sequence = count + 1
        reminder_payload: dict[str, Any] = {
            "quote_id": str(quote.id),
            "total": str(quote.total),
        }
        if personal_message:
            # Cache the draft on the row so retries/replays and later episodes
            # of this chase reuse the same copy without re-paying the LLM.
            reminder_payload["ai_draft"] = personal_message
        db.add(
            Reminder(
                tenant_id=tenant.id,
                entity_type="quote",
                entity_id=quote.id,
                channel="email",
                sequence=sequence,
                payload=reminder_payload,
            )
        )
        await notify_staff(
            db,
            tenant.id,
            kind="quote_reminder_sent",
            title="Quote reminder sent",
            body=f"Reminder {sequence} of {effective_max} emailed to "
            f"{contact.name if contact is not None else 'the customer'} for '{quote.title}'.",
            link=f"/quotes/{quote.id}",
        )
        await write_audit_log(
            db,
            tenant_id=tenant.id,
            actor=None,
            action=Actions.QUOTE_REMINDER_SENT,
            entity_type="quote",
            entity_id=quote.id,
            payload={"sequence": sequence, "max": effective_max},
        )
        sent += 1
    return sent


async def _process_invoice_reminders(
    db: AsyncSession, tenant: Tenant, config: _ReminderConfig, now: datetime
) -> int:
    """Send due invoice reminders for one tenant. Returns the number sent."""
    if not config.invoice_enabled:
        return 0
    sent = 0
    interval = timedelta(days=config.invoice_interval_days)
    invoices = (
        (
            await db.execute(
                select(Invoice).where(
                    Invoice.tenant_id == tenant.id,
                    Invoice.status == "sent",
                )
            )
        )
        .scalars()
        .all()
    )
    for invoice in invoices:
        contact = await db.get(Contact, invoice.contact_id)
        # Per-customer overrides (F2): opt out of invoice chases and/or cap
        # the recurrence count below the (unbounded) tenant cadence.
        if not _chase_enabled(contact, "invoice"):
            continue
        contact_max = _contact_max_reminders(contact)

        count, last_sent = await _reminder_state(db, "invoice", invoice.id)
        if contact_max is not None and count >= contact_max:
            continue
        # First reminder fires one interval after the due date (falling back
        # to the issue date when no due date was set); subsequent ones recur
        # every interval after the previous reminder, indefinitely.
        anchor = last_sent or invoice.due_date or invoice.issue_date
        if anchor is None or now - anchor < interval:
            continue

        sequence = count + 1
        # Same magic-link rule as quote reminders: a portal sign-in link
        # replaces the document token so the emailed view link stays valid.
        portal_url = await resolve_customer_magic_link(
            db, tenant, contact, f"/invoices/{invoice.id}"
        )
        view_url = (
            None
            if portal_url is not None
            else await _document_view_url(
                db, "invoice", invoice.id, tenant.id, contact.email if contact else None
            )
        )
        if invoice.due_date is not None:
            overdue_days = max(0, (now.date() - invoice.due_date.date()).days)
            status_line = f"due {overdue_days} day(s) ago and still unpaid"
        elif invoice.issue_date is not None:
            issued_days = max(0, (now.date() - invoice.issue_date.date()).days)
            status_line = f"issued {issued_days} day(s) ago and still unpaid"
        else:
            status_line = "still unpaid"
        personal_message = await _reminder_personal_message(
            db,
            tenant,
            contact,
            kind="invoice",
            entity_id=invoice.id,
            document_label=invoice.invoice_number,
            total=f"£{invoice.total}",
            status_line=status_line,
        )
        subject, html, text = invoice_reminder_template(
            customer_name=contact.name.split()[0]
            if contact is not None and contact.name
            else "there",
            business_name=tenant.name,
            invoice_number=invoice.invoice_number,
            invoice_total=f"£{invoice.total}",
            payment_details=tenant_payment_details(
                tenant.settings, reference=invoice.invoice_number
            ),
            view_url=view_url,
            portal_url=portal_url,
            personal_message=personal_message,
            brand_color=tenant.primary_color,
        )
        delivered = await send_customer_email(
            db,
            tenant_id=tenant.id,
            contact_id=contact.id if contact is not None else None,
            purpose="invoice reminder",
            to_email=contact.email if contact is not None else None,
            subject=subject,
            html_body=html,
            text_body=text,
            event="invoice_reminder",
            template="invoice_reminder",
            from_name=tenant.name,
            reply_to=tenant_reply_to(tenant, invoice_id=str(invoice.id)),
            context={"invoice_id": str(invoice.id), "tenant_id": str(tenant.id)},
        )
        if not delivered:
            continue

        reminder_payload: dict[str, Any] = {
            "invoice_id": str(invoice.id),
            "invoice_number": invoice.invoice_number,
            "total": str(invoice.total),
        }
        if personal_message:
            reminder_payload["ai_draft"] = personal_message
        db.add(
            Reminder(
                tenant_id=tenant.id,
                entity_type="invoice",
                entity_id=invoice.id,
                channel="email",
                sequence=sequence,
                payload=reminder_payload,
            )
        )
        await notify_staff(
            db,
            tenant.id,
            kind="invoice_reminder_sent",
            title="Invoice reminder sent",
            body=f"Payment reminder {sequence} emailed to "
            f"{contact.name if contact is not None else 'the customer'} for invoice "
            f"{invoice.invoice_number} (£{invoice.total}).",
            link=f"/invoices/{invoice.id}",
        )
        await write_audit_log(
            db,
            tenant_id=tenant.id,
            actor=None,
            action=Actions.INVOICE_REMINDER_SENT,
            entity_type="invoice",
            entity_id=invoice.id,
            payload={"sequence": sequence},
        )
        sent += 1
    return sent


async def _process_tenant(db: AsyncSession, tenant: Tenant, now: datetime) -> dict[str, int]:
    """Process one tenant inside a lock-guarded transaction."""
    locked = (
        await db.execute(
            text("SELECT pg_try_advisory_xact_lock(:namespace, hashtext(:key))"),
            {"namespace": _LOCK_NAMESPACE, "key": f"reminders:{tenant.id}"},
        )
    ).scalar()
    if not locked:
        logger.info("reminder_tenant_locked_elsewhere", tenant_id=str(tenant.id))
        return {
            "quote_reminders": 0,
            "invoice_reminders": 0,
            "dunning_reminders": 0,
            "appointment_customer_sms": 0,
            "appointment_staff_sms": 0,
            "appointment_email_fallbacks": 0,
            "skipped_locked": 1,
        }

    await set_tenant_in_session(db, tenant.id)
    config = _ReminderConfig(tenant.settings)
    quote_sent = await _process_quote_reminders(db, tenant, config, now)
    invoice_sent = await _process_invoice_reminders(db, tenant, config, now)
    dunning_sent = await run_dunning_followups(db, tenant, now)
    appointment_counts = await process_appointment_reminders(db, tenant, now)
    await db.commit()
    return {
        "quote_reminders": quote_sent,
        "invoice_reminders": invoice_sent,
        "dunning_reminders": dunning_sent,
        "appointment_customer_sms": appointment_counts["customer_sms"],
        "appointment_staff_sms": appointment_counts["staff_sms"],
        "appointment_email_fallbacks": appointment_counts["email_fallbacks"],
        "skipped_locked": 0,
    }


async def _run_tick(db: AsyncSession, now: datetime) -> dict[str, int]:
    summary = {
        "tenants": 0,
        "quote_reminders": 0,
        "invoice_reminders": 0,
        "dunning_reminders": 0,
        "appointment_customer_sms": 0,
        "appointment_staff_sms": 0,
        "appointment_email_fallbacks": 0,
        "skipped_locked": 0,
        "errors": 0,
    }
    tenants = (await db.execute(select(Tenant).where(Tenant.is_active.is_(True)))).scalars().all()
    for tenant in tenants:
        summary["tenants"] += 1
        try:
            result = await _process_tenant(db, tenant, now)
        except Exception as exc:
            # A broken tenant (bad settings shape, transient DB error) must
            # not stop the sweep for everyone else.
            await db.rollback()
            summary["errors"] += 1
            logger.error(
                "reminder_tenant_failed",
                tenant_id=str(tenant.id),
                error_type=type(exc).__name__,
                error=str(exc)[:300],
            )
            continue
        summary["quote_reminders"] += result["quote_reminders"]
        summary["invoice_reminders"] += result["invoice_reminders"]
        summary["dunning_reminders"] += result["dunning_reminders"]
        summary["appointment_customer_sms"] += result["appointment_customer_sms"]
        summary["appointment_staff_sms"] += result["appointment_staff_sms"]
        summary["appointment_email_fallbacks"] += result["appointment_email_fallbacks"]
        summary["skipped_locked"] += result["skipped_locked"]
    return summary


async def run_reminder_tick(
    db: AsyncSession | None = None, now: datetime | None = None
) -> dict[str, int]:
    """Run one reminder sweep across all active tenants.

    Also sweeps lapsed trials (``trialing`` → ``trial_expired``) so the stored
    subscription status matches what the paywall gate already enforces. The
    sweep runs in its own session on the production path so a broken tenant's
    rollback can never undo it; with an injected ``db`` it joins the caller's
    transaction (test isolation).

    ``db`` is injectable for tests (which run inside a rolled-back outer
    transaction the default session factory cannot see); production callers
    get a fresh session. Returns a summary dict for logging.
    """
    from app.trial import expire_lapsed_trials, send_pending_trial_expiry_emails

    now = now or datetime.utcnow()
    if db is not None:
        expired = await expire_lapsed_trials(db, now)
        trial_emails = await send_pending_trial_expiry_emails(db, now)
        summary = await _run_tick(db, now)
    else:
        async with AsyncSessionLocal() as session:
            expired = await expire_lapsed_trials(session, now)
            trial_emails = await send_pending_trial_expiry_emails(session, now)
            await session.commit()
        async with AsyncSessionLocal() as session:
            summary = await _run_tick(session, now)
    summary["trials_expired"] = expired
    summary.update(trial_emails)
    return summary


async def reminder_loop(stop: asyncio.Event) -> None:
    """Scheduler task body: sweep once per ``REMINDER_TICK_SECONDS``.

    The first sweep runs one full interval after startup so a fresh deploy
    never immediately emails customers. The task never raises — sweep
    failures are logged and the loop continues. The ``reminder_tick_complete``
    log line doubles as the scheduler heartbeat; consecutive tick failures
    past ``_TICK_FAILURE_ALERT_THRESHOLD`` fire one ops alert per outage
    streak (reset on the next successful tick).
    """
    from app.alerting import send_alert

    logger.info("reminder_scheduler_started", tick_seconds=REMINDER_TICK_SECONDS)
    consecutive_failures = 0
    failure_alert_sent = False
    while not stop.is_set():
        try:
            await asyncio.wait_for(stop.wait(), timeout=REMINDER_TICK_SECONDS)
            break
        except TimeoutError:
            pass
        try:
            summary = await run_reminder_tick()
            logger.info("reminder_tick_complete", **summary)
            consecutive_failures = 0
            failure_alert_sent = False
        except Exception as exc:
            consecutive_failures += 1
            logger.error(
                "reminder_tick_failed",
                error_type=type(exc).__name__,
                error=str(exc)[:300],
                consecutive_failures=consecutive_failures,
            )
            if consecutive_failures >= _TICK_FAILURE_ALERT_THRESHOLD and not failure_alert_sent:
                failure_alert_sent = True
                await send_alert(
                    "Reminder scheduler tick failing",
                    f"The reminder/trial-expiry sweep has failed "
                    f"{consecutive_failures} times in a row "
                    f"(latest: {type(exc).__name__}: {str(exc)[:200]}). "
                    "Quote/invoice reminders and trial expiry are not running.",
                )
    logger.info("reminder_scheduler_stopped")


# ---------------------------------------------------------------------------
# W1-C NIGHTLY AI ROLLUP + ALERTS
#
# A second asyncio loop (``rollup_loop``) started from the lifespan next to
# ``reminder_loop``. Once per UTC day (default 02:30) it:
#
# 1. Re-folds the previous UTC day from ``ai_call_events`` into
#    ``ai_rollup_user_day`` (tenant/user/feature), ``ai_rollup_feature_day``
#    (platform-wide) and ``ai_rollup_org_day`` (tenant totals across all
#    features, incl. p99 + active-user counts for the staff ops leaderboard).
#    The fold deletes and re-inserts that day's rows inside
#    a global advisory lock, so it is idempotent and safe to re-run.
# 2. Refreshes the USD→GBP rate when the newest ``fx_rates`` row is older
#    than ``FX_REFRESH_MAX_AGE_DAYS`` (weekly cadence; failures keep the
#    last-known rate).
# 3. Fires budget alerts (50/80/100% of ``AI_MONTHLY_BUDGET_GBP``, each once
#    per month), anomaly alerts (daily cost > 3x trailing-7-day mean;
#    daily latency p95 > 2x trailing-7-day p95, each once per day), and
#    fair-use alerts (an org's current-month AI action count reaches
#    ``AI_FAIR_USE_MONTHLY_THRESHOLD``, once per org per month — internal ops
#    only, never customer-visible), all deduped via the ``ai_alert_state``
#    table. On the first tick of a new month it also reconciles the month
#    that just closed: estimated rollup spend vs ``AI_MONTHLY_INVOICE_USD``
#    (provider invoice), alerting once per month when |variance| > 10% (#60).
#    An unhandled exception in the pass itself fires a once-per-day
#    ``rollup_failed`` alert and the loop keeps its schedule.
#
# The loop never raises; per-step failures are logged and the next step still
# runs (alerts must not be lost because the FX endpoint is down).
# ---------------------------------------------------------------------------

# Advisory-lock namespace for the rollup job (distinct from the reminder
# scheduler's 727). One global lock covers the whole fold: there is exactly
# one (date) target per run, so per-tenant locking buys nothing here.
_ROLLUP_LOCK_NAMESPACE = 728

_OUTCOME_FEATURE = "outcome"
_QUOTE_SENT_OUTCOME = "quote_sent"

# Monthly budget thresholds, checked in ascending order; each fires once per
# month via ai_alert_state.
_BUDGET_THRESHOLDS: tuple[tuple[str, Decimal], ...] = (
    ("budget_50", Decimal("0.50")),
    ("budget_80", Decimal("0.80")),
    ("budget_100", Decimal("1.00")),
)

_COST_SPIKE_FACTOR = Decimal("3")
_LATENCY_SPIKE_FACTOR = 2.0
# |variance| above this percent between the platform-estimated month and the
# provider invoice fires one cost-drift alert per month (#60).
_COST_DRIFT_THRESHOLD_PCT = Decimal("10")
# Require at least this many trailing days of data before anomaly detection
# fires, so a quiet first week does not page anyone.
_ANOMALY_MIN_TRAILING_DAYS = 3


class _Measures:
    """Accumulator for one rollup group (user-day, feature-day or org-day)."""

    __slots__ = (
        "cost_gbp",
        "est_cost_usd",
        "generations",
        "latencies",
        "quotes_sent",
        "retries",
        "tokens_cached",
        "tokens_input",
        "tokens_output",
        "user_ids",
    )

    def __init__(self) -> None:
        self.generations = 0
        self.retries = 0
        self.tokens_input = 0
        self.tokens_output = 0
        self.tokens_cached = 0
        self.est_cost_usd = Decimal("0")
        self.cost_gbp = Decimal("0")
        self.latencies: list[float] = []
        self.quotes_sent = 0
        # Distinct non-NULL user ids behind spend events (org-day fold only).
        self.user_ids: set[UUID] = set()

    def add(self, event: AiCallEvent) -> None:
        if event.feature == _OUTCOME_FEATURE:
            if (event.raw_payload or {}).get("outcome") == _QUOTE_SENT_OUTCOME:
                self.quotes_sent += 1
            return
        if event.status == "success":
            self.generations += 1
        else:
            self.retries += 1
        self.tokens_input += event.gen_ai_usage_input_tokens or 0
        self.tokens_output += event.gen_ai_usage_output_tokens or 0
        self.tokens_cached += event.gen_ai_usage_cached_input_tokens or 0
        self.est_cost_usd += event.est_cost_usd or Decimal("0")
        self.cost_gbp += event.cost_gbp or Decimal("0")
        if event.latency_seconds is not None:
            self.latencies.append(event.latency_seconds)
        if event.user_id is not None:
            self.user_ids.add(event.user_id)


def _percentile(sorted_values: list[float], pct: int) -> float | None:
    """Nearest-rank percentile of an ascending-sorted list (None when empty)."""
    if not sorted_values:
        return None
    index = max(0, math.ceil(pct / 100 * len(sorted_values)) - 1)
    return sorted_values[index]


def _mean_decimal(values: list[Decimal]) -> Decimal:
    """Arithmetic mean of a non-empty Decimal list."""
    return sum(values, Decimal("0")) / Decimal(len(values))


def fold_events(events: list[AiCallEvent]) -> dict[tuple[Any, ...], _Measures]:
    """Group raw events into rollup measures keyed by (tenant_id, user_id, feature).

    Pure function over already-fetched events so the fold math is unit-testable
    without a database. Events with ``tenant_id=None`` (demo/embedding) are
    excluded — they are platform-rollups-only and land in
    :func:`fold_events_platform` instead.
    """
    groups: dict[tuple[Any, ...], _Measures] = {}
    for event in events:
        if event.tenant_id is None:
            continue
        key = (event.tenant_id, event.user_id, event.feature)
        groups.setdefault(key, _Measures()).add(event)
    return groups


def fold_events_platform(events: list[AiCallEvent]) -> dict[str, _Measures]:
    """Group raw events into platform-wide measures keyed by feature."""
    groups: dict[str, _Measures] = {}
    for event in events:
        groups.setdefault(event.feature, _Measures()).add(event)
    return groups


def fold_events_org(events: list[AiCallEvent]) -> dict[UUID, _Measures]:
    """Group raw events into per-tenant measures keyed by tenant_id.

    One group per org per day (all features combined) — the staff ops
    leaderboard granularity. Events with ``tenant_id=None`` (demo/embedding)
    carry no org attribution and are excluded.
    """
    groups: dict[UUID, _Measures] = {}
    for event in events:
        if event.tenant_id is None:
            continue
        groups.setdefault(event.tenant_id, _Measures()).add(event)
    return groups


async def _table_exists(db: AsyncSession, table_name: str) -> bool:
    """True when ``table_name`` exists in the public schema.

    Used to fold ``ai_draft_feedback`` defensively: that table is built by a
    concurrent workstream, so the rollup must work whether or not it has
    landed yet.
    """
    result = await db.scalar(select(func.to_regclass(f"public.{table_name}")))
    return result is not None


async def _load_keep_rates(
    db: AsyncSession, day_start: datetime, day_end: datetime
) -> tuple[dict[tuple[Any, ...], Decimal], dict[str, Decimal], dict[UUID, Decimal]]:
    """Average keep_rate per group from ai_draft_feedback, when that table exists.

    Feedback rows are attributed to the tenant/user/feature of the generation
    event they reference (``generation_event_id`` → ``ai_call_events``). Raw
    SQL because the ORM model lives in a different workstream's tree.
    Returns (user_day_rates, feature_day_rates, org_day_rates); all empty when
    the table is absent.
    """
    if not await _table_exists(db, "ai_draft_feedback"):
        return {}, {}, {}
    rows = (
        await db.execute(
            text(
                "SELECT e.tenant_id, e.user_id, e.feature, AVG(f.keep_rate) "
                "FROM ai_draft_feedback f "
                "JOIN ai_call_events e ON e.id = f.generation_event_id "
                "WHERE f.created_at >= :start AND f.created_at < :end "
                "GROUP BY e.tenant_id, e.user_id, e.feature"
            ),
            {"start": day_start, "end": day_end},
        )
    ).all()
    user_day: dict[tuple[Any, ...], Decimal] = {}
    feature_day: dict[str, list[Decimal]] = {}
    for tenant_id, user_id, feature, avg_keep in rows:
        if avg_keep is None:
            continue
        rate = Decimal(str(avg_keep)).quantize(Decimal("0.001"))
        if tenant_id is not None:
            user_day[(tenant_id, user_id, feature)] = rate
        feature_day.setdefault(feature, []).append(rate)
    feature_rates = {
        feature: _mean_decimal(rates).quantize(Decimal("0.001"))
        for feature, rates in feature_day.items()
    }
    # Org-day rates: a separate tenant-only grouping — averaging the
    # per-user rates above would weight a 1-draft user like a 20-draft user.
    org_rows = (
        await db.execute(
            text(
                "SELECT e.tenant_id, AVG(f.keep_rate) "
                "FROM ai_draft_feedback f "
                "JOIN ai_call_events e ON e.id = f.generation_event_id "
                "WHERE f.created_at >= :start AND f.created_at < :end "
                "AND e.tenant_id IS NOT NULL "
                "GROUP BY e.tenant_id"
            ),
            {"start": day_start, "end": day_end},
        )
    ).all()
    org_rates = {
        tenant_id: Decimal(str(avg_keep)).quantize(Decimal("0.001"))
        for tenant_id, avg_keep in org_rows
        if avg_keep is not None
    }
    return user_day, feature_rates, org_rates


async def _events_for_day(
    db: AsyncSession, day_start: datetime, day_end: datetime
) -> list[AiCallEvent]:
    return list(
        (
            await db.execute(
                select(AiCallEvent).where(
                    AiCallEvent.created_at >= day_start,
                    AiCallEvent.created_at < day_end,
                )
            )
        )
        .scalars()
        .all()
    )


def _user_day_row(
    day: date, key: tuple[Any, ...], measures: _Measures, keep_rates: dict[tuple[Any, ...], Decimal]
) -> AiRollupUserDay:
    tenant_id, user_id, feature = key
    ordered = sorted(measures.latencies)
    return AiRollupUserDay(
        date=day,
        tenant_id=tenant_id,
        user_id=user_id,
        feature=feature,
        generations=measures.generations,
        retries=measures.retries,
        tokens_input=measures.tokens_input,
        tokens_output=measures.tokens_output,
        tokens_cached=measures.tokens_cached,
        est_cost_usd=measures.est_cost_usd.quantize(Decimal("0.000001")),
        cost_gbp=measures.cost_gbp.quantize(Decimal("0.0001")),
        latency_p50=_percentile(ordered, 50),
        latency_p95=_percentile(ordered, 95),
        avg_keep_rate=keep_rates.get(key),
        quotes_sent=measures.quotes_sent,
    )


def _feature_day_row(
    day: date, feature: str, measures: _Measures, keep_rates: dict[str, Decimal]
) -> AiRollupFeatureDay:
    ordered = sorted(measures.latencies)
    return AiRollupFeatureDay(
        date=day,
        feature=feature,
        generations=measures.generations,
        retries=measures.retries,
        tokens_input=measures.tokens_input,
        tokens_output=measures.tokens_output,
        tokens_cached=measures.tokens_cached,
        est_cost_usd=measures.est_cost_usd.quantize(Decimal("0.000001")),
        cost_gbp=measures.cost_gbp.quantize(Decimal("0.0001")),
        latency_p50=_percentile(ordered, 50),
        latency_p95=_percentile(ordered, 95),
        avg_keep_rate=keep_rates.get(feature),
        quotes_sent=measures.quotes_sent,
    )


def _org_day_row(
    day: date, tenant_id: UUID, measures: _Measures, keep_rates: dict[UUID, Decimal]
) -> AiRollupOrgDay:
    ordered = sorted(measures.latencies)
    return AiRollupOrgDay(
        date=day,
        tenant_id=tenant_id,
        users_active=len(measures.user_ids),
        generations=measures.generations,
        retries=measures.retries,
        tokens_input=measures.tokens_input,
        tokens_output=measures.tokens_output,
        tokens_cached=measures.tokens_cached,
        est_cost_usd=measures.est_cost_usd.quantize(Decimal("0.000001")),
        cost_gbp=measures.cost_gbp.quantize(Decimal("0.0001")),
        latency_p50=_percentile(ordered, 50),
        latency_p95=_percentile(ordered, 95),
        latency_p99=_percentile(ordered, 99),
        avg_keep_rate=keep_rates.get(tenant_id),
        quotes_sent=measures.quotes_sent,
    )


async def run_rollup_for_day(db: AsyncSession, day: date) -> dict[str, int]:
    """Idempotently re-fold one UTC day of ai_call_events into all rollup tables.

    Takes the global rollup advisory lock for the transaction; a concurrent
    replica folds nothing and reports ``locked=1``. Deletes + re-inserts the
    day's rows so re-runs converge to the same state.
    """
    locked = (
        await db.execute(
            text("SELECT pg_try_advisory_xact_lock(:namespace, hashtext(:key))"),
            {"namespace": _ROLLUP_LOCK_NAMESPACE, "key": "ai_rollup"},
        )
    ).scalar()
    if not locked:
        logger.info("rollup_locked_elsewhere", date=str(day))
        return {"user_day_rows": 0, "feature_day_rows": 0, "org_day_rows": 0, "locked": 1}

    day_start = datetime(day.year, day.month, day.day)
    day_end = day_start + timedelta(days=1)
    events = await _events_for_day(db, day_start, day_end)
    user_keep_rates, feature_keep_rates, org_keep_rates = await _load_keep_rates(
        db, day_start, day_end
    )

    await db.execute(delete(AiRollupUserDay).where(AiRollupUserDay.date == day))
    await db.execute(delete(AiRollupFeatureDay).where(AiRollupFeatureDay.date == day))
    await db.execute(delete(AiRollupOrgDay).where(AiRollupOrgDay.date == day))

    user_rows = [
        _user_day_row(day, key, measures, user_keep_rates)
        for key, measures in fold_events(events).items()
    ]
    feature_rows = [
        _feature_day_row(day, feature, measures, feature_keep_rates)
        for feature, measures in fold_events_platform(events).items()
    ]
    org_rows = [
        _org_day_row(day, tenant_id, measures, org_keep_rates)
        for tenant_id, measures in fold_events_org(events).items()
    ]
    db.add_all(user_rows)
    db.add_all(feature_rows)
    db.add_all(org_rows)
    await db.commit()
    return {
        "user_day_rows": len(user_rows),
        "feature_day_rows": len(feature_rows),
        "org_day_rows": len(org_rows),
        "locked": 0,
    }


async def _maybe_refresh_fx(db: AsyncSession, today: date) -> str:
    """Refresh USD→GBP when the newest stored rate is stale. Never raises."""
    latest = await db.scalar(select(FxRate).order_by(FxRate.rate_date.desc()).limit(1))
    if latest is not None and (today - latest.rate_date).days < FX_REFRESH_MAX_AGE_DAYS:
        return "fresh"
    rate = await fetch_usd_gbp_rate()
    if rate is None:
        logger.warning("fx_refresh_skipped", reason="fetch_failed_keeping_last_known")
        return "fetch_failed"
    await store_fx_rate(db, today, Decimal(str(rate)))
    await db.commit()
    logger.info("fx_rate_refreshed", rate_date=str(today), usd_gbp=rate)
    return "refreshed"


async def _fire_alert_once(
    db: AsyncSession, period: str, threshold: str, subject: str, body: str
) -> bool:
    """Dispatch an alert unless (period, threshold) already fired. Returns fired?."""
    existing = await db.scalar(
        select(AiAlertState).where(
            AiAlertState.period == period, AiAlertState.threshold == threshold
        )
    )
    if existing is not None:
        return False
    db.add(
        AiAlertState(period=period, threshold=threshold, payload={"subject": subject, "body": body})
    )
    await db.commit()
    channels = await send_alert(subject, body)
    logger.info("ai_alert_fired", period=period, threshold=threshold, channels=channels)
    return True


async def _check_budget_alerts(db: AsyncSession, day: date) -> list[str]:
    """Fire 50/80/100% monthly-budget alerts against feature-day rollups."""
    if not AI_MONTHLY_BUDGET_GBP:
        return []
    try:
        budget = Decimal(AI_MONTHLY_BUDGET_GBP)
    except Exception:
        logger.warning("ai_budget_invalid", value=AI_MONTHLY_BUDGET_GBP)
        return []
    if budget <= 0:
        return []
    month_start = date(day.year, day.month, 1)
    month_end = date(day.year + (day.month == 12), day.month % 12 + 1, 1)
    spent = await db.scalar(
        select(func.coalesce(func.sum(AiRollupFeatureDay.cost_gbp), 0)).where(
            AiRollupFeatureDay.date >= month_start,
            AiRollupFeatureDay.date < month_end,
        )
    )
    spent_gbp = Decimal(str(spent or 0))
    period = f"{day.year:04d}-{day.month:02d}"
    fired: list[str] = []
    for threshold_name, fraction in _BUDGET_THRESHOLDS:
        if spent_gbp < budget * fraction:
            break
        subject = f"AI spend {fraction * 100:.0f}% of monthly budget ({period})"
        body = (
            f"Platform AI spend for {period} is £{spent_gbp:.2f} — "
            f"{fraction * 100:.0f}% of the £{budget:.2f} monthly budget."
        )
        if await _fire_alert_once(db, period, threshold_name, subject, body):
            fired.append(threshold_name)
    return fired


async def _daily_platform_latency_p95(
    db: AsyncSession, start: date, end: date
) -> dict[date, float]:
    """Per-day platform latency p95 over non-outcome events in [start, end)."""
    rows = (
        await db.execute(
            select(AiCallEvent.created_at, AiCallEvent.latency_seconds).where(
                AiCallEvent.created_at >= datetime(start.year, start.month, start.day),
                AiCallEvent.created_at < datetime(end.year, end.month, end.day),
                AiCallEvent.feature != _OUTCOME_FEATURE,
                AiCallEvent.latency_seconds.isnot(None),
            )
        )
    ).all()
    by_day: dict[date, list[float]] = {}
    for created_at, latency in rows:
        by_day.setdefault(created_at.date(), []).append(latency)
    result: dict[date, float] = {}
    for day, latencies in by_day.items():
        p95 = _percentile(sorted(latencies), 95)
        if p95 is not None:
            result[day] = p95
    return result


async def _check_anomaly_alerts(db: AsyncSession, day: date) -> list[str]:
    """Fire daily cost/latency anomaly alerts vs the trailing 7 days."""
    fired: list[str] = []
    period = day.isoformat()
    trailing_start = day - timedelta(days=7)

    cost_rows = (
        await db.execute(
            select(AiRollupFeatureDay.date, func.sum(AiRollupFeatureDay.cost_gbp))
            .where(
                AiRollupFeatureDay.date >= trailing_start,
                AiRollupFeatureDay.date <= day,
            )
            .group_by(AiRollupFeatureDay.date)
        )
    ).all()
    daily_cost = {row_date: Decimal(str(total)) for row_date, total in cost_rows}
    trailing_costs = [total for row_date, total in daily_cost.items() if row_date < day]
    today_cost = daily_cost.get(day, Decimal("0"))
    if len(trailing_costs) >= _ANOMALY_MIN_TRAILING_DAYS:
        mean_cost = _mean_decimal(trailing_costs)
        if mean_cost > 0 and today_cost > mean_cost * _COST_SPIKE_FACTOR:
            subject = f"AI daily cost spike ({period})"
            body = (
                f"Platform AI spend on {period} was £{today_cost:.2f} — more than "
                f"{_COST_SPIKE_FACTOR}x the trailing-7-day mean of £{mean_cost:.2f}."
            )
            if await _fire_alert_once(db, period, "cost_spike", subject, body):
                fired.append("cost_spike")

    latency_end = day + timedelta(days=1)
    daily_p95 = await _daily_platform_latency_p95(db, trailing_start, latency_end)
    trailing_p95 = [p95 for row_date, p95 in daily_p95.items() if row_date < day]
    today_p95 = daily_p95.get(day)
    if (
        today_p95 is not None
        and len(trailing_p95) >= _ANOMALY_MIN_TRAILING_DAYS
        and (mean_p95 := sum(trailing_p95) / len(trailing_p95)) > 0
        and today_p95 > mean_p95 * _LATENCY_SPIKE_FACTOR
    ):
        subject = f"AI latency p95 spike ({period})"
        body = (
            f"Platform AI latency p95 on {period} was {today_p95:.2f}s — more than "
            f"{_LATENCY_SPIKE_FACTOR}x the trailing-7-day mean of {mean_p95:.2f}s."
        )
        if await _fire_alert_once(db, period, "latency_p95_spike", subject, body):
            fired.append("latency_p95_spike")
    return fired


async def _check_fair_use_alerts(db: AsyncSession, day: date) -> list[str]:
    """Fire one internal ops alert per org per month at the fair-use cap.

    Counts each tenant's current-month ``ai_call_events`` (outcome rows
    excluded — they carry no AI spend) and alerts ops when the count reaches
    ``AI_FAIR_USE_MONTHLY_THRESHOLD``. Internal only: this must never surface
    to the customer. Deduped per (tenant, month) via ``ai_alert_state``; the
    tenant id rides in the ``threshold`` column (``fair_use:<uuid>``) so the
    ``period`` stays the shared ``YYYY-MM`` shape.
    """
    month_start = datetime(day.year, day.month, 1)
    month_end = datetime(day.year + (day.month == 12), day.month % 12 + 1, 1)
    rows = (
        await db.execute(
            select(AiCallEvent.tenant_id, func.count(func.distinct(ai_action_key())))
            .where(
                AiCallEvent.tenant_id.isnot(None),
                AiCallEvent.feature.not_in([_OUTCOME_FEATURE, "embedding"]),
                AiCallEvent.created_at >= month_start,
                AiCallEvent.created_at < month_end,
            )
            .group_by(AiCallEvent.tenant_id)
            .having(func.count(AiCallEvent.id) > 0)
        )
    ).all()
    period = f"{day.year:04d}-{day.month:02d}"
    fired: list[str] = []
    for tenant_id, action_count in rows:
        tenant = await db.get(Tenant, tenant_id)
        if tenant is None:
            continue
        threshold = await monthly_fair_use_threshold(tenant, db)
        if action_count < threshold:
            continue
        subject = f"AI fair-use threshold reached by tenant ({period})"
        body = (
            f"Tenant {tenant_id} has used {action_count} AI actions in {period}, "
            f"reaching the plan's fair-use threshold of {threshold}. "
            "Internal ops alert — review the tenant's usage; nothing is customer-visible."
        )
        if await _fire_alert_once(db, period, f"fair_use:{tenant_id}", subject, body):
            fired.append(str(tenant_id))
    return fired


async def _check_cost_drift_alerts(db: AsyncSession, day: date) -> list[str]:
    """Reconcile the just-closed month's estimated spend vs the provider invoice.

    Sums ``cost_gbp`` over ``ai_rollup_feature_day`` for the month containing
    ``day`` (the budget alert's source of truth), converts
    ``AI_MONTHLY_INVOICE_USD`` to GBP at the stored USD→GBP rate, and fires
    one alert per month when the absolute variance exceeds 10% (#60). A
    structured event is logged either way. The automatic companion to the
    manual ``scripts/reconcile_ai_costs.py`` run.

    Empty/invalid invoice = check skipped, like an unset monthly budget.
    """
    if not AI_MONTHLY_INVOICE_USD:
        return []
    try:
        invoice_usd = Decimal(AI_MONTHLY_INVOICE_USD)
    except Exception:
        logger.warning("ai_cost_drift_invoice_invalid", value=AI_MONTHLY_INVOICE_USD)
        return []
    if invoice_usd <= 0:
        return []
    month_start = date(day.year, day.month, 1)
    month_end = date(day.year + (day.month == 12), day.month % 12 + 1, 1)
    spent = await db.scalar(
        select(func.coalesce(func.sum(AiRollupFeatureDay.cost_gbp), 0)).where(
            AiRollupFeatureDay.date >= month_start,
            AiRollupFeatureDay.date < month_end,
        )
    )
    spent_gbp = Decimal(str(spent or 0))
    rate, rate_date = await get_usd_gbp_rate(db, day)
    invoice_gbp = invoice_usd * rate
    variance = (spent_gbp - invoice_gbp) / invoice_gbp * Decimal("100") if invoice_gbp > 0 else None
    period = f"{day.year:04d}-{day.month:02d}"
    drifted = variance is not None and abs(variance) > _COST_DRIFT_THRESHOLD_PCT
    logger.info(
        "ai_cost_drift_check",
        period=period,
        spent_gbp=str(spent_gbp),
        invoice_usd=str(invoice_usd),
        invoice_gbp=str(invoice_gbp),
        usd_gbp=str(rate),
        fx_rate_date=str(rate_date),
        variance_pct=str(variance) if variance is not None else None,
        drift=drifted,
    )
    if not drifted:
        return []
    assert variance is not None  # narrowed by drifted
    subject = f"AI cost drift {variance:+.1f}% ({period})"
    body = (
        f"Platform-estimated AI spend for {period} was £{spent_gbp:.2f} vs the "
        f"provider invoice of ${invoice_usd:.2f} (≈ £{invoice_gbp:.2f} at the stored "
        f"USD→GBP rate of {rate}) — a variance of {variance:+.2f}%, over the 10% "
        "threshold. Investigate pricing drift, missing models in the price list, "
        "or untracked calls."
    )
    return ["cost_drift"] if await _fire_alert_once(db, period, "cost_drift", subject, body) else []


async def _run_rollup_tick(db: AsyncSession, now: datetime) -> dict[str, Any]:
    """One nightly pass: fold yesterday, refresh FX, evaluate alerts."""
    yesterday = (now - timedelta(days=1)).date()
    summary: dict[str, Any] = {"date": yesterday.isoformat()}
    summary.update(await run_rollup_for_day(db, yesterday))
    summary["fx"] = await _maybe_refresh_fx(db, now.date())
    try:
        summary["budget_alerts"] = await _check_budget_alerts(db, yesterday)
        summary["anomaly_alerts"] = await _check_anomaly_alerts(db, yesterday)
        summary["fair_use_alerts"] = await _check_fair_use_alerts(db, yesterday)
        # The drift check reconciles the month that just closed, so it only
        # runs on the first tick of a new month (yesterday = month's last day).
        next_day = yesterday + timedelta(days=1)
        if (next_day.year, next_day.month) != (yesterday.year, yesterday.month):
            summary["cost_drift_alerts"] = await _check_cost_drift_alerts(db, yesterday)
        # AI overage billing runs once per period; it is gated by consent and
        # the AI_OVERAGE_BILLING_ENABLED switch, so it is safe to call every
        # tick (pending rows are created while billing is off).
        summary["overage_charges"] = await charge_monthly_overages(db, now)
    except Exception as exc:
        # Alert evaluation must not be lost with the fold — the rollup rows
        # are already committed; log and continue.
        await db.rollback()
        summary["alert_error"] = type(exc).__name__
        logger.error(
            "ai_alert_check_failed",
            error_type=type(exc).__name__,
            error=str(exc)[:300],
        )
    return summary


async def run_rollup_tick(
    db: AsyncSession | None = None, now: datetime | None = None
) -> dict[str, Any]:
    """Run one nightly rollup+alert pass (``db`` injectable for tests)."""
    now = now or datetime.utcnow()
    if db is not None:
        return await _run_rollup_tick(db, now)
    async with AsyncSessionLocal() as session:
        return await _run_rollup_tick(session, now)


# In-process fallback dedupe for the rollup-failure alert, used only when the
# database itself is the failure (the ai_alert_state write cannot land).
_rollup_failure_alerted_in_process: set[str] = set()


async def _alert_rollup_failure(exc: Exception, db: AsyncSession | None = None) -> None:
    """Fire a once-per-day ops alert when the nightly pass itself crashes.

    Deduped through ``ai_alert_state`` (``threshold="rollup_failed"``, period
    = today's date). When the database itself is the failure the dedupe write
    cannot land, so an in-process set bounds the blast radius to one send per
    day per replica. Never raises — the caller is the scheduler's last line
    of defence.
    """
    period = datetime.utcnow().date().isoformat()
    subject = f"AI rollup job failed ({period})"
    body = (
        f"The nightly AI rollup pass raised {type(exc).__name__}: {str(exc)[:300]}. "
        "The scheduler loop is still running and will retry on the next tick."
    )
    try:
        if db is not None:
            await _fire_alert_once(db, period, "rollup_failed", subject, body)
            return
        async with AsyncSessionLocal() as session:
            await _fire_alert_once(session, period, "rollup_failed", subject, body)
    except Exception as fallback_exc:
        if period in _rollup_failure_alerted_in_process:
            return
        _rollup_failure_alerted_in_process.add(period)
        logger.warning(
            "rollup_failure_alert_dedupe_unavailable",
            error_type=type(fallback_exc).__name__,
            error=str(fallback_exc)[:300],
        )
        await send_alert(subject, body)


async def rollup_loop(stop: asyncio.Event) -> None:
    """Scheduler task body: run the nightly pass once per UTC day.

    Ticks every ``ROLLUP_TICK_SECONDS`` but only acts once the wall clock is
    past ``ROLLUP_RUN_HOUR_UTC``:``ROLLUP_RUN_MINUTE_UTC`` (default 02:30
    UTC); a process that boots after the run time catches up the missed fold
    on its first tick. The fold itself is idempotent, so a crash between fold
    and bookkeeping is harmless. The task never raises.
    """
    logger.info(
        "rollup_scheduler_started",
        tick_seconds=ROLLUP_TICK_SECONDS,
        run_at_utc=f"{ROLLUP_RUN_HOUR_UTC:02d}:{ROLLUP_RUN_MINUTE_UTC:02d}",
    )
    last_run_date: date | None = None
    while not stop.is_set():
        try:
            await asyncio.wait_for(stop.wait(), timeout=ROLLUP_TICK_SECONDS)
            break
        except TimeoutError:
            pass
        now = datetime.utcnow()
        run_at = now.replace(
            hour=ROLLUP_RUN_HOUR_UTC,
            minute=ROLLUP_RUN_MINUTE_UTC,
            second=0,
            microsecond=0,
        )
        if now < run_at or last_run_date == now.date():
            continue
        try:
            summary = await run_rollup_tick()
            last_run_date = now.date()
            logger.info("rollup_tick_complete", **summary)
        except Exception as exc:
            logger.error(
                "rollup_tick_failed",
                error_type=type(exc).__name__,
                error=str(exc)[:300],
            )
            # The pass crashed before its own per-step guards (e.g. the fold
            # itself raised): alert ops once per day and keep the schedule.
            await _alert_rollup_failure(exc)
    logger.info("rollup_scheduler_stopped")
