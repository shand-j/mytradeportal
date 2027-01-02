"""Pre-signup email capture for app downloaders.

John's decision (2027-01-02): in-app plan prices are shown only with an
email capture before signup, so people who download the app but do not
finish registering can be contacted about getting started. Capture is
consent-gated: the client must send ``consent: true`` with the version of
the consent wording shown, and no marketing send may use these rows
without it. Rows are deletable on request and marked converted at signup
(see ``public_signup``) so converted leads are never chased.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.limiter import limiter
from app.models import AppLead

router = APIRouter(prefix="/leads", tags=["Leads"])
DbDep = Annotated[AsyncSession, Depends(get_db)]

CONSENT_VERSION = "app-download-v1"


class AppLeadCreate(BaseModel):
    email: EmailStr
    consent: bool
    consent_version: str = Field(default=CONSENT_VERSION, max_length=50)
    source: Literal["ios_app"] = "ios_app"


class AppLeadDelete(BaseModel):
    email: EmailStr


@router.post("/app-download", status_code=status.HTTP_201_CREATED)
@limiter.limit("10/hour")
async def capture_app_lead(request: Request, data: AppLeadCreate, db: DbDep) -> dict[str, str]:
    """Store (or refresh) a consented pre-signup email. Idempotent by email."""
    if not data.consent:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Consent is required to store your email.",
        )
    email = data.email.strip().lower()
    lead = await db.scalar(select(AppLead).where(AppLead.email == email))
    if lead is None:
        db.add(
            AppLead(
                email=email,
                source=data.source,
                consent=True,
                consent_version=data.consent_version,
            )
        )
    else:
        lead.consent = True
        lead.consent_version = data.consent_version
        lead.source = data.source
    await db.commit()
    return {"status": "captured"}


@router.delete("/app-download", status_code=status.HTTP_204_NO_CONTENT)
@limiter.limit("10/hour")
async def delete_app_lead(request: Request, data: AppLeadDelete, db: DbDep) -> None:
    """Delete a captured email on request. Always 204 (no enumeration)."""
    email = data.email.strip().lower()
    await db.execute(delete(AppLead).where(AppLead.email == email))
    await db.commit()


async def mark_lead_converted(db: AsyncSession, *, email: str, tenant_id: object) -> None:
    """Mark a captured lead converted at signup so it is never chased."""
    lead = await db.scalar(select(AppLead).where(AppLead.email == email.strip().lower()))
    if lead is not None and lead.converted_at is None:
        lead.converted_tenant_id = tenant_id  # type: ignore[assignment]
        lead.converted_at = datetime.now(UTC).replace(tzinfo=None)
