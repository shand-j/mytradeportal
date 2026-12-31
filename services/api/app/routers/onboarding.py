"""Progressive business onboarding endpoints."""

from datetime import datetime
from typing import Annotated, Any
from urllib.parse import urlparse
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import cast, select, update
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import CurrentUserDep, TenantDep
from app.models import BusinessService, Tenant
from app.rls import set_tenant_in_session
from app.schemas import OnboardingStatusRead, OnboardingStepUpdate

router = APIRouter(prefix="/onboarding", tags=["Onboarding"])
DbDep = Annotated[AsyncSession, Depends(get_db)]


async def _set_tenant(db: AsyncSession, tenant_id: UUID) -> None:
    await set_tenant_in_session(db, tenant_id)


@router.get("/status", response_model=OnboardingStatusRead)
async def get_onboarding_status(
    tenant: TenantDep,
    current_user: CurrentUserDep,
    db: DbDep,
) -> OnboardingStatusRead:
    """Return the current onboarding state for the tenant."""
    await _set_tenant(db, tenant.id)

    progress: dict[str, Any] = tenant.onboarding_progress or {}

    # Launch gate: business identity, compliance, services.
    required_steps = ["business_identity", "compliance", "services"]
    completed_steps = [s for s in required_steps if progress.get(s, {}).get("completed") is True]
    pending_steps = [s for s in required_steps if s not in completed_steps]

    launch_enabled = tenant.status == "active" or (
        len(pending_steps) == 0 and tenant.status in {"onboarding", "provisional"}
    )

    return OnboardingStatusRead(
        status=tenant.status,
        onboarding_progress=progress,
        launch_enabled=launch_enabled,
        pending_steps=pending_steps,
    )


async def _sync_business_services(db: AsyncSession, tenant_id: UUID, value: dict[str, Any]) -> None:
    """Persist the services selected during onboarding as BusinessService rows.

    These rows power the customer quote-request category list and can later be
    enriched with pricing profiles per service.
    """
    services = value.get("services") or []
    if not isinstance(services, list):
        return

    existing = {
        row.category: row
        for row in (
            await db.scalars(select(BusinessService).where(BusinessService.tenant_id == tenant_id))
        ).all()
    }

    selected = set(services)
    for category in selected:
        if category in existing:
            existing[category].is_active = True
            existing[category].is_launch_enabled = True
        else:
            db.add(
                BusinessService(
                    tenant_id=tenant_id,
                    category=category,
                    is_active=True,
                    is_launch_enabled=True,
                )
            )

    for category, row in existing.items():
        if category not in selected:
            row.is_active = False
            row.is_launch_enabled = False


@router.patch("/step/{step_name}", response_model=OnboardingStatusRead)
async def update_onboarding_step(
    step_name: str,
    data: OnboardingStepUpdate,
    tenant: TenantDep,
    current_user: CurrentUserDep,
    db: DbDep,
) -> OnboardingStatusRead:
    """Update a single onboarding step and recalculate launch eligibility."""
    await _set_tenant(db, tenant.id)

    if step_name == "business_identity":
        year = data.value.get("year")
        if year is not None and year != "":
            if isinstance(year, bool) or (isinstance(year, float) and not year.is_integer()):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Year established must be a valid year.",
                )
            try:
                numeric_year = int(year)
            except (TypeError, ValueError):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Year established must be a valid year.",
                ) from None
            current_year = datetime.utcnow().year
            if numeric_year < 1800 or numeric_year > current_year:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Year established must be between 1800 and {current_year}.",
                )

        website = data.value.get("website")
        if isinstance(website, str) and website.strip():
            parsed = urlparse(website.strip())
            if (
                parsed.scheme not in {"http", "https"}
                or not parsed.hostname
                or "." not in parsed.hostname
            ):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Website must be a valid http:// or https:// URL.",
                )

        for key, label in (
            ("quotes_per_week", "Quotes per week"),
            ("avg_minutes_per_quote", "Average minutes per quote"),
        ):
            metric = data.value.get(key)
            if metric is None:
                continue
            if isinstance(metric, bool) or not isinstance(metric, int) or metric < 0:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"{label} must be zero or a positive whole number.",
                )

    if step_name == "branding":
        review_url = data.value.get("review_url")
        if isinstance(review_url, str) and review_url.strip():
            parsed = urlparse(review_url.strip())
            if parsed.scheme != "https" or not parsed.hostname or "." not in parsed.hostname:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Review link must be a valid https:// URL.",
                )

    # Merge this step into onboarding_progress atomically in SQL (#702).
    # get_db commits after the response is sent, so the client's next step
    # PATCH can read the blob before this step's commit lands; a whole-blob
    # read-modify-write from that stale read silently dropped the earlier
    # step (business_identity vanished, launch then failed "pending steps").
    # The JSONB || merge applies to the latest row version once the row lock
    # is granted, so overlapping step writes accumulate instead of clobbering.
    step_entry = {step_name: {"completed": True, "value": data.value}}
    progress: dict[str, Any] = (
        await db.scalar(
            update(Tenant)
            .where(Tenant.id == tenant.id)
            .values(
                onboarding_progress=Tenant.onboarding_progress.op("||")(cast(step_entry, JSONB))
            )
            .returning(Tenant.onboarding_progress)
        )
        or {}
    )
    # The ORM object still holds the pre-merge blob; expire it so the flush
    # below cannot write the stale value back over the merged one.
    db.expire(tenant, ["onboarding_progress"])

    if step_name == "services":
        await _sync_business_services(db, tenant.id, data.value)

    if step_name == "business_identity":
        year = data.value.get("year")
        if year is not None and year != "":
            tenant.year_established = int(year)
        website = data.value.get("website")
        if isinstance(website, str):
            tenant.settings = {
                **(tenant.settings or {}),
                "website": website.strip() or None,
            }

    # Workload metrics captured during onboarding (e.g. in the business
    # identity step) are persisted into tenant.settings verbatim; the
    # time-saved metric is computed client-side from them later.
    metrics = {
        key: int(data.value[key])
        for key in ("quotes_per_week", "avg_minutes_per_quote")
        if isinstance(data.value.get(key), int) and not isinstance(data.value.get(key), bool)
    }
    if metrics:
        tenant.settings = {**(tenant.settings or {}), **metrics}

    # Public review link captured during onboarding (business identity step)
    # lands in tenant.settings so the portal public config can surface it.
    review_url = data.value.get("review_url")
    if isinstance(review_url, str) and review_url:
        tenant.settings = {**(tenant.settings or {}), "review_url": review_url}

    if step_name == "branding":
        # Branding captured in onboarding must land in tenant.settings — that
        # is what Tenant.primary_color and the white-label public config read.
        colour = data.value.get("primary_color")
        if isinstance(colour, str) and colour:
            tenant.settings = {**(tenant.settings or {}), "primary_color": colour}

    if step_name == "tax":
        # VAT answers drive quote/invoice VAT rates (calculations.tenant_vat_rate).
        if "vat_registered" in data.value:
            tenant.vat_registered = bool(data.value["vat_registered"])
        if data.value.get("vat_number"):
            tenant.vat_number = str(data.value["vat_number"])[:12]
        if data.value.get("vat_scheme"):
            tenant.vat_scheme = str(data.value["vat_scheme"])[:50]

    if step_name == "compliance":
        # CPS scheme + membership also land on tenant.settings so they are
        # visible beyond the onboarding_progress blob (admin, profile, quotes).
        compliance_settings = {
            key: data.value[key]
            for key in ("scheme", "membership", "cps_status")
            if data.value.get(key)
        }
        if compliance_settings:
            tenant.settings = {**(tenant.settings or {}), **compliance_settings}

    required_steps = ["business_identity", "compliance", "services"]
    completed_steps = [s for s in required_steps if progress.get(s, {}).get("completed") is True]
    pending_steps = [s for s in required_steps if s not in completed_steps]

    if pending_steps:
        tenant.status = "onboarding"
    elif tenant.status in {"onboarding", "provisional"}:
        tenant.status = "active"
        tenant.launched_at = datetime.utcnow()

    await db.flush()
    # Build the response from the merged progress returned above rather than
    # re-reading the (expired) ORM attribute.
    launch_enabled = tenant.status == "active" or (
        len(pending_steps) == 0 and tenant.status in {"onboarding", "provisional"}
    )
    return OnboardingStatusRead(
        status=tenant.status,
        onboarding_progress=progress,
        launch_enabled=launch_enabled,
        pending_steps=pending_steps,
    )


@router.post("/launch", status_code=status.HTTP_200_OK, response_model=OnboardingStatusRead)
async def launch_business(
    tenant: TenantDep,
    current_user: CurrentUserDep,
    db: DbDep,
) -> OnboardingStatusRead:
    """Mark the business as active once launch-gate steps are complete."""
    await _set_tenant(db, tenant.id)

    progress: dict[str, Any] = tenant.onboarding_progress or {}
    required_steps = ["business_identity", "compliance", "services"]
    completed_steps = [s for s in required_steps if progress.get(s, {}).get("completed") is True]
    pending_steps = [s for s in required_steps if s not in completed_steps]

    if pending_steps:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot launch; pending steps: {', '.join(pending_steps)}",
        )

    tenant.status = "active"
    tenant.launched_at = datetime.utcnow()
    await db.flush()
    return await get_onboarding_status(tenant, current_user, db)
