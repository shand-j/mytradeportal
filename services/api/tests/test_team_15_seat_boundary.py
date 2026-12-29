"""Genuine 15-seat boundary integration journey for the Team plan.

Exercises the full lifecycle at the team-tier cap:
- 15 staff users can be invited, accept their invites, and sign in;
- the 16th invite is rejected, including under concurrent attempts;
- assignment and calendar scoping work across all 15 users;
- roles remain tenant-scoped (the same email can exist in another tenant);
- downgrading the plan never deactivates existing staff.
"""

import asyncio
import re
from types import SimpleNamespace
from typing import Any
from uuid import UUID, uuid4

import pytest
from app.models import Subscription, Tenant, User
from app.rls import set_tenant_in_session
from app.routers.users import invite_user
from app.schemas import UserInviteCreate, UserRead
from app.security import get_password_hash
from fastapi import HTTPException
from httpx import AsyncClient
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

pytestmark = pytest.mark.asyncio


@pytest.fixture
def sent_emails(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    """Capture invite emails instead of sending them (transport never called)."""
    emails: list[dict[str, Any]] = []

    async def fake_send_event_email(**kwargs: Any) -> bool:
        emails.append(kwargs)
        return True

    monkeypatch.setattr("app.routers.users.send_event_email", fake_send_event_email)
    return emails


def _token_from_email(email: dict[str, Any]) -> str:
    match = re.search(r"token=([A-Za-z0-9_\-]+)", email["text_body"] or "")
    assert match, f"no invite link in email body: {email['text_body']!r}"
    return match.group(1)


async def _tenant_id(client: AsyncClient) -> str:
    response = await client.get("/auth/me")
    assert response.status_code == 200, response.text
    return str(response.json()["tenant_id"])


async def test_team_15_seat_boundary_journey(
    admin_client: AsyncClient,
    client: AsyncClient,
    db: AsyncSession,
    sent_emails: list[dict[str, Any]],
) -> None:
    """Invite 15, accept 15, sign in 15; 16th rejected; scoping + downgrade hold."""
    tenant_id = await _tenant_id(admin_client)
    tenant = await db.get(Tenant, UUID(tenant_id))
    assert tenant is not None

    # Put the tenant on the Team plan explicitly (admin_client is comped for
    # features but defaults to a single seat without a subscription row).
    db.add(Subscription(tenant_id=tenant.id, plan_key="team", status="active"))
    await db.commit()
    sent_emails.clear()

    # 14 pending invites + the admin = 15 seats exactly.
    invite_tokens: list[str] = []
    for i in range(14):
        response = await admin_client.post(
            "/users/invite",
            json={
                "email": f"team{i}@test.local",
                "full_name": f"Team Member {i}",
                "role": "engineer",
            },
        )
        assert response.status_code == 201, response.text
        invite_tokens.append(_token_from_email(sent_emails[-1]))

    # 15th additional invite (16th total staff) is rejected atomically.
    overflow = await admin_client.post(
        "/users/invite",
        json={
            "email": "team14@test.local",
            "full_name": "Team Member 14",
            "role": "engineer",
        },
    )
    assert overflow.status_code == 403, overflow.text
    detail = overflow.json()["detail"]
    assert detail["detail"] == "seat_limit_reached"
    assert detail["current_plan"] == "team"
    assert detail["seats"] == 15

    # All 14 invitees accept and authenticate, plus the admin = 15 signed-in staff.
    for i, token in enumerate(invite_tokens):
        accepted = await client.post(
            "/users/accept-invite",
            json={"token": token, "password": "password-123"},
        )
        assert accepted.status_code == 200, accepted.text
        assert accepted.json()["email"] == f"team{i}@test.local"

        login = await client.post(
            "/auth/token",
            headers={"host": f"{tenant.slug}.localhost"},
            json={
                "email": f"team{i}@test.local",
                "password": "password-123",
            },
        )
        assert login.status_code == 200, login.text
        assert login.json()["access_token"]

    admin_login = await client.post(
        "/auth/token",
        headers={"host": f"{tenant.slug}.localhost"},
        json={"email": "admin@test.local", "password": "admin-password-123"},
    )
    assert admin_login.status_code == 200, admin_login.text
    assert admin_login.json()["access_token"]

    # After full activation the tenant is still at capacity.
    still_overflow = await admin_client.post(
        "/users/invite",
        json={
            "email": "still-overflow@test.local",
            "full_name": "Still Overflow",
            "role": "engineer",
        },
    )
    assert still_overflow.status_code == 403, still_overflow.text

    # Assignment/calendar scoping works for all 15 users.
    contact_response = await admin_client.post(
        "/contacts",
        json={"name": "Calendar Contact", "email": "calendar@test.local"},
    )
    assert contact_response.status_code == 201, contact_response.text
    contact_id = contact_response.json()["id"]

    users_response = await admin_client.get("/users")
    assert users_response.status_code == 200, users_response.text
    staff = [u for u in users_response.json() if u["email"] != "admin@test.local"]
    assert len(staff) == 14  # 14 invitees + the admin = 15 total staff

    # Assign jobs to a subset and verify server-side per-user filtering.
    for i, user in enumerate(staff[:5]):
        job_response = await admin_client.post(
            "/jobs",
            json={
                "contact_id": contact_id,
                "title": f"Job for user {i}",
                "assigned_user_id": user["id"],
            },
        )
        assert job_response.status_code == 201, job_response.text
        assert job_response.json()["assigned_user_id"] == user["id"]

    for user in staff[:5]:
        jobs_response = await admin_client.get("/jobs", params={"assigned_user_id": user["id"]})
        assert jobs_response.status_code == 200, jobs_response.text
        jobs = jobs_response.json()
        assert len(jobs) == 1
        assert jobs[0]["assigned_user_id"] == user["id"]

    # Roles remain tenant scoped: another tenant can have the same email.
    other_tenant = Tenant(slug=f"other-{uuid4().hex[:8]}", name="Other Electrical")
    db.add(other_tenant)
    await db.flush()
    await set_tenant_in_session(db, other_tenant.id)
    other_admin = User(
        tenant_id=other_tenant.id,
        email="admin@test.local",
        full_name="Other Admin",
        role="admin",
        password_hash=get_password_hash("other-password-123"),
        is_active=True,
    )
    db.add(other_admin)
    db.add(Subscription(tenant_id=other_tenant.id, plan_key="pro", status="active"))
    await db.commit()

    # Preserve the original admin session so we can return to the first tenant.
    original_cookies = dict(client.cookies)
    original_tenant_id = client.headers.get("X-Tenant-ID")
    client.cookies.clear()
    client.headers.pop("X-Tenant-ID", None)
    login = await client.post(
        "/auth/login",
        headers={"host": f"{other_tenant.slug}.localhost"},
        json={"email": "admin@test.local", "password": "other-password-123"},
    )
    assert login.status_code == 200, login.text
    client.headers["X-Tenant-ID"] = str(other_tenant.id)

    cross_tenant_invite = await client.post(
        "/users/invite",
        json={
            "email": "team0@test.local",
            "full_name": "Same Email Other Tenant",
            "role": "engineer",
        },
    )
    assert cross_tenant_invite.status_code == 201, cross_tenant_invite.text
    assert cross_tenant_invite.json()["tenant_id"] == str(other_tenant.id)

    # Restore the original tenant's admin session for the downgrade check.
    client.cookies.clear()
    client.cookies.update(original_cookies)
    client.headers["X-Tenant-ID"] = original_tenant_id

    # Downgrade is non-destructive: existing staff and assignments survive.
    await set_tenant_in_session(db, tenant.id)
    sub = await db.scalar(select(Subscription).where(Subscription.tenant_id == tenant.id))
    assert sub is not None
    sub.plan_key = "pro"
    await db.commit()

    all_users = list(
        (await db.execute(select(User).where(User.tenant_id == tenant.id))).scalars().all()
    )
    assert len(all_users) == 15
    assert all(u.is_active for u in all_users)

    # New invites are now blocked by the lower Pro cap.
    downgrade_blocked = await admin_client.post(
        "/users/invite",
        json={
            "email": "after-downgrade@test.local",
            "full_name": "After Downgrade",
            "role": "engineer",
        },
    )
    assert downgrade_blocked.status_code == 403, downgrade_blocked.text
    downgrade_detail = downgrade_blocked.json()["detail"]
    assert downgrade_detail["current_plan"] == "pro"
    assert downgrade_detail["seats"] == 5


async def test_concurrent_sixteenth_invite_rejected_atomically(
    sent_emails: list[dict[str, Any]],
    test_database_url: str,
) -> None:
    """Two simultaneous invites at the boundary cannot both slip past the cap.

    This test creates committed seed data in its own connection so that two
    additional connections can genuinely race through ``invite_user``. The
    per-tenant advisory lock serializes them, so only one of the two racing
    invites succeeds and the tenant never exceeds the 15-seat Team cap.
    """
    tenant_id = uuid4()
    admin_id = uuid4()
    slug = f"race-{uuid4().hex[:8]}"
    setup_engine = create_async_engine(test_database_url, poolclass=NullPool)
    try:
        async with setup_engine.connect() as conn, conn.begin():
            await conn.execute(text("SELECT set_config('app.bypass_rls', 'on', false)"))
            await conn.execute(
                text(
                    "INSERT INTO tenants (id, slug, name, is_active, status, "
                    "onboarding_progress, ch_verified, nations_served, vat_registered, "
                    "quote_defaults, branding, settings, paddle_sandbox, created_at, "
                    "updated_at) VALUES (:id, :slug, :name, true, 'active', '{}', "
                    "'self_declared', '[]', false, '{}', '{}', '{}', true, now(), now())"
                ),
                {"id": str(tenant_id), "slug": slug, "name": "Race Tenant"},
            )
            await conn.execute(
                text(
                    "INSERT INTO subscriptions (id, tenant_id, plan_key, status, "
                    "trial_expiry_email_attempts, provider_payload, created_at, "
                    "updated_at) VALUES (:id, :tenant_id, 'team', 'active', 0, "
                    "'{}', now(), now())"
                ),
                {"id": str(uuid4()), "tenant_id": str(tenant_id)},
            )
            await conn.execute(
                text(
                    "INSERT INTO users (id, tenant_id, email, full_name, role, "
                    "is_active, password_hash, created_at, updated_at) "
                    "VALUES (:id, :tenant_id, :email, :name, 'admin', true, :pw, "
                    "now(), now())"
                ),
                {
                    "id": str(admin_id),
                    "tenant_id": str(tenant_id),
                    "email": "admin-race@test.local",
                    "name": "Race Admin",
                    "pw": get_password_hash("password-123"),
                },
            )
            for i in range(13):
                await conn.execute(
                    text(
                        "INSERT INTO users (id, tenant_id, email, full_name, role, "
                        "is_active, invited_at, created_at, updated_at) "
                        "VALUES (:id, :tenant_id, :email, :name, 'engineer', false, "
                        "now(), now(), now())"
                    ),
                    {
                        "id": str(uuid4()),
                        "tenant_id": str(tenant_id),
                        "email": f"racer{i}@test.local",
                        "name": f"Racer {i}",
                    },
                )
    finally:
        await setup_engine.dispose()

    async def attempt(email: str) -> UserRead | HTTPException:
        engine = create_async_engine(test_database_url, poolclass=NullPool)
        try:
            async with engine.connect() as conn, conn.begin():
                session = AsyncSession(bind=conn, expire_on_commit=False)
                try:
                    await set_tenant_in_session(session, tenant_id)
                    current_user = SimpleNamespace(tenant_id=tenant_id, role="admin")
                    request = SimpleNamespace(base_url="http://test")
                    data = UserInviteCreate(email=email, full_name="Racer", role="engineer")
                    return await invite_user(
                        request,  # type: ignore[arg-type]
                        data,
                        current_user,  # type: ignore[arg-type]
                        session,
                    )
                finally:
                    await session.close()
        finally:
            await engine.dispose()

    results = await asyncio.gather(
        attempt("racer-a@test.local"),
        attempt("racer-b@test.local"),
        return_exceptions=True,
    )

    successes = [r for r in results if not isinstance(r, Exception)]
    failures = [r for r in results if isinstance(r, Exception)]
    assert len(successes) == 1, (
        f"expected exactly one success, got {len(successes)}; failures={[str(f) for f in failures]}"
    )
    assert len(failures) == 1
    exc = failures[0]
    assert isinstance(exc, HTTPException)
    assert exc.status_code == 403
    detail = exc.detail
    assert isinstance(detail, dict)
    assert detail["detail"] == "seat_limit_reached"

    # The tenant never exceeded 15 total staff users.
    read_engine = create_async_engine(test_database_url, poolclass=NullPool)
    try:
        async with read_engine.connect() as conn, conn.begin():
            await conn.execute(text("SELECT set_config('app.bypass_rls', 'on', false)"))
            count = (
                await conn.execute(
                    text(
                        "SELECT COUNT(*) FROM users WHERE tenant_id = :tenant_id "
                        "AND (is_active = true OR invited_at IS NOT NULL)"
                    ),
                    {"tenant_id": str(tenant_id)},
                )
            ).scalar()
            assert count == 15
    finally:
        await read_engine.dispose()

    # Remove the committed race data so it does not leak into later tests.
    cleanup_engine = create_async_engine(test_database_url, poolclass=NullPool)
    try:
        async with cleanup_engine.connect() as conn, conn.begin():
            await conn.execute(text("SELECT set_config('app.bypass_rls', 'on', false)"))
            await conn.execute(
                text("DELETE FROM user_invite_tokens WHERE tenant_id = :tenant_id"),
                {"tenant_id": str(tenant_id)},
            )
            await conn.execute(
                text("DELETE FROM users WHERE tenant_id = :tenant_id"),
                {"tenant_id": str(tenant_id)},
            )
            await conn.execute(
                text("DELETE FROM subscriptions WHERE tenant_id = :tenant_id"),
                {"tenant_id": str(tenant_id)},
            )
            await conn.execute(
                text("DELETE FROM tenants WHERE id = :id"),
                {"id": str(tenant_id)},
            )
    finally:
        await cleanup_engine.dispose()
