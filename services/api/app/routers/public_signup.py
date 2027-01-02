"""Public signup for trade businesses and their first administrator.

Shared by web subscribe and native onboarding (#689): the setup token is
injected server-side here, so no client ever carries that secret.
"""

from __future__ import annotations

import re
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import EmailStr  # noqa: TC002 - FastAPI resolves Query annotations at runtime
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.analytics import track
from app.config import APP_STORE_URL, settings
from app.database import get_db
from app.email import send_event_email
from app.email_templates import signup_welcome
from app.legal import record_legal_acceptance
from app.limiter import limiter
from app.models import Tenant, User
from app.plans import get_plan
from app.rls import bypass_rls_for_transaction
from app.routers.public_leads import mark_lead_converted
from app.routers.tenants import create_tenant
from app.schemas import (
    EmailAvailabilityRead,
    PublicBusinessSignupCreate,
    TenantCreate,
    TokenResponse,
)
from app.security import create_access_token

router = APIRouter(prefix="/auth", tags=["Auth"])
DbDep = Annotated[AsyncSession, Depends(get_db)]


def _slug_base(business_name: str) -> str:
    value = re.sub(r"[^a-z0-9]+", "-", business_name.lower()).strip("-")[:40]
    return value if len(value) >= 2 else "business"


@router.post("/signup", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
@limiter.limit("10/hour")
async def signup_business(
    request: Request,
    data: PublicBusinessSignupCreate,
    db: DbDep,
) -> TokenResponse:
    """Create a business account without exposing the setup token."""
    try:
        plan = get_plan(data.plan_key)
    except KeyError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unknown plan",
        ) from None

    result = None
    for _ in range(5):
        slug = f"{_slug_base(data.business_name)}-{uuid4().hex[:6]}"
        try:
            result = await create_tenant(
                TenantCreate(
                    slug=slug,
                    name=data.business_name.strip(),
                    email=data.email,
                    phone=data.phone,
                    address=data.address,
                    postcode=data.postcode,
                    admin_email=data.email,
                    admin_password=data.password,
                    admin_name=data.full_name.strip(),
                    plan_key=plan.key,
                ),
                db,
                x_setup_token=settings.setup_token or None,
            )
            break
        except HTTPException as exc:
            if exc.status_code == status.HTTP_409_CONFLICT and "slug" in str(exc.detail):
                continue
            raise
    if result is None or result.admin_user is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Could not create a unique business portal. Please try again.",
        )

    admin = result.admin_user
    price_gbp = plan.monthly_price_gbp if data.interval == "month" else plan.annual_price_gbp
    tenant = await db.get(Tenant, result.id)
    if tenant is None:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR)
    await record_legal_acceptance(
        db,
        tenant=tenant,
        user=admin,
        plan_key=plan.key,
        interval=data.interval,
        price_gbp=price_gbp,
        source=data.source,
    )
    await mark_lead_converted(db, email=admin.email, tenant_id=result.id)
    await track(
        "web_signup_completed" if data.source == "web_signup" else "native_signup_completed",
        tenant_id=result.id,
        user_id=admin.id,
        db=db,
        source=data.source,
        plan_key=plan.key,
        interval=data.interval,
    )
    await db.commit()

    subject, html, text = signup_welcome(
        business_name=result.name,
        app_store_url=APP_STORE_URL,
    )
    await send_event_email(
        to_email=admin.email,
        subject=subject,
        html_body=html,
        text_body=text,
        event="web_signup_welcome",
        template="signup_welcome",
        from_name="My Trade Portal",
        context={"tenant_id": str(result.id), "user_id": str(admin.id)},
        tags={"mtp_tenant": str(result.id), "mtp_purpose": "signup_welcome"},
        idempotency_key=f"signup-welcome/{admin.id}",
    )

    return TokenResponse(
        access_token=create_access_token(
            user_id=admin.id,
            tenant_id=result.id,
            role=admin.role,
            email=admin.email,
        ),
        tenant_slug=result.slug,
        user=admin,
    )


@router.get("/email-availability", response_model=EmailAvailabilityRead)
@limiter.limit("10/minute")
async def check_email_availability(
    request: Request,
    db: DbDep,
    email: Annotated[EmailStr, Query()],
) -> EmailAvailabilityRead:
    """Pre-flight duplicate-account check for the onboarding email step.

    Public (no setup token) so the native app never carries that secret
    (#689). This is an account-enumeration surface, so it is rate limited
    per source IP; the signup endpoint's duplicate-email 409 already reveals
    existence to anyone who attempts registration, so the pre-flight adds
    convenience, not a new class of disclosure. Case-insensitive, matching
    the login and tenant-creation guards.
    """
    await bypass_rls_for_transaction(db)
    existing_user = await db.scalar(
        select(User).where(func.lower(User.email) == str(email).lower())
    )
    return EmailAvailabilityRead(email=str(email), available=existing_user is None)
