"""AI-assisted EICR drafts, remedial quotes and reviewed A4 issue."""

import asyncio
from datetime import datetime
from decimal import Decimal
from io import BytesIO
from typing import Annotated
from uuid import UUID, uuid4

import structlog
from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai_telemetry import AiCallContext
from app.calculations import calculate_quote_totals
from app.certificate_pdf import generate_certificate_pdf
from app.config import settings
from app.database import get_db
from app.dependencies import ActiveUserDep, AiAllowanceDep, TenantDep, require_tier_feature
from app.llm_privacy import direct_identifiers
from app.models import (
    Contact,
    ElectricalCertificate,
    Job,
    MediaAsset,
    Quote,
    QuoteLineItem,
    Tenant,
    User,
)
from app.rag.certificates import generate_certificate_draft
from app.rag.vision import ImageRef, build_data_url, caption_images
from app.rls import set_tenant_in_session
from app.routers.files import s3_client
from app.routers.invoices import _load_invoice_logo
from app.routers.quotes import _generate_quote_impl
from app.schemas import (
    CertificateDraftCreate,
    CertificateIssueRequest,
    CertificatePayload,
    CertificateRead,
    CertificateUpdate,
    QuoteGenerateRequest,
)

router = APIRouter(
    prefix="/certificates",
    tags=["Certificates"],
    dependencies=[Depends(require_tier_feature("certificates"))],
)
DbDep = Annotated[AsyncSession, Depends(get_db)]
logger = structlog.getLogger(__name__)


async def _get_certificate(
    db: AsyncSession, tenant: Tenant, certificate_id: UUID
) -> ElectricalCertificate:
    await set_tenant_in_session(db, tenant.id)
    certificate = await db.get(ElectricalCertificate, certificate_id)
    if certificate is None or certificate.tenant_id != tenant.id:
        raise HTTPException(status_code=404, detail="Certificate not found")
    return certificate


def _media_object(file_key: str) -> bytes:
    result = s3_client().get_object(Bucket=settings.minio_bucket, Key=file_key)
    return result["Body"].read()  # type: ignore[no-any-return]


async def _source_photo(
    db: AsyncSession,
    tenant: Tenant,
    job: Job,
    media_asset_id: UUID | None,
    user: User,
) -> tuple[MediaAsset | None, list[str]]:
    if media_asset_id is None:
        return None, []
    asset = await db.get(MediaAsset, media_asset_id)
    if (
        asset is None
        or asset.tenant_id != tenant.id
        or asset.job_id != job.id
        or not (asset.mime_type or "").lower().startswith("image/")
    ):
        raise HTTPException(status_code=400, detail="Invalid job photo")
    try:
        if asset.file_key:
            content = await asyncio.to_thread(_media_object, asset.file_key)
            data_url = build_data_url(content, asset.mime_type or "image/jpeg")
            if not data_url:
                return asset, []
            images = [ImageRef(url=data_url, mime_type=asset.mime_type or "image/jpeg")]
        elif asset.file_url.lower().startswith(("http://", "https://")):
            images = [ImageRef(url=asset.file_url, mime_type=asset.mime_type or "image/jpeg")]
        else:
            return asset, []
        observations = await caption_images(
            images,
            telemetry=AiCallContext(
                feature="certificate_photo",
                db=db,
                tenant_id=tenant.id,
                user_id=user.id,
            ),
        )
        return asset, observations
    except Exception as exc:
        logger.warning(
            "certificate_photo_unavailable",
            tenant_id=str(tenant.id),
            error_type=type(exc).__name__,
        )
        return asset, []


async def _create_remedial_quote(
    db: AsyncSession,
    tenant: Tenant,
    certificate: ElectricalCertificate,
    current_user: User,
) -> None:
    observations = CertificatePayload.model_validate(certificate.payload).observations
    remedial = [item for item in observations if item.code in {"C1", "C2"}]
    if not remedial:
        certificate.remedial_quote_error = None
        return
    if certificate.remedial_quote_id is not None:
        certificate.remedial_quote_error = None
        return

    description = "\n".join(
        f"{item.code}: {item.description}. {item.remedial_action}".strip() for item in remedial
    )
    try:
        generated = await _generate_quote_impl(
            QuoteGenerateRequest(
                contact_id=certificate.contact_id,
                description=f"Remedial work required from EICR observations:\n{description}",
            ),
            tenant,
            current_user,
            db,
        )
        certificate.remedial_quote_id = generated.id
        missing = 0
        quote = await db.get(Quote, generated.id)
        if quote is not None:
            await db.refresh(quote, ["line_items"])
            quote.extra_data = {
                **(quote.extra_data or {}),
                "certificate_id": str(certificate.id),
                "remedial_observation_count": len(remedial),
            }
            missing = max(0, len(remedial) - len(quote.line_items))
            for index in range(missing):
                observation = remedial[len(quote.line_items) + index]
                quote.line_items.append(
                    QuoteLineItem(
                        tenant_id=tenant.id,
                        quote_id=quote.id,
                        description=f"{observation.code}: {observation.description} — pricing requires review",
                        quantity=Decimal("1"),
                        unit_price=Decimal("0"),
                        total=Decimal("0"),
                        ai_generated=False,
                    )
                )
            if missing:
                calculate_quote_totals(quote)
        certificate.remedial_quote_error = None
        if missing:
            certificate.ai_metadata = {
                **certificate.ai_metadata,
                "remedial_pricing_review_required": True,
            }
    except Exception as exc:
        certificate.remedial_quote_error = (
            "The remedial quote could not be generated. Review the observations and retry."
        )
        logger.warning(
            "certificate_remedial_quote_failed",
            tenant_id=str(tenant.id),
            certificate_id=str(certificate.id),
            error_type=type(exc).__name__,
            error=str(exc)[:200],
        )
    await db.commit()


def _issue_errors(certificate: ElectricalCertificate) -> list[str]:
    payload = CertificatePayload.model_validate(certificate.payload)
    errors: list[str] = []
    required = {
        "client_name": "Client name",
        "installation_address": "Installation address",
        "inspection_date": "Inspection date",
        "inspector_name": "Inspector name",
        "extent": "Extent of inspection",
    }
    for key, label in required.items():
        if not getattr(payload, key):
            errors.append(label)
    if not payload.circuits:
        errors.append("At least one circuit test result")
    if payload.overall_assessment == "needs_review":
        errors.append("Overall assessment must be reviewed")
    remedial = [item for item in payload.observations if item.code in {"C1", "C2"}]
    if remedial and payload.overall_assessment != "unsatisfactory":
        errors.append("C1/C2 observations require an unsatisfactory assessment")
    if remedial and certificate.remedial_quote_id is None:
        errors.append("C1/C2 observations require a linked remedial quote")
    if certificate.generation_error:
        errors.append("Resolve the certificate generation failure or complete the fields manually")
    if certificate.remedial_quote_error:
        errors.append("Review or retry the remedial quote")
    return errors


@router.get("", response_model=list[CertificateRead])
async def list_certificates(
    tenant: TenantDep,
    current_user: ActiveUserDep,
    db: DbDep,
    job_id: UUID | None = Query(default=None),
) -> list[CertificateRead]:
    await set_tenant_in_session(db, tenant.id)
    query = select(ElectricalCertificate).where(ElectricalCertificate.tenant_id == tenant.id)
    if job_id:
        query = query.where(ElectricalCertificate.job_id == job_id)
    records = (await db.scalars(query.order_by(ElectricalCertificate.created_at.desc()))).all()
    return [CertificateRead.model_validate(record) for record in records]


@router.post("/draft", response_model=CertificateRead, status_code=status.HTTP_201_CREATED)
@router.post("", response_model=CertificateRead, status_code=status.HTTP_201_CREATED)
async def draft_certificate(
    data: CertificateDraftCreate,
    tenant: TenantDep,
    current_user: ActiveUserDep,
    db: DbDep,
    allowance: AiAllowanceDep,
) -> CertificateRead:
    await set_tenant_in_session(db, tenant.id)
    job = await db.get(Job, data.job_id)
    if job is None or job.tenant_id != tenant.id:
        raise HTTPException(status_code=404, detail="Job not found")
    media, photo_observations = await _source_photo(
        db, tenant, job, data.media_asset_id, current_user
    )
    certificate = ElectricalCertificate(
        tenant_id=tenant.id,
        job_id=job.id,
        contact_id=job.contact_id,
        source_media_id=media.id if media else None,
        payload=CertificatePayload().model_dump(mode="json"),
        ai_metadata={
            "source_transcript": data.transcript,
            "photo_observations": photo_observations,
            "review_required": True,
        },
    )
    contact = await db.get(Contact, job.contact_id)
    try:
        payload, metadata = await generate_certificate_draft(
            data.transcript,
            photo_observations,
            privacy_identifiers=direct_identifiers(contact, tenant),
            telemetry=AiCallContext(
                feature="certificate_draft",
                db=db,
                tenant_id=tenant.id,
                user_id=current_user.id,
            ),
        )
        certificate.payload = payload.model_dump(mode="json")
        certificate.ai_metadata = {**certificate.ai_metadata, **metadata}
    except RuntimeError:
        certificate.generation_error = "AI drafting failed. The source transcript is saved; retry or complete the report manually."
    db.add(certificate)
    await db.flush()
    await _create_remedial_quote(db, tenant, certificate, current_user)
    await db.commit()
    await db.refresh(certificate)
    return CertificateRead.model_validate(certificate)


@router.get("/{certificate_id}", response_model=CertificateRead)
async def get_certificate(
    certificate_id: UUID,
    tenant: TenantDep,
    current_user: ActiveUserDep,
    db: DbDep,
) -> CertificateRead:
    return CertificateRead.model_validate(await _get_certificate(db, tenant, certificate_id))


@router.patch("/{certificate_id}", response_model=CertificateRead)
async def update_certificate(
    certificate_id: UUID,
    data: CertificateUpdate,
    tenant: TenantDep,
    current_user: ActiveUserDep,
    db: DbDep,
) -> CertificateRead:
    certificate = await _get_certificate(db, tenant, certificate_id)
    if certificate.status != "draft":
        raise HTTPException(status_code=409, detail="Issued certificates are immutable")
    certificate.payload = data.payload.model_dump(mode="json")
    certificate.generation_error = None
    certificate.ai_metadata = {
        **certificate.ai_metadata,
        "manual_review_edited": True,
        "review_required": True,
    }
    await _create_remedial_quote(db, tenant, certificate, current_user)
    await db.commit()
    await db.refresh(certificate)
    return CertificateRead.model_validate(certificate)


@router.post("/{certificate_id}/remedial-quote", response_model=CertificateRead)
async def retry_remedial_quote(
    certificate_id: UUID,
    tenant: TenantDep,
    current_user: ActiveUserDep,
    db: DbDep,
) -> CertificateRead:
    certificate = await _get_certificate(db, tenant, certificate_id)
    if certificate.status != "draft":
        raise HTTPException(status_code=409, detail="Issued certificates are immutable")
    await _create_remedial_quote(db, tenant, certificate, current_user)
    await db.refresh(certificate)
    return CertificateRead.model_validate(certificate)


@router.post("/{certificate_id}/issue", response_model=CertificateRead)
async def issue_certificate(
    certificate_id: UUID,
    data: CertificateIssueRequest,
    tenant: TenantDep,
    current_user: ActiveUserDep,
    db: DbDep,
) -> CertificateRead:
    certificate = await _get_certificate(db, tenant, certificate_id)
    if certificate.status != "draft":
        raise HTTPException(status_code=409, detail="Certificate is already issued")
    errors = _issue_errors(certificate)
    if errors:
        raise HTTPException(
            status_code=422, detail={"code": "certificate_incomplete", "fields": errors}
        )
    certificate.status = "issued"
    certificate.certificate_number = f"EICR-{uuid4().hex[:8].upper()}"
    certificate.issued_at = datetime.utcnow()
    certificate.issued_by_id = current_user.id
    certificate.issued_by_name = data.signer_name.strip()
    certificate.signature_attestation = data.attestation
    await db.commit()
    await db.refresh(certificate)
    return CertificateRead.model_validate(certificate)


@router.get("/{certificate_id}/pdf")
async def certificate_pdf(
    certificate_id: UUID, tenant: TenantDep, current_user: ActiveUserDep, db: DbDep
) -> StreamingResponse:
    certificate = await _get_certificate(db, tenant, certificate_id)
    logo = await asyncio.to_thread(_load_invoice_logo, tenant)
    content = await asyncio.to_thread(generate_certificate_pdf, certificate, tenant, logo)
    filename = f"{certificate.certificate_number or 'eicr-draft'}.pdf"
    return StreamingResponse(
        BytesIO(content),
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{filename}"'},
    )
