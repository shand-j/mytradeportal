"""Quote endpoints."""

import asyncio
import time
from collections import Counter
from dataclasses import replace
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from io import BytesIO
from typing import Annotated, Any
from urllib.parse import parse_qs, urlparse
from uuid import UUID, uuid4

import structlog
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, status
from fastapi.responses import StreamingResponse
from fpdf import FPDF
from sqlalchemy import or_, select
from sqlalchemy import update as sa_update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.ai_quality import (
    capture_draft_feedback,
    compute_draft_quality,
    finalize_draft_feedback,
)
from app.ai_telemetry import (
    FEATURE_INTAKE_SUMMARY,
    FEATURE_MEDIA_OBSERVATION,
    FEATURE_QUOTE_DRAFT,
    FEATURE_QUOTE_REFINE,
    FEATURE_QUOTE_REFINE_RATING,
    AiCallContext,
    get_last_event_id,
    get_or_create_trace_id,
    next_attempt_no,
    record_ai_event,
    record_quote_outcome,
    set_last_event_id,
)
from app.analytics import track
from app.audit import Actions, write_audit_log
from app.calculations import (
    apply_quote_rounding,
    build_invoice_from_quote,
    calculate_quote_totals,
    tenant_vat_rate,
    vat_rate_within_tenant_limit,
)
from app.config import settings
from app.database import get_db
from app.dependencies import (
    AiAllowanceDep,
    CurrentUserDep,
    TenantDep,
    single_active_user,
    tenant_has_feature,
)
from app.dispatch import enforce_assignment_guardrails
from app.email import resolve_customer_magic_link, send_customer_email, tenant_reply_to
from app.email_templates import quote_ready as quote_ready_template
from app.limiter import limiter, tenant_key
from app.llm_privacy import direct_identifiers
from app.models import (
    BillOfQuantities,
    Communication,
    Contact,
    Event,
    Invoice,
    Job,
    MediaAsset,
    Quote,
    QuoteLineItem,
    QuoteRequest,
    Tenant,
    User,
)
from app.pdf_fonts import configure_pdf_fonts
from app.preferred_dates import parse_preferred_date
from app.push import notify_customer
from app.rag import (
    estimate_llm_cost_usd,
    generate_quote_from_prompt,
    resolve_refine_route,
    search_cost_items_with_status,
    summarise_forwarded_messages,
    validate_generated_quote,
)
from app.rag.errors import LLMProviderError, public_llm_error
from app.rag.validation import build_quote_from_validation
from app.rag.vision import (
    MAX_OBSERVED_IMAGES,
    ImageRef,
    build_data_url,
    caption_images,
)
from app.rls import set_tenant_in_session
from app.routers.files import s3_client
from app.routers.invoices import _get_invoice, generate_invoice_number
from app.routers.jobs import (
    _email_booking_confirmed,
    create_block_appointments,
    merge_contact_notes,
    plan_job_blocks,
    scheduled_spans,
)
from app.routers.public_docs import issue_document_token, public_document_url
from app.schemas import (
    ForwardedMessagesSummaryRead,
    ForwardedMessagesSummaryRequest,
    InvoiceRead,
    JobConvertRequest,
    JobRead,
    QuoteApprove,
    QuoteConvertToInvoice,
    QuoteCreate,
    QuoteGenerateAsyncResponse,
    QuoteGenerateRequest,
    QuoteRead,
    QuoteRefineRatingRequest,
    QuoteRefineRequest,
    QuoteTrainingEventRead,
    QuoteUpdate,
)
from app.trial import maybe_extend_trial
from app.work_blocks import (
    WorkBlock,
    daily_working_hours,
    resolve_estimated_hours,
)

router = APIRouter(prefix="/quotes", tags=["Quotes"])
DbDep = Annotated[AsyncSession, Depends(get_db)]
MONEY_QUANTIZE = Decimal("0.01")
logger = structlog.get_logger("api.quotes")

# Hard ceiling for the refine round-trip (catalogue retrieval + LLM generation).
# Each LLM attempt already has its own timeout, but retries stack, so without an
# overall budget a slow provider holds the request open long past the mobile
# client's patience. Exceeding it returns a retryable 503.
_REFINE_LLM_TIMEOUT_SECONDS = 120.0


async def _get_quote(db: AsyncSession, tenant_id: UUID, quote_id: UUID) -> Quote:
    await set_tenant_in_session(db, tenant_id)
    result = await db.execute(
        select(Quote)
        .options(
            selectinload(Quote.line_items),
            selectinload(Quote.contact),
            selectinload(Quote.bill_of_quantities).selectinload(BillOfQuantities.line_items),
        )
        .where(Quote.id == quote_id, Quote.tenant_id == tenant_id)
    )
    quote = result.scalar_one_or_none()
    if quote is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Quote not found")
    # Attach the tenant's daily working hours transiently so QuoteRead can
    # derive ``is_multi_day`` from ``estimated_hours`` (see the schema).
    tenant_row = await db.get(Tenant, tenant_id)
    setattr(  # noqa: B010 - mypy strict rejects assigning an undeclared attr
        quote,
        "_tenant_daily_hours",
        daily_working_hours(tenant_row.settings if tenant_row is not None else None),
    )
    return quote


# Statuses in which a quote is locked against edits (John, 2 Jan 2027:
# "lock on send but have an ability to unlock at any point"). The lock is
# derived from status; an explicit unlock is recorded in extra_data so the
# status itself (sent/approved) is never rewritten to fake editability.
LOCKED_QUOTE_STATUSES = {"sent", "approved"}


def quote_is_locked(quote: Quote) -> bool:
    if quote.status not in LOCKED_QUOTE_STATUSES:
        return False
    return not bool((quote.extra_data or {}).get("unlocked"))


def _set_quote_unlocked(quote: Quote, unlocked: bool) -> None:
    extra = {**(quote.extra_data or {})}
    if unlocked:
        extra["unlocked"] = True
        extra["unlocked_at"] = datetime.utcnow().isoformat()
    else:
        extra.pop("unlocked", None)
        extra.pop("unlocked_at", None)
    quote.extra_data = extra


async def _assert_quote_editable(db: AsyncSession, tenant_id: UUID, quote: Quote) -> None:
    """Reject edits to a locked (sent/approved, not unlocked) quote: 409."""
    if quote_is_locked(quote):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="quote_locked",
        )
    await _assert_quote_not_invoiced(db, tenant_id, quote)


async def _assert_quote_not_invoiced(db: AsyncSession, tenant_id: UUID, quote: Quote) -> None:
    """Reject edits once a sent invoice exists for the quote (409 ``quote_invoiced``).

    Draft invoices don't block — the electrician may still be fixing the quote
    that seeded them. A sent (or paid) invoice does: the quote's numbers are now
    what the customer was billed, so the quote becomes read-only.
    """
    sent_invoice_id = await db.scalar(
        select(Invoice.id).where(
            Invoice.tenant_id == tenant_id,
            Invoice.quote_id == quote.id,
            Invoice.status.in_(["sent", "paid"]),
        )
    )
    if sent_invoice_id is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="quote_invoiced",
        )


@router.get("")
async def list_quotes(tenant: TenantDep, db: DbDep) -> list[QuoteRead]:
    """List quotes for the current tenant."""
    await set_tenant_in_session(db, tenant.id)
    result = await db.execute(
        select(Quote)
        .options(
            selectinload(Quote.line_items),
            selectinload(Quote.contact),
            selectinload(Quote.bill_of_quantities).selectinload(BillOfQuantities.line_items),
        )
        .where(Quote.tenant_id == tenant.id)
        .order_by(Quote.created_at.desc())
    )
    daily_hours = daily_working_hours(tenant.settings)
    quotes = list(result.scalars().all())
    for q in quotes:
        # Transient attribute QuoteRead uses to derive ``is_multi_day``.
        setattr(q, "_tenant_daily_hours", daily_hours)  # noqa: B010 - mypy strict
    return [QuoteRead.model_validate(q) for q in quotes]


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_quote(
    data: QuoteCreate,
    tenant: TenantDep,
    current_user: CurrentUserDep,
    db: DbDep,
) -> QuoteRead:
    """Create a quote with line items."""
    await set_tenant_in_session(db, tenant.id)

    contact = await db.get(Contact, data.contact_id)
    if contact is None or contact.tenant_id != tenant.id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid contact")

    if "vat_rate" in data.model_fields_set and not vat_rate_within_tenant_limit(
        tenant, data.vat_rate
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"vat_rate {data.vat_rate} is above the tenant's registered VAT rate "
                f"({tenant_vat_rate(tenant)}); per-quote VAT overrides may only "
                "lower or remove VAT (e.g. 0 for zero-rated jobs)"
            ),
        )

    quote = Quote(
        tenant_id=tenant.id,
        contact_id=data.contact_id,
        title=data.title,
        description=data.description,
        notes=merge_contact_notes(data.notes, contact.notes),
        # QuoteCreate.vat_rate defaults to 0.20, so "not sent" is only
        # detectable via model_fields_set — otherwise non-VAT-registered
        # tenants would never fall through to their 0% rate.
        vat_rate=data.vat_rate if "vat_rate" in data.model_fields_set else tenant_vat_rate(tenant),
        valid_until=data.valid_until,
        estimated_hours=data.estimated_hours,
    )
    quote.line_items = [
        # QuoteLineItemCreate.unit is None when the client omits it; the column
        # is NOT NULL, so coalesce to the "ea" default here.
        QuoteLineItem(tenant_id=tenant.id, **{**item.model_dump(), "unit": item.unit or "ea"})
        for item in data.line_items
    ]
    calculate_quote_totals(quote)
    apply_quote_rounding(quote, tenant.settings)

    db.add(quote)
    await db.flush()
    await write_audit_log(
        db,
        tenant_id=tenant.id,
        actor=current_user,
        action=Actions.QUOTE_CREATED,
        entity_type="quote",
        entity_id=quote.id,
        payload={"title": quote.title, "total": str(quote.total)},
    )
    await track(
        "quote_created",
        tenant_id=tenant.id,
        user_id=current_user.id if current_user is not None else None,
        db=db,
        entity_type="quote",
        entity_id=quote.id,
        source="manual",
    )
    await db.commit()
    return QuoteRead.model_validate(await _get_quote(db, tenant.id, quote.id))


@router.get("/training-events")
async def list_quote_training_events(
    tenant: TenantDep,
    db: DbDep,
    limit: int = 200,
) -> list[QuoteTrainingEventRead]:
    """Export the quote-edit fine-tuning dataset for this tenant.

    Every manual edit to a quote's line items (``quote_lines_edited``) and
    every AI refine (``quote_refined``) is captured as an event row with
    before/after line-item snapshots (see ``_record_quote_training_event``).
    This endpoint is the read path for that dataset: newest first, capped by
    ``limit`` (max 1000).

    For bulk offline export (e.g. building a training set), query the
    ``events`` table directly::

        SELECT created_at, event_type, entity_id AS quote_id, payload
        FROM events
        WHERE tenant_id = :tenant_id
          AND event_type IN ('quote_lines_edited', 'quote_refined')
        ORDER BY created_at;

    ``payload.before`` / ``payload.after`` hold the line-item snapshots and
    ``payload.instructions`` the electrician's refine instructions when present.
    """
    await set_tenant_in_session(db, tenant.id)
    capped = max(1, min(limit, 1000))
    result = await db.execute(
        select(Event)
        .where(
            Event.tenant_id == tenant.id,
            Event.event_type.in_({"quote_lines_edited", "quote_refined"}),
        )
        .order_by(Event.created_at.desc())
        .limit(capped)
    )
    return [QuoteTrainingEventRead.model_validate(e) for e in result.scalars().all()]


@router.get("/{quote_id}")
async def get_quote(quote_id: UUID, tenant: TenantDep, db: DbDep) -> QuoteRead:
    """Get a single quote."""
    quote = await _get_quote(db, tenant.id, quote_id)
    return QuoteRead.model_validate(quote)


@router.patch("/{quote_id}")
async def update_quote(
    quote_id: UUID,
    data: QuoteUpdate,
    tenant: TenantDep,
    current_user: CurrentUserDep,
    db: DbDep,
) -> QuoteRead:
    """Update a quote's details, status, or line items."""
    quote = await _get_quote(db, tenant.id, quote_id)
    await _assert_quote_editable(db, tenant.id, quote)
    update_data = data.model_dump(exclude_unset=True)

    # Snapshot before mutating so the training event keeps the pre-edit state.
    lines_before = _line_items_snapshot(quote) if "line_items" in update_data else None

    totals_dirty = False
    if "vat_rate" in data.model_fields_set:
        new_rate = update_data.pop("vat_rate")
        if new_rate is None or not vat_rate_within_tenant_limit(tenant, new_rate):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"vat_rate {new_rate} is above the tenant's registered VAT rate "
                    f"({tenant_vat_rate(tenant)}); per-quote VAT overrides may only "
                    "lower or remove VAT (e.g. 0 for zero-rated jobs)"
                ),
            )
        quote.vat_rate = new_rate
        totals_dirty = True

    if "line_items" in update_data:
        new_items = update_data.pop("line_items")
        # An ``ai_generated`` flag is only honoured when the line still matches
        # an existing AI-drafted line exactly (description, quantity, price,
        # unit). Anything the electrician changed or added is manual —
        # otherwise /quotes/{id}/refine would regenerate over the edit.
        #
        # Unit matching is lenient for clients that omit the field entirely
        # (``unit`` arrives as None — the mobile/web auto-save payloads carry
        # no unit): the line keeps its lineage AND its stored unit. Without
        # this, every AI line drafted in a non-"ea" unit ("job", "hour",
        # "each", ...) silently flipped to manual on the next save and refine
        # became a no-op.
        existing_ai_exact: Counter[tuple[str, Decimal, Decimal, str]] = Counter()
        existing_ai_units: dict[tuple[str, Decimal, Decimal], Counter[str]] = {}
        for li in quote.line_items:
            if not li.ai_generated:
                continue
            content_key = (li.description.strip().lower(), li.quantity, li.unit_price)
            existing_ai_exact[(*content_key, li.unit)] += 1
            existing_ai_units.setdefault(content_key, Counter())[li.unit] += 1
        for item in list(quote.line_items):
            await db.delete(item)
        rebuilt_items = []
        for item in new_items:
            content_key = (
                item["description"].strip().lower(),
                item["quantity"],
                item["unit_price"],
            )
            sent_unit = item.get("unit")
            ai_generated = False
            unit = sent_unit
            if item.get("ai_generated"):
                if sent_unit is not None and existing_ai_exact[(*content_key, sent_unit)] > 0:
                    # Exact match including the unit the client sent.
                    existing_ai_exact[(*content_key, sent_unit)] -= 1
                    existing_ai_units[content_key][sent_unit] -= 1
                    ai_generated = True
                elif sent_unit is None and any(
                    n > 0 for n in existing_ai_units.get(content_key, {}).values()
                ):
                    # Unit omitted: preserve lineage and the stored unit.
                    units = existing_ai_units[content_key]
                    stored_unit = next(u for u, n in units.items() if n > 0)
                    units[stored_unit] -= 1
                    existing_ai_exact[(*content_key, stored_unit)] -= 1
                    unit = stored_unit
                    ai_generated = True
                # A sent unit that doesn't match the stored AI line's unit is a
                # genuine unit edit: the line correctly falls through to manual.
            rebuilt_items.append(
                QuoteLineItem(
                    tenant_id=tenant.id,
                    **{**item, "unit": unit or "ea", "ai_generated": ai_generated},
                )
            )
        quote.line_items = rebuilt_items
        totals_dirty = True

    if totals_dirty:
        # Mirror the create-time math exactly: rebuild subtotal/VAT/total from
        # the line items, then re-apply the tenant's rounding increment so the
        # rounding adjustment reflects the new VAT-inclusive total.
        calculate_quote_totals(quote)
        apply_quote_rounding(quote, tenant.settings)

    for key, value in update_data.items():
        setattr(quote, key, value)

    _refresh_ai_feedback(quote)
    await db.flush()
    if lines_before is not None:
        _record_quote_training_event(
            db, tenant.id, quote, "quote_lines_edited", current_user, lines_before
        )
    await write_audit_log(
        db,
        tenant_id=tenant.id,
        actor=current_user,
        action=Actions.QUOTE_UPDATED,
        entity_type="quote",
        entity_id=quote.id,
        payload={"changed_fields": sorted(data.model_dump(exclude_unset=True).keys())},
    )
    await db.commit()
    return QuoteRead.model_validate(await _get_quote(db, tenant.id, quote.id))


@router.post("/{quote_id}/send")
async def send_quote(
    quote_id: UUID,
    background_tasks: BackgroundTasks,
    tenant: TenantDep,
    current_user: CurrentUserDep,
    db: DbDep,
) -> QuoteRead:
    """Mark a quote as sent."""
    quote = await _get_quote(db, tenant.id, quote_id)
    quote.status = "sent"
    quote.sent_at = datetime.utcnow()
    _set_quote_unlocked(quote, False)
    _refresh_ai_feedback(quote)
    # Finalise the AI draft feedback row (when the quote has an open one) so
    # the background keep-rate worker can compare draft vs as-sent.
    feedback_id = await finalize_draft_feedback(db, quote)
    await db.flush()
    # Trial extension hook: a trialing tenant that has now sent enough
    # AI-drafted quotes gets the trial extended (see app/trial.py). No-op for
    # non-trialing tenants and once the extension has fired. Committed below
    # with the rest of the send.
    await maybe_extend_trial(db, tenant.id)
    await write_audit_log(
        db,
        tenant_id=tenant.id,
        actor=current_user,
        action=Actions.QUOTE_SENT,
        entity_type="quote",
        entity_id=quote.id,
    )
    await record_quote_outcome(
        db,
        outcome="quote_sent",
        tenant_id=tenant.id,
        quote=quote,
        user_id=current_user.id if current_user is not None else None,
    )
    await track(
        "quote_sent",
        tenant_id=tenant.id,
        user_id=current_user.id if current_user is not None else None,
        db=db,
        entity_type="quote",
        entity_id=quote.id,
        ai_generated=bool((quote.ai_metadata or {}).get("trace_id")),
    )
    # Notify the linked homeowner (when the quote is linked to a customer
    # account via its quote_request) so their bell + push fires as soon as the
    # electrician sends.
    if quote.quote_request_id is not None:
        quote_request = await db.get(QuoteRequest, quote.quote_request_id)
        if quote_request is not None and quote_request.customer_id is not None:
            await notify_customer(
                db,
                tenant.id,
                quote_request.customer_id,
                kind="quote_sent",
                title="Your quote is ready to review",
                body=f"Your electrician sent you a quote for '{quote.title}'.",
                link=f"/quotes/{quote.id}",
            )
    # Email the customer a review link. Non-fatal — if delivery fails they
    # can still open the quote from the mobile app via the notification. The
    # wrapper logs Resend failures at error level and warns when the customer
    # has no contact email instead of dropping the send silently.
    contact = await db.get(Contact, quote.contact_id)
    tenant_row = await db.get(Tenant, tenant.id)
    contact_email = contact.email if contact is not None else None
    # Mint the secure web-link token so customers without the app can open
    # the quote on the landing site. Re-sending revokes earlier tokens.
    raw_token = await issue_document_token(
        db,
        kind="quote",
        document_id=quote.id,
        tenant_id=tenant.id,
        contact_email=contact_email,
    )
    view_url = public_document_url("quote", raw_token)
    # Magic portal sign-in link when the contact has a customer account;
    # otherwise the email carries the view-only document link alone.
    portal_url = await resolve_customer_magic_link(db, tenant_row, contact, f"/quotes/{quote.id}")
    business_name = tenant_row.name if tenant_row is not None else "Your electrician"
    subject, html, text = quote_ready_template(
        customer_name=contact.name.split()[0] if contact is not None and contact.name else "there",
        business_name=business_name,
        quote_title=quote.title,
        quote_total=f"£{quote.total}",
        view_url=view_url,
        portal_url=portal_url,
        brand_color=tenant_row.primary_color if tenant_row is not None else None,
    )
    await send_customer_email(
        db,
        tenant_id=tenant.id,
        contact_id=contact.id if contact is not None else None,
        purpose="quote",
        to_email=contact.email if contact is not None else None,
        subject=subject,
        html_body=html,
        text_body=text,
        event="quote_sent",
        template="quote_ready",
        from_name=business_name,
        reply_to=tenant_reply_to(tenant_row, quote_id=str(quote.id)),
        context={
            "quote_id": str(quote.id),
            "contact_id": str(quote.contact_id),
            "tenant_id": str(tenant.id),
        },
    )
    await db.commit()
    if feedback_id is not None:
        # Runs after the response (and the commit above) with its own session.
        background_tasks.add_task(compute_draft_quality, feedback_id, tenant.id)
    return QuoteRead.model_validate(await _get_quote(db, tenant.id, quote.id))


@router.post("/{quote_id}/reject")
async def reject_quote(
    quote_id: UUID,
    tenant: TenantDep,
    current_user: CurrentUserDep,
    db: DbDep,
) -> QuoteRead:
    """Mark a quote as rejected."""
    quote = await _get_quote(db, tenant.id, quote_id)
    quote.status = "rejected"
    quote.approved_at = None
    await db.flush()
    await write_audit_log(
        db,
        tenant_id=tenant.id,
        actor=current_user,
        action=Actions.QUOTE_REJECTED,
        entity_type="quote",
        entity_id=quote.id,
    )
    await db.commit()
    return QuoteRead.model_validate(await _get_quote(db, tenant.id, quote.id))


@router.post("/{quote_id}/approve")
async def approve_quote(
    quote_id: UUID,
    data: QuoteApprove,
    tenant: TenantDep,
    current_user: CurrentUserDep,
    db: DbDep,
) -> QuoteRead:
    """Approve or reject a quote."""
    quote = await _get_quote(db, tenant.id, quote_id)
    if data.approved:
        quote.status = "approved"
        quote.approved_at = datetime.utcnow()
        _set_quote_unlocked(quote, False)
        action = Actions.QUOTE_APPROVED
    else:
        quote.status = "rejected"
        quote.approved_at = None
        action = Actions.QUOTE_REJECTED
    await db.flush()
    await write_audit_log(
        db,
        tenant_id=tenant.id,
        actor=current_user,
        action=action,
        entity_type="quote",
        entity_id=quote.id,
        payload={"approved": data.approved},
    )
    if data.approved:
        await record_quote_outcome(
            db,
            outcome="quote_accepted",
            tenant_id=tenant.id,
            quote=quote,
            user_id=current_user.id if current_user is not None else None,
            extra_payload={"actor": "staff"},
        )
        await track(
            "quote_accepted",
            tenant_id=tenant.id,
            user_id=current_user.id if current_user is not None else None,
            db=db,
            entity_type="quote",
            entity_id=quote.id,
            source="staff",
        )
    await db.commit()
    return QuoteRead.model_validate(await _get_quote(db, tenant.id, quote.id))


@router.post("/{quote_id}/unlock")
async def unlock_quote(
    quote_id: UUID,
    tenant: TenantDep,
    current_user: CurrentUserDep,
    db: DbDep,
) -> QuoteRead:
    """Unlock a sent/approved quote for editing (status is preserved).

    Sending or approving again re-locks it. A quote with a sent invoice
    stays read-only regardless (409 ``quote_invoiced`` on edit).
    """
    quote = await _get_quote(db, tenant.id, quote_id)
    _set_quote_unlocked(quote, True)
    await db.flush()
    await write_audit_log(
        db,
        tenant_id=tenant.id,
        actor=current_user,
        action=Actions.QUOTE_UPDATED,
        entity_type="quote",
        entity_id=quote.id,
        payload={"unlocked": True, "status": quote.status},
    )
    await db.commit()
    return QuoteRead.model_validate(await _get_quote(db, tenant.id, quote.id))


@router.post("/{quote_id}/refine")
@limiter.limit("10/minute", key_func=tenant_key)
async def refine_quote(
    request: Request,
    quote_id: UUID,
    data: QuoteRefineRequest,
    tenant: TenantDep,
    current_user: CurrentUserDep,
    db: DbDep,
    allowance: AiAllowanceDep,
) -> QuoteRead:
    """Regenerate the AI-drafted line items from the electrician's instructions.

    Only lines flagged ``ai_generated`` are replaced; line items the
    electrician added or edited manually are preserved. Rate limited like
    ``/generate`` because it makes the same expensive LLM calls.
    """
    quote = await _get_quote(db, tenant.id, quote_id)
    await _assert_quote_editable(db, tenant.id, quote)

    # Snapshot pre-refine so the training event keeps the pre-edit state.
    lines_before = _line_items_snapshot(quote)
    total_before = quote.total

    ai_items = [li for li in quote.line_items if li.ai_generated]
    manual_items = [li for li in quote.line_items if not li.ai_generated]

    if not ai_items and _heal_ai_lineage_from_baseline(quote):
        # Quotes drafted before the unit-lenient lineage fix (or saved by a
        # client that omits ``unit``) lost every ai_generated flag on PATCH,
        # which made refine a no-op. Recover lineage from the stored AI draft
        # baseline: lines still matching it are AI-drafted and refinable;
        # anything else (genuine manual additions/edits) stays manual.
        ai_items = [li for li in quote.line_items if li.ai_generated]
        manual_items = [li for li in quote.line_items if not li.ai_generated]

    previous_rag = (quote.extra_data or {}).get("rag")
    previous_rag = previous_rag if isinstance(previous_rag, dict) else {}
    # Photo observations belong to the lead, not to a single generation: they
    # are carried across the refine below and re-fed to the model so the
    # regeneration stays conditioned on what the customer's photos show (#198).
    image_observations = previous_rag.get("observations") or []

    current_ai_lines = "\n".join(
        f"- {li.description} | quantity {li.quantity} | unit {li.unit} | unit price £{li.unit_price}"
        for li in ai_items
    )
    description = f"Quote: {quote.title}\n{quote.description or ''}\n"
    # Customer context: the original generation saw the lead's contact and
    # intake data, so the refine must too (e.g. "make it cheaper" needs the
    # same grounding).
    if quote.contact is not None:
        customer_bits = [quote.contact.name]
        if quote.contact.postcode:
            customer_bits.append(f"postcode {quote.contact.postcode}")
        description += f"Customer: {', '.join(b for b in customer_bits if b)}\n"
    if quote.notes:
        description += f"Internal notes: {quote.notes}\n"
    description += f"\nAI-drafted line items to regenerate:\n{current_ai_lines or '(none)'}\n\n"
    if manual_items:
        manual_lines = "\n".join(
            f"- {li.description} | quantity {li.quantity} | unit {li.unit} | unit price £{li.unit_price}"
            for li in manual_items
        )
        description += (
            "Manually added line items (final — they are kept separately; do NOT "
            f"include them in your response):\n{manual_lines}\n\n"
        )
    description += (
        f"Electrician's refinement instructions (apply these to the line items):\n"
        f"{data.instructions}\n\n"
        "Also return a ``refine_summary`` key: one short sentence describing what "
        "you changed and why (shown to the electrician with the refined quote)."
    )

    started = time.perf_counter()
    # Link this regeneration to the original AI generation: same trace_id,
    # parent_event_id = the previous generation's event, bumped attempt.
    refine_trace_id = get_or_create_trace_id(quote)
    telemetry = AiCallContext(
        feature=FEATURE_QUOTE_REFINE,
        db=db,
        tenant_id=tenant.id,
        user_id=current_user.id if current_user is not None else None,
        trace_id=refine_trace_id,
        parent_event_id=get_last_event_id(quote),
        attempt_no=next_attempt_no(quote),
        quote_id=quote.id,
        quote_request_id=quote.quote_request_id,
    )
    # Route refine through the dedicated fast model (LLM_REFINE_MODEL, cheap by
    # default): on the flagship (e.g. Kimi k2.6) one chat completion alone takes
    # 60-120s, so it races the overall budget below even on a healthy provider.
    refine_model, refine_api_key, refine_api_base = resolve_refine_route()
    try:
        async with asyncio.timeout(_REFINE_LLM_TIMEOUT_SECONDS):
            # Retrieval re-runs per refine: the original retrieval context is
            # not persisted on the quote, and the instructions can introduce
            # new materials/scope the original query never covered. Both
            # lookups are one embedding each (fast, per-text cached) — the
            # chat completion above is the real latency driver.
            retrieved, retrieval_status = await search_cost_items_with_status(
                f"{quote.title} {data.instructions}"
            )
            privacy_contact = await db.get(Contact, quote.contact_id)
            generated = await generate_quote_from_prompt(
                job_description=description,
                cost_items=retrieved,
                tenant_settings=tenant.settings,
                image_observations=image_observations or None,
                model=refine_model,
                api_base=refine_api_base,
                api_key=refine_api_key,
                telemetry=telemetry,
                privacy_identifiers=direct_identifiers(privacy_contact, tenant),
            )
    except TimeoutError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=public_llm_error(exc),
        ) from exc
    except RuntimeError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                public_llm_error(exc)
                if isinstance(exc, LLMProviderError)
                else {
                    "code": "llm_unavailable",
                    "reason": "The AI service is temporarily unavailable. Please try again.",
                }
            ),
        ) from exc

    validated = validate_generated_quote(
        generated=generated,
        retrieved_items=retrieved,
        tenant_settings=tenant.settings,
        job_description=quote.description or data.instructions,
    )
    if not validated["line_items"]:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="The AI did not return any line items for this refinement. Please try again.",
        )

    # Dedupe safety: even with prompt guidance the model sometimes re-emits a
    # preserved manual line — drop exact duplicates (same description + price).
    manual_keys = {(li.description.strip().lower(), li.unit_price) for li in manual_items}
    kept_lines = []
    for line in validated["line_items"]:
        # Compare numerically: Decimal("100.00") == Decimal("100.0000") but the
        # string forms differ depending on whether the price came back from the
        # DB (Numeric(12,4)) or is still in memory — the old str() keys flaked.
        key = (str(line["description"]).strip().lower(), line["unit_price"])
        if key in manual_keys:
            validated["warnings"].append(
                f"Dropped duplicate of manual line '{line['description']}' from the AI regeneration"
            )
            continue
        kept_lines.append(line)

    # Replace only the AI-generated lines; manual lines keep their positions.
    for item in list(quote.line_items):
        if item.ai_generated:
            await db.delete(item)
    quote.line_items = manual_items
    for line in kept_lines:
        quote.line_items.append(
            QuoteLineItem(
                tenant_id=tenant.id,
                description=line["description"],
                quantity=line["quantity"],
                unit_price=line["unit_price"],
                unit=line.get("unit") or "ea",
                ai_generated=True,
            )
        )
    calculate_quote_totals(quote)
    apply_quote_rounding(quote, tenant.settings)
    # Refresh the duration estimate from the regenerated lines (manual lines
    # are in quote.line_items too, so their hours keep counting).
    quote.estimated_hours = resolve_estimated_hours(
        ((float(li.quantity), li.unit) for li in quote.line_items),
        generated.get("estimated_hours"),
        tenant.settings,
    )
    _record_quote_training_event(
        db,
        tenant.id,
        quote,
        "quote_refined",
        current_user,
        lines_before,
        extra={"instructions": data.instructions},
    )
    # The amends summary surfaced with the refined quote: prefer the model's
    # own ``refine_summary``; fall back to a deterministic server-side diff of
    # the before/after line items so the electrician always sees what changed.
    refine_summary = generated.get("refine_summary")
    if not isinstance(refine_summary, str) or not refine_summary.strip():
        refine_summary = _summarise_refine_amends(
            lines_before, quote.line_items, total_before, quote.total
        )
    quote.extra_data = {
        **(quote.extra_data or {}),
        "rag": {
            "confidence": validated["confidence"],
            "warnings": validated["warnings"],
            "assumptions": validated.get("assumptions", []),
            "notes": validated["notes"],
            "retrieval_status": retrieval_status,
            "generation_seconds": round(time.perf_counter() - started, 2),
            "refine_summary": refine_summary.strip(),
        },
    }
    # Photo observations belong to the lead, not to a single generation, so
    # carry them across the refine that replaces the rest of the rag record.
    if previous_rag.get("observations"):
        quote.extra_data["rag"]["observations"] = previous_rag["observations"]
    # A prior refine rating judged the previous output, so it is NOT carried
    # across: the fresh refine resets it (the rating history lives on the
    # append-only ai_call_events rows written by /refine-rating).
    llm_usage = _accumulate_llm_usage(
        previous_rag,
        generated.get("usage"),
        generated.get("model"),
    )
    if llm_usage is not None:
        quote.extra_data["rag"]["llm_usage"] = llm_usage
    set_last_event_id(quote, telemetry.event_id)
    _snapshot_ai_draft(quote)
    await capture_draft_feedback(db, quote)

    await db.flush()
    await write_audit_log(
        db,
        tenant_id=tenant.id,
        actor=current_user,
        action=Actions.QUOTE_UPDATED,
        entity_type="quote",
        entity_id=quote.id,
        payload={
            "refined": True,
            "instructions_chars": len(data.instructions),
            "retrieval_status": retrieval_status,
            "confidence": validated["confidence"],
            "refine_summary": refine_summary.strip(),
            "total": str(quote.total),
        },
    )
    await db.commit()
    return QuoteRead.model_validate(await _get_quote(db, tenant.id, quote.id))


@router.post("/{quote_id}/refine-rating")
async def rate_quote_refine(
    quote_id: UUID,
    data: QuoteRefineRatingRequest,
    tenant: TenantDep,
    current_user: CurrentUserDep,
    db: DbDep,
) -> QuoteRead:
    """Record the electrician's thumbs up/down on an AI-refined quote.

    Writes an audit-log entry (``quote.refine_rated``) and an
    ``ai_call_events`` quality row (``quote_refine_rating``) linked to the
    quote's trace id, so the rating shows up in cost/quality analytics
    alongside the refine's spend. The latest rating is also stored on the
    quote's rag record and surfaced as ``ai_refine_rating``.
    """
    quote = await _get_quote(db, tenant.id, quote_id)
    rag = (quote.extra_data or {}).get("rag")
    if not isinstance(rag, dict) or not rag.get("refine_summary"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This quote has no AI refinement to rate.",
        )

    quote.extra_data = {
        **(quote.extra_data or {}),
        "rag": {**rag, "refine_rating": data.rating},
    }
    await db.flush()
    await write_audit_log(
        db,
        tenant_id=tenant.id,
        actor=current_user,
        action=Actions.QUOTE_REFINE_RATED,
        entity_type="quote",
        entity_id=quote.id,
        payload={"rating": data.rating, "refine_summary": rag.get("refine_summary")},
    )
    # Quality signal for the telemetry pipeline: joins the refine's cost rows
    # via trace_id/parent_event_id. Fail-open by design (record_ai_event).
    await record_ai_event(
        db,
        feature=FEATURE_QUOTE_REFINE_RATING,
        tenant_id=tenant.id,
        user_id=current_user.id if current_user is not None else None,
        trace_id=(quote.ai_metadata or {}).get("trace_id"),
        parent_event_id=get_last_event_id(quote),
        quote_id=quote.id,
        quote_request_id=quote.quote_request_id,
        confidence=1.0 if data.rating == "up" else 0.0,
        raw_payload={"rating": data.rating, "refine_summary": rag.get("refine_summary")},
    )
    await db.commit()
    return QuoteRead.model_validate(await _get_quote(db, tenant.id, quote.id))


@router.delete("/{quote_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_quote(
    quote_id: UUID,
    tenant: TenantDep,
    current_user: CurrentUserDep,
    db: DbDep,
) -> None:
    """Delete a quote."""
    quote = await _get_quote(db, tenant.id, quote_id)
    snapshot = {"title": quote.title, "status": quote.status, "total": str(quote.total)}
    await db.delete(quote)
    await db.flush()
    await write_audit_log(
        db,
        tenant_id=tenant.id,
        actor=current_user,
        action=Actions.QUOTE_DELETED,
        entity_type="quote",
        entity_id=quote_id,
        payload=snapshot,
    )
    await db.commit()


def _snapshot_ai_draft(quote: Quote) -> None:
    """Snapshot the AI draft into extra_data so later edits can be measured."""
    quote.extra_data = {
        **(quote.extra_data or {}),
        "ai_draft": {
            "line_items": [
                {
                    "description": item.description,
                    "quantity": str(item.quantity),
                    "unit_price": str(item.unit_price),
                    "unit": item.unit,
                }
                for item in quote.line_items
            ],
            "total": str(quote.total),
        },
    }


def _heal_ai_lineage_from_baseline(quote: Quote) -> bool:
    """Re-derive lost ``ai_generated`` flags from the stored AI draft baseline.

    Quotes whose flags were wiped by a unitless PATCH (see ``update_quote``)
    would otherwise make refine a no-op. Lines whose content still matches the
    baseline snapshot are AI-drafted and refinable; anything else (genuine
    manual additions/edits) stays manual. Returns True when any flag changed.
    """
    draft = (quote.extra_data or {}).get("ai_draft")
    if not isinstance(draft, dict):
        return False
    baseline: Counter[tuple[str, Decimal, Decimal]] = Counter()
    for raw in draft.get("line_items") or []:
        if not isinstance(raw, dict):
            continue
        try:
            key = (
                str(raw.get("description", "")).strip().lower(),
                Decimal(str(raw.get("quantity", "0") or "0")),
                Decimal(str(raw.get("unit_price", "0") or "0")),
            )
        except InvalidOperation:
            continue
        baseline[key] += 1
    if not baseline:
        return False
    healed = False
    for li in quote.line_items:
        if li.ai_generated:
            continue
        key = (li.description.strip().lower(), li.quantity, li.unit_price)
        if baseline[key] > 0:
            baseline[key] -= 1
            li.ai_generated = True
            healed = True
    return healed


def _summarise_refine_amends(
    before: list[dict[str, Any]],
    after: list[QuoteLineItem],
    total_before: Decimal,
    total_after: Decimal,
) -> str:
    """Short human-readable amends summary for a refine, diffed server-side.

    Fallback for when the model doesn't return its own ``refine_summary`` so
    the electrician always sees what the refinement actually changed.
    """

    def _key(desc: Any, qty: Any, price: Any, unit: Any) -> tuple[str, Decimal, Decimal, str]:
        return (
            " ".join(str(desc).strip().lower().split()),
            Decimal(str(qty)),
            Decimal(str(price)),
            str(unit or "ea"),
        )

    before_keys = Counter(
        _key(li["description"], li["quantity"], li["unit_price"], li.get("unit")) for li in before
    )
    after_keys = Counter(_key(li.description, li.quantity, li.unit_price, li.unit) for li in after)
    removed = before_keys - after_keys
    added = after_keys - before_keys
    # A removal+addition pair sharing a description is one line updated.
    removed_descs = Counter(k[0] for k, n in removed.items() for _ in range(n))
    added_descs = Counter(k[0] for k, n in added.items() for _ in range(n))
    n_updated = sum((removed_descs & added_descs).values())
    n_removed = sum(removed.values()) - n_updated
    n_added = sum(added.values()) - n_updated
    parts = []
    if n_updated:
        parts.append(f"{n_updated} line{'s' if n_updated != 1 else ''} updated")
    if n_added:
        parts.append(f"{n_added} line{'s' if n_added != 1 else ''} added")
    if n_removed:
        parts.append(f"{n_removed} line{'s' if n_removed != 1 else ''} removed")
    if not parts:
        parts.append("no line changes")
    summary = "Refined: " + ", ".join(parts)
    if total_before != total_after:
        summary += f"; total £{total_before:.2f} → £{total_after:.2f} incl. VAT"
    return summary


def _line_items_snapshot(quote: Quote) -> list[dict[str, Any]]:
    """Full-fidelity line-item snapshot for the fine-tuning dataset."""
    return [
        {
            "description": li.description,
            "quantity": str(li.quantity),
            "unit": li.unit,
            "unit_price": str(li.unit_price),
            "ai_generated": li.ai_generated,
        }
        for li in quote.line_items
    ]


def _record_quote_training_event(
    db: AsyncSession,
    tenant_id: UUID,
    quote: Quote,
    event_type: str,
    actor: User | None,
    before: list[dict[str, Any]],
    extra: dict[str, Any] | None = None,
) -> None:
    """Capture an electrician edit/refine as a training event.

    Every quote mutation records before/after line-item snapshots so we can
    build a fine-tuning dataset (prompt context -> AI draft -> human edit).
    """
    db.add(
        Event(
            tenant_id=tenant_id,
            actor_type="user" if actor is not None else "system",
            actor_id=actor.id if actor is not None else None,
            event_type=event_type,
            entity_type="quote",
            entity_id=quote.id,
            payload={
                "title": quote.title,
                "before": before,
                "after": _line_items_snapshot(quote),
                **(extra or {}),
            },
        )
    )


def _refresh_ai_feedback(quote: Quote) -> None:
    """Compare the current quote against its AI draft snapshot.

    Stored in ``extra_data["ai_feedback"]`` so analytics can measure how often
    electricians edit AI drafts and how far the price drifts. Recomputed on
    every update/send so it always reflects the latest state.
    """
    draft = (quote.extra_data or {}).get("ai_draft")
    if not isinstance(draft, dict):
        return
    draft_lines = draft.get("line_items") or []
    draft_total = Decimal(str(draft.get("total", "0") or "0"))

    line_count_delta = len(quote.line_items) - len(draft_lines)
    price_drift_pct: float | None = None
    if draft_total:
        drift = (quote.total - draft_total) / draft_total * 100
        price_drift_pct = float(round(drift, 2))

    quote.extra_data = {
        **(quote.extra_data or {}),
        "ai_feedback": {
            "edited": line_count_delta != 0 or price_drift_pct not in (None, 0.0),
            "line_count_delta": line_count_delta,
            "price_drift_pct": price_drift_pct,
        },
    }


def _fallback_line_items(description: str) -> list[dict[str, Any]]:
    """Demo fallback: plausible guide-priced line items for common jobs.

    Used only when the LLM returns an empty quote so onboarding and demo flows
    never hard-fail for the categories exercised in the app.
    """
    lower = description.lower()
    if "ev charger" in lower or "ev-charger" in lower or "electric vehicle" in lower:
        return [
            {
                "description": "EV charger supply and install (labour)",
                "quantity": Decimal("1"),
                "unit_price": Decimal("450.00"),
            },
            {
                "description": "6mm SWA cable and gland kit",
                "quantity": Decimal("10"),
                "unit_price": Decimal("4.50"),
            },
            {
                "description": "RCBO protection and minor materials",
                "quantity": Decimal("1"),
                "unit_price": Decimal("85.00"),
            },
            {
                "description": "Call-out fee",
                "quantity": Decimal("1"),
                "unit_price": Decimal("45.00"),
            },
        ]
    if "consumer unit" in lower or "fuse board" in lower or "fusebox" in lower:
        return [
            {
                "description": "Consumer unit replacement labour",
                "quantity": Decimal("1"),
                "unit_price": Decimal("520.00"),
            },
            {
                "description": "Metal 12-way RCBO consumer unit",
                "quantity": Decimal("1"),
                "unit_price": Decimal("180.00"),
            },
            {
                "description": "Labelling, testing and certification",
                "quantity": Decimal("1"),
                "unit_price": Decimal("95.00"),
            },
            {
                "description": "Call-out fee",
                "quantity": Decimal("1"),
                "unit_price": Decimal("45.00"),
            },
        ]
    if "eicr" in lower or "electrical inspection" in lower or "condition report" in lower:
        return [
            {
                "description": "EICR inspection and testing",
                "quantity": Decimal("1"),
                "unit_price": Decimal("225.00"),
            },
            {
                "description": "EICR certificate and documentation",
                "quantity": Decimal("1"),
                "unit_price": Decimal("35.00"),
            },
            {
                "description": "Call-out fee",
                "quantity": Decimal("1"),
                "unit_price": Decimal("45.00"),
            },
        ]
    if "socket" in lower or "additional points" in lower:
        return [
            {
                "description": "Install double socket (labour per point)",
                "quantity": Decimal("2"),
                "unit_price": Decimal("85.00"),
            },
            {
                "description": "Double socket faceplate and back box",
                "quantity": Decimal("2"),
                "unit_price": Decimal("18.50"),
            },
            {
                "description": "Cable and containment",
                "quantity": Decimal("1"),
                "unit_price": Decimal("45.00"),
            },
            {
                "description": "Call-out fee",
                "quantity": Decimal("1"),
                "unit_price": Decimal("45.00"),
            },
        ]
    if "fault" in lower or "emergency" in lower:
        return [
            {
                "description": "Fault finding and diagnostics (first hour)",
                "quantity": Decimal("1"),
                "unit_price": Decimal("120.00"),
            },
            {
                "description": "Subsequent labour (per hour)",
                "quantity": Decimal("1"),
                "unit_price": Decimal("75.00"),
            },
            {
                "description": "Call-out fee",
                "quantity": Decimal("1"),
                "unit_price": Decimal("65.00"),
            },
        ]
    # Generic fallback so a plausible electrical job never comes back empty.
    return [
        {
            "description": "Electrical labour (guide price)",
            "quantity": Decimal("1"),
            "unit_price": Decimal("250.00"),
        },
        {
            "description": "Materials and sundries",
            "quantity": Decimal("1"),
            "unit_price": Decimal("75.00"),
        },
        {"description": "Call-out fee", "quantity": Decimal("1"), "unit_price": Decimal("45.00")},
    ]


# Structured-intake keys that count as "consumer-unit / access information"
# for the intake-completeness signal (across questionnaire and ai_extracted).
_ACCESS_INFO_KEYS = (
    "consumer_unit_location",
    "consumer_unit",
    "fuse_box_location",
    "fuse_box",
    "access_notes",
    "access",
    "parking",
    "preferred_time",
    "hours_available",
)

# Keys that indicate the customer told us something specific about THIS job
# (as opposed to generic property facts). Extracting any of these is the
# biggest lever the AI chat has to push confidence up.
_JOB_SPECIFICITY_KEYS = (
    "location",
    "room",
    "rooms",
    "quantity",
    "count",
    "how_many",
    "existing_setup",
    "existing",
    "current_state",
    "symptoms",
    "problem",
    "issue",
    "when_started",
    "timeline",
    "preference",
    "wants",
    "wanted",
    "brand",
    "finish",
    "budget",
)

# Signal weights (must sum to 1.0). Weighted rather than 6-equal so a rich AI
# chat can push completeness above 0.7 even without a fully-filled form.
_INTAKE_WEIGHTS = {
    "description": 0.10,
    "property_type": 0.10,
    "bedrooms": 0.10,
    "access_info": 0.15,
    "urgency": 0.05,
    "triage_run": 0.10,
    "job_specificity": 0.25,  # AI chat's biggest lever
    "extraction_richness": 0.15,  # scales 0-1 by number of extracted facts
}


def _intake_completeness(
    description: str,
    quote_request: QuoteRequest | None = None,
    property_type: str | None = None,
    site_survey: dict[str, Any] | None = None,
) -> float:
    """Score how complete the customer's intake is, as a 0-1 fraction.

    Weighted signals (weights in :data:`_INTAKE_WEIGHTS`):
        - description length > 10 chars
        - property type (form OR ai_extracted)
        - bedroom count (form OR ai_extracted)
        - access / consumer-unit info (form OR ai_extracted, expanded key set)
        - urgency recorded
        - triage completed (any ai_extracted facts)
        - job-specificity (customer told us something specific about THIS job)
        - extraction-richness (0-1 by how many facts the AI chat extracted)

    The last two carry ~40% of the weight so a rich AI follow-up chat
    meaningfully pushes confidence up rather than just adding a single 1/6
    triage-completed bump. Feeds the Confidence 2.0 formula in
    :func:`app.rag.validation.validate_generated_quote`.
    """
    structured = (quote_request.structured_data if quote_request else None) or {}
    survey = site_survey or {}

    def _section(name: str) -> dict[str, Any]:
        value = structured.get(name)
        return value if isinstance(value, dict) else {}

    property_info = _section("property")
    questionnaire = _section("questionnaire")
    ai_extracted = _section("ai_extracted")

    known_property_type = (
        property_type
        or property_info.get("type")
        or ai_extracted.get("property_type")
        or survey.get("property_type")
    )
    bedrooms = (
        property_info.get("bedrooms") or ai_extracted.get("bedrooms") or survey.get("bedrooms")
    )
    access_info = any(questionnaire.get(key) or ai_extracted.get(key) for key in _ACCESS_INFO_KEYS)
    urgency = quote_request.urgency if quote_request is not None else None
    job_specificity = any(ai_extracted.get(key) for key in _JOB_SPECIFICITY_KEYS)
    # Count non-empty extracted facts, capped at 4. 4+ facts = full richness
    # credit; 2-3 = partial; 0-1 = none.
    extraction_count = sum(1 for value in ai_extracted.values() if value not in (None, "", [], {}))
    extraction_richness = min(extraction_count, 4) / 4

    signals: dict[str, float] = {
        "description": 1.0 if len(description.strip()) > 10 else 0.0,
        "property_type": 1.0 if known_property_type else 0.0,
        "bedrooms": 1.0 if bedrooms is not None else 0.0,
        "access_info": 1.0 if access_info else 0.0,
        "urgency": 1.0 if urgency else 0.0,
        "triage_run": 1.0 if ai_extracted else 0.0,
        "job_specificity": 1.0 if job_specificity else 0.0,
        "extraction_richness": extraction_richness,
    }
    total = sum(_INTAKE_WEIGHTS[key] * signals[key] for key in _INTAKE_WEIGHTS)
    return round(total, 2)


def _accumulate_llm_usage(
    existing_rag: dict[str, Any],
    usage: dict[str, Any] | None,
    model: str | None = None,
) -> dict[str, Any] | None:
    """Merge one LLM call's token usage into the rag ``llm_usage`` record.

    Multi-call flows (generate → refine → re-quote) sum prompt/completion
    tokens and the estimated cost so ``extra_data["rag"]["llm_usage"]``
    reflects the quote's total AI spend. Returns the existing record
    unchanged when the provider did not report usage, or ``None`` when no
    usage has ever been recorded.

    ``model`` must be the ACTUAL model the call used (``generated["model"]``);
    it falls back to ``settings.llm_model`` only when the caller does not know
    — passing the configured model unconditionally was the mislabel bug on
    override paths (e.g. the demo's gpt-4o-mini recorded as the prod model).
    """
    existing = existing_rag.get("llm_usage")
    if usage is None:
        return existing if isinstance(existing, dict) else None
    resolved_model = model or settings.llm_model
    prompt_tokens = int(usage.get("prompt_tokens") or 0)
    completion_tokens = int(usage.get("completion_tokens") or 0)
    cost = estimate_llm_cost_usd(resolved_model, prompt_tokens, completion_tokens)
    if isinstance(existing, dict):
        prompt_tokens += int(existing.get("prompt_tokens") or 0)
        completion_tokens += int(existing.get("completion_tokens") or 0)
        previous_cost = existing.get("est_cost_usd")
        if cost is not None or previous_cost is not None:
            cost = round(float(cost or 0.0) + float(previous_cost or 0.0), 6)
    return {
        "model": resolved_model,
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "est_cost_usd": cost,
    }


_IMAGE_URL_EXTENSIONS = (".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif")


def _is_image_asset(asset: MediaAsset) -> bool:
    """Filter media rows down to photos the vision step can caption."""
    if asset.mime_type:
        return asset.mime_type.lower().startswith("image/")
    return asset.file_url.lower().split("?")[0].endswith(_IMAGE_URL_EXTENSIONS)


def _fetch_object_bytes(file_key: str) -> bytes:
    obj = s3_client().get_object(Bucket=settings.minio_bucket, Key=file_key)
    return obj["Body"].read()  # type: ignore[no-any-return]


async def _load_quote_request_image_refs(
    db: AsyncSession, tenant_id: UUID, quote_request_id: UUID
) -> list[ImageRef]:
    """Resolve a lead's photos to image references the LLM provider can read.

    MinIO is private-network-only, so objects stored there are fetched
    server-side and inlined as base64 data URLs; absolute http(s) URLs pass
    through for the provider to fetch. Fail-open per asset: anything
    unreadable is logged and skipped so quote generation is never blocked by
    a bad photo.
    """
    await set_tenant_in_session(db, tenant_id)
    result = await db.execute(
        select(MediaAsset)
        .where(
            MediaAsset.tenant_id == tenant_id,
            MediaAsset.quote_request_id == quote_request_id,
        )
        .order_by(MediaAsset.created_at.asc())
    )
    refs: list[ImageRef] = []
    for asset in result.scalars():
        if len(refs) >= MAX_OBSERVED_IMAGES:
            break
        if not _is_image_asset(asset):
            continue
        try:
            if asset.file_key:
                content = await asyncio.to_thread(_fetch_object_bytes, asset.file_key)
                mime_type = asset.mime_type or "image/jpeg"
                data_url = build_data_url(content, mime_type)
                if data_url:
                    refs.append(ImageRef(url=data_url, mime_type=mime_type))
            elif asset.file_url.lower().startswith(("http://", "https://")):
                refs.append(ImageRef(url=asset.file_url, mime_type=asset.mime_type or "image/jpeg"))
        except Exception as exc:
            logger.warning(
                "media_observation_fetch_failed",
                media_asset_id=str(asset.id),
                error_type=type(exc).__name__,
            )
    return refs


async def _caption_quote_request_media(
    db: AsyncSession,
    tenant: Tenant,
    quote_request: QuoteRequest | None,
    telemetry: AiCallContext | None,
) -> list[str]:
    """Caption the lead's photos so generation is conditioned on what they show.

    Returns the vision-step observations (empty when the lead has no photos,
    the tier excludes drawing analysis, or captioning failed — generation then
    proceeds exactly as before). Caption calls are tracked under the
    ``media_observation`` feature so their cost is attributable separately from
    the draft generation itself.
    """
    if quote_request is None:
        return []
    image_refs = await _load_quote_request_image_refs(db, tenant.id, quote_request.id)
    if not image_refs or not await tenant_has_feature(tenant, db, "drawing_analysis"):
        return []
    caption_context = (
        replace(telemetry, feature=FEATURE_MEDIA_OBSERVATION, parent_event_id=None)
        if telemetry is not None
        else None
    )
    return await caption_images(image_refs, telemetry=caption_context)


async def _generate_rag_quote(
    db: AsyncSession,
    quote: Quote,
    data: QuoteGenerateRequest,
    tenant: TenantDep,
    quote_request: QuoteRequest | None = None,
    telemetry: AiCallContext | None = None,
) -> None:
    """Populate a quote using the faster RAG path (retrieval + LLM)."""
    started = time.perf_counter()
    retrieved, retrieval_status = await search_cost_items_with_status(data.description)
    image_observations = await _caption_quote_request_media(db, tenant, quote_request, telemetry)
    privacy_contact = (
        await db.get(Contact, quote_request.contact_id)
        if quote_request is not None and quote_request.contact_id is not None
        else None
    )
    generated = await generate_quote_from_prompt(
        job_description=data.description,
        cost_items=retrieved,
        tenant_settings=tenant.settings,
        property_type=data.property_type,
        site_survey=data.site_survey,
        image_observations=image_observations,
        telemetry=telemetry,
        privacy_identifiers=direct_identifiers(
            quote_request.structured_data if quote_request is not None else None,
            privacy_contact,
            tenant,
        ),
    )
    generation_seconds = round(time.perf_counter() - started, 2)
    completeness = _intake_completeness(
        data.description,
        quote_request,
        property_type=data.property_type,
        site_survey=data.site_survey,
    )
    validated = validate_generated_quote(
        generated=generated,
        retrieved_items=retrieved,
        tenant_settings=tenant.settings,
        completeness=completeness,
        job_description=data.description,
    )
    build_quote_from_validation(quote, validated, retrieval_status=retrieval_status)
    if not quote.line_items:
        # Safety net: if the LLM returns no line items, seed the quote with
        # sensible defaults for the demo categories so the electrician can still
        # review, edit and send.
        for line in _fallback_line_items(data.description):
            quote.line_items.append(
                QuoteLineItem(
                    tenant_id=quote.tenant_id,
                    description=line["description"],
                    quantity=line["quantity"],
                    unit_price=line["unit_price"],
                    ai_generated=True,
                )
            )
        calculate_quote_totals(quote)

    quote.estimated_hours = resolve_estimated_hours(
        ((float(li.quantity), li.unit) for li in quote.line_items),
        generated.get("estimated_hours"),
        tenant.settings,
    )

    quote.extra_data = {**(quote.extra_data or {})}
    quote.extra_data["rag"]["generation_seconds"] = generation_seconds
    quote.extra_data["rag"]["completeness"] = completeness
    if image_observations:
        # Surfaced on QuoteRead as ai_observations — the visible evidence that
        # the customer's photos informed the draft.
        quote.extra_data["rag"]["observations"] = image_observations
    llm_usage = _accumulate_llm_usage(
        quote.extra_data["rag"], generated.get("usage"), generated.get("model")
    )
    if llm_usage is not None:
        quote.extra_data["rag"]["llm_usage"] = llm_usage
    if telemetry is not None:
        # Cache the generation event id so a later refine/requote can link
        # back via parent_event_id.
        set_last_event_id(quote, telemetry.event_id)
    _snapshot_ai_draft(quote)
    await capture_draft_feedback(db, quote)


def _build_lead_description(quote_request: QuoteRequest) -> str:
    """Compose an LLM job description from a captured quote request."""
    sd = quote_request.structured_data or {}
    parts: list[str] = []
    category = sd.get("category") or sd.get("title")
    if category:
        parts.append(f"Job type: {category}.")
    if quote_request.raw_text:
        parts.append(str(quote_request.raw_text))

    def _summarise(label: str, obj: object) -> None:
        if isinstance(obj, dict):
            pairs = [f"{k}: {v}" for k, v in obj.items() if v not in (None, "", [], {})]
            if pairs:
                parts.append(f"{label}: " + ", ".join(pairs) + ".")

    _summarise("Property", sd.get("property"))
    _summarise("Details", sd.get("questionnaire"))
    # Facts the customer confirmed during AI triage chat.
    _summarise("Customer-confirmed details", sd.get("ai_extracted"))

    description = " ".join(parts).strip()
    return description or "Electrical work requested by a customer."


async def _fetch_quote_request_communications(
    db: AsyncSession, tenant_id: UUID, quote_request_id: UUID
) -> list[Communication]:
    """Load in-app chat messages linked to a quote request, oldest first."""
    await set_tenant_in_session(db, tenant_id)
    result = await db.execute(
        select(Communication)
        .where(
            Communication.tenant_id == tenant_id,
            Communication.quote_request_id == quote_request_id,
        )
        .order_by(Communication.created_at.asc())
    )
    return list(result.scalars().all())


async def _append_chat_context(
    db: AsyncSession,
    tenant_id: UUID,
    quote_request: QuoteRequest,
    description: str,
) -> str:
    """Append the lead's chat history (customer/AI/business) to the job
    description so clarifying answers supplied after the lead was submitted
    inform the generated quote."""
    communications = await _fetch_quote_request_communications(db, tenant_id, quote_request.id)
    chat_messages = [comm for comm in communications if comm.body]
    if not chat_messages:
        return description
    role_labels = {
        "customer": "Customer",
        "business": "Electrician",
        "ai": "Assistant",
    }
    chat_parts = ["\n\nAdditional context from customer chat:"]
    for comm in chat_messages:
        label = role_labels.get(comm.sender_role, "Assistant")
        chat_parts.append(f"{label}: {comm.body}")
    return description + "\n" + "\n".join(chat_parts)


class QuoteGenerationError(HTTPException):
    def __init__(self, detail: Any, quote_id: UUID | None = None) -> None:
        super().__init__(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=detail)
        self.quote_id = quote_id


async def _generate_quote_impl(
    data: QuoteGenerateRequest,
    tenant: TenantDep,
    current_user: CurrentUserDep,
    db: DbDep,
    preserve_failed_draft: bool = False,
) -> QuoteRead:
    """Shared implementation for the quote-generation routes.

    Kept decorator-free: slowapi fires on internal calls too, so routes must
    wrap this rather than calling each other, or one request debits the
    tenant's rate-limit bucket twice.
    """
    await set_tenant_in_session(db, tenant.id)

    # Generating from a lead: pull the description and contact from the captured
    # quote request, and link the resulting quote back to it.
    quote_request: QuoteRequest | None = None
    lead_title: str | None = None
    if data.quote_request_id:
        quote_request = await db.scalar(
            select(QuoteRequest)
            .options(selectinload(QuoteRequest.contact))
            .where(QuoteRequest.id == data.quote_request_id)
        )
        if quote_request is None or quote_request.tenant_id != tenant.id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid quote request"
            )
        if not data.description.strip():
            data.description = _build_lead_description(quote_request)

        # The customer-facing title comes from the lead itself — before any
        # chat transcript is appended to the prompt context below.
        sd = quote_request.structured_data or {}
        lead_title = sd.get("title") or sd.get("category") or quote_request.raw_text or ""

        # Append any customer/AI/business chat history to the job description so
        # clarifying answers supplied after the lead was submitted inform the
        # generated quote.
        data.description = await _append_chat_context(
            db, tenant.id, quote_request, data.description
        )

    if quote_request is not None and quote_request.contact_id:
        contact = await db.get(Contact, quote_request.contact_id)
        if contact is None or contact.tenant_id != tenant.id:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid contact")
    elif data.contact_id:
        contact = await db.get(Contact, data.contact_id)
        if contact is None or contact.tenant_id != tenant.id:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid contact")
    else:
        contact = Contact(
            tenant_id=tenant.id,
            name=data.customer_name or "Generated lead",
            email=data.customer_email,
            phone=data.customer_phone,
        )
        db.add(contact)
        await db.flush()
        await db.refresh(contact)

    quote = Quote(
        tenant_id=tenant.id,
        contact_id=contact.id,
        title=str(lead_title or data.description)[:80].strip() or "AI-drafted quote",
        description=data.description,
        notes=merge_contact_notes(None, contact.notes),
        vat_rate=tenant_vat_rate(tenant),
    )
    # Assign the id up-front (the column default would only fire at INSERT) so
    # the telemetry event for the generation below can reference the quote.
    quote.id = uuid4()
    # Mint/persist the quote-level trace id on the previously-unused
    # ai_metadata column; refines and outcomes join back on it.
    trace_id = get_or_create_trace_id(quote)
    telemetry = AiCallContext(
        feature=FEATURE_QUOTE_DRAFT,
        db=db,
        tenant_id=tenant.id,
        user_id=current_user.id if current_user is not None else None,
        trace_id=trace_id,
        attempt_no=next_attempt_no(quote),
        quote_id=quote.id,
        quote_request_id=quote_request.id if quote_request is not None else None,
    )

    try:
        await _generate_rag_quote(db, quote, data, tenant, quote_request, telemetry=telemetry)
        if not quote.line_items:
            raise RuntimeError(
                "The AI did not return any line items for this job. Please try "
                "again or build the quote manually."
            )
    except RuntimeError as exc:
        failed_quote_id: UUID | None = None
        if preserve_failed_draft:
            extra_data = quote.extra_data or {}
            rag = extra_data.get("rag")
            rag_data = rag if isinstance(rag, dict) else {}
            quote.extra_data = {
                **extra_data,
                "rag": {**rag_data, "generation_status": "failed"},
            }
            if quote_request is not None:
                quote.quote_request_id = quote_request.id
                quote_request.quote_id = quote.id
            db.add(quote)
            await db.commit()
            failed_quote_id = quote.id
        if isinstance(exc, LLMProviderError):
            detail = public_llm_error(exc)
        elif "did not return any line items" in str(exc):
            detail = {
                "code": "llm_no_output",
                "reason": str(exc),
            }
        else:
            detail = {
                "code": "llm_unavailable",
                "reason": "The AI service is temporarily unavailable. Please try again.",
            }
        raise QuoteGenerationError(detail, failed_quote_id) from exc

    # Round the (freshly calculated) total up when the tenant enabled it.
    apply_quote_rounding(quote, tenant.settings)

    db.add(quote)
    await db.flush()

    # Link the lead to the generated quote so the two-sided loop is traceable.
    if quote_request is not None:
        quote_request.quote_id = quote.id
        quote_request.status = "converted_to_quote"
        quote_request.converted_at = datetime.utcnow()
        quote.quote_request_id = quote_request.id

    await write_audit_log(
        db,
        tenant_id=tenant.id,
        actor=current_user,
        action=Actions.QUOTE_GENERATED,
        entity_type="quote",
        entity_id=quote.id,
        payload={
            "backend": "rag",
            "description_chars": len(data.description or ""),
            "property_type": data.property_type,
            "quote_request_id": str(data.quote_request_id) if data.quote_request_id else None,
            "total": str(quote.total),
        },
    )
    await track(
        "ai_draft_generated",
        tenant_id=tenant.id,
        user_id=current_user.id if current_user is not None else None,
        db=db,
        entity_type="quote",
        entity_id=quote.id,
        source="staff" if current_user is not None else "automation",
        from_quote_request=quote_request is not None,
        line_count=len(quote.line_items),
        generation_seconds=(quote.extra_data or {}).get("rag", {}).get("generation_seconds"),
    )
    await db.commit()
    return QuoteRead.model_validate(await _get_quote(db, tenant.id, quote.id))


@router.post("/generate", status_code=status.HTTP_201_CREATED)
@limiter.limit("10/minute", key_func=tenant_key)
async def generate_quote(
    request: Request,
    data: QuoteGenerateRequest,
    tenant: TenantDep,
    current_user: CurrentUserDep,
    db: DbDep,
    allowance: AiAllowanceDep,
) -> QuoteRead:
    """Generate a draft quote from a natural-language job description.

    Rate limited to 10 generations per minute per tenant — LLM + OCERP calls
    are expensive and a runaway client can otherwise exhaust the budget.
    """
    return await _generate_quote_impl(data, tenant, current_user, db)


@router.post("/generate-async", status_code=status.HTTP_202_ACCEPTED)
@limiter.limit("10/minute", key_func=tenant_key)
async def generate_quote_async(
    request: Request,
    data: QuoteGenerateRequest,
    background_tasks: BackgroundTasks,
    tenant: TenantDep,
    current_user: CurrentUserDep,
    db: DbDep,
    allowance: AiAllowanceDep,
) -> QuoteGenerateAsyncResponse:
    """Accept a quote-generation request and run it in a background worker.

    Returns 202 immediately; the worker runs the same generation pipeline as
    ``POST /quotes/generate`` and notifies the tenant's staff (and the
    customer, when the lead is linked to a customer account) of the outcome
    via persistent notifications. Same per-tenant rate limit as ``/generate``.
    """
    # Validate synchronously what can be validated cheaply so the client gets
    # an immediate 400 instead of a silent background failure.
    if data.quote_request_id is not None:
        await set_tenant_in_session(db, tenant.id)
        quote_request = await db.scalar(
            select(QuoteRequest).where(QuoteRequest.id == data.quote_request_id)
        )
        if quote_request is None or quote_request.tenant_id != tenant.id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid quote request"
            )

    # Imported lazily: app.quote_automation already imports this router, so a
    # module-level import would be circular.
    from app.quote_automation import generate_quote_async_worker

    background_tasks.add_task(generate_quote_async_worker, tenant.id, data)
    return QuoteGenerateAsyncResponse(status="generating", quote_request_id=data.quote_request_id)


@router.post("/summarise-messages", response_model=ForwardedMessagesSummaryRead)
@limiter.limit("20/minute", key_func=tenant_key)
async def summarise_messages(
    request: Request,
    data: ForwardedMessagesSummaryRequest,
    tenant: TenantDep,
    current_user: CurrentUserDep,
    db: DbDep,
    allowance: AiAllowanceDep,
) -> ForwardedMessagesSummaryRead:
    """Turn forwarded customer messages into an editable job description."""
    await set_tenant_in_session(db, tenant.id)
    try:
        description = await summarise_forwarded_messages(
            data.messages,
            privacy_identifiers=direct_identifiers(current_user, tenant),
            telemetry=AiCallContext(
                feature=FEATURE_INTAKE_SUMMARY,
                db=db,
                tenant_id=tenant.id,
                user_id=current_user.id if current_user is not None else None,
            ),
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Could not summarise the messages. Please try again or write the job description yourself.",
        ) from exc
    return ForwardedMessagesSummaryRead(description=description)


@router.post("/generate-boq", status_code=status.HTTP_501_NOT_IMPLEMENTED)
@limiter.limit("10/minute", key_func=tenant_key)
async def generate_boq_quote(
    request: Request,
    data: QuoteGenerateRequest,
    tenant: TenantDep,
    current_user: CurrentUserDep,
    db: DbDep,
) -> QuoteRead:
    """OCERP / BoQ generation is parked for the mobile-pivot MVP."""
    raise HTTPException(
        status_code=status.HTTP_501_NOT_IMPLEMENTED,
        detail="OCERP / BoQ generation is parked for the mobile-pivot MVP. Use /quotes/generate instead.",
    )


@router.get("/{quote_id}/boq")
async def get_quote_boq(quote_id: UUID, tenant: TenantDep, db: DbDep) -> None:
    """OCERP / BoQ endpoints are parked for the mobile-pivot MVP."""
    raise HTTPException(
        status_code=status.HTTP_501_NOT_IMPLEMENTED,
        detail="BoQ endpoints are parked for the mobile-pivot MVP.",
    )


@router.patch("/{quote_id}/boq")
async def update_quote_boq(
    quote_id: UUID,
    data: QuoteUpdate,
    tenant: TenantDep,
    current_user: CurrentUserDep,
    db: DbDep,
) -> None:
    """OCERP / BoQ endpoints are parked for the mobile-pivot MVP."""
    raise HTTPException(
        status_code=status.HTTP_501_NOT_IMPLEMENTED,
        detail="BoQ endpoints are parked for the mobile-pivot MVP.",
    )


@router.post(
    "/{quote_id}/boq/regenerate",
    status_code=status.HTTP_501_NOT_IMPLEMENTED,
)
@limiter.limit("10/minute", key_func=tenant_key)
async def regenerate_quote_boq(
    request: Request,
    quote_id: UUID,
    tenant: TenantDep,
    current_user: CurrentUserDep,
    db: DbDep,
) -> None:
    """OCERP / BoQ endpoints are parked for the mobile-pivot MVP."""
    raise HTTPException(
        status_code=status.HTTP_501_NOT_IMPLEMENTED,
        detail="BoQ endpoints are parked for the mobile-pivot MVP.",
    )


# Server-side equivalent of the mobile HOUR_UNIT_RE: labour lines priced per hour.
_HOUR_UNITS = frozenset({"h", "hr", "hrs", "hour", "hours"})
# Fallback visit length when the quote has no per-hour labour lines.
_DEFAULT_JOB_DURATION = timedelta(hours=2)


def _quoted_labour_hours(quote: Quote) -> float:
    """Sum per-hour labour line items (3 lines x 10h → 30 working hours)."""
    total = 0.0
    for item in quote.line_items:
        if item.unit.strip().lower() in _HOUR_UNITS:
            total += float(item.quantity)
    return total


def _parse_accepted_date(raw: Any, today: date) -> date | None:
    """Parse one accepted_dates entry into a concrete date.

    Delegates to :func:`app.preferred_dates.parse_preferred_date` — the
    shared implementation (ISO dates, ISO dates with a "(window)" suffix,
    and the en-GB short labels the customer app offers). Unparseable entries
    are ignored.
    """
    return parse_preferred_date(raw, today)


def _earliest_accepted_date(accepted_dates: list[str]) -> date | None:
    """Earliest parseable entry of the customer's reconfirmed visit dates."""
    today = datetime.utcnow().date()
    parsed = [d for d in (_parse_accepted_date(raw, today) for raw in accepted_dates) if d]
    return min(parsed) if parsed else None


def _file_key_from_url(url: str) -> str | None:
    """Storage key inside an API-proxied download URL, when the URL carries one."""
    keys = parse_qs(urlparse(url).query).get("key")
    return keys[0] if keys else None


async def _carry_intake_photos_to_job(
    db: AsyncSession, tenant_id: UUID, quote: Quote, job: Job
) -> None:
    """Promote the quote request's ``media_urls`` photos onto the job.

    The public intake form and staff quote-request create store photos only in
    the quote request's ``media_urls`` JSONB — never as ``MediaAsset`` rows —
    so the re-point above cannot see them and they vanish from the job record.
    URLs already attached as media assets (customer-app uploads) are skipped.
    """
    if quote.quote_request_id is None:
        return
    quote_request = await db.get(QuoteRequest, quote.quote_request_id)
    if quote_request is None:
        return
    urls = [url for url in (quote_request.media_urls or []) if url]
    if not urls:
        return
    existing = await db.scalars(
        select(MediaAsset.file_url).where(
            MediaAsset.tenant_id == tenant_id, MediaAsset.job_id == job.id
        )
    )
    seen = set(existing.all())
    for url in urls:
        if url in seen:
            continue
        seen.add(url)
        db.add(
            MediaAsset(
                tenant_id=tenant_id,
                quote_request_id=quote_request.id,
                job_id=job.id,
                file_url=url,
                file_key=_file_key_from_url(url),
                source="intake",
            )
        )


@router.post("/{quote_id}/convert-to-job", status_code=status.HTTP_201_CREATED)
async def convert_quote_to_job(
    quote_id: UUID,
    tenant: TenantDep,
    current_user: CurrentUserDep,
    db: DbDep,
    data: JobConvertRequest | None = None,
) -> JobRead:
    """Convert an approved quote into a scheduled job (quote → job → invoice).

    The customer's reconfirmed visit dates (accepted_dates) ride along into
    the job notes so they survive onto the electrician's calendar. When no
    explicit scheduled_start is given, the earliest accepted date also
    prefills it (09:00 local, naive-UTC convention), with scheduled_end
    derived from the quote's estimated hours, falling back to its per-hour
    labour lines (two-hour default). An explicitly provided scheduled_start
    always wins. When the total duration exceeds the tenant's daily working
    hours the job is multi-day: day 1 is capped at the daily hours and the
    remaining consecutive working-day blocks are created as appointments on
    the job. The job's address and postcode are denormalised from the contact
    at this point — a later contact edit does not rewrite the job. When the
    conversion lands on a schedule the customer gets the ``booking_confirmed``
    email, same as job create and reschedules. Photos attached to the quote or
    its quote request (``MediaAsset`` rows and the intake form's ``media_urls``)
    move onto the job record. When the acceptance flow already auto-created a
    tentative DRAFT job for the quote, conversion adopts and confirms that job
    in place instead of raising the usual already-has-a-job 409. A rescheduled
    draft keeps the tradesperson's chosen slot when conversion supplies none.
    """
    quote = await _get_quote(db, tenant.id, quote_id)
    if quote.status != "approved":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only approved quotes can be converted to a job",
        )

    existing = await db.scalar(
        select(Job).where(Job.quote_id == quote.id, Job.tenant_id == tenant.id)
    )
    # A DRAFT job is the tentative hold auto-created at quote acceptance (see
    # app.quote_acceptance.ensure_draft_job): conversion adopts and confirms
    # it in place instead of refusing. Any other existing job still conflicts.
    if existing is not None and existing.status != "draft":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This quote already has a job",
        )

    schedule = data or JobConvertRequest()
    assigned_user_id = schedule.assigned_user_id
    if assigned_user_id is not None:
        assignee = await db.get(User, assigned_user_id)
        if assignee is None or assignee.tenant_id != tenant.id or not assignee.is_active:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid assignee")
    else:
        # Same sole-staff default as POST /jobs: a single-seat tenant's only
        # active user is the implicit assignee when none is supplied.
        sole_user = await single_active_user(db, tenant.id)
        if sole_user is not None:
            assigned_user_id = sole_user.id

    dates_note = ""
    if quote.accepted_dates:
        dates_note = "Customer confirmed preferred dates: " + ", ".join(quote.accepted_dates)
    notes_parts = [p for p in [schedule.notes, quote.notes, dates_note] if p]

    # Carry the AI quote's assumptions/footnotes into the job notes so the
    # electrician sees on-site what the estimator assumed.
    rag = quote.extra_data.get("rag") if isinstance(quote.extra_data, dict) else None
    if isinstance(rag, dict):
        assumptions = [a for a in (rag.get("assumptions") or []) if a]
        if assumptions:
            notes_parts.append("AI quote assumptions:\n" + "\n".join(f"- {a}" for a in assumptions))
        ai_notes = rag.get("notes")
        if ai_notes:
            notes_parts.append(f"AI notes: {ai_notes}")

    scheduled_start = schedule.scheduled_start
    scheduled_end = schedule.scheduled_end
    if existing is not None and scheduled_start is None and existing.scheduled_start is not None:
        scheduled_start = existing.scheduled_start
        if scheduled_end is None:
            scheduled_end = existing.scheduled_end
    # The quote's stored estimate wins over the older labour-lines heuristic.
    estimated = float(quote.estimated_hours) if quote.estimated_hours is not None else 0.0
    if estimated <= 0:
        estimated = _quoted_labour_hours(quote)
    if scheduled_start is None and quote.accepted_dates:
        earliest = _earliest_accepted_date(quote.accepted_dates)
        if earliest is not None:
            # 09:00 local under the naive-UTC convention of the schedule columns.
            scheduled_start = datetime(earliest.year, earliest.month, earliest.day, 9, 0)
            if scheduled_end is None:
                duration = timedelta(hours=estimated) if estimated > 0 else _DEFAULT_JOB_DURATION
                scheduled_end = scheduled_start + duration

    # An explicit start without an end inherits the quote's estimated
    # duration; the multi-day split below caps it at the daily hours.
    if scheduled_start is not None and scheduled_end is None and estimated > 0:
        scheduled_end = scheduled_start + timedelta(hours=estimated)

    # Multi-day split: when the total duration exceeds the tenant's daily
    # working hours, day 1 is capped at the daily hours and the remaining
    # working-day blocks become appointments on the job (see app.work_blocks).
    blocks: list[WorkBlock] = []
    if scheduled_start is not None:
        total_hours: float | None = None
        if scheduled_end is not None:
            total_hours = (scheduled_end - scheduled_start).total_seconds() / 3600
        elif estimated > 0:
            total_hours = estimated
        if total_hours is not None and total_hours > 0:
            blocks = plan_job_blocks(
                tenant.settings, scheduled_start, scheduled_start + timedelta(hours=total_hours)
            )
            if blocks:
                scheduled_end = scheduled_start + timedelta(hours=blocks[0].hours)

    # Dispatch guardrails (double-booking / 10h daily cap) apply to the
    # converted job's whole block sequence before anything is persisted. The
    # adopted draft never self-conflicts: drafts don't block the calendar.
    if scheduled_start is not None:
        await enforce_assignment_guardrails(
            db,
            tenant.id,
            assigned_user_id,
            scheduled_spans(scheduled_start, scheduled_end, blocks, tenant.settings),
        )

    job = Job(
        tenant_id=tenant.id,
        contact_id=quote.contact_id,
        quote_id=quote.id,
        title=quote.title,
        description=quote.description,
        scheduled_start=scheduled_start,
        scheduled_end=scheduled_end,
        assigned_user_id=assigned_user_id,
        # Denormalise the contact's current address for display stability;
        # lat/lng stay null (no geocoding yet).
        address=quote.contact.address,
        postcode=quote.contact.postcode,
        # quote.notes already carries the contact's CRM notes for quotes
        # created after they were merged at creation; the merge also covers
        # older quotes and is a no-op when the notes are already present.
        notes=merge_contact_notes("\n\n".join(notes_parts) or None, quote.contact.notes),
        # Structured measurements recorded at conversion time ride onto the job.
        measurements=[m.model_dump() for m in schedule.measurements],
    )
    if existing is not None:
        # Adopt the acceptance-time draft: confirm it in place with the
        # requested schedule/notes/assignee (id, contact and quote link stay).
        existing.scheduled_start = job.scheduled_start
        existing.scheduled_end = job.scheduled_end
        existing.assigned_user_id = job.assigned_user_id
        existing.notes = job.notes
        existing.measurements = job.measurements
        existing.status = "scheduled"
        job = existing
    else:
        db.add(job)
    await db.flush()
    if blocks:
        await create_block_appointments(db, tenant.id, job, blocks, tenant.settings)
    # A converted quote that lands on a schedule confirms the booking to the
    # customer (same helper as job create/PATCH reschedule; no-ops when the
    # job is unscheduled).
    if job.scheduled_start is not None:
        await _email_booking_confirmed(db, tenant.id, job)

    # Photos uploaded against the quote's quote request (or the quote itself)
    # carry through to the job record.
    media_conditions = []
    if quote.quote_request_id is not None:
        media_conditions.append(MediaAsset.quote_request_id == quote.quote_request_id)
    media_conditions.append(MediaAsset.quote_id == quote.id)
    await db.execute(
        sa_update(MediaAsset)
        .where(MediaAsset.tenant_id == tenant.id, or_(*media_conditions))
        .values(job_id=job.id)
    )
    # Intake photos live only in the quote request's media_urls JSONB; promote
    # them to media assets on the job or they would be lost here.
    await _carry_intake_photos_to_job(db, tenant.id, quote, job)

    await write_audit_log(
        db,
        tenant_id=tenant.id,
        actor=current_user,
        action=Actions.QUOTE_CONVERTED_TO_JOB,
        entity_type="quote",
        entity_id=quote.id,
        payload={"job_id": str(job.id)},
    )
    await track(
        "job_created",
        tenant_id=tenant.id,
        user_id=current_user.id if current_user is not None else None,
        db=db,
        entity_type="job",
        entity_id=job.id,
        source="quote_conversion",
        scheduled=job.scheduled_start is not None,
        multi_day=len(blocks) > 1,
        adopted_draft=existing is not None,
    )
    await db.commit()
    refreshed = await db.scalar(
        select(Job)
        .options(
            selectinload(Job.contact),
            selectinload(Job.assignee),
            selectinload(Job.media),
        )
        .where(Job.id == job.id)
    )
    return JobRead.model_validate(refreshed)


@router.post(
    "/{quote_id}/convert-to-invoice",
    status_code=status.HTTP_201_CREATED,
)
async def convert_quote_to_invoice(
    quote_id: UUID,
    data: QuoteConvertToInvoice,
    tenant: TenantDep,
    current_user: CurrentUserDep,
    db: DbDep,
) -> InvoiceRead:
    """Convert a quote into a draft invoice."""
    quote = await _get_quote(db, tenant.id, quote_id)

    if quote.status in {"invoiced", "cancelled", "rejected"}:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Quote cannot be converted to an invoice",
        )
    if not quote.line_items:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Quote has no line items",
        )

    invoice_number = data.invoice_number or await generate_invoice_number(db, tenant.id)
    due_date = data.due_date or (datetime.utcnow() + timedelta(days=14))

    invoice = build_invoice_from_quote(quote, invoice_number, due_date)
    quote.status = "invoiced"

    db.add(invoice)
    await db.flush()
    await write_audit_log(
        db,
        tenant_id=tenant.id,
        actor=current_user,
        action=Actions.QUOTE_CONVERTED_TO_INVOICE,
        entity_type="quote",
        entity_id=quote.id,
        payload={
            "invoice_id": str(invoice.id),
            "invoice_number": invoice.invoice_number,
            "total": str(invoice.total),
        },
    )
    await track(
        "invoice_created",
        tenant_id=tenant.id,
        user_id=current_user.id if current_user is not None else None,
        db=db,
        entity_type="invoice",
        entity_id=invoice.id,
        source="quote_conversion",
    )
    await db.commit()
    return InvoiceRead.model_validate(await _get_invoice(db, tenant.id, invoice.id))


@router.get("/{quote_id}/pdf")
async def quote_pdf(quote_id: UUID, tenant: TenantDep, db: DbDep) -> StreamingResponse:
    """Generate a PDF version of a quote.

    FPDF is synchronous I/O and blocks the event loop for tens to hundreds of
    milliseconds per quote — long enough to stall every other request on the
    same worker. We snapshot the ORM data into plain dicts first (no lazy
    loading from inside the thread) and then build the PDF in a worker
    thread via :func:`asyncio.to_thread`.
    """
    quote = await _get_quote(db, tenant.id, quote_id)
    snapshot = _quote_pdf_snapshot(quote, tenant.name)
    pdf_bytes = await asyncio.to_thread(_render_quote_pdf, snapshot)

    buffer = BytesIO(pdf_bytes)
    buffer.seek(0)
    filename = f"quote-{quote.id}.pdf"
    headers = {"Content-Disposition": f"attachment; filename={filename}"}
    return StreamingResponse(buffer, media_type="application/pdf", headers=headers)


def _quote_pdf_snapshot(quote: Quote, tenant_name: str) -> dict[str, Any]:
    """Pre-materialise everything the PDF renderer needs as plain primitives.

    Done on the asyncio thread (where the AsyncSession lives) so the
    threadpool job never accidentally triggers an ORM lazy-load — which
    would crash with a "greenlet_spawn has not been called" error.
    """
    snapshot_line_items = [
        {
            "description": li.description,
            "quantity": float(li.quantity),
            "unit_price": float(li.unit_price),
            "total": float(li.total),
        }
        for li in quote.line_items
    ]

    boq = quote.bill_of_quantities
    if boq and boq.customer_summary_lines:
        snapshot_line_items = [
            {
                "description": str(item.get("description", "")),
                "quantity": 1.0,
                "unit_price": float(item.get("total", 0) or 0),
                "total": float(item.get("total", 0) or 0),
            }
            for item in boq.customer_summary_lines
        ]

    return {
        "id": str(quote.id),
        "tenant_name": tenant_name,
        "title": quote.title,
        "status": quote.status,
        "created_at": quote.created_at,
        "subtotal": float(quote.subtotal),
        "vat_rate": float(quote.vat_rate),
        "vat_amount": float(quote.vat_amount),
        "total": float(quote.total),
        "contact": {
            "name": quote.contact.name,
            "email": quote.contact.email,
            "phone": quote.contact.phone,
        },
        "line_items": snapshot_line_items,
    }


def _quote_pdf_total_lines(snapshot: dict[str, Any]) -> list[str]:
    """Totals block for the quote PDF.

    The VAT row is conditioned on a positive rate, matching the #708
    guard in ``app/pdf.py``: non-VAT-registered tenants are priced at
    0% (see ``tenant_vat_rate``) and must see no VAT label anywhere,
    including this PDF (#697). VAT-registered tenants at a positive
    rate keep the VAT row.
    """
    lines = [f"Subtotal: £{snapshot['subtotal']:,.2f}"]
    if snapshot["vat_rate"]:
        lines.append(f"VAT ({snapshot['vat_rate'] * 100:.0f}%): £{snapshot['vat_amount']:,.2f}")
    lines.append(f"Total: £{snapshot['total']:,.2f}")
    return lines


def _render_quote_pdf(snapshot: dict[str, Any]) -> bytes:
    """Render a quote PDF from a pre-materialised snapshot.

    Pure-sync, no ORM, safe to call from a worker thread.
    """
    pdf = FPDF()
    configure_pdf_fonts(pdf)
    pdf.add_page()

    def safe_text(value: Any) -> str:
        return str(value or "")

    # Header
    pdf.set_font("DejaVu", "B", 16)
    pdf.cell(0, 10, safe_text(snapshot["tenant_name"]), ln=True)  # type: ignore[arg-type]
    pdf.set_font("DejaVu", "", 12)
    pdf.cell(0, 10, "Quote", ln=True)  # type: ignore[arg-type]
    pdf.line(10, pdf.get_y(), 200, pdf.get_y())
    pdf.ln(5)

    # Customer details
    contact = snapshot["contact"]
    pdf.set_font("DejaVu", "B", 11)
    pdf.cell(0, 8, "Customer", ln=True)  # type: ignore[arg-type]
    pdf.set_font("DejaVu", "", 11)
    pdf.cell(0, 8, safe_text(contact["name"]), ln=True)  # type: ignore[arg-type]
    if contact["email"]:
        pdf.cell(0, 8, safe_text(contact["email"]), ln=True)  # type: ignore[arg-type]
    if contact["phone"]:
        pdf.cell(0, 8, safe_text(contact["phone"]), ln=True)  # type: ignore[arg-type]
    pdf.ln(5)

    # Quote summary
    pdf.set_font("DejaVu", "B", 12)
    pdf.cell(0, 10, safe_text(snapshot["title"]), ln=True)  # type: ignore[arg-type]
    pdf.set_font("DejaVu", "", 10)
    pdf.cell(0, 6, f"Date: {snapshot['created_at'].strftime('%d/%m/%Y')}", ln=True)  # type: ignore[arg-type]
    pdf.cell(0, 6, safe_text(f"Status: {snapshot['status'].upper()}"), ln=True)  # type: ignore[arg-type]
    pdf.ln(5)

    # Line items table
    pdf.set_fill_color(245, 244, 240)
    pdf.set_font("DejaVu", "B", 10)
    pdf.cell(100, 8, "Item", 1, 0, "L", True)  # type: ignore[arg-type]
    pdf.cell(25, 8, "Qty", 1, 0, "C", True)  # type: ignore[arg-type]
    pdf.cell(30, 8, "Unit Price", 1, 0, "R", True)  # type: ignore[arg-type]
    pdf.cell(30, 8, "Total", 1, 1, "R", True)  # type: ignore[arg-type]

    pdf.set_font("DejaVu", "", 10)
    for item in snapshot["line_items"]:
        start_y = pdf.get_y()
        pdf.multi_cell(100, 8, safe_text(item["description"]), border=1, align="L")
        row_h = pdf.get_y() - start_y
        pdf.set_xy(110, start_y)
        pdf.cell(25, row_h, str(item["quantity"]), 1, 0, "C")  # type: ignore[arg-type]
        pdf.set_xy(135, start_y)
        pdf.cell(30, row_h, f"£{item['unit_price']:,.2f}", 1, 0, "R")  # type: ignore[arg-type]
        pdf.set_xy(165, start_y)
        pdf.cell(30, row_h, f"£{item['total']:,.2f}", 1, 1, "R")  # type: ignore[arg-type]

    pdf.ln(5)

    # Totals
    pdf.set_font("DejaVu", "B", 11)
    for line in _quote_pdf_total_lines(snapshot):
        pdf.cell(0, 8, line, ln=True, align="R")  # type: ignore[arg-type]

    output = pdf.output(dest="S")  # type: ignore[call-overload]
    # fpdf2 returns bytearray; older fpdf returns str. Normalise to bytes.
    if isinstance(output, str):
        return output.encode("latin-1")
    return bytes(output)
