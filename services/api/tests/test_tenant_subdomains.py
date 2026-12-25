"""Tenant-configurable customer-portal subdomain tests."""

from typing import Any
from uuid import UUID

import pytest
from app.models import Tenant
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

pytestmark = pytest.mark.asyncio


async def _create_tenant(client: AsyncClient, slug: str) -> dict[str, Any]:
    response = await client.post("/tenants", json={"slug": slug, "name": f"{slug} Ltd"})
    assert response.status_code == 201, response.text
    return response.json()  # type: ignore[no-any-return]


async def test_slug_availability_handles_current_duplicate_reserved_and_invalid(
    admin_client: AsyncClient, client: AsyncClient
) -> None:
    current = (await admin_client.get("/tenants/me")).json()
    await _create_tenant(client, "duplicate-spark")

    own = await admin_client.get(
        "/tenants/slug-availability", params={"slug": current["slug"].upper()}
    )
    assert own.status_code == 200
    assert own.json()["available"] is True
    assert own.json()["slug"] == current["slug"].lower()

    duplicate = await admin_client.get(
        "/tenants/slug-availability", params={"slug": "DUPLICATE-SPARK"}
    )
    assert duplicate.json()["available"] is False
    assert duplicate.json()["reason"] == "This subdomain is already in use"

    reserved = await admin_client.get("/tenants/slug-availability", params={"slug": "api"})
    assert reserved.json()["available"] is False
    assert reserved.json()["reason"] == "This subdomain is reserved"

    invalid = await admin_client.get("/tenants/slug-availability", params={"slug": "a"})
    assert invalid.json()["available"] is False
    assert invalid.json()["reason"] is not None


async def test_subdomain_update_normalises_and_moves_public_config(
    admin_client: AsyncClient,
) -> None:
    response = await admin_client.patch("/tenants/me", json={"slug": "  Friendly-Spark  "})
    assert response.status_code == 200, response.text
    assert response.json()["slug"] == "friendly-spark"

    new_config = await admin_client.get("/businesses/friendly-spark/public-config")
    assert new_config.status_code == 200
    assert new_config.json()["slug"] == "friendly-spark"
    assert (await admin_client.get("/businesses/friendly-spark/logo")).status_code == 404


async def test_subdomain_update_rejects_duplicate_without_renaming(
    admin_client: AsyncClient, client: AsyncClient
) -> None:
    current = (await admin_client.get("/tenants/me")).json()
    await _create_tenant(client, "already-taken")

    response = await admin_client.patch("/tenants/me", json={"slug": "ALREADY-TAKEN"})
    assert response.status_code == 409
    assert response.json()["detail"] == "This subdomain is already in use"
    assert (await admin_client.get("/tenants/me")).json()["slug"] == current["slug"]


async def test_subdomain_update_rejects_reserved_name(admin_client: AsyncClient) -> None:
    response = await admin_client.patch("/tenants/me", json={"slug": "www"})
    assert response.status_code == 400
    assert response.json()["detail"] == "This subdomain is reserved"


async def test_subdomain_update_versions_logo_for_new_host(
    admin_client: AsyncClient, db: AsyncSession
) -> None:
    current = (await admin_client.get("/tenants/me")).json()
    tenant = await db.get(Tenant, UUID(current["id"]))
    assert tenant is not None
    tenant.settings = {
        **tenant.settings,
        "logo_key": f"tenants/{tenant.id}/branding/logo-original.png",
        "logo_url": f"https://api.example.com/businesses/{tenant.slug}/logo?v=original",
    }
    await db.commit()

    response = await admin_client.patch("/tenants/me", json={"slug": "branded-spark"})
    assert response.status_code == 200, response.text
    logo_url = response.json()["logoUrl"]
    assert "/businesses/branded-spark/logo?v=" in logo_url
    assert not logo_url.endswith("original")
