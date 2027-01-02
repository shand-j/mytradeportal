"""Pre-signup app email capture tests."""

from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from app.models import AppLead
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

pytestmark = pytest.mark.asyncio


def _email() -> str:
    return f"lead-{uuid4().hex[:8]}@example.com"


async def test_capture_requires_consent(client: AsyncClient, db: AsyncSession) -> None:
    email = _email()
    response = await client.post("/leads/app-download", json={"email": email, "consent": False})
    assert response.status_code == 422, response.text
    assert await db.scalar(select(AppLead).where(AppLead.email == email)) is None


async def test_capture_stores_consented_lead_idempotently(
    client: AsyncClient, db: AsyncSession
) -> None:
    email = _email()
    for _ in range(2):
        response = await client.post(
            "/leads/app-download",
            json={"email": email.upper(), "consent": True, "consent_version": "app-download-v1"},
        )
        assert response.status_code == 201, response.text
    leads = (await db.scalars(select(AppLead).where(AppLead.email == email))).all()
    assert len(leads) == 1
    assert leads[0].consent is True
    assert leads[0].consent_version == "app-download-v1"
    assert leads[0].source == "ios_app"
    assert leads[0].converted_at is None


async def test_delete_lead_on_request(client: AsyncClient, db: AsyncSession) -> None:
    email = _email()
    await client.post("/leads/app-download", json={"email": email, "consent": True})
    response = await client.request("DELETE", "/leads/app-download", json={"email": email})
    assert response.status_code == 204, response.text
    assert await db.scalar(select(AppLead).where(AppLead.email == email)) is None
    # Deleting an unknown email is also 204 (no enumeration).
    response = await client.request("DELETE", "/leads/app-download", json={"email": email})
    assert response.status_code == 204


async def test_signup_marks_lead_converted(
    client: AsyncClient, db: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("app.routers.public_signup.send_event_email", AsyncMock(return_value=True))
    email = _email()
    await client.post("/leads/app-download", json={"email": email, "consent": True})
    response = await client.post(
        "/auth/signup",
        json={
            "business_name": f"Lead Convert {uuid4().hex[:8]}",
            "full_name": "Lead Owner",
            "email": email,
            "password": "secure-password-123",
            "plan_key": "pro",
            "interval": "month",
            "terms_accepted": True,
            "source": "native_onboarding",
        },
    )
    assert response.status_code == 201, response.text
    lead = await db.scalar(select(AppLead).where(AppLead.email == email))
    assert lead is not None
    assert lead.converted_at is not None
    assert lead.converted_tenant_id is not None
