"""Amendment 4 EICR drafting, remedial quote and issue integration tests."""

from typing import Any
from unittest.mock import AsyncMock, patch
from uuid import UUID, uuid4

import pytest
from app.config import settings
from app.models import Quote, Subscription
from app.rls import set_tenant_in_session
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

pytestmark = pytest.mark.asyncio

ATTESTATION = "I have verified this report against the inspection, test results and current BS 7671 requirements."


async def _job(client: AsyncClient, db: AsyncSession) -> dict[str, Any]:
    tenant_id = UUID(client.headers["X-Tenant-ID"])
    db.add(Subscription(tenant_id=tenant_id, plan_key="pro", status="active"))
    await db.commit()
    contact = await client.post(
        "/contacts",
        json={"name": "Certificate Customer", "email": "certificate@example.com"},
    )
    assert contact.status_code == 201, contact.text
    response = await client.post(
        "/jobs",
        json={"contact_id": contact.json()["id"], "title": "EICR inspection"},
    )
    assert response.status_code == 201, response.text
    return response.json()  # type: ignore[no-any-return]


def _complete_payload(certificate: dict[str, Any]) -> dict[str, Any]:
    return {
        **certificate["payload"],
        "client_name": "Certificate Customer",
        "client_address": "1 Client Road",
        "installation_address": "1 Client Road",
        "inspection_date": "2026-12-29",
        "inspector_name": "Qualified Reviewer",
        "qualification_reference": "CPS-TEST-1",
        "extent": "Whole flat, all final circuits",
        "limitations": "Loft insulation not moved",
        "overall_assessment": "unsatisfactory",
        "supply_details": "TN-C-S, 100A supply",
        "circuits": [
            {
                "circuit_reference": "Circuit 1",
                "description": "Kitchen sockets",
                "protective_device": "RCBO",
                "rating_amps": "32",
                "zs_ohms": "0.45",
                "insulation_resistance_megohms": "500",
                "polarity_verified": True,
                "rcd_trip_ms": "22",
                "notes": "Verified by reviewer",
            }
        ],
    }


async def _draft(client: AsyncClient, db: AsyncSession) -> dict[str, Any]:
    job = await _job(client, db)
    response = await client.post(
        "/certificates/draft",
        json={
            "job_id": job["id"],
            "transcript": (
                "Circuit 1 has no RCD protection, code C2. "
                "Circuit 2 has exposed live parts, code C1."
            ),
        },
    )
    assert response.status_code == 201, response.text
    return response.json()  # type: ignore[no-any-return]


async def test_certificate_draft_requires_pro_tier(
    uncomped_admin_client: AsyncClient, db: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "llm_provider_mode", "deterministic")
    job = await _job(uncomped_admin_client, db)
    subscription = await db.scalar(
        select(Subscription).where(
            Subscription.tenant_id == UUID(uncomped_admin_client.headers["X-Tenant-ID"])
        )
    )
    assert subscription is not None
    subscription.plan_key = "sole_trader"
    await db.commit()

    response = await uncomped_admin_client.post(
        "/certificates/draft",
        json={"job_id": job["id"], "transcript": "Circuit 1 polarity verified."},
    )

    assert response.status_code == 403
    detail = response.json()["detail"]
    assert detail["detail"] == "feature_not_in_plan"
    assert detail["feature"] == "certificates"
    assert "Pro" in detail["upgrade_hint"]


async def test_ai_draft_creates_reviewable_c1_c2_remedial_quote(
    uncomped_admin_client: AsyncClient, db: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "llm_provider_mode", "deterministic")

    certificate = await _draft(uncomped_admin_client, db)

    assert certificate["status"] == "draft"
    assert certificate["standard"] == "BS 7671:2018+A4:2026"
    assert certificate["payload"]["overall_assessment"] == "unsatisfactory"
    assert certificate["payload"]["inspection_date"] is not None  # prefilled from job
    assert [item["code"] for item in certificate["payload"]["observations"]] == ["C2", "C1"]
    assert certificate["ai_metadata"]["source_transcript"]
    assert certificate["remedial_quote_id"] is not None
    quote = await uncomped_admin_client.get(f"/quotes/{certificate['remedial_quote_id']}")
    assert quote.status_code == 200, quote.text
    assert quote.json()["status"] == "draft"
    assert len(quote.json()["line_items"]) >= 2


async def test_incomplete_certificate_cannot_issue_until_signed_review(
    uncomped_admin_client: AsyncClient, db: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "llm_provider_mode", "deterministic")
    certificate = await _draft(uncomped_admin_client, db)

    incomplete = await uncomped_admin_client.post(
        f"/certificates/{certificate['id']}/issue",
        json={"signer_name": "Qualified Reviewer", "attestation": ATTESTATION},
    )
    assert incomplete.status_code == 422
    assert incomplete.json()["detail"]["code"] == "certificate_incomplete"

    updated = await uncomped_admin_client.patch(
        f"/certificates/{certificate['id']}",
        json={"payload": _complete_payload(certificate)},
    )
    assert updated.status_code == 200, updated.text
    issued = await uncomped_admin_client.post(
        f"/certificates/{certificate['id']}/issue",
        json={"signer_name": "Qualified Reviewer", "attestation": ATTESTATION},
    )
    assert issued.status_code == 200, issued.text
    assert issued.json()["status"] == "issued"
    assert issued.json()["certificate_number"].startswith("EICR-")
    assert issued.json()["issued_by_name"] == "Qualified Reviewer"
    assert issued.json()["signature_attestation"] == ATTESTATION

    immutable = await uncomped_admin_client.patch(
        f"/certificates/{certificate['id']}",
        json={"payload": _complete_payload(certificate)},
    )
    assert immutable.status_code == 409

    pdf = await uncomped_admin_client.get(f"/certificates/{certificate['id']}/pdf")
    assert pdf.status_code == 200
    assert pdf.headers["content-type"] == "application/pdf"
    assert pdf.content.startswith(b"%PDF")
    assert b"/Type /Page" in pdf.content


async def test_quote_failure_preserves_draft_and_retries_without_duplicate(
    uncomped_admin_client: AsyncClient, db: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "llm_provider_mode", "deterministic")
    job = await _job(uncomped_admin_client, db)
    with patch(
        "app.routers.certificates._generate_quote_impl",
        new=AsyncMock(side_effect=RuntimeError("quote unavailable")),
    ):
        response = await uncomped_admin_client.post(
            "/certificates/draft",
            json={
                "job_id": job["id"],
                "transcript": "Circuit 1 has no RCD protection, code C2.",
            },
        )
    certificate = response.json()
    assert response.status_code == 201
    assert certificate["remedial_quote_error"]
    assert certificate["remedial_quote_id"] is None

    retry = await uncomped_admin_client.post(f"/certificates/{certificate['id']}/remedial-quote")
    assert retry.status_code == 200, retry.text
    assert retry.json()["remedial_quote_id"] is not None
    assert retry.json()["remedial_quote_error"] is None
    quotes = await db.scalars(
        select(Quote).where(Quote.tenant_id == UUID(uncomped_admin_client.headers["X-Tenant-ID"]))
    )
    assert len(quotes.all()) == 1


async def test_ai_failure_preserves_transcript_for_manual_completion(
    uncomped_admin_client: AsyncClient, db: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "llm_provider_mode", "deterministic")
    job = await _job(uncomped_admin_client, db)
    with patch(
        "app.routers.certificates.generate_certificate_draft",
        new=AsyncMock(side_effect=RuntimeError("provider unavailable")),
    ):
        response = await uncomped_admin_client.post(
            "/certificates/draft",
            json={"job_id": job["id"], "transcript": "Circuit 1 polarity verified."},
        )

    assert response.status_code == 201
    certificate = response.json()
    assert certificate["generation_error"]
    assert certificate["ai_metadata"]["source_transcript"] == "Circuit 1 polarity verified."


async def test_manual_c1_observation_creates_remedial_quote(
    uncomped_admin_client: AsyncClient, db: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "llm_provider_mode", "deterministic")
    certificate = await _draft(uncomped_admin_client, db)
    payload = certificate["payload"]
    payload["observations"] = [
        {
            "code": "C1",
            "description": "Exposed live terminal identified during review",
            "circuit_reference": "Circuit 3",
            "location": "Consumer unit",
            "remedial_action": "Isolate and replace the damaged terminal",
        }
    ]

    response = await uncomped_admin_client.patch(
        f"/certificates/{certificate['id']}", json={"payload": payload}
    )

    assert response.status_code == 200, response.text
    assert response.json()["remedial_quote_id"] is not None


async def test_certificate_is_not_accessible_across_tenants(
    uncomped_admin_client: AsyncClient,
    client: AsyncClient,
    db: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "llm_provider_mode", "deterministic")
    certificate = await _draft(uncomped_admin_client, db)
    slug = f"other-{uuid4().hex[:8]}"
    password = "other-password-123"
    created = await client.post(
        "/tenants",
        json={
            "slug": slug,
            "name": "Other Electrical",
            "admin_email": "other@example.com",
            "admin_password": password,
            "admin_name": "Other Owner",
        },
    )
    assert created.status_code == 201, created.text
    other_tenant_id = UUID(created.json()["id"])
    await set_tenant_in_session(db, other_tenant_id)
    other_subscription = await db.scalar(
        select(Subscription).where(Subscription.tenant_id == other_tenant_id)
    )
    assert other_subscription is not None
    other_subscription.plan_key = "pro"
    await db.commit()
    login = await client.post(
        "/auth/token", json={"email": "other@example.com", "password": password}
    )
    assert login.status_code == 200

    response = await client.get(
        f"/certificates/{certificate['id']}",
        headers={
            "X-Tenant-ID": created.json()["id"],
            "host": f"{slug}.localhost",
            "Authorization": f"Bearer {login.json()['access_token']}",
        },
    )

    assert response.status_code == 404, response.text


async def test_draft_prefills_identity_from_job_contact_and_tenant(
    uncomped_admin_client: AsyncClient, db: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "llm_provider_mode", "deterministic")
    tenant_id = UUID(uncomped_admin_client.headers["X-Tenant-ID"])
    db.add(Subscription(tenant_id=tenant_id, plan_key="pro", status="active"))
    await db.commit()
    contact = await uncomped_admin_client.post(
        "/contacts",
        json={
            "name": "Prefill Customer",
            "email": "prefill@example.com",
            "phone": "07123456789",
            "address": "1 Client Road",
            "postcode": "SK8 2BB",
            "property_type": "Detached house",
        },
    )
    assert contact.status_code == 201, contact.text
    job = await uncomped_admin_client.post(
        "/jobs",
        json={
            "contact_id": contact.json()["id"],
            "title": "EICR at rental",
            "address": "9 Site Street",
            "postcode": "SK8 1AA",
        },
    )
    assert job.status_code == 201, job.text
    response = await uncomped_admin_client.post(
        "/certificates/draft",
        json={"job_id": job.json()["id"], "transcript": "Circuit 1 polarity verified."},
    )
    assert response.status_code == 201, response.text
    payload = response.json()["payload"]
    assert payload["client_name"] == "Prefill Customer"
    assert payload["client_address"] == "1 Client Road, SK8 2BB"
    assert payload["client_email"] == "prefill@example.com"
    assert payload["client_phone"] == "07123456789"
    # Job site address wins over the customer address for the installation.
    assert payload["installation_address"] == "9 Site Street, SK8 1AA"
    assert payload["job_reference"] == "EICR at rental"
    assert payload["premises_type"] == "Detached house"
    assert payload["inspector_name"]
    assert payload["inspector_company"]
    assert payload["inspection_date"] is not None
    sources = response.json()["ai_metadata"]["prefill_sources"]
    assert sources["client_name"] == "Customer record"
    assert sources["installation_address"] == "Job site address"


async def test_ai_failure_still_prefills_identity(
    uncomped_admin_client: AsyncClient, db: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "llm_provider_mode", "deterministic")
    job = await _job(uncomped_admin_client, db)
    with patch(
        "app.routers.certificates.generate_certificate_draft",
        new=AsyncMock(side_effect=RuntimeError("provider unavailable")),
    ):
        response = await uncomped_admin_client.post(
            "/certificates/draft",
            json={"job_id": job["id"], "transcript": "Circuit 1 polarity verified."},
        )
    assert response.status_code == 201, response.text
    assert response.json()["payload"]["client_name"] == "Certificate Customer"
    assert response.json()["payload"]["client_email"] == "certificate@example.com"


async def test_ai_payload_null_and_object_circuit_values_coerce() -> None:
    """#696 regression: AI emits null/object/list for unknown measurements.

    Production logs showed certificate_draft_invalid with string_type errors
    at circuits[1].insulation_resistance_megohms / rcd_trip_ms — the model
    returned null for the second circuit's unknown readings and validation
    rejected the whole draft.
    """
    from app.schemas import CertificatePayload

    payload = CertificatePayload.model_validate(
        {
            "client_name": None,
            "circuits": [
                {
                    "circuit_reference": "1",
                    "insulation_resistance_megohms": ">200",
                    "rcd_trip_ms": 24,
                    "rating_amps": 32,
                    "zs_ohms": "0.42",
                },
                {
                    "circuit_reference": 2,
                    "insulation_resistance_megohms": None,
                    "rcd_trip_ms": None,
                    "rating_amps": {"value": 6},
                    "zs_ohms": [0.85],
                    "notes": None,
                },
            ],
            "observations": [{"code": "c2", "description": None}],
        }
    )
    assert payload.client_name == ""
    assert payload.circuits[0].insulation_resistance_megohms == ">200"
    assert payload.circuits[0].rcd_trip_ms == "24"
    assert payload.circuits[1].insulation_resistance_megohms == ""
    assert payload.circuits[1].rcd_trip_ms == ""
    assert payload.circuits[1].rating_amps == "6"
    assert payload.circuits[1].zs_ohms == "0.85"
    assert payload.observations[0].code == "C2"
    assert payload.observations[0].description == ""
