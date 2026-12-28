"""Public web-first business signup tests."""

from typing import Any
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from app.models import AuditLog, Subscription, Tenant
from app.rls import bypass_rls_in_session
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

pytestmark = pytest.mark.asyncio


def _payload(**overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "business_name": f"Web Signup {uuid4().hex[:8]}",
        "full_name": "Web Owner",
        "email": f"owner-{uuid4().hex[:8]}@example.com",
        "password": "secure-password-123",
        "plan_key": "pro",
        "interval": "month",
        "terms_accepted": True,
    }
    payload.update(overrides)
    return payload


async def test_public_signup_creates_trial_session_acceptance_and_welcome_email(
    client: AsyncClient, db: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    send = AsyncMock(return_value=True)
    monkeypatch.setattr("app.routers.public_signup.send_event_email", send)
    payload = _payload()

    response = await client.post("/auth/signup", json=payload)

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["token_type"] == "bearer"
    assert body["tenant_slug"].startswith("web-signup-")
    assert body["user"]["email"] == payload["email"]

    me = await client.get(
        "/auth/me",
        headers={"Authorization": f"Bearer {body['access_token']}"},
    )
    assert me.status_code == 200

    tenant = await db.scalar(select(Tenant).where(Tenant.slug == body["tenant_slug"]))
    assert tenant is not None
    acceptance = tenant.settings["legal_acceptance"]
    assert acceptance["plan_key"] == "pro"
    assert acceptance["price_gbp"] == 59
    assert acceptance["terms_accepted"] is True
    assert acceptance["vat_treatment"] == "not_vat_registered"
    assert acceptance["user_id"] == body["user"]["id"]

    subscription = await db.scalar(select(Subscription).where(Subscription.tenant_id == tenant.id))
    assert subscription is not None
    assert subscription.status == "trialing"
    assert subscription.plan_key == "pro"
    assert subscription.trial_ends_at is not None

    await bypass_rls_in_session(db)
    audit = await db.scalar(
        select(AuditLog).where(
            AuditLog.tenant_id == tenant.id,
            AuditLog.action == "tenant.terms_accepted",
        )
    )
    assert audit is not None
    assert audit.payload["price_gbp"] == 59

    assert send.await_count == 1
    assert send.await_args is not None
    email = send.await_args.kwargs
    assert email["to_email"] == payload["email"]
    assert email["template"] == "signup_welcome"
    assert "https://apps.apple.com/gb/app/id6809771299" in email["html_body"]
    assert "https://apps.apple.com/gb/app/id6809771299" in email["text_body"]


async def test_public_signup_duplicate_email_returns_signin_conflict(
    client: AsyncClient,
) -> None:
    payload = _payload()
    first = await client.post("/auth/signup", json=payload)
    assert first.status_code == 201

    duplicate = await client.post("/auth/signup", json=_payload(email=payload["email"]))

    assert duplicate.status_code == 409
    assert duplicate.json()["detail"] == "An account with this email already exists"


async def test_public_signup_requires_business_terms_acceptance(client: AsyncClient) -> None:
    response = await client.post("/auth/signup", json=_payload(terms_accepted=False))
    assert response.status_code == 422


async def test_public_signup_rejects_unknown_plan(client: AsyncClient) -> None:
    response = await client.post("/auth/signup", json=_payload(plan_key="unknown"))
    assert response.status_code == 400
    assert response.json()["detail"] == "Unknown plan"
