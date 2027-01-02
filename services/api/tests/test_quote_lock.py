"""Quote lock on send, unlock at any point (John, 2 Jan 2027).

A sent or approved quote rejects PATCH and refine with 409 ``quote_locked``
until POST /quotes/{id}/unlock records an explicit unlock (status is
preserved). Sending or approving again re-locks. ``locked`` is exposed on
QuoteRead. An entirely empty EICR circuit is dropped server-side.
"""

from typing import Any
from uuid import uuid4

import pytest
from app.schemas import CertificatePayload
from httpx import AsyncClient

pytestmark = pytest.mark.asyncio


async def _setup(client: AsyncClient) -> tuple[str, dict[str, Any]]:
    slug = f"lock-{uuid4().hex[:8]}"
    tenant = (await client.post("/tenants", json={"slug": slug, "name": f"{slug} Ltd"})).json()
    contact = (
        await client.post(
            "/contacts",
            headers={"X-Tenant-ID": tenant["id"]},
            json={"name": "Lock Owner", "email": "lock.owner@example.com"},
        )
    ).json()
    quote = (
        await client.post(
            "/quotes",
            headers={"X-Tenant-ID": tenant["id"]},
            json={
                "contact_id": contact["id"],
                "title": "Lockable quote",
                "line_items": [{"description": "Labour", "quantity": "1", "unit_price": "100.00"}],
            },
        )
    ).json()
    return tenant["id"], quote


async def test_draft_quote_editable_and_not_locked(client: AsyncClient) -> None:
    tenant_id, quote = await _setup(client)
    assert quote["locked"] is False
    response = await client.patch(
        f"/quotes/{quote['id']}",
        headers={"X-Tenant-ID": tenant_id},
        json={"title": "Edited draft"},
    )
    assert response.status_code == 200, response.text


async def test_sent_quote_locked_until_unlocked(client: AsyncClient) -> None:
    tenant_id, quote = await _setup(client)
    sent = await client.post(f"/quotes/{quote['id']}/send", headers={"X-Tenant-ID": tenant_id})
    assert sent.status_code == 200, sent.text
    assert sent.json()["status"] == "sent"
    assert sent.json()["locked"] is True

    blocked = await client.patch(
        f"/quotes/{quote['id']}",
        headers={"X-Tenant-ID": tenant_id},
        json={"title": "Sneaky post-send edit"},
    )
    assert blocked.status_code == 409
    assert blocked.json()["detail"] == "quote_locked"

    refine_blocked = await client.post(
        f"/quotes/{quote['id']}/refine",
        headers={"X-Tenant-ID": tenant_id},
        json={"instructions": "Regenerate"},
    )
    assert refine_blocked.status_code == 409
    assert refine_blocked.json()["detail"] == "quote_locked"

    unlocked = await client.post(
        f"/quotes/{quote['id']}/unlock", headers={"X-Tenant-ID": tenant_id}
    )
    assert unlocked.status_code == 200, unlocked.text
    assert unlocked.json()["status"] == "sent"  # status preserved
    assert unlocked.json()["locked"] is False

    edited = await client.patch(
        f"/quotes/{quote['id']}",
        headers={"X-Tenant-ID": tenant_id},
        json={"title": "Edited after unlock"},
    )
    assert edited.status_code == 200, edited.text
    assert edited.json()["title"] == "Edited after unlock"


async def test_resend_relocks(client: AsyncClient) -> None:
    tenant_id, quote = await _setup(client)
    await client.post(f"/quotes/{quote['id']}/send", headers={"X-Tenant-ID": tenant_id})
    await client.post(f"/quotes/{quote['id']}/unlock", headers={"X-Tenant-ID": tenant_id})
    resent = await client.post(f"/quotes/{quote['id']}/send", headers={"X-Tenant-ID": tenant_id})
    assert resent.json()["locked"] is True
    blocked = await client.patch(
        f"/quotes/{quote['id']}",
        headers={"X-Tenant-ID": tenant_id},
        json={"title": "Blocked again"},
    )
    assert blocked.status_code == 409


async def test_approved_quote_locked(client: AsyncClient) -> None:
    tenant_id, quote = await _setup(client)
    await client.post(f"/quotes/{quote['id']}/send", headers={"X-Tenant-ID": tenant_id})
    await client.post(f"/quotes/{quote['id']}/unlock", headers={"X-Tenant-ID": tenant_id})
    approved = await client.post(
        f"/quotes/{quote['id']}/approve",
        headers={"X-Tenant-ID": tenant_id},
        json={"approved": True},
    )
    assert approved.json()["status"] == "approved"
    assert approved.json()["locked"] is True
    blocked = await client.patch(
        f"/quotes/{quote['id']}",
        headers={"X-Tenant-ID": tenant_id},
        json={"title": "Blocked"},
    )
    assert blocked.status_code == 409


def test_empty_circuit_dropped_server_side() -> None:
    payload = CertificatePayload.model_validate(
        {
            "circuits": [
                {},
                {"circuit_reference": "1", "description": "Lighting"},
                {"circuit_reference": "  ", "notes": ""},
            ]
        }
    )
    assert len(payload.circuits) == 1
    assert payload.circuits[0].description == "Lighting"
