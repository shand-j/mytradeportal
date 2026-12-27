"""Public web signup for trade businesses and their first administrator."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.analytics import track
from app.audit import write_audit_log
from app.config import APP_STORE_URL, settings
from app.database import get_db
from app.email import send_event_email
from app.email_templates import signup_welcome
from app.limiter import limiter
from app.models import Subscription, Tenant
from app.plans import get_plan
from app.routers.tenants import create_tenant
from app.schemas import PublicBusinessSignupCreate, TenantCreate, TokenResponse
from app.security import create_access_token

router = APIRouter(prefix="/auth", tags=["Auth"])
DbDep = Annotated[AsyncSession, Depends(get_db)]
CURRENT_LEGAL_VERSION = "2026-11-20"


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
    """Create a web-first business account without exposing the setup token."""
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
                    admin_email=data.email,
                    admin_password=data.password,
                    admin_name=data.full_name.strip(),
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

    trial = await db.scalar(select(Subscription).where(Subscription.tenant_id == result.id))
    if trial is not None:
        trial.plan_key = plan.key

    admin = result.admin_user
    accepted_at = datetime.now(UTC).isoformat()
    price_gbp = plan.monthly_price_gbp if data.interval == "month" else plan.annual_price_gbp
    tenant = await db.get(Tenant, result.id)
    if tenant is None:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR)
    tenant.settings = {
        **tenant.settings,
        "legal_acceptance": {
            "accepted_at": accepted_at,
            "terms_accepted": True,
            "terms_version": CURRENT_LEGAL_VERSION,
            "dpa_version": CURRENT_LEGAL_VERSION,
            "privacy_version": CURRENT_LEGAL_VERSION,
            "user_id": str(admin.id),
            "email": admin.email,
            "plan_key": plan.key,
            "interval": data.interval,
            "price_gbp": price_gbp,
            "currency": "GBP",
            "vat_treatment": "ex_vat",
        },
    }
    await write_audit_log(
        db,
        tenant_id=result.id,
        actor=None,
        action="tenant.terms_accepted",
        entity_type="tenant",
        entity_id=result.id,
        payload={
            "user_id": str(admin.id),
            "accepted_at": accepted_at,
            "terms_version": CURRENT_LEGAL_VERSION,
            "dpa_version": CURRENT_LEGAL_VERSION,
            "plan_key": plan.key,
            "interval": data.interval,
            "price_gbp": price_gbp,
            "source": "web_signup",
        },
    )
    await track(
        "web_signup_completed",
        tenant_id=result.id,
        user_id=admin.id,
        db=db,
        source="subscribe",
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
