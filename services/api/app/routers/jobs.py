"""Job endpoints.

Address model: a job's address/postcode are denormalised from its contact at
creation time (both POST /jobs and the quote convert-to-job path) so a later
contact edit does not rewrite the job's history. They are display-only
afterwards — this router never writes them again.

Schedule sync: job schedules and appointments are kept as separate concepts,
synced one way only — job → appointment. When a job's scheduled_start/
scheduled_end is set or changed via PATCH /jobs/{id} and Appointment rows
reference the job (appointment.job_id), the first appointment moves to the
job's new slot and any further linked appointments shift by the same delta,
preserving their per-day spacing (multi-day jobs create one appointment per
working-day block beyond day 1). An end-less job schedule keeps each
appointment's existing duration; unscheduling a job leaves its appointments
untouched. Appointment edits never propagate back onto the job.

Multi-day jobs: when a job's duration exceeds the tenant's daily working
hours (tenant settings ``working_day_start`` / ``working_day_end`` /
``working_days``), POST /jobs caps day 1 at the daily hours and creates one
appointment per subsequent working-day block (see ``app.work_blocks``).
GET /jobs/suggest-schedule returns the earliest start where a quote's whole
block sequence fits around existing appointments and scheduled jobs.

Free/busy math lives in ``app.availability`` (shared with the public
quote-page availability endpoint): appointments and scheduled jobs block
time; cancelled/completed/draft jobs and cancelled/no-show appointments do
not. A draft job is the tentative hold auto-created at quote acceptance —
unconfirmed, so it never blocks the calendar.

Dispatch guardrails (``app.dispatch``, epic #233 phase 2) run on every
assignment/reschedule here and in the appointments/quotes routers:
double-booking and the 10h daily cap are 409s with structured detail
(``code``/``reason``), and in-progress/completed jobs reject
reassignment/reschedule outright.

Booking confirmation: creating a job with a real slot (``scheduled_start``
set, directly or via quote convert-to-job) emails the customer a
``booking_confirmed`` email (best-effort, tenant-branded, Reply-To the
tenant), and so does every later PATCH that moves ``scheduled_start``
(reschedules included). Passwordless (auto-provisioned) customers get an
account-claim magic-link CTA in that email; customers with a password do
not. Creating a job without a schedule, unrelated PATCHes and unscheduling
send nothing.
"""

from datetime import date, datetime, time, timedelta
from typing import Annotated, Any
from uuid import UUID

import structlog
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.analytics import track
from app.availability import (
    DEFAULT_JOB_DURATION,
    NON_BLOCKING_APPOINTMENT_STATUSES,
    busy_periods,
    free_hours,
)
from app.database import get_db
from app.dependencies import CurrentUserDep, TenantDep, single_active_user
from app.dispatch import enforce_assignment_guardrails, ensure_job_mutable
from app.email import send_customer_email, tenant_reply_to
from app.email_templates import booking_confirmed as booking_confirmed_template
from app.models import (
    Appointment,
    Contact,
    Customer,
    Job,
    MediaAsset,
    Quote,
    QuoteLineItem,
    Tenant,
    User,
)
from app.portal_links import magic_link_url
from app.push import notify_staff
from app.rls import set_tenant_in_session
from app.schemas import (
    JobCreate,
    JobMediaCreate,
    JobMediaUpdate,
    JobRead,
    JobUpdate,
    ScheduleSuggestion,
    ScheduleSuggestionDay,
)
from app.work_blocks import (
    WorkBlock,
    daily_working_hours,
    estimate_hours_from_lines,
    plan_working_blocks,
    wall_clock_to_utc_naive,
    working_hours,
)

router = APIRouter(prefix="/jobs", tags=["Jobs"])
logger = structlog.get_logger("api.jobs")
DbDep = Annotated[AsyncSession, Depends(get_db)]


def _job_load_options() -> tuple[Any, ...]:
    """Eager-load everything JobRead derives display fields from."""
    return (
        selectinload(Job.contact),
        selectinload(Job.assignee),
        selectinload(Job.media),
    )


async def _get_job(db: AsyncSession, tenant_id: UUID, job_id: UUID) -> Job:
    await set_tenant_in_session(db, tenant_id)
    result = await db.execute(
        select(Job)
        .options(*_job_load_options())
        .where(Job.id == job_id, Job.tenant_id == tenant_id)
    )
    job = result.scalar_one_or_none()
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")
    return job


async def _validate_assignee(
    db: AsyncSession, tenant_id: UUID, assigned_user_id: UUID | None
) -> None:
    """Assignees must be active staff of the same tenant."""
    if assigned_user_id is None:
        return
    user = await db.get(User, assigned_user_id)
    if user is None or user.tenant_id != tenant_id or not user.is_active:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid assignee")


def merge_contact_notes(notes: str | None, contact_notes: str | None) -> str | None:
    """Merge the CRM contact's notes into a new quote/job's notes.

    Notes typed on the creation screen win and stay first; the contact's
    notes are appended under a "Customer notes:" heading unless they are
    already present (e.g. the caller pre-filled them). Returns ``notes``
    unchanged when the contact has none.
    """
    customer = (contact_notes or "").strip()
    if not customer:
        return notes
    typed = (notes or "").strip()
    if not typed:
        return f"Customer notes: {customer}"
    if customer in typed:
        return notes
    return f"{typed}\n\nCustomer notes: {customer}"


def plan_job_blocks(
    settings: dict[str, Any] | None, start: datetime, end: datetime
) -> list[WorkBlock]:
    """Working-day block plan for a scheduled job.

    Empty when the scheduled span fits within a single working day; otherwise
    the split produced by :func:`app.work_blocks.plan_working_blocks` — the
    caller caps day 1 at ``blocks[0].hours`` and books the rest as
    appointments.
    """
    total_hours = (end - start).total_seconds() / 3600
    _, work_end, _ = working_hours(settings)
    # Day 1 only has the working hours left after the start time; work that
    # cannot finish by closing spills to the next working day even when the
    # total fits inside one full working day. The dispatch daily-hours cap
    # still binds on the distributed day-1 span.
    first_day_hours = (
        (work_end.hour * 60 + work_end.minute) - (start.hour * 60 + start.minute)
    ) / 60.0
    if total_hours <= max(first_day_hours, 0.0):
        return []
    return plan_working_blocks(settings, start.date(), total_hours, first_day_hours=first_day_hours)


def block_appointment_span(
    block: WorkBlock, settings: dict[str, Any] | None
) -> tuple[datetime, datetime]:
    """The calendar span a working-day block appointment occupies."""
    work_start, _, _ = working_hours(settings)
    start_at = wall_clock_to_utc_naive(block.day, work_start)
    return start_at, start_at + timedelta(hours=block.hours)


def scheduled_spans(
    start: datetime,
    end: datetime | None,
    blocks: list[WorkBlock],
    settings: dict[str, Any] | None,
) -> list[tuple[datetime, datetime]]:
    """Every window an assignment puts on the assignee's calendar.

    The job's own (day-1) span — end-less jobs block one hour, matching the
    availability math — plus one span per working-day block appointment.
    """
    spans = [(start, end or start + DEFAULT_JOB_DURATION)]
    spans.extend(block_appointment_span(block, settings) for block in blocks[1:])
    return spans


async def create_block_appointments(
    db: AsyncSession,
    tenant_id: UUID,
    job: Job,
    blocks: list[WorkBlock],
    settings: dict[str, Any] | None,
) -> None:
    """Create one appointment per working-day block beyond day 1.

    Day 1 is represented by the job's own scheduled_start/scheduled_end (the
    availability busy-check counts scheduled jobs too), so appointments cover
    days 2..N, each starting at the tenant's working-day start.
    """
    if len(blocks) < 2:
        return
    total_days = len(blocks)
    for index, block in enumerate(blocks[1:], start=2):
        start_at, end_at = block_appointment_span(block, settings)
        db.add(
            Appointment(
                tenant_id=tenant_id,
                contact_id=job.contact_id,
                job_id=job.id,
                title=f"{job.title} — day {index} of {total_days}",
                start_at=start_at,
                end_at=end_at,
                address=job.address,
                assigned_user_id=job.assigned_user_id,
            )
        )


@router.get("")
async def list_jobs(
    tenant: TenantDep,
    db: DbDep,
    assigned_user_id: UUID | None = Query(default=None),
) -> list[JobRead]:
    """List jobs for the current tenant.

    ``assigned_user_id`` narrows the list to jobs assigned to that staff
    member (the mobile calendar's "Me" view); omitting it returns the whole
    team ("All").
    """
    await set_tenant_in_session(db, tenant.id)
    query = (
        select(Job)
        .options(*_job_load_options())
        .where(Job.tenant_id == tenant.id)
        .order_by(Job.created_at.desc())
    )
    if assigned_user_id is not None:
        query = query.where(Job.assigned_user_id == assigned_user_id)
    result = await db.execute(query)
    return [JobRead.model_validate(j) for j in result.scalars().all()]


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_job(
    data: JobCreate, tenant: TenantDep, current_user: CurrentUserDep, db: DbDep
) -> JobRead:
    """Create a job."""
    await set_tenant_in_session(db, tenant.id)

    contact = await db.get(Contact, data.contact_id)
    if contact is None or contact.tenant_id != tenant.id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid contact")

    if data.quote_id:
        quote = await db.get(Quote, data.quote_id)
        if quote is None or quote.tenant_id != tenant.id:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid quote")

    # Sole-staff tenants never pick an assignee (single-seat plans have no
    # assignment UI): default to the tenant's only active user so the job is
    # never orphaned. Multi-staff tenants keep the explicit choice (or none).
    assigned_user_id = data.assigned_user_id
    if assigned_user_id is None:
        sole_user = await single_active_user(db, tenant.id)
        if sole_user is not None:
            assigned_user_id = sole_user.id
    await _validate_assignee(db, tenant.id, assigned_user_id)

    job = Job(
        tenant_id=tenant.id,
        # Denormalise the contact's current address for display stability
        # unless a site address was supplied; lat/lng stay null.
        **{
            **data.model_dump(),
            "address": data.address or contact.address,
            "postcode": data.postcode or contact.postcode,
            "assigned_user_id": assigned_user_id,
            "notes": merge_contact_notes(data.notes, contact.notes),
        },
    )
    # Multi-day split: a duration beyond the tenant's daily working hours is
    # capped at day 1 here; the remaining blocks become appointments below.
    blocks: list[WorkBlock] = []
    if job.scheduled_start is not None and job.scheduled_end is not None:
        blocks = plan_job_blocks(tenant.settings, job.scheduled_start, job.scheduled_end)
        if blocks:
            job.scheduled_end = job.scheduled_start + timedelta(hours=blocks[0].hours)
    # Dispatch guardrails run before anything is persisted: double-booking and
    # the 10h daily cap reject with a structured 409.
    if job.scheduled_start is not None:
        await enforce_assignment_guardrails(
            db,
            tenant.id,
            assigned_user_id,
            scheduled_spans(job.scheduled_start, job.scheduled_end, blocks, tenant.settings),
        )
    db.add(job)
    await db.flush()
    if blocks:
        await create_block_appointments(db, tenant.id, job, blocks, tenant.settings)
    if job.status == "scheduled":
        scheduled_str = (
            job.scheduled_start.strftime("%a %d %b %H:%M") if job.scheduled_start else "TBC"
        )
        await notify_staff(
            db,
            tenant.id,
            kind="job_scheduled",
            title="Job scheduled",
            body=f"'{job.title}' scheduled for {scheduled_str}.",
            link=f"/job/{job.id}",
        )
    # First scheduling emails the booking confirmation just like a reschedule
    # does — the email dispatches only when the job landed on a real slot.
    if job.scheduled_start is not None:
        await _email_booking_confirmed(db, tenant.id, job)
    await track(
        "job_created",
        tenant_id=tenant.id,
        user_id=current_user.id if current_user is not None else None,
        db=db,
        entity_type="job",
        entity_id=job.id,
        source="quote" if job.quote_id is not None else "manual",
        scheduled=job.scheduled_start is not None,
        multi_day=len(blocks) > 1,
    )
    await db.commit()
    return JobRead.model_validate(await _get_job(db, tenant.id, job.id))


async def _sync_linked_appointments(
    db: AsyncSession, tenant_id: UUID, job: Job, previous_start: datetime | None
) -> list[Appointment]:
    """One-way job → appointment schedule sync (see module docstring).

    Every linked appointment shifts by the job's own movement (new start
    minus ``previous_start``), so the day-2..N block appointments of a
    multi-day job keep their working-day spacing. When the job was previously
    unscheduled there is no movement to apply: the first appointment snaps to
    the job's new slot and the rest keep their offset from it. An end-less
    job schedule keeps each appointment's existing duration; a job being
    unscheduled (no start) leaves its appointments untouched, since
    appointments cannot represent an unscheduled slot.

    Returns the linked appointments (post-shift) so the caller can run the
    dispatch guardrails over their new spans.
    """
    if job.scheduled_start is None:
        return []
    result = await db.execute(
        select(Appointment)
        .where(Appointment.job_id == job.id, Appointment.tenant_id == tenant_id)
        .order_by(Appointment.start_at)
    )
    appointments = list(result.scalars().all())
    if not appointments:
        return []
    if previous_start is not None:
        delta = job.scheduled_start - previous_start
    else:
        delta = job.scheduled_start - appointments[0].start_at
    for index, appointment in enumerate(appointments):
        duration = appointment.end_at - appointment.start_at
        appointment.start_at = appointment.start_at + delta
        # The day-1 appointment (the one landing on the job's own slot) tracks
        # the job's scheduled_end; later blocks keep their planned duration.
        if (
            index == 0
            and job.scheduled_end is not None
            and appointment.start_at == (job.scheduled_start)
        ):
            appointment.end_at = job.scheduled_end
        else:
            appointment.end_at = appointment.start_at + duration
    return appointments


async def _email_booking_confirmed(db: AsyncSession, tenant_id: UUID, job: Job) -> None:
    """Email the customer a booking confirmation for a freshly scheduled job.

    Best-effort and never raises: dispatch gaps surface via
    ``send_customer_email``'s logging. Tenant-branded with the tenant's own
    Reply-To so "need to change it? reply to this email" lands with the
    tradesperson.
    """
    if job.scheduled_start is None:
        return
    try:
        contact = await db.get(Contact, job.contact_id)
        if contact is None:
            logger.warning(
                "booking_confirmed_email_skipped",
                job_id=str(job.id),
                reason="no_contact",
            )
            return
        tenant_row = await db.get(Tenant, tenant_id)
        business_name = tenant_row.name if tenant_row is not None else "Your tradesperson"
        visit_date = job.scheduled_start.strftime("%A %d %B %Y")
        start_time = job.scheduled_start.strftime("%H:%M")
        if job.scheduled_end is not None:
            time_window = f"{start_time} - {job.scheduled_end.strftime('%H:%M')}"
        else:
            time_window = f"from {start_time}"
        address_parts = [part for part in (job.address, job.postcode) if part]
        # Account-claim CTA only for passwordless (auto-provisioned) customers:
        # the magic link lands on the portal claim page where they set a
        # password. Customers who already chose a password get no CTA.
        claim_url: str | None = None
        if tenant_row is not None:
            customer = await db.scalar(
                select(Customer).where(
                    Customer.tenant_id == tenant_id,
                    Customer.contact_id == contact.id,
                    Customer.is_active.is_(True),
                )
            )
            if customer is not None and customer.password_hash is None:
                claim_url = await magic_link_url(db, tenant_row, customer, "/claim")
        subject, html, text = booking_confirmed_template(
            customer_name=contact.name.split()[0] if contact.name else "there",
            business_name=business_name,
            job_title=job.title,
            visit_date=visit_date,
            time_window=time_window,
            address=", ".join(address_parts) if address_parts else None,
            tradie_name=business_name,
            tradie_phone=(
                tenant_row.phone if tenant_row is not None and tenant_row.phone else None
            ),
            claim_url=claim_url,
        )
        await send_customer_email(
            db,
            tenant_id=tenant_id,
            contact_id=contact.id,
            purpose="booking confirmation",
            to_email=contact.email,
            subject=subject,
            html_body=html,
            text_body=text,
            event="booking_confirmed",
            template="booking_confirmed",
            from_name=business_name,
            reply_to=tenant_reply_to(tenant_row, job_id=str(job.id)),
            context={"job_id": str(job.id), "tenant_id": str(tenant_id)},
        )
    except Exception as exc:
        logger.error(
            "booking_confirmed_email_failed",
            job_id=str(job.id),
            error_type=type(exc).__name__,
            error=str(exc)[:300],
        )


@router.patch("/{job_id}")
async def update_job(
    job_id: UUID,
    data: JobUpdate,
    tenant: TenantDep,
    db: DbDep,
) -> JobRead:
    """Update a job's schedule, notes or assignee.

    Dispatch guardrails apply to schedule/assignee changes: in-progress and
    completed jobs are locked (409 ``job_locked``), and the new placement must
    not double-book the assignee or push them over the daily hours cap.
    """
    job = await _get_job(db, tenant.id, job_id)
    changes = data.model_dump(exclude_unset=True)
    schedule_changed = "scheduled_start" in changes or "scheduled_end" in changes
    assignee_changed = "assigned_user_id" in changes
    if schedule_changed or assignee_changed:
        ensure_job_mutable(job)
    if assignee_changed:
        await _validate_assignee(db, tenant.id, changes["assigned_user_id"])
    previous_start = job.scheduled_start
    previous_end = job.scheduled_end
    for key, value in changes.items():
        setattr(job, key, value)
    if (
        "scheduled_start" in changes
        and "scheduled_end" not in changes
        and previous_start is not None
        and previous_end is not None
        and job.scheduled_start is not None
    ):
        job.scheduled_end = previous_end + (job.scheduled_start - previous_start)
    if (
        job.scheduled_start is not None
        and job.scheduled_end is not None
        and job.scheduled_end <= job.scheduled_start
    ):
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="scheduled_end must be after scheduled_start",
        )
    if "scheduled_start" in changes or "scheduled_end" in changes:
        appointments = await _sync_linked_appointments(db, tenant.id, job, previous_start)
        # Guardrails run after the new spans are known but before the booking
        # confirmation email and commit; a rejection rolls the mutation back.
        if job.scheduled_start is not None:
            try:
                await enforce_assignment_guardrails(
                    db,
                    tenant.id,
                    job.assigned_user_id,
                    scheduled_spans(job.scheduled_start, job.scheduled_end, [], None)
                    + [
                        (a.start_at, a.end_at)
                        for a in appointments
                        if a.status not in NON_BLOCKING_APPOINTMENT_STATUSES
                    ],
                    exclude_job_id=job.id,
                    exclude_appointment_ids=frozenset(a.id for a in appointments),
                )
            except HTTPException:
                await db.rollback()
                raise
        # Booking confirmation to the customer on every schedule change that
        # lands on a real slot (first scheduling and reschedules alike;
        # unscheduling sends nothing — the electrician tells them directly).
        if "scheduled_start" in changes and job.scheduled_start != previous_start:
            await _email_booking_confirmed(db, tenant.id, job)
    elif assignee_changed and job.scheduled_start is not None:
        # Pure reassignment: the existing slot moves to another calendar.
        try:
            await enforce_assignment_guardrails(
                db,
                tenant.id,
                job.assigned_user_id,
                scheduled_spans(job.scheduled_start, job.scheduled_end, [], None),
                exclude_job_id=job.id,
            )
        except HTTPException:
            await db.rollback()
            raise
    await db.commit()
    # The assignee/media relationships were loaded by the initial _get_job;
    # expire them so the re-read reflects the values just written.
    db.expire(job, ["assignee", "media"])
    return JobRead.model_validate(await _get_job(db, tenant.id, job.id))


@router.post("/{job_id}/start")
async def start_job(
    job_id: UUID, tenant: TenantDep, current_user: CurrentUserDep, db: DbDep
) -> JobRead:
    """Mark a job as in progress."""
    job = await _get_job(db, tenant.id, job_id)
    job.status = "in_progress"
    await track(
        "job_started",
        tenant_id=tenant.id,
        user_id=current_user.id if current_user is not None else None,
        db=db,
        entity_type="job",
        entity_id=job.id,
    )
    await db.commit()
    return JobRead.model_validate(job)


@router.post("/{job_id}/complete")
async def complete_job(
    job_id: UUID, tenant: TenantDep, current_user: CurrentUserDep, db: DbDep
) -> JobRead:
    """Mark a job as completed."""
    job = await _get_job(db, tenant.id, job_id)
    job.status = "completed"
    job.completed_at = datetime.utcnow()
    await track(
        "job_completed",
        tenant_id=tenant.id,
        user_id=current_user.id if current_user is not None else None,
        db=db,
        entity_type="job",
        entity_id=job.id,
    )
    await db.commit()
    return JobRead.model_validate(job)


@router.post("/{job_id}/cancel")
async def cancel_job(job_id: UUID, tenant: TenantDep, db: DbDep) -> JobRead:
    """Cancel a job."""
    job = await _get_job(db, tenant.id, job_id)
    job.status = "cancelled"
    await db.commit()
    return JobRead.model_validate(job)


@router.delete("/{job_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_job(job_id: UUID, tenant: TenantDep, db: DbDep) -> None:
    """Delete a job."""
    job = await _get_job(db, tenant.id, job_id)
    await db.delete(job)
    await db.commit()


async def _busy_periods(
    db: AsyncSession, tenant_id: UUID, window_start: datetime, window_end: datetime
) -> list[tuple[datetime, datetime]]:
    """Appointments + scheduled jobs overlapping the window, as busy intervals.

    Thin wrapper over :func:`app.availability.busy_periods` — the shared
    implementation used by the public quote-page availability endpoint, so
    staff and customers see the same calendar.
    """
    return await busy_periods(db, tenant_id, window_start, window_end)


def _free_hours(
    day: date,
    work_start: time,
    work_end: time,
    busy: list[tuple[datetime, datetime]],
) -> float:
    """Unbooked hours inside one day's working window."""
    return free_hours(day, work_start, work_end, busy)


# How far ahead the schedule suggestion searches for a fitting start.
_SUGGESTION_SEARCH_DAYS = 45


@router.get("/suggest-schedule")
async def suggest_schedule(
    tenant: TenantDep,
    db: DbDep,
    quote_id: UUID | None = Query(default=None),
    hours: float | None = Query(default=None, gt=0),
) -> ScheduleSuggestion:
    """Earliest start where a job's full working-day block sequence fits.

    The work volume comes from ``hours`` directly, or from the quote's
    estimated hours (falling back to its time-billed line items). A candidate
    start only qualifies when EVERY block day has enough free time inside the
    tenant's working hours around existing appointments and scheduled jobs —
    a 3-day job starting Friday loses to one starting Monday when the weekend
    is off and Monday is half-booked.
    """
    await set_tenant_in_session(db, tenant.id)

    total_hours = hours
    if quote_id is not None:
        quote = await db.get(Quote, quote_id)
        if quote is None or quote.tenant_id != tenant.id:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid quote")
        if total_hours is None:
            if quote.estimated_hours is not None:
                total_hours = float(quote.estimated_hours)
            else:
                result = await db.execute(
                    select(QuoteLineItem).where(QuoteLineItem.quote_id == quote.id)
                )
                total_hours = estimate_hours_from_lines(
                    ((float(li.quantity), li.unit) for li in result.scalars().all()),
                    tenant.settings,
                )
    if total_hours is None or total_hours <= 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="hours or a quote with an estimated duration is required",
        )

    work_start, work_end, working_days = working_hours(tenant.settings)
    daily = daily_working_hours(tenant.settings)
    if daily <= 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Tenant working hours are not configured",
        )
    search_start = date.today() + timedelta(days=1)
    # The busy window must cover the search range plus the longest possible
    # block sequence (each block consumes at most one working day).
    max_blocks = int(total_hours // daily) + 2
    window_end = datetime.combine(
        search_start + timedelta(days=_SUGGESTION_SEARCH_DAYS + max_blocks * 7),
        time.max,
    )
    busy = await _busy_periods(db, tenant.id, datetime.combine(search_start, time.min), window_end)

    for offset in range(_SUGGESTION_SEARCH_DAYS):
        candidate = search_start + timedelta(days=offset)
        if candidate.weekday() not in working_days:
            continue
        blocks = plan_working_blocks(tenant.settings, candidate, total_hours)
        if not blocks:
            break
        if all(
            _free_hours(block.day, work_start, work_end, busy) >= block.hours - 1e-6
            for block in blocks
        ):
            return ScheduleSuggestion(
                start_date=candidate,
                start_time=work_start.strftime("%H:%M"),
                days=[ScheduleSuggestionDay(date=block.day, hours=block.hours) for block in blocks],
                is_multi_day=len(blocks) > 1,
            )
    raise HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail=f"No suitable slot found in the next {_SUGGESTION_SEARCH_DAYS} days",
    )


@router.get("/{job_id}")
async def get_job(job_id: UUID, tenant: TenantDep, db: DbDep) -> JobRead:
    """Get a single job."""
    job = await _get_job(db, tenant.id, job_id)
    return JobRead.model_validate(job)


@router.post("/{job_id}/media", status_code=status.HTTP_201_CREATED)
async def attach_job_media(
    job_id: UUID,
    data: JobMediaCreate,
    tenant: TenantDep,
    db: DbDep,
) -> JobRead:
    """Attach an uploaded photo to a job, labelled before/after/general."""
    job = await _get_job(db, tenant.id, job_id)
    asset = MediaAsset(
        tenant_id=tenant.id,
        job_id=job.id,
        file_url=data.file_url,
        file_key=data.file_key,
        mime_type=data.mime_type,
        size_bytes=data.size_bytes,
        source=data.source,
        kind=data.kind,
    )
    db.add(asset)
    await db.commit()
    # The media relationship was loaded by the initial _get_job and the
    # session does not expire on commit — expire it so the re-read sees the
    # newly attached asset.
    db.expire(job, ["media"])
    return JobRead.model_validate(await _get_job(db, tenant.id, job.id))


@router.patch("/{job_id}/media/{asset_id}")
async def update_job_media(
    job_id: UUID,
    asset_id: UUID,
    data: JobMediaUpdate,
    tenant: TenantDep,
    db: DbDep,
) -> JobRead:
    """Relabel a job photo (before/after/general)."""
    job = await _get_job(db, tenant.id, job_id)
    asset = await db.get(MediaAsset, asset_id)
    if asset is None or asset.tenant_id != tenant.id or asset.job_id != job.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Media asset not found")
    asset.kind = data.kind
    await db.commit()
    db.expire(job, ["media"])
    return JobRead.model_validate(await _get_job(db, tenant.id, job.id))
