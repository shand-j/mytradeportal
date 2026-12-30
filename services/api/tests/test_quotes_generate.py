"""Integration tests for AI quote generation endpoint."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from decimal import Decimal
from typing import Any
from unittest.mock import AsyncMock, patch
from uuid import UUID, uuid4

import pytest
from app.config import settings
from app.models import (
    AiCallEvent,
    AuditLog,
    Contact,
    Customer,
    Notification,
    Quote,
    QuoteLineItem,
    QuoteRequest,
    Subscription,
    Tenant,
)
from app.rag.errors import LLM_TIMEOUT, LLMProviderError
from app.rls import set_tenant_in_session
from httpx import AsyncClient
from mtp_shared import BoQGenerateResponse, BoQLineItem
from sqlalchemy import select
from sqlalchemy import update as sa_update
from sqlalchemy.ext.asyncio import AsyncSession


async def _create_tenant(client: AsyncClient, slug: str) -> dict[str, Any]:
    response = await client.post("/tenants", json={"slug": slug, "name": f"{slug} Ltd"})
    assert response.status_code == 201
    return response.json()  # type: ignore[no-any-return]


async def _mark_vat_registered(db: AsyncSession, tenant_id: str) -> None:
    """Fixture tenants are VAT-registered businesses (quotes carry 20% VAT)."""
    await db.execute(
        sa_update(Tenant).where(Tenant.id == UUID(tenant_id)).values(vat_registered=True)
    )
    await db.commit()


async def _create_contact(client: AsyncClient, tenant_id: str, name: str) -> dict[str, Any]:
    response = await client.post(
        "/contacts",
        headers={"X-Tenant-ID": tenant_id},
        json={"name": name, "email": f"{name.lower().replace(' ', '.')}@example.com"},
    )
    assert response.status_code == 201
    return response.json()  # type: ignore[no-any-return]


@pytest.mark.asyncio
async def test_generate_quote_provider_timeout_returns_safe_error_without_quote(
    client: AsyncClient, db: AsyncSession
) -> None:
    tenant = await _create_tenant(client, f"timeout-{uuid4().hex[:8]}")
    contact = await _create_contact(client, tenant["id"], "Timeout Customer")

    with (
        patch(
            "app.routers.quotes.search_cost_items_with_status",
            new=AsyncMock(return_value=([], "not_found")),
        ),
        patch(
            "app.routers.quotes.generate_quote_from_prompt",
            new=AsyncMock(
                side_effect=LLMProviderError(
                    LLM_TIMEOUT,
                    "APITimeoutError sk-live-fake-secret-litellm timeout value=30",
                )
            ),
        ),
    ):
        response = await client.post(
            "/quotes/generate",
            headers={"X-Tenant-ID": tenant["id"]},
            json={
                "contact_id": contact["id"],
                "description": "Replace my consumer unit",
                "use_ocerp": False,
            },
        )

    assert response.status_code == 503
    body = response.json()
    assert body["detail"]["code"] == LLM_TIMEOUT
    assert "APITimeoutError" not in str(body)
    assert "sk-live-fake-secret-litellm" not in str(body)
    quotes = await client.get("/quotes", headers={"X-Tenant-ID": tenant["id"]})
    assert quotes.json() == []


@pytest.mark.asyncio
async def test_generate_quote_applies_zero_vat_for_unregistered_tenant(
    client: AsyncClient, db: AsyncSession
) -> None:
    """Onboarding VAT answer drives quote VAT: not registered → 0% (total ==
    subtotal), not the hardcoded 20% default."""
    tenant = await _create_tenant(client, f"novat-{uuid4().hex[:8]}")
    contact = await _create_contact(client, tenant["id"], "No VAT Customer")

    retrieved = [
        {
            "code": "ELEC-SOCKET-ADD",
            "description": "Install one additional double socket",
            "unit": "each",
            "unit_price": "85.00",
            "category": "Sockets",
        }
    ]
    generated = {
        "line_items": [{"code": "ELEC-SOCKET-ADD", "quantity": 2, "reason": "two sockets"}],
        "notes": "",
    }

    with (
        patch(
            "app.routers.quotes.search_cost_items_with_status",
            new=AsyncMock(return_value=(retrieved, "grounded")),
        ),
        patch(
            "app.routers.quotes.generate_quote_from_prompt", new=AsyncMock(return_value=generated)
        ),
    ):
        response = await client.post(
            "/quotes/generate",
            headers={"X-Tenant-ID": tenant["id"]},
            json={
                "description": "Add two sockets",
                "customer_id": None,
                "contact_id": contact["id"],
                "customer_name": None,
                "customer_email": None,
                "customer_phone": None,
            },
        )

    assert response.status_code == 201, response.text
    body = response.json()
    assert Decimal(body["subtotal"]) == Decimal("170.00")
    assert Decimal(body["vat_amount"]) == Decimal("0.00")
    assert Decimal(body["total"]) == Decimal("170.00")


@pytest.mark.asyncio
async def test_generate_quote_creates_draft_quote(client: AsyncClient, db: AsyncSession) -> None:
    tenant = await _create_tenant(client, f"sparky-{uuid4().hex[:8]}")
    await _mark_vat_registered(db, tenant["id"])
    contact = await _create_contact(client, tenant["id"], "AI Customer")

    retrieved = [
        {
            "code": "ELEC-SOCKET-ADD",
            "description": "Install one additional double socket",
            "unit": "each",
            "unit_price": "85.00",
            "category": "Sockets",
        }
    ]
    generated = {
        "line_items": [{"code": "ELEC-SOCKET-ADD", "quantity": 2, "reason": "two new sockets"}],
        "notes": "Generated by AI",
    }

    with (
        patch(
            "app.routers.quotes.search_cost_items_with_status",
            new=AsyncMock(return_value=(retrieved, "grounded")),
        ),
        patch(
            "app.routers.quotes.generate_quote_from_prompt", new=AsyncMock(return_value=generated)
        ),
    ):
        response = await client.post(
            "/quotes/generate",
            headers={"X-Tenant-ID": tenant["id"]},
            json={
                "contact_id": contact["id"],
                "description": "I need two extra double sockets installed",
                "use_ocerp": False,
            },
        )

    assert response.status_code == 201
    quote = response.json()
    assert quote["contact_id"] == contact["id"]
    assert quote["status"] == "draft"
    assert quote["subtotal"] == "170.00"
    assert quote["vat_amount"] == "34.00"
    assert quote["total"] == "204.00"
    assert len(quote["line_items"]) == 1
    assert quote["line_items"][0]["quantity"] == "2"
    assert quote["line_items"][0]["ai_generated"] is True
    # AI metadata derived from extra_data["rag"] is exposed on QuoteRead.
    assert quote["ai_generated"] is True
    # Mechanical rubric: line_validity 1.0x0.30 + request_coverage 0.33x0.25
    # (1/5 request terms) + price_plausibility 1.0x0.15 + catalogue_grounding
    # 1.0x0.15 + estimated_hours 0.0x0.10 (none returned) + intake_completeness
    # 0.10x0.05 (description-only request) = 0.6875 → 0.69.
    assert quote["ai_confidence"] == 0.69
    assert quote["retrieval_status"] == "grounded"
    assert quote["ai_warnings"] == []


@pytest.mark.asyncio
async def test_generate_quote_from_lead_links_back(client: AsyncClient) -> None:
    """Generating from a quote request builds the description from the captured
    data, reuses its contact, and links the lead to the resulting quote."""
    tenant = await _create_tenant(client, f"sparky-{uuid4().hex[:8]}")

    # Submit a lead through the public (homeowner) endpoint.
    submit = await client.post(
        f"/businesses/{tenant['slug']}/quote-requests",
        json={
            "contact": {
                "name": "Lead Owner",
                "email": "lead.owner@example.com",
                "postcode": "M1 1AA",
            },
            "category": "consumer_unit",
            "title": "Consumer unit upgrade",
            "raw_text": "Old fuse board keeps tripping",
        },
    )
    assert submit.status_code == 201, submit.text
    lead_id = submit.json()["id"]

    retrieved = [
        {
            "code": "ELEC-CU-UPGRADE",
            "description": "Upgrade consumer unit",
            "unit": "each",
            "unit_price": "480.00",
            "category": "Consumer Units",
        }
    ]
    generated = {"line_items": [{"code": "ELEC-CU-UPGRADE", "quantity": 1}], "notes": ""}

    captured: dict[str, str] = {}

    async def _fake_generate(**kwargs: Any) -> dict[str, Any]:
        captured["description"] = kwargs["job_description"]
        return generated

    with (
        patch(
            "app.routers.quotes.search_cost_items_with_status",
            new=AsyncMock(return_value=(retrieved, "grounded")),
        ),
        patch(
            "app.routers.quotes.generate_quote_from_prompt",
            new=AsyncMock(side_effect=_fake_generate),
        ),
    ):
        response = await client.post(
            "/quotes/generate",
            headers={"X-Tenant-ID": tenant["id"]},
            json={"quote_request_id": lead_id, "use_ocerp": False},
        )

    assert response.status_code == 201, response.text
    quote = response.json()
    # Description was built from the lead (category + raw text).
    assert "consumer_unit" in captured["description"] or "Consumer unit" in captured["description"]
    assert "fuse board" in captured["description"]
    # The quote reuses the lead's contact.
    assert quote["customer"]["name"] == "Lead Owner"

    # The lead is now linked to the generated quote.
    lead = await client.get(f"/quote-requests/{lead_id}", headers={"X-Tenant-ID": tenant["id"]})
    assert lead.status_code == 200
    lead_body = lead.json()
    assert lead_body["quote_id"] == quote["id"]
    assert lead_body["status"] == "converted_to_quote"


@pytest.mark.asyncio
async def test_generate_quote_creates_contact_when_not_provided(
    client: AsyncClient, db: AsyncSession
) -> None:
    tenant = await _create_tenant(client, f"sparky-{uuid4().hex[:8]}")
    await _mark_vat_registered(db, tenant["id"])

    retrieved = [
        {
            "code": "ELEC-CU-UPGRADE",
            "description": "Upgrade consumer unit",
            "unit": "each",
            "unit_price": "480.00",
            "category": "Consumer Units",
        }
    ]
    generated = {
        "line_items": [{"code": "ELEC-CU-UPGRADE", "quantity": 1}],
        "notes": "",
    }

    with (
        patch(
            "app.routers.quotes.search_cost_items_with_status",
            new=AsyncMock(return_value=(retrieved, "grounded")),
        ),
        patch(
            "app.routers.quotes.generate_quote_from_prompt", new=AsyncMock(return_value=generated)
        ),
    ):
        response = await client.post(
            "/quotes/generate",
            headers={"X-Tenant-ID": tenant["id"]},
            json={
                "description": "Upgrade my consumer unit",
                "customer_name": "New Lead",
                "customer_email": "lead@example.com",
                "use_ocerp": False,
            },
        )

    assert response.status_code == 201
    quote = response.json()
    assert quote["tenant_id"] == tenant["id"]
    assert Decimal(quote["total"]) == Decimal("576.00")


@pytest.mark.asyncio
async def test_generate_quote_returns_503_when_ai_not_configured(client: AsyncClient) -> None:
    tenant = await _create_tenant(client, f"sparky-{uuid4().hex[:8]}")
    contact = await _create_contact(client, tenant["id"], "AI Customer")

    with (
        patch(
            "app.routers.quotes.search_cost_items_with_status",
            new=AsyncMock(side_effect=RuntimeError("OPENAI_API_KEY is not configured")),
        ),
    ):
        response = await client.post(
            "/quotes/generate",
            headers={"X-Tenant-ID": tenant["id"]},
            json={
                "contact_id": contact["id"],
                "description": "I need a new socket",
                "use_ocerp": False,
            },
        )

    assert response.status_code == 503
    detail = response.json()["detail"]
    assert detail["code"] == "llm_unavailable"
    assert "private" not in detail["reason"]
    assert "temporarily unavailable" in detail["reason"]


@pytest.mark.asyncio
async def test_refine_quote_replaces_ai_lines_and_keeps_manual_lines(
    client: AsyncClient, db: AsyncSession
) -> None:
    """Refining a quote regenerates only the AI-drafted line items; lines the
    electrician owns (ai_generated=False) are preserved."""
    tenant = await _create_tenant(client, f"sparky-{uuid4().hex[:8]}")
    await _mark_vat_registered(db, tenant["id"])
    contact = await _create_contact(client, tenant["id"], "Refine Customer")

    generated_v1 = {
        "line_items": [
            {
                "description": "Garden lighting labour",
                "kind": "labour",
                "unit": "job",
                "quantity": 1,
                "unit_price": 300.00,
            },
            {
                "description": "Spike lights and cable",
                "kind": "material",
                "unit": "each",
                "quantity": 1,
                "unit_price": 120.00,
            },
        ],
        "notes": "",
    }

    with (
        patch(
            "app.routers.quotes.search_cost_items_with_status",
            new=AsyncMock(return_value=([], "no_index")),
        ),
        patch(
            "app.routers.quotes.generate_quote_from_prompt",
            new=AsyncMock(return_value=generated_v1),
        ),
    ):
        created = await client.post(
            "/quotes/generate",
            headers={"X-Tenant-ID": tenant["id"]},
            json={
                "contact_id": contact["id"],
                "description": "Install garden lighting",
                "use_ocerp": False,
            },
        )
    assert created.status_code == 201, created.text
    quote_id = created.json()["id"]

    # Simulate the electrician repricing one line manually.
    await set_tenant_in_session(db, UUID(tenant["id"]))
    rows = (
        (await db.execute(select(QuoteLineItem).where(QuoteLineItem.quote_id == UUID(quote_id))))
        .scalars()
        .all()
    )
    manual = next(li for li in rows if li.description == "Spike lights and cable")
    manual.ai_generated = False
    manual.description = "Electrician-priced spike lights"
    manual.unit_price = Decimal("150.00")
    await db.flush()

    generated_v2 = {
        "line_items": [
            {
                "description": "Garden lighting labour incl. containment",
                "kind": "labour",
                "unit": "job",
                "quantity": 1,
                "unit_price": 350.00,
            }
        ],
        "notes": "Refined per instructions",
    }

    with (
        patch(
            "app.routers.quotes.search_cost_items_with_status",
            new=AsyncMock(return_value=([], "no_index")),
        ),
        patch(
            "app.routers.quotes.generate_quote_from_prompt",
            new=AsyncMock(return_value=generated_v2),
        ),
    ):
        refined = await client.post(
            f"/quotes/{quote_id}/refine",
            headers={"X-Tenant-ID": tenant["id"]},
            json={"instructions": "Add containment and increase labour"},
        )

    assert refined.status_code == 200, refined.text
    body = refined.json()
    by_description = {li["description"]: li for li in body["line_items"]}

    # The manual line survives untouched; the AI line was regenerated.
    assert "Electrician-priced spike lights" in by_description
    assert by_description["Electrician-priced spike lights"]["ai_generated"] is False
    assert Decimal(by_description["Electrician-priced spike lights"]["unit_price"]) == Decimal(
        "150.00"
    )
    assert "Garden lighting labour" not in by_description
    assert "Garden lighting labour incl. containment" in by_description
    assert by_description["Garden lighting labour incl. containment"]["ai_generated"] is True

    # Totals recalculated: (350 + 150) * 1.2 VAT.
    assert Decimal(body["subtotal"]) == Decimal("500.00")
    assert Decimal(body["total"]) == Decimal("600.00")

    # Fresh AI metadata reflects the refinement.
    assert body["ai_generated"] is True
    assert body["ai_confidence"] is not None
    assert body["retrieval_status"] == "no_index"
    assert body["ai_notes"] == "Refined per instructions"


@pytest.mark.asyncio
async def test_edited_ai_line_survives_refine(client: AsyncClient, db: AsyncSession) -> None:
    """DEFECT-007 regression: editing an AI line's price via PATCH (the mobile
    auto-save round-trips ai_generated=True) must flip the line to manual so a
    later refine preserves the edit instead of regenerating over it."""
    tenant = await _create_tenant(client, f"sparky-{uuid4().hex[:8]}")
    await _mark_vat_registered(db, tenant["id"])
    contact = await _create_contact(client, tenant["id"], "Refine Customer")

    generated_v1 = {
        "line_items": [
            {
                "description": "Supply and fit consumer unit",
                "kind": "labour",
                "unit": "ea",
                "quantity": 1,
                "unit_price": 65.00,
            },
            {
                "description": "Consumer unit materials",
                "kind": "material",
                "unit": "ea",
                "quantity": 1,
                "unit_price": 120.00,
            },
        ],
        "notes": "",
    }

    with (
        patch(
            "app.routers.quotes.search_cost_items_with_status",
            new=AsyncMock(return_value=([], "no_index")),
        ),
        patch(
            "app.routers.quotes.generate_quote_from_prompt",
            new=AsyncMock(return_value=generated_v1),
        ),
    ):
        created = await client.post(
            "/quotes/generate",
            headers={"X-Tenant-ID": tenant["id"]},
            json={
                "contact_id": contact["id"],
                "description": "Replace consumer unit",
                "use_ocerp": False,
            },
        )
    assert created.status_code == 201, created.text
    quote = created.json()
    quote_id = quote["id"]

    # Simulate the mobile auto-save: the electrician reprices line 1 but the
    # client round-trips ai_generated=True for both lines.
    patched = await client.patch(
        f"/quotes/{quote_id}",
        headers={"X-Tenant-ID": tenant["id"]},
        json={
            "line_items": [
                {
                    "description": "Supply and fit consumer unit",
                    "quantity": 1,
                    "unit_price": 72.50,
                    "unit": "ea",
                    "ai_generated": True,
                },
                {
                    "description": "Consumer unit materials",
                    "quantity": 1,
                    "unit_price": 120.00,
                    "unit": "ea",
                    "ai_generated": True,
                },
            ]
        },
    )
    assert patched.status_code == 200, patched.text
    patched_lines = {li["description"]: li for li in patched.json()["line_items"]}
    assert patched_lines["Supply and fit consumer unit"]["ai_generated"] is False
    # Untouched lines keep their AI lineage.
    assert patched_lines["Consumer unit materials"]["ai_generated"] is True

    generated_v2 = {
        "line_items": [
            {
                "description": "Consumer unit materials",
                "kind": "material",
                "unit": "ea",
                "quantity": 1,
                "unit_price": 130.00,
            },
            {
                "description": "2 double sockets",
                "kind": "material",
                "unit": "ea",
                "quantity": 2,
                "unit_price": 80.00,
            },
        ],
        "notes": "Refined per instructions",
    }

    with (
        patch(
            "app.routers.quotes.search_cost_items_with_status",
            new=AsyncMock(return_value=([], "no_index")),
        ),
        patch(
            "app.routers.quotes.generate_quote_from_prompt",
            new=AsyncMock(return_value=generated_v2),
        ),
    ):
        refined = await client.post(
            f"/quotes/{quote_id}/refine",
            headers={"X-Tenant-ID": tenant["id"]},
            json={"instructions": "add 2 double sockets"},
        )

    assert refined.status_code == 200, refined.text
    body = refined.json()
    by_description = {li["description"]: li for li in body["line_items"]}

    # The manual edit survives refinement at the edited price, exactly once.
    edited = [
        li for li in body["line_items"] if li["description"] == "Supply and fit consumer unit"
    ]
    assert len(edited) == 1
    assert Decimal(edited[0]["unit_price"]) == Decimal("72.50")
    assert edited[0]["ai_generated"] is False
    # The AI lines were regenerated as instructed.
    assert "2 double sockets" in by_description
    assert Decimal(by_description["Consumer unit materials"]["unit_price"]) == Decimal("130.00")
    assert by_description["Consumer unit materials"]["ai_generated"] is True


@pytest.mark.asyncio
async def test_refine_regenerates_ai_lines_after_unitless_autosave(
    client: AsyncClient, db: AsyncSession
) -> None:
    """Founder defect: "Refine with AI shows loading then displays the original
    quote".

    The mobile auto-save PATCHes line items WITHOUT the ``unit`` field (the
    client only round-trips description/quantity/unit_price/ai_generated). LLM
    drafts commonly use units like "job"/"hour"/"each", so #268's exact-match
    re-derivation (description, quantity, unit_price, unit) finds no match and
    flips every AI line to manual. With zero ``ai_generated`` lines, refine has
    nothing to regenerate: the re-emitted lines are dropped as duplicates of
    the "manual" lines and the quote comes back unchanged."""
    tenant = await _create_tenant(client, f"sparky-{uuid4().hex[:8]}")
    await _mark_vat_registered(db, tenant["id"])
    contact = await _create_contact(client, tenant["id"], "Refine Customer")

    generated_v1 = {
        "line_items": [
            {
                "description": "Garden lighting labour",
                "kind": "labour",
                "unit": "job",
                "quantity": 1,
                "unit_price": 300.00,
            },
            {
                "description": "Spike lights and cable",
                "kind": "material",
                "unit": "each",
                "quantity": 4,
                "unit_price": 30.00,
            },
        ],
        "notes": "",
    }

    with (
        patch(
            "app.routers.quotes.search_cost_items_with_status",
            new=AsyncMock(return_value=([], "no_index")),
        ),
        patch(
            "app.routers.quotes.generate_quote_from_prompt",
            new=AsyncMock(return_value=generated_v1),
        ),
    ):
        created = await client.post(
            "/quotes/generate",
            headers={"X-Tenant-ID": tenant["id"]},
            json={
                "contact_id": contact["id"],
                "description": "Install garden lighting",
                "use_ocerp": False,
            },
        )
    assert created.status_code == 201, created.text
    quote_id = created.json()["id"]

    # Mobile auto-save: round-trips the lines with ai_generated=True but NO
    # unit field (mobile/src/api/quotes.ts updateQuote payload).
    patched = await client.patch(
        f"/quotes/{quote_id}",
        headers={"X-Tenant-ID": tenant["id"]},
        json={
            "line_items": [
                {
                    "description": "Garden lighting labour",
                    "quantity": 1,
                    "unit_price": 300.00,
                    "ai_generated": True,
                },
                {
                    "description": "Spike lights and cable",
                    "quantity": 4,
                    "unit_price": 30.00,
                    "ai_generated": True,
                },
            ]
        },
    )
    assert patched.status_code == 200, patched.text

    generated_v2 = {
        "line_items": [
            {
                "description": "Garden lighting labour incl. containment",
                "kind": "labour",
                "unit": "job",
                "quantity": 1,
                "unit_price": 350.00,
            },
            {
                "description": "Spike lights and cable",
                "kind": "material",
                "unit": "each",
                "quantity": 6,
                "unit_price": 30.00,
            },
        ],
        "notes": "Refined per instructions",
    }

    with (
        patch(
            "app.routers.quotes.search_cost_items_with_status",
            new=AsyncMock(return_value=([], "no_index")),
        ),
        patch(
            "app.routers.quotes.generate_quote_from_prompt",
            new=AsyncMock(return_value=generated_v2),
        ),
    ):
        refined = await client.post(
            f"/quotes/{quote_id}/refine",
            headers={"X-Tenant-ID": tenant["id"]},
            json={"instructions": "Add containment, bump to 6 lights"},
        )

    assert refined.status_code == 200, refined.text
    body = refined.json()
    by_description = {li["description"]: li for li in body["line_items"]}

    # The AI draft was actually regenerated — not returned unchanged.
    assert "Garden lighting labour" not in by_description
    assert "Garden lighting labour incl. containment" in by_description
    assert by_description["Garden lighting labour incl. containment"]["ai_generated"] is True
    assert Decimal(by_description["Spike lights and cable"]["quantity"]) == Decimal("6")

    # The mock returned no refine_summary, so the server diffs old vs new
    # lines into a human-readable amends summary stored on the rag record.
    assert body["ai_refine_summary"] is not None
    assert body["ai_refine_summary"].startswith("Refined:")
    assert "updated" in body["ai_refine_summary"]
    # Refreshed confidence rides along on the response.
    assert body["ai_confidence"] is not None


@pytest.mark.asyncio
async def test_refine_feeds_photo_observations_and_customer_context_to_llm(
    client: AsyncClient, db: AsyncSession
) -> None:
    """The refine prompt must carry everything the original generation saw:
    the customer's photo observations (stored on the rag record by #198) are
    re-fed as image_observations, and the customer context is in the prompt."""
    tenant = await _create_tenant(client, f"sparky-{uuid4().hex[:8]}")
    await _mark_vat_registered(db, tenant["id"])
    contact = await _create_contact(client, tenant["id"], "Observant Customer")

    generated_v1 = {
        "line_items": [
            {
                "description": "Fuse board replacement",
                "kind": "labour",
                "unit": "job",
                "quantity": 1,
                "unit_price": 450.00,
            }
        ],
        "notes": "",
    }
    with (
        patch(
            "app.routers.quotes.search_cost_items_with_status",
            new=AsyncMock(return_value=([], "no_index")),
        ),
        patch(
            "app.routers.quotes.generate_quote_from_prompt",
            new=AsyncMock(return_value=generated_v1),
        ),
    ):
        created = await client.post(
            "/quotes/generate",
            headers={"X-Tenant-ID": tenant["id"]},
            json={
                "contact_id": contact["id"],
                "description": "Replace fuse board",
                "use_ocerp": False,
            },
        )
    assert created.status_code == 201, created.text
    quote_id = created.json()["id"]

    # Simulate the vision step's output from the original generation (#198).
    await set_tenant_in_session(db, UUID(tenant["id"]))
    quote = await db.get(Quote, UUID(quote_id))
    assert quote is not None
    extra = dict(quote.extra_data or {})
    rag = dict(extra.get("rag") or {})
    rag["observations"] = ["Photo shows a dated rewireable fuse board"]
    extra["rag"] = rag
    quote.extra_data = extra
    await db.commit()

    generated_v2 = {
        "line_items": [
            {
                "description": "Fuse board replacement, RCBO board",
                "kind": "labour",
                "unit": "job",
                "quantity": 1,
                "unit_price": 520.00,
            }
        ],
        "notes": "",
    }
    mock_generate = AsyncMock(return_value=generated_v2)
    with (
        patch(
            "app.routers.quotes.search_cost_items_with_status",
            new=AsyncMock(return_value=([], "no_index")),
        ),
        patch("app.routers.quotes.generate_quote_from_prompt", new=mock_generate),
    ):
        refined = await client.post(
            f"/quotes/{quote_id}/refine",
            headers={"X-Tenant-ID": tenant["id"]},
            json={"instructions": "Upgrade to RCBO board"},
        )

    assert refined.status_code == 200, refined.text
    kwargs = mock_generate.call_args.kwargs
    assert kwargs["image_observations"] == ["Photo shows a dated rewireable fuse board"]
    assert "Observant Customer" in kwargs["job_description"]


async def _generate_and_refine_quote(client: AsyncClient, tenant_id: str, contact_id: str) -> str:
    """Generate a quote and run one mocked refine; return the quote id."""
    generated_v1 = {
        "line_items": [
            {
                "description": "Garden lighting labour",
                "kind": "labour",
                "unit": "job",
                "quantity": 1,
                "unit_price": 300.00,
            }
        ],
        "notes": "",
    }
    with (
        patch(
            "app.routers.quotes.search_cost_items_with_status",
            new=AsyncMock(return_value=([], "no_index")),
        ),
        patch(
            "app.routers.quotes.generate_quote_from_prompt",
            new=AsyncMock(return_value=generated_v1),
        ),
    ):
        created = await client.post(
            "/quotes/generate",
            headers={"X-Tenant-ID": tenant_id},
            json={
                "contact_id": contact_id,
                "description": "Install garden lighting",
                "use_ocerp": False,
            },
        )
    assert created.status_code == 201, created.text
    quote_id = created.json()["id"]

    generated_v2 = {
        "line_items": [
            {
                "description": "Garden lighting labour incl. containment",
                "kind": "labour",
                "unit": "job",
                "quantity": 1,
                "unit_price": 350.00,
            }
        ],
        "notes": "Refined per instructions",
        "refine_summary": "Added containment to the labour line.",
    }
    with (
        patch(
            "app.routers.quotes.search_cost_items_with_status",
            new=AsyncMock(return_value=([], "no_index")),
        ),
        patch(
            "app.routers.quotes.generate_quote_from_prompt",
            new=AsyncMock(return_value=generated_v2),
        ),
    ):
        refined = await client.post(
            f"/quotes/{quote_id}/refine",
            headers={"X-Tenant-ID": tenant_id},
            json={"instructions": "Add containment"},
        )
    assert refined.status_code == 200, refined.text
    return str(created.json()["id"])


@pytest.mark.asyncio
async def test_refine_uses_llm_summary_when_returned(client: AsyncClient, db: AsyncSession) -> None:
    """When the model returns its own ``refine_summary``, it is stored on the
    rag record and surfaced on the response instead of the server-side diff."""
    tenant = await _create_tenant(client, f"sparky-{uuid4().hex[:8]}")
    await _mark_vat_registered(db, tenant["id"])
    contact = await _create_contact(client, tenant["id"], "Summary Customer")
    quote_id = await _generate_and_refine_quote(client, tenant["id"], contact["id"])

    quote = await client.get(f"/quotes/{quote_id}", headers={"X-Tenant-ID": tenant["id"]})
    assert quote.status_code == 200
    assert quote.json()["ai_refine_summary"] == "Added containment to the labour line."


@pytest.mark.asyncio
async def test_refine_rating_writes_audit_log_and_telemetry(
    client: AsyncClient, db: AsyncSession
) -> None:
    """Thumbs up/down on a refined quote is recorded in the audit log AND as
    an ai_call_events quality signal linked to the quote's trace."""
    tenant = await _create_tenant(client, f"sparky-{uuid4().hex[:8]}")
    await _mark_vat_registered(db, tenant["id"])
    contact = await _create_contact(client, tenant["id"], "Rating Customer")
    quote_id = await _generate_and_refine_quote(client, tenant["id"], contact["id"])

    rated = await client.post(
        f"/quotes/{quote_id}/refine-rating",
        headers={"X-Tenant-ID": tenant["id"]},
        json={"rating": "up"},
    )
    assert rated.status_code == 200, rated.text
    assert rated.json()["ai_refine_rating"] == "up"

    await set_tenant_in_session(db, UUID(tenant["id"]))
    audit_rows = (
        (
            await db.execute(
                select(AuditLog).where(
                    AuditLog.entity_type == "quote",
                    AuditLog.entity_id == UUID(quote_id),
                    AuditLog.action == "quote.refine_rated",
                )
            )
        )
        .scalars()
        .all()
    )
    assert len(audit_rows) == 1
    assert audit_rows[0].payload["rating"] == "up"

    telemetry_rows = (
        (
            await db.execute(
                select(AiCallEvent).where(
                    AiCallEvent.quote_id == UUID(quote_id),
                    AiCallEvent.feature == "quote_refine_rating",
                )
            )
        )
        .scalars()
        .all()
    )
    assert len(telemetry_rows) == 1
    assert telemetry_rows[0].raw_payload["rating"] == "up"
    assert telemetry_rows[0].trace_id  # joins the refine's cost rows


@pytest.mark.asyncio
async def test_refine_rating_rejects_bad_value(client: AsyncClient, db: AsyncSession) -> None:
    tenant = await _create_tenant(client, f"sparky-{uuid4().hex[:8]}")
    await _mark_vat_registered(db, tenant["id"])
    contact = await _create_contact(client, tenant["id"], "Rating Customer")
    quote_id = await _generate_and_refine_quote(client, tenant["id"], contact["id"])

    response = await client.post(
        f"/quotes/{quote_id}/refine-rating",
        headers={"X-Tenant-ID": tenant["id"]},
        json={"rating": "meh"},
    )
    assert response.status_code == 422


@pytest.mark.asyncio
async def test_refine_rating_requires_a_prior_refine(client: AsyncClient, db: AsyncSession) -> None:
    """A quote that was never AI-refined has nothing to rate."""
    tenant = await _create_tenant(client, f"sparky-{uuid4().hex[:8]}")
    await _mark_vat_registered(db, tenant["id"])
    contact = await _create_contact(client, tenant["id"], "Rating Customer")
    created = await client.post(
        "/quotes",
        headers={"X-Tenant-ID": tenant["id"]},
        json={"contact_id": contact["id"], "title": "Manual quote"},
    )
    assert created.status_code == 201
    quote_id = created.json()["id"]

    response = await client.post(
        f"/quotes/{quote_id}/refine-rating",
        headers={"X-Tenant-ID": tenant["id"]},
        json={"rating": "down"},
    )
    assert response.status_code == 409


@pytest.mark.asyncio
async def test_refine_quote_validates_instructions(client: AsyncClient, db: AsyncSession) -> None:
    tenant = await _create_tenant(client, f"sparky-{uuid4().hex[:8]}")
    await _mark_vat_registered(db, tenant["id"])
    contact = await _create_contact(client, tenant["id"], "Refine Customer")
    created = await client.post(
        "/quotes",
        headers={"X-Tenant-ID": tenant["id"]},
        json={"contact_id": contact["id"], "title": "Manual quote"},
    )
    assert created.status_code == 201
    quote_id = created.json()["id"]

    response = await client.post(
        f"/quotes/{quote_id}/refine",
        headers={"X-Tenant-ID": tenant["id"]},
        json={"instructions": ""},
    )
    assert response.status_code == 422


@pytest.mark.asyncio
async def test_refine_quote_times_out_with_retryable_503(
    client: AsyncClient, db: AsyncSession
) -> None:
    """A hung LLM round-trip is bounded server-side: refine returns a clear
    retryable 503 instead of holding the request open for many minutes."""
    tenant = await _create_tenant(client, f"sparky-{uuid4().hex[:8]}")
    await _mark_vat_registered(db, tenant["id"])
    contact = await _create_contact(client, tenant["id"], "Refine Customer")
    created = await client.post(
        "/quotes",
        headers={"X-Tenant-ID": tenant["id"]},
        json={"contact_id": contact["id"], "title": "Manual quote"},
    )
    assert created.status_code == 201
    quote_id = created.json()["id"]

    async def _hanging_generate(**kwargs: Any) -> dict[str, Any]:
        await asyncio.sleep(30)
        return {"line_items": [], "notes": ""}

    with (
        patch("app.routers.quotes._REFINE_LLM_TIMEOUT_SECONDS", 0.05),
        patch(
            "app.routers.quotes.search_cost_items_with_status",
            new=AsyncMock(return_value=([], "no_index")),
        ),
        patch(
            "app.routers.quotes.generate_quote_from_prompt",
            new=AsyncMock(side_effect=_hanging_generate),
        ),
    ):
        response = await client.post(
            f"/quotes/{quote_id}/refine",
            headers={"X-Tenant-ID": tenant["id"]},
            json={"instructions": "Add a second consumer unit"},
        )

    assert response.status_code == 503
    detail = response.json()["detail"]
    assert detail["code"] == "llm_timeout"
    assert "too long" in detail["reason"]


@pytest.mark.asyncio
async def test_refine_quote_uses_resolved_refine_route(
    client: AsyncClient, db: AsyncSession
) -> None:
    """Refine routes generation through the dedicated refine model (cheap/fast
    by default) so a slow flagship completion cannot race the 120s budget."""
    tenant = await _create_tenant(client, f"sparky-{uuid4().hex[:8]}")
    await _mark_vat_registered(db, tenant["id"])
    contact = await _create_contact(client, tenant["id"], "Refine Customer")
    created = await client.post(
        "/quotes",
        headers={"X-Tenant-ID": tenant["id"]},
        json={"contact_id": contact["id"], "title": "Manual quote"},
    )
    assert created.status_code == 201
    quote_id = created.json()["id"]

    generated = {
        "line_items": [
            {
                "description": "Refined labour",
                "kind": "labour",
                "unit": "job",
                "quantity": 1,
                "unit_price": 200.00,
            }
        ],
        "notes": "",
    }
    generate_mock = AsyncMock(return_value=generated)
    with (
        patch(
            "app.routers.quotes.resolve_refine_route",
            return_value=("gpt-4o-mini", "sk-openai", ""),
        ) as route_mock,
        patch(
            "app.routers.quotes.search_cost_items_with_status",
            new=AsyncMock(return_value=([], "no_index")),
        ),
        patch("app.routers.quotes.generate_quote_from_prompt", new=generate_mock),
    ):
        refined = await client.post(
            f"/quotes/{quote_id}/refine",
            headers={"X-Tenant-ID": tenant["id"]},
            json={"instructions": "Increase labour"},
        )

    assert refined.status_code == 200, refined.text
    route_mock.assert_called_once_with()
    kwargs = generate_mock.call_args.kwargs
    assert kwargs["model"] == "gpt-4o-mini"
    assert kwargs["api_key"] == "sk-openai"
    assert kwargs["api_base"] == ""


@pytest.mark.asyncio
async def test_refine_quote_default_route_resolves_to_cheap_model(
    client: AsyncClient, db: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """End-to-end wiring: with a Kimi flagship configured, the refine call
    still goes to the default cheap model (the timeout backstop stays at
    120s, so it is never the thing that saves a healthy provider)."""
    tenant = await _create_tenant(client, f"sparky-{uuid4().hex[:8]}")
    await _mark_vat_registered(db, tenant["id"])
    contact = await _create_contact(client, tenant["id"], "Refine Customer")
    created = await client.post(
        "/quotes",
        headers={"X-Tenant-ID": tenant["id"]},
        json={"contact_id": contact["id"], "title": "Manual quote"},
    )
    assert created.status_code == 201
    quote_id = created.json()["id"]

    monkeypatch.setattr(settings, "llm_model", "openai/kimi-k2.6")
    monkeypatch.setattr(settings, "llm_api_base", "https://api.moonshot.ai/v1")
    monkeypatch.setattr(settings, "llm_api_key", "sk-moonshot")
    monkeypatch.setattr(settings, "openai_api_key", "sk-openai")
    monkeypatch.setattr(settings, "llm_refine_model", "gpt-4o-mini")

    generated = {
        "line_items": [
            {
                "description": "Refined labour",
                "kind": "labour",
                "unit": "job",
                "quantity": 1,
                "unit_price": 200.00,
            }
        ],
        "notes": "",
    }
    generate_mock = AsyncMock(return_value=generated)
    with (
        patch(
            "app.routers.quotes.search_cost_items_with_status",
            new=AsyncMock(return_value=([], "no_index")),
        ),
        patch("app.routers.quotes.generate_quote_from_prompt", new=generate_mock),
    ):
        refined = await client.post(
            f"/quotes/{quote_id}/refine",
            headers={"X-Tenant-ID": tenant["id"]},
            json={"instructions": "Increase labour"},
        )

    assert refined.status_code == 200, refined.text
    kwargs = generate_mock.call_args.kwargs
    assert kwargs["model"] == "gpt-4o-mini"
    assert kwargs["api_key"] == "sk-openai"
    assert kwargs["api_base"] == ""


@pytest.mark.skip(reason="OCERP/BoQ is parked for the mobile-pivot MVP")
@pytest.mark.asyncio
async def test_generate_quote_with_ocerp(client: AsyncClient) -> None:
    tenant = await _create_tenant(client, f"sparky-{uuid4().hex[:8]}")
    contact = await _create_contact(client, tenant["id"], "OCERP Customer")

    boq_response = BoQGenerateResponse(
        line_items=[
            BoQLineItem(
                code="ELEC-CU-UPGRADE",
                description="Upgrade consumer unit",
                unit="each",
                quantity=Decimal("1"),
                labour_hours=Decimal("2.00"),
                labour_rate=Decimal("45.00"),
                labour_total=Decimal("90.00"),
                material_cost=Decimal("390.00"),
                material_total=Decimal("390.00"),
                plant_cost=Decimal("0.00"),
                plant_total=Decimal("0.00"),
                unit_price=Decimal("480.00"),
                total=Decimal("480.00"),
            )
        ],
        subtotal=Decimal("480.00"),
        vat_amount=Decimal("96.00"),
        total=Decimal("576.00"),
        confidence=Decimal("1.0"),
        notes="CU upgrade BoQ",
        standard="nrm1",
    )

    with patch(
        "app.clients.ocerp.OCERPClient.generate_boq",
        new=AsyncMock(return_value=boq_response),
    ):
        response = await client.post(
            "/quotes/generate",
            headers={"X-Tenant-ID": tenant["id"]},
            json={
                "contact_id": contact["id"],
                "description": "Upgrade consumer unit",
                "use_ocerp": True,
            },
        )

    assert response.status_code == 201
    quote = response.json()
    assert quote["contact_id"] == contact["id"]
    assert quote["status"] == "draft"
    assert Decimal(quote["total"]) == Decimal("576.00")
    assert len(quote["line_items"]) == 1
    assert quote["line_items"][0]["description"] == "Upgrade consumer unit"
    assert quote["bill_of_quantities"] is not None
    assert Decimal(quote["bill_of_quantities"]["total"]) == Decimal("576.00")
    assert len(quote["bill_of_quantities"]["line_items"]) == 1
    boq_line = quote["bill_of_quantities"]["line_items"][0]
    assert boq_line["code"] == "ELEC-CU-UPGRADE"
    assert Decimal(boq_line["labour_total"]) == Decimal("90.00")
    assert Decimal(boq_line["material_total"]) == Decimal("390.00")


@pytest.mark.skip(reason="OCERP/BoQ is parked for the mobile-pivot MVP")
@pytest.mark.asyncio
async def test_generate_quote_with_ocerp_uses_updated_tenant_pricing_settings(
    admin_client: AsyncClient,
) -> None:
    contact = await _create_contact(
        admin_client, admin_client.headers["X-Tenant-ID"], "Pricing Customer"
    )

    def _mock_generate_boq(request: Any) -> BoQGenerateResponse:
        tenant_settings = request.tenant_settings or {}
        hourly = Decimal(str(tenant_settings.get("hourly_labour_rate", "45")))
        markup = Decimal(str(tenant_settings.get("markup_percentage", "0")))
        minimum_charge = Decimal(str(tenant_settings.get("minimum_charge", "0")))

        material_base = Decimal("100.00")
        material_total = (material_base * (Decimal("1") + markup / Decimal("100"))).quantize(
            Decimal("0.01")
        )
        subtotal = (material_total + hourly).quantize(Decimal("0.01"))
        if minimum_charge > subtotal:
            subtotal = minimum_charge
        vat_amount = (subtotal * Decimal("0.20")).quantize(Decimal("0.01"))
        total = (subtotal + vat_amount).quantize(Decimal("0.01"))

        return BoQGenerateResponse(
            line_items=[
                BoQLineItem(
                    code="TEST-LINE",
                    description="Tenant priced line",
                    unit="each",
                    quantity=Decimal("1"),
                    labour_hours=Decimal("1.00"),
                    labour_rate=hourly,
                    labour_total=hourly,
                    material_cost=material_total,
                    material_total=material_total,
                    plant_cost=Decimal("0.00"),
                    plant_total=Decimal("0.00"),
                    unit_price=subtotal,
                    total=subtotal,
                )
            ],
            subtotal=subtotal,
            vat_amount=vat_amount,
            total=total,
            confidence=Decimal("1.0"),
            notes="Pricing derived from tenant settings",
            standard="nrm1",
        )

    with patch(
        "app.clients.ocerp.OCERPClient.generate_boq", new=AsyncMock(side_effect=_mock_generate_boq)
    ):
        before = await admin_client.post(
            "/quotes/generate",
            headers={"X-Tenant-ID": admin_client.headers["X-Tenant-ID"]},
            json={
                "contact_id": contact["id"],
                "description": "Generate pricing before settings update",
                "use_ocerp": True,
            },
        )
        assert before.status_code == 201

        update = await admin_client.patch(
            "/tenants/me",
            json={
                "settings": {
                    "hourly_labour_rate": "80.00",
                    "markup_percentage": "25.00",
                    "minimum_charge": "300.00",
                }
            },
        )
        assert update.status_code == 200

        after = await admin_client.post(
            "/quotes/generate",
            headers={"X-Tenant-ID": admin_client.headers["X-Tenant-ID"]},
            json={
                "contact_id": contact["id"],
                "description": "Generate pricing after settings update",
                "use_ocerp": True,
            },
        )
        assert after.status_code == 201

    before_total = Decimal(before.json()["total"])
    after_total = Decimal(after.json()["total"])
    assert after_total > before_total
    assert before_total == Decimal("174.00")
    assert after_total == Decimal("360.00")


@pytest.mark.skip(reason="OCERP/BoQ is parked for the mobile-pivot MVP")
@pytest.mark.asyncio
async def test_regenerate_boq_keeps_customer_total_locked_while_boq_reprices(
    admin_client: AsyncClient,
) -> None:
    contact = await _create_contact(
        admin_client,
        admin_client.headers["X-Tenant-ID"],
        "Reprice Customer",
    )

    initial_boq = BoQGenerateResponse(
        line_items=[
            BoQLineItem(
                code="TEST-LINE",
                description="Initial priced line",
                unit="each",
                quantity=Decimal("1"),
                labour_hours=Decimal("1.00"),
                labour_rate=Decimal("20.00"),
                labour_total=Decimal("20.00"),
                material_cost=Decimal("80.00"),
                material_total=Decimal("80.00"),
                plant_cost=Decimal("0.00"),
                plant_total=Decimal("0.00"),
                unit_price=Decimal("100.00"),
                total=Decimal("100.00"),
            )
        ],
        subtotal=Decimal("100.00"),
        vat_amount=Decimal("20.00"),
        total=Decimal("120.00"),
        confidence=Decimal("1.0"),
        notes="Initial pricing",
        standard="nrm1",
    )
    repriced_boq = BoQGenerateResponse(
        line_items=[
            BoQLineItem(
                code="TEST-LINE",
                description="Repriced line",
                unit="each",
                quantity=Decimal("1"),
                labour_hours=Decimal("1.00"),
                labour_rate=Decimal("15.00"),
                labour_total=Decimal("15.00"),
                material_cost=Decimal("55.00"),
                material_total=Decimal("55.00"),
                plant_cost=Decimal("0.00"),
                plant_total=Decimal("0.00"),
                unit_price=Decimal("70.00"),
                total=Decimal("70.00"),
            )
        ],
        subtotal=Decimal("70.00"),
        vat_amount=Decimal("14.00"),
        total=Decimal("84.00"),
        confidence=Decimal("1.0"),
        notes="Repriced lower",
        standard="nrm1",
    )

    with patch(
        "app.clients.ocerp.OCERPClient.generate_boq",
        new=AsyncMock(side_effect=[initial_boq, repriced_boq]),
    ):
        created = await admin_client.post(
            "/quotes/generate",
            headers={"X-Tenant-ID": admin_client.headers["X-Tenant-ID"]},
            json={
                "contact_id": contact["id"],
                "description": "Generate quote for reprice test",
                "use_ocerp": True,
            },
        )
        assert created.status_code == 201
        quote_id = created.json()["id"]

        regenerated = await admin_client.post(
            f"/quotes/{quote_id}/boq/regenerate",
            headers={"X-Tenant-ID": admin_client.headers["X-Tenant-ID"]},
        )
        assert regenerated.status_code == 201

    # Internal BoQ is refreshed to the lower repriced amount.
    regenerated_boq = regenerated.json()
    assert Decimal(regenerated_boq["total"]) == Decimal("84.00")
    assert any("customer quote total" in warning.lower() for warning in regenerated_boq["warnings"])

    # Customer-facing quote remains locked to the original commercial total.
    quote_after = await admin_client.get(
        f"/quotes/{quote_id}",
        headers={"X-Tenant-ID": admin_client.headers["X-Tenant-ID"]},
    )
    assert quote_after.status_code == 200
    assert Decimal(quote_after.json()["total"]) == Decimal("120.00")


@pytest.mark.skip(reason="OCERP/BoQ is parked for the mobile-pivot MVP")
@pytest.mark.asyncio
async def test_manual_boq_edit_updates_boq_total_but_keeps_customer_quote_locked(
    admin_client: AsyncClient,
) -> None:
    contact = await _create_contact(
        admin_client,
        admin_client.headers["X-Tenant-ID"],
        "Manual Edit Customer",
    )

    initial_boq = BoQGenerateResponse(
        line_items=[
            BoQLineItem(
                code="EDIT-LINE",
                description="Editable line",
                unit="each",
                quantity=Decimal("1"),
                labour_hours=Decimal("1.00"),
                labour_rate=Decimal("20.00"),
                labour_total=Decimal("20.00"),
                material_cost=Decimal("80.00"),
                material_total=Decimal("80.00"),
                plant_cost=Decimal("0.00"),
                plant_total=Decimal("0.00"),
                unit_price=Decimal("100.00"),
                total=Decimal("100.00"),
            )
        ],
        subtotal=Decimal("100.00"),
        vat_amount=Decimal("20.00"),
        total=Decimal("120.00"),
        confidence=Decimal("1.0"),
        notes="Initial pricing",
        standard="nrm1",
    )

    with patch(
        "app.clients.ocerp.OCERPClient.generate_boq",
        new=AsyncMock(return_value=initial_boq),
    ):
        created = await admin_client.post(
            "/quotes/generate",
            headers={"X-Tenant-ID": admin_client.headers["X-Tenant-ID"]},
            json={
                "contact_id": contact["id"],
                "description": "Generate quote for manual BoQ edit test",
                "use_ocerp": True,
            },
        )
        assert created.status_code == 201
        quote_id = created.json()["id"]

    updated_boq = await admin_client.patch(
        f"/quotes/{quote_id}/boq",
        headers={"X-Tenant-ID": admin_client.headers["X-Tenant-ID"]},
        json={
            "notes": "Adjusted after review",
            "line_items": [
                {
                    "code": "EDIT-LINE",
                    "description": "Editable line",
                    "unit": "each",
                    "quantity": "1",
                    "labour_hours": "1.00",
                    "labour_rate": "10.00",
                    "labour_total": "10.00",
                    "material_cost": "50.00",
                    "material_total": "50.00",
                    "plant_cost": "0.00",
                    "plant_total": "0.00",
                    "notes": "edited",
                }
            ],
        },
    )
    assert updated_boq.status_code == 200
    assert Decimal(updated_boq.json()["total"]) == Decimal("72.00")

    quote_after = await admin_client.get(
        f"/quotes/{quote_id}",
        headers={"X-Tenant-ID": admin_client.headers["X-Tenant-ID"]},
    )
    assert quote_after.status_code == 200
    assert Decimal(quote_after.json()["total"]) == Decimal("120.00")


# ---------------------------------------------------------------------------
# POST /quotes/generate-async
# ---------------------------------------------------------------------------


def _worker_session(db: AsyncSession) -> Any:
    """Patch the background worker's session factory to the test session."""

    @asynccontextmanager
    async def _session() -> AsyncIterator[AsyncSession]:
        yield db

    return patch("app.quote_automation.get_db_session", _session)


_ASYNC_RETRIEVED = [
    {
        "code": "ELEC-SOCKET-ADD",
        "description": "Install one additional double socket",
        "unit": "each",
        "unit_price": "85.00",
        "category": "Sockets",
    }
]


async def _tenant_notifications(db: AsyncSession, tenant_id: str) -> list[Notification]:
    await set_tenant_in_session(db, UUID(tenant_id))
    rows = await db.execute(select(Notification).where(Notification.tenant_id == UUID(tenant_id)))
    return list(rows.scalars().all())


@pytest.mark.asyncio
async def test_generate_async_returns_202_and_worker_creates_quote_and_notification(
    client: AsyncClient, db: AsyncSession
) -> None:
    tenant = await _create_tenant(client, f"sparky-{uuid4().hex[:8]}")
    contact = await _create_contact(client, tenant["id"], "Async Customer")

    generated = {
        "line_items": [{"code": "ELEC-SOCKET-ADD", "quantity": 2, "reason": "two sockets"}],
        "notes": "",
    }

    with (
        _worker_session(db),
        patch(
            "app.routers.quotes.search_cost_items_with_status",
            new=AsyncMock(return_value=(_ASYNC_RETRIEVED, "grounded")),
        ),
        patch(
            "app.routers.quotes.generate_quote_from_prompt",
            new=AsyncMock(return_value=generated),
        ),
    ):
        response = await client.post(
            "/quotes/generate-async",
            headers={"X-Tenant-ID": tenant["id"]},
            json={
                "contact_id": contact["id"],
                "description": "I need two extra double sockets installed",
                "use_ocerp": False,
            },
        )

    assert response.status_code == 202, response.text
    assert response.json() == {"status": "generating", "quote_request_id": None}

    # The background worker already ran: the draft quote exists...
    quotes = await client.get("/quotes", headers={"X-Tenant-ID": tenant["id"]})
    assert quotes.status_code == 200
    quote_rows = quotes.json()
    assert len(quote_rows) == 1
    quote = quote_rows[0]
    assert quote["status"] == "draft"
    assert quote["ai_generated"] is True

    # ...and a tenant-wide staff notification was recorded.
    notifications = await _tenant_notifications(db, tenant["id"])
    assert len(notifications) == 1
    notification = notifications[0]
    assert notification.type == "quote_ready"
    assert notification.title == "Quote ready for review"
    assert notification.recipient_type == "staff"
    assert notification.recipient_id is None
    assert notification.link == f"/quotes/{quote['id']}"
    assert quote["title"] in notification.body


@pytest.mark.asyncio
async def test_generate_async_with_lead_notifies_linked_customer(
    client: AsyncClient, db: AsyncSession
) -> None:
    """When the lead has a customer account, the customer is notified too."""
    tenant = await _create_tenant(client, f"sparky-{uuid4().hex[:8]}")
    tenant_id = UUID(tenant["id"])
    await set_tenant_in_session(db, tenant_id)

    contact = Contact(tenant_id=tenant_id, name="Lead Owner", email="lead.owner@example.com")
    db.add(contact)
    await db.flush()
    customer = Customer(
        tenant_id=tenant_id,
        contact_id=contact.id,
        email="lead.owner@example.com",
        full_name="Lead Owner",
    )
    db.add(customer)
    await db.flush()
    lead = QuoteRequest(
        tenant_id=tenant_id,
        contact_id=contact.id,
        customer_id=customer.id,
        source="web_form",
        raw_text="Old fuse board keeps tripping in the hallway",
        structured_data={"category": "consumer_unit", "title": "Consumer unit upgrade"},
    )
    db.add(lead)
    await db.flush()

    generated = {"line_items": [{"code": "ELEC-SOCKET-ADD", "quantity": 1}], "notes": ""}
    with (
        _worker_session(db),
        patch(
            "app.routers.quotes.search_cost_items_with_status",
            new=AsyncMock(return_value=(_ASYNC_RETRIEVED, "grounded")),
        ),
        patch(
            "app.routers.quotes.generate_quote_from_prompt",
            new=AsyncMock(return_value=generated),
        ),
    ):
        response = await client.post(
            "/quotes/generate-async",
            headers={"X-Tenant-ID": tenant["id"]},
            json={"quote_request_id": str(lead.id), "use_ocerp": False},
        )

    assert response.status_code == 202, response.text
    assert response.json() == {"status": "generating", "quote_request_id": str(lead.id)}

    notifications = await _tenant_notifications(db, tenant["id"])
    by_recipient = {n.recipient_type: n for n in notifications}
    assert set(by_recipient) == {"staff", "customer"}
    customer_notification = by_recipient["customer"]
    assert customer_notification.recipient_id == customer.id
    assert customer_notification.type == "quote_ready"
    assert customer_notification.link is not None
    assert customer_notification.link.startswith("/quotes/")


@pytest.mark.asyncio
async def test_generate_async_failure_creates_quote_failed_notification(
    client: AsyncClient, db: AsyncSession
) -> None:
    tenant = await _create_tenant(client, f"sparky-{uuid4().hex[:8]}")

    with (
        _worker_session(db),
        patch(
            "app.routers.quotes.search_cost_items_with_status",
            new=AsyncMock(side_effect=RuntimeError("LLM API key is not configured")),
        ),
    ):
        response = await client.post(
            "/quotes/generate-async",
            headers={"X-Tenant-ID": tenant["id"]},
            json={"description": "Upgrade my consumer unit", "use_ocerp": False},
        )

    # The ack is unaffected by the background failure.
    assert response.status_code == 202, response.text

    # The failed attempt leaves an empty draft that staff can build manually.
    quotes = await client.get("/quotes", headers={"X-Tenant-ID": tenant["id"]})
    quote_rows = quotes.json()
    assert len(quote_rows) == 1
    quote = quote_rows[0]
    assert quote["status"] == "draft"
    assert quote["line_items"] == []

    notifications = await _tenant_notifications(db, tenant["id"])
    assert len(notifications) == 1
    notification = notifications[0]
    assert notification.type == "quote_failed"
    assert notification.title == "Quote generation failed"
    assert notification.recipient_type == "staff"
    assert notification.recipient_id is None
    assert notification.link == f"/quotes/{quote['id']}"
    assert "manually or retry" in notification.body


@pytest.mark.asyncio
async def test_generate_async_rejects_unknown_quote_request(client: AsyncClient) -> None:
    tenant = await _create_tenant(client, f"sparky-{uuid4().hex[:8]}")
    response = await client.post(
        "/quotes/generate-async",
        headers={"X-Tenant-ID": tenant["id"]},
        json={"quote_request_id": str(uuid4()), "use_ocerp": False},
    )
    assert response.status_code == 400


@pytest.mark.asyncio
async def test_summarise_forwarded_messages_combines_all_messages(client: AsyncClient) -> None:
    tenant = await _create_tenant(client, f"sparky-{uuid4().hex[:8]}")
    summary = "Replace the hallway consumer unit and investigate why the shower circuit trips."
    with patch(
        "app.routers.quotes.summarise_forwarded_messages",
        new=AsyncMock(return_value=summary),
    ) as summarise:
        response = await client.post(
            "/quotes/summarise-messages",
            headers={"X-Tenant-ID": tenant["id"]},
            json={"messages": ["Consumer unit is in the hallway", "It trips when the shower runs"]},
        )

    assert response.status_code == 200, response.text
    assert response.json() == {"description": summary}
    assert summarise.await_args is not None
    assert summarise.await_args.args[0] == [
        "Consumer unit is in the hallway",
        "It trips when the shower runs",
    ]


@pytest.mark.asyncio
async def test_summarise_forwarded_messages_rejects_empty_input(client: AsyncClient) -> None:
    tenant = await _create_tenant(client, f"sparky-{uuid4().hex[:8]}")
    response = await client.post(
        "/quotes/summarise-messages",
        headers={"X-Tenant-ID": tenant["id"]},
        json={"messages": ["  "]},
    )
    assert response.status_code == 422


# ---------------------------------------------------------------------------
# LLM usage / AI spend tracking
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_generate_stores_llm_usage_and_refine_accumulates(
    client: AsyncClient, db: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Token usage from the LLM response lands in extra_data["rag"]["llm_usage"]
    with a cost estimate, and multi-call flows sum the totals."""
    monkeypatch.setattr(settings, "llm_model", "openai/kimi-k2.6")
    tenant = await _create_tenant(client, f"sparky-{uuid4().hex[:8]}")
    contact = await _create_contact(client, tenant["id"], "Usage Customer")

    generated = {
        "line_items": [{"code": "ELEC-SOCKET-ADD", "quantity": 1}],
        "notes": "",
        "usage": {"prompt_tokens": 1000, "completion_tokens": 500},
    }

    with (
        patch(
            "app.routers.quotes.search_cost_items_with_status",
            new=AsyncMock(return_value=(_ASYNC_RETRIEVED, "grounded")),
        ),
        patch(
            "app.routers.quotes.generate_quote_from_prompt",
            new=AsyncMock(return_value=generated),
        ),
    ):
        created = await client.post(
            "/quotes/generate",
            headers={"X-Tenant-ID": tenant["id"]},
            json={
                "contact_id": contact["id"],
                "description": "Install one extra double socket",
                "use_ocerp": False,
            },
        )
    assert created.status_code == 201, created.text
    quote_id = created.json()["id"]

    await set_tenant_in_session(db, UUID(tenant["id"]))
    quote = await db.get(Quote, UUID(quote_id))
    assert quote is not None
    usage = quote.extra_data["rag"]["llm_usage"]
    assert usage["model"] == "openai/kimi-k2.6"
    assert usage["prompt_tokens"] == 1000
    assert usage["completion_tokens"] == 500
    # kimi-k2.6 estimate: (1000 * 0.0006 + 500 * 0.0025) / 1000
    assert usage["est_cost_usd"] == pytest.approx(0.00185)

    # A refine call accumulates onto the same record.
    refined_generated = {
        "line_items": [{"code": "ELEC-SOCKET-ADD", "quantity": 2}],
        "notes": "",
        "usage": {"prompt_tokens": 2000, "completion_tokens": 1000},
    }
    with (
        patch(
            "app.routers.quotes.search_cost_items_with_status",
            new=AsyncMock(return_value=(_ASYNC_RETRIEVED, "grounded")),
        ),
        patch(
            "app.routers.quotes.generate_quote_from_prompt",
            new=AsyncMock(return_value=refined_generated),
        ),
    ):
        refined = await client.post(
            f"/quotes/{quote_id}/refine",
            headers={"X-Tenant-ID": tenant["id"]},
            json={"instructions": "Make it two sockets"},
        )
    assert refined.status_code == 200, refined.text

    await db.refresh(quote)
    usage = quote.extra_data["rag"]["llm_usage"]
    assert usage["prompt_tokens"] == 3000
    assert usage["completion_tokens"] == 1500
    assert usage["est_cost_usd"] == pytest.approx(0.00185 + 0.0037)


@pytest.mark.asyncio
async def test_generate_records_unpriced_usage_when_model_unknown(
    client: AsyncClient, db: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A model missing from the pricing map stores tokens with est_cost_usd=None."""
    monkeypatch.setattr(settings, "llm_model", "some-unknown-model")
    tenant = await _create_tenant(client, f"sparky-{uuid4().hex[:8]}")
    contact = await _create_contact(client, tenant["id"], "Usage Customer")

    generated = {
        "line_items": [{"code": "ELEC-SOCKET-ADD", "quantity": 1}],
        "notes": "",
        "usage": {"prompt_tokens": 100, "completion_tokens": 50},
    }
    with (
        patch(
            "app.routers.quotes.search_cost_items_with_status",
            new=AsyncMock(return_value=(_ASYNC_RETRIEVED, "grounded")),
        ),
        patch(
            "app.routers.quotes.generate_quote_from_prompt",
            new=AsyncMock(return_value=generated),
        ),
    ):
        created = await client.post(
            "/quotes/generate",
            headers={"X-Tenant-ID": tenant["id"]},
            json={
                "contact_id": contact["id"],
                "description": "Install one extra double socket",
                "use_ocerp": False,
            },
        )
    assert created.status_code == 201, created.text

    await set_tenant_in_session(db, UUID(tenant["id"]))
    quote = await db.get(Quote, UUID(created.json()["id"]))
    assert quote is not None
    usage = quote.extra_data["rag"]["llm_usage"]
    assert usage == {
        "model": "some-unknown-model",
        "prompt_tokens": 100,
        "completion_tokens": 50,
        "est_cost_usd": None,
    }


@pytest.mark.asyncio
async def test_generate_quote_from_lead_surfaces_photo_observations(
    client: AsyncClient, db: AsyncSession
) -> None:
    """A Pro lead with photos exposes the resulting AI observations."""
    tenant = await _create_tenant(client, f"sparky-{uuid4().hex[:8]}")
    await db.execute(
        sa_update(Subscription)
        .where(Subscription.tenant_id == UUID(tenant["id"]))
        .values(plan_key="pro")
    )
    await db.commit()

    submit = await client.post(
        f"/businesses/{tenant['slug']}/quote-requests",
        json={
            "contact": {
                "name": "Photo Lead",
                "email": "photo.lead@example.com",
                "postcode": "M1 1AA",
            },
            "category": "consumer_unit",
            "title": "Consumer unit upgrade",
            "raw_text": "Old fuse board keeps tripping",
        },
    )
    assert submit.status_code == 201, submit.text
    lead_id = submit.json()["id"]

    attach = await client.post(
        f"/quote-requests/{lead_id}/media",
        headers={"X-Tenant-ID": tenant["id"]},
        json={
            "file_url": "https://photos.example.com/consumer-unit.jpg",
            "mime_type": "image/jpeg",
        },
    )
    assert attach.status_code == 201, attach.text

    retrieved = [
        {
            "code": "ELEC-CU-UPGRADE",
            "description": "Upgrade consumer unit",
            "unit": "each",
            "unit_price": "480.00",
            "category": "Consumer Units",
        }
    ]
    generated = {"line_items": [{"code": "ELEC-CU-UPGRADE", "quantity": 1}], "notes": ""}
    from app.rag.vision import PhotoObservation

    observations = [
        PhotoObservation(
            summary="The photo shows a rewireable-fuse consumer unit with no RCD protection."
        )
    ]
    observation_texts = [obs.to_text() for obs in observations]

    captured: dict[str, Any] = {}

    async def _fake_generate(**kwargs: Any) -> dict[str, Any]:
        captured.update(kwargs)
        return generated

    with (
        patch(
            "app.routers.quotes.search_cost_items_with_status",
            new=AsyncMock(return_value=(retrieved, "grounded")),
        ),
        patch("app.routers.quotes.observe_images", new=AsyncMock(return_value=observations)),
        patch(
            "app.routers.quotes.generate_quote_from_prompt",
            new=AsyncMock(side_effect=_fake_generate),
        ),
    ):
        response = await client.post(
            "/quotes/generate",
            headers={"X-Tenant-ID": tenant["id"]},
            json={"quote_request_id": lead_id, "use_ocerp": False},
        )

    assert response.status_code == 201, response.text
    quote = response.json()
    # The vision observations conditioned the generation call as redacted text...
    assert captured["image_observations"] == observation_texts
    # ...and are visible on the quote as evidence the photo was used.
    assert quote["ai_observations"] == observation_texts
