"""Tests for the local/staging demo estate seed script."""

import sys
from pathlib import Path
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.rls import bypass_rls_in_session  # noqa: E402

from scripts.seed_demo_estate import SEED_PASSWORD, TENANT_SPECS, seed_tenant  # noqa: E402

pytestmark = pytest.mark.asyncio


async def _staff_token(client: AsyncClient, tenant: Any, email: str) -> str:
    response = await client.post(
        "/auth/token",
        json={"email": email, "password": SEED_PASSWORD, "tenant_slug": tenant.slug},
    )
    assert response.status_code == 200, response.text
    return str(response.json()["access_token"])


async def test_seed_demo_estate_unlocks_pro_tenant(client: AsyncClient, db: AsyncSession) -> None:
    """A seeded Pro tenant has an active subscription, certificate and working logins."""
    spec = next(s for s in TENANT_SPECS if s["settings"].get("plan_tier") == "pro")

    await bypass_rls_in_session(db)
    summary = await seed_tenant(db, spec)
    await db.commit()

    tenant = summary["tenant"]
    owner = next(u for u in summary["users"] if u.role == "owner")

    token = await _staff_token(client, tenant, owner.email)
    client.headers["Authorization"] = f"Bearer {token}"
    client.headers["X-Tenant-ID"] = str(tenant.id)

    billing = await client.get("/billing/subscription")
    assert billing.status_code == 200, billing.text
    billing_data = billing.json()
    assert billing_data["status"] == "active"
    assert billing_data["plan_key"] == "pro"
    assert billing_data["seats"] == 5

    certificates = await client.get("/certificates")
    assert certificates.status_code == 200, certificates.text
    assert len(certificates.json()) == 1

    customer_email = summary["customers"][0].email
    customer_login = await client.post(
        "/customer/login",
        json={"email": customer_email, "password": SEED_PASSWORD, "slug": tenant.slug},
    )
    assert customer_login.status_code == 200, customer_login.text
    assert customer_login.json()["accessToken"]


async def test_seed_demo_estate_starter_tenant_maps_to_sole_trader(
    client: AsyncClient, db: AsyncSession
) -> None:
    """A seeded Starter tenant maps to the Sole Trader plan and has no certificates."""
    spec = next(s for s in TENANT_SPECS if s["settings"].get("plan_tier") == "starter")

    await bypass_rls_in_session(db)
    summary = await seed_tenant(db, spec)
    await db.commit()

    tenant = summary["tenant"]
    owner = next(u for u in summary["users"] if u.role == "owner")

    token = await _staff_token(client, tenant, owner.email)
    client.headers["Authorization"] = f"Bearer {token}"
    client.headers["X-Tenant-ID"] = str(tenant.id)

    billing = await client.get("/billing/subscription")
    assert billing.status_code == 200, billing.text
    assert billing.json()["plan_key"] == "sole_trader"
    assert billing.json()["seats"] == 1

    certificates = await client.get("/certificates")
    assert certificates.status_code == 403, certificates.text


async def test_seed_demo_estate_creates_expected_counts(
    client: AsyncClient, db: AsyncSession
) -> None:
    """The seed produces the documented demo estate shape for a tenant."""
    spec = TENANT_SPECS[0]

    await bypass_rls_in_session(db)
    summary = await seed_tenant(db, spec)
    await db.commit()

    tenant = summary["tenant"]
    assert len(summary["users"]) == len(spec["users"])
    assert len(summary["customers"]) == 4  # first three contacts + showcase lead
    assert tenant.code is not None
    assert len(tenant.code) == 6
    assert tenant.code.isdigit()

    owner = next(u for u in summary["users"] if u.role == "owner")
    token = await _staff_token(client, tenant, owner.email)
    client.headers["Authorization"] = f"Bearer {token}"
    client.headers["X-Tenant-ID"] = str(tenant.id)

    counts = [
        ("/quote-requests", 3),
        ("/quotes", 5),
        ("/jobs", 3),
        ("/invoices", 3),
        ("/appointments", 6),
        ("/reviews", 3),
    ]
    for path, expected in counts:
        response = await client.get(path)
        assert response.status_code == 200, response.text
        assert len(response.json()) == expected, f"{path} expected {expected}"
