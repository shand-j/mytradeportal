"""Job-page vision draft-aid endpoints.

These endpoints let staff ask the OVHcloud-hosted vision model to look at a
job photo and return **draft aid only** — suggested diagnostics, a test-result
transcription, or (via the existing certificates router) EICR drafting support.
Every response is labelled as requiring human review and must never be used as
a certification decision.
"""

import asyncio
from typing import Annotated
from uuid import UUID

import structlog
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai_telemetry import AiCallContext
from app.config import settings
from app.database import get_db
from app.dependencies import ActiveUserDep, TenantDep, require_tier_feature
from app.llm_privacy import direct_identifiers
from app.models import Contact, Job, MediaAsset, Tenant
from app.rag.vision import (
    ImageRef,
    PhotoObservation,
    build_data_url,
    diagnose_faults,
    redact_observations,
    transcribe_test_results,
)
from app.rls import set_tenant_in_session
from app.routers.files import s3_client

router = APIRouter(prefix="/jobs", tags=["Job vision"])
DbDep = Annotated[AsyncSession, Depends(get_db)]
logger = structlog.getLogger(__name__)


class _JobMediaIn(BaseModel):
    media_asset_id: UUID


class _ObservationOut(BaseModel):
    summary: str = ""
    equipment: str = ""
    condition: str = ""
    safety_notes: str = ""
    confidence: str = ""


class JobVisionDiagnosticsOut(BaseModel):
    draft_aid: bool = True
    unavailable_reason: str | None = None
    summary: str = ""
    suggestions: list[str] = Field(default_factory=list)
    safety_notes: str = ""
    confidence: str = ""
    observations: list[_ObservationOut] = Field(default_factory=list)


class JobVisionTestingOut(BaseModel):
    draft_aid: bool = True
    unavailable_reason: str | None = None
    summary: str = ""
    readings: list[dict[str, str]] = Field(default_factory=list)
    safety_notes: str = ""
    confidence: str = ""


def _media_object(file_key: str) -> bytes:
    result = s3_client().get_object(Bucket=settings.minio_bucket, Key=file_key)
    return result["Body"].read()  # type: ignore[no-any-return]


async def _resolve_job_and_media(
    db: AsyncSession,
    tenant: Tenant,
    job_id: UUID,
    media_asset_id: UUID,
) -> tuple[Job, MediaAsset]:
    await set_tenant_in_session(db, tenant.id)
    job = await db.get(Job, job_id)
    if job is None or job.tenant_id != tenant.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")
    asset = await db.get(MediaAsset, media_asset_id)
    if (
        asset is None
        or asset.tenant_id != tenant.id
        or asset.job_id != job.id
        or not (asset.mime_type or "").lower().startswith("image/")
    ):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid job photo")
    return job, asset


async def _image_refs_for_asset(asset: MediaAsset) -> list[ImageRef]:
    try:
        if asset.file_key:
            content = await asyncio.to_thread(_media_object, asset.file_key)
            data_url = build_data_url(content, asset.mime_type or "image/jpeg")
            if data_url:
                return [ImageRef(url=data_url, mime_type=asset.mime_type or "image/jpeg")]
        elif asset.file_url.lower().startswith(("http://", "https://")):
            return [ImageRef(url=asset.file_url, mime_type=asset.mime_type or "image/jpeg")]
    except Exception as exc:
        logger.warning(
            "job_vision_media_fetch_failed",
            media_asset_id=str(asset.id),
            error_type=type(exc).__name__,
        )
    return []


def _privacy_identifiers(job: Job, tenant: Tenant, contact: Contact | None) -> list[str]:
    return direct_identifiers(contact, tenant)


@router.post(
    "/{job_id}/vision/diagnostics",
    response_model=JobVisionDiagnosticsOut,
    dependencies=[Depends(require_tier_feature("drawing_analysis"))],
)
async def job_vision_diagnostics(
    job_id: UUID,
    data: _JobMediaIn,
    tenant: TenantDep,
    current_user: ActiveUserDep,
    db: DbDep,
) -> JobVisionDiagnosticsOut:
    """Return draft diagnostic suggestions from a single job photo.

    The output is labelled as a draft aid for a qualified electrician to review;
    it is never a definitive diagnosis.
    """
    job, asset = await _resolve_job_and_media(db, tenant, job_id, data.media_asset_id)
    image_refs = await _image_refs_for_asset(asset)
    if not image_refs:
        return JobVisionDiagnosticsOut(
            draft_aid=True,
            unavailable_reason="Photo could not be loaded for analysis",
            summary="Vision unavailable",
        )

    telemetry = AiCallContext(
        feature="job_diagnostics",
        db=db,
        tenant_id=tenant.id,
        user_id=current_user.id,
    )
    try:
        draft = await diagnose_faults(image_refs, telemetry=telemetry)
    except Exception as exc:
        logger.warning("job_diagnostics_failed", error_type=type(exc).__name__)
        return JobVisionDiagnosticsOut(
            draft_aid=True,
            unavailable_reason="Vision analysis failed",
            summary="Vision unavailable",
        )

    contact = await db.get(Contact, job.contact_id) if job.contact_id else None
    redacted = redact_observations(
        [
            PhotoObservation(
                summary=draft.summary, safety_notes=draft.safety_notes, confidence=draft.confidence
            )
        ],
        _privacy_identifiers(job, tenant, contact),
    )[0]

    return JobVisionDiagnosticsOut(
        draft_aid=True,
        summary=redacted.summary,
        suggestions=draft.suggestions,
        safety_notes=redacted.safety_notes,
        confidence=redacted.confidence,
        observations=[
            _ObservationOut(
                summary=redacted.summary,
                safety_notes=redacted.safety_notes,
                confidence=redacted.confidence,
            )
        ],
    )


@router.post(
    "/{job_id}/vision/testing",
    response_model=JobVisionTestingOut,
    dependencies=[Depends(require_tier_feature("drawing_analysis"))],
)
async def job_vision_testing(
    job_id: UUID,
    data: _JobMediaIn,
    tenant: TenantDep,
    current_user: ActiveUserDep,
    db: DbDep,
) -> JobVisionTestingOut:
    """Return a draft transcription of test-result values from a job photo.

    The electrician must confirm every value before recording it; the response
    is labelled as a draft aid only.
    """
    job, asset = await _resolve_job_and_media(db, tenant, job_id, data.media_asset_id)
    image_refs = await _image_refs_for_asset(asset)
    if not image_refs:
        return JobVisionTestingOut(
            draft_aid=True,
            unavailable_reason="Photo could not be loaded for analysis",
            summary="Vision unavailable",
        )

    telemetry = AiCallContext(
        feature="job_test_transcription",
        db=db,
        tenant_id=tenant.id,
        user_id=current_user.id,
    )
    try:
        transcript = await transcribe_test_results(image_refs, telemetry=telemetry)
    except Exception as exc:
        logger.warning("job_test_transcription_failed", error_type=type(exc).__name__)
        return JobVisionTestingOut(
            draft_aid=True,
            unavailable_reason="Vision transcription failed",
            summary="Vision unavailable",
        )

    contact = await db.get(Contact, job.contact_id) if job.contact_id else None
    redacted = redact_observations(
        [
            PhotoObservation(
                summary=transcript.summary,
                safety_notes=transcript.safety_notes,
                confidence=transcript.confidence,
            )
        ],
        _privacy_identifiers(job, tenant, contact),
    )[0]

    return JobVisionTestingOut(
        draft_aid=True,
        summary=redacted.summary,
        readings=transcript.readings,
        safety_notes=redacted.safety_notes,
        confidence=redacted.confidence,
    )
