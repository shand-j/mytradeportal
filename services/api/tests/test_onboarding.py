"""Tests for the progressive business-onboarding endpoints."""

from datetime import datetime
from uuid import uuid4

from app.models import Tenant
from app.routers.onboarding import update_onboarding_step
from app.schemas import OnboardingStepUpdate
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

_LAUNCH_GATE_STEPS = ["business_identity", "compliance", "services"]


async def _complete_step(client: AsyncClient, step: str, value: dict[str, object]) -> None:
    response = await client.patch(
        f"/onboarding/step/{step}",
        json={"step": step, "value": value},
    )
    assert response.status_code == 200, response.text


async def test_multiple_steps_persist_across_requests(admin_client: AsyncClient) -> None:
    """Each launch-gate step, sent in a separate request, must persist.

    Regression: the endpoint mutated the JSONB ``onboarding_progress`` dict in
    place and reassigned the same reference, so SQLAlchemy did not detect the
    change and every step after the first was silently dropped.
    """
    await _complete_step(admin_client, "business_identity", {"trading_name": "Acme"})
    await _complete_step(admin_client, "compliance", {"scheme": "napit"})
    await _complete_step(admin_client, "services", {"services": ["ev_charger"]})

    status = await admin_client.get("/onboarding/status")
    assert status.status_code == 200
    body = status.json()

    progress = body["onboarding_progress"]
    for step in _LAUNCH_GATE_STEPS:
        assert step in progress, f"{step} was not persisted"
        assert progress[step]["completed"] is True

    assert body["pending_steps"] == []


async def test_step_write_from_stale_read_does_not_clobber_earlier_step(
    test_database_url: str,
) -> None:
    """A step write based on a stale progress read must not drop earlier steps.

    Regression #702: get_db commits after the response is sent, so the next
    step PATCH could read onboarding_progress before the previous step's
    commit landed; its whole-blob write then dropped business_identity and
    launch failed "pending steps: business_identity" on the first attempt.
    The endpoint now merges atomically in SQL. The shared-session test client
    cannot overlap requests (and its outer transaction is invisible to other
    connections), so this drives the endpoint from two sessions against a
    committed tenant: session A loads the tenant (empty progress), session B
    records business_identity and commits, then A records compliance from
    its stale tenant object.
    """
    engine = create_async_engine(test_database_url, poolclass=NullPool)
    tenant_id = None
    try:
        async with AsyncSession(engine, expire_on_commit=False) as setup:
            tenant = Tenant(slug=f"stale-{uuid4().hex[:8]}", name="Stale Read Electrical")
            setup.add(tenant)
            await setup.commit()
            tenant_id = tenant.id

        async with AsyncSession(engine, expire_on_commit=False) as session_a:
            tenant_a = await session_a.get(Tenant, tenant_id)
            assert tenant_a is not None
            assert tenant_a.onboarding_progress == {}

            async with AsyncSession(engine, expire_on_commit=False) as session_b:
                tenant_b = await session_b.get(Tenant, tenant_id)
                assert tenant_b is not None
                await update_onboarding_step(
                    "business_identity",
                    OnboardingStepUpdate(step="business_identity", value={"trading_name": "Acme"}),
                    tenant_b,
                    None,
                    session_b,
                )
                await session_b.commit()

            result = await update_onboarding_step(
                "compliance",
                OnboardingStepUpdate(step="compliance", value={"scheme": "napit"}),
                tenant_a,
                None,
                session_a,
            )
            await session_a.commit()

        assert result.onboarding_progress["business_identity"]["completed"] is True
        assert result.onboarding_progress["compliance"]["completed"] is True
    finally:
        if tenant_id is not None:
            async with AsyncSession(engine) as cleanup:
                existing = await cleanup.get(Tenant, tenant_id)
                if existing is not None:
                    await cleanup.delete(existing)
                    await cleanup.commit()
        await engine.dispose()


async def test_launch_succeeds_after_all_steps(admin_client: AsyncClient) -> None:
    for step in _LAUNCH_GATE_STEPS:
        await _complete_step(admin_client, step, {})

    launch = await admin_client.post("/onboarding/launch")
    assert launch.status_code == 200
    assert launch.json()["status"] == "active"


async def test_launch_blocked_when_steps_pending(admin_client: AsyncClient) -> None:
    await _complete_step(admin_client, "business_identity", {})

    launch = await admin_client.post("/onboarding/launch")
    assert launch.status_code == 400
    assert "pending" in launch.json()["detail"].lower()


async def test_onboarding_metrics_persist_to_tenant_settings(
    admin_client: AsyncClient,
) -> None:
    """quotes_per_week / avg_minutes_per_quote from an onboarding step land in
    tenant.settings (verbatim, no server-side computation)."""
    await _complete_step(
        admin_client,
        "business_identity",
        {"trading_name": "Acme", "quotes_per_week": 12, "avg_minutes_per_quote": 45},
    )

    tenant = await admin_client.get("/tenants/me")
    assert tenant.status_code == 200
    settings = tenant.json()["settings"]
    assert settings["quotes_per_week"] == 12
    assert settings["avg_minutes_per_quote"] == 45


async def test_onboarding_branding_persists_primary_color(admin_client: AsyncClient) -> None:
    """The branding step's primary_color lands in tenant.settings so the
    white-label public config (Tenant.primary_color) picks it up."""
    await _complete_step(admin_client, "branding", {"primary_color": "#123ABC"})

    tenant = await admin_client.get("/tenants/me")
    assert tenant.status_code == 200
    assert tenant.json()["settings"]["primary_color"] == "#123ABC"
    assert tenant.json()["primaryColor"] == "#123ABC"


async def test_onboarding_metrics_via_tenant_update(admin_client: AsyncClient) -> None:
    """The same fields are accepted by PATCH /tenants/me (camelCase aliases)."""
    response = await admin_client.patch(
        "/tenants/me", json={"quotesPerWeek": 8, "avgMinutesPerQuote": 30}
    )
    assert response.status_code == 200, response.text

    tenant = await admin_client.get("/tenants/me")
    settings = tenant.json()["settings"]
    assert settings["quotes_per_week"] == 8
    assert settings["avg_minutes_per_quote"] == 30


async def test_onboarding_rejects_invalid_identity_metrics_and_urls(
    admin_client: AsyncClient,
) -> None:
    current_year = datetime.utcnow().year
    invalid_values = [
        {"year": "9999"},
        {"year": str(current_year + 1)},
        {"quotes_per_week": -5},
        {"avg_minutes_per_quote": -1},
        {"quotes_per_week": True},
        {"quotes_per_week": "6"},
        {"avg_minutes_per_quote": 1.5},
        {"year": 2020.5},
        {"website": "not-a-url"},
    ]
    for value in invalid_values:
        response = await admin_client.patch(
            "/onboarding/step/business_identity",
            json={"step": "business_identity", "value": value},
        )
        assert response.status_code == 400, response.text

    valid = await admin_client.patch(
        "/onboarding/step/business_identity",
        json={
            "step": "business_identity",
            "value": {
                "year": "1800",
                "website": "",
                "quotes_per_week": 0,
                "avg_minutes_per_quote": 0,
            },
        },
    )
    assert valid.status_code == 200, valid.text


async def test_onboarding_rejects_malformed_review_url(admin_client: AsyncClient) -> None:
    response = await admin_client.patch(
        "/onboarding/step/branding",
        json={"step": "branding", "value": {"review_url": "not-a-url"}},
    )
    assert response.status_code == 400, response.text

    optional_blank = await admin_client.patch(
        "/onboarding/step/branding",
        json={"step": "branding", "value": {"review_url": ""}},
    )
    assert optional_blank.status_code == 200, optional_blank.text


async def test_brand_colours_persist_via_tenant_update(admin_client: AsyncClient) -> None:
    """primary_color / secondary_color persist through the settings path."""
    response = await admin_client.patch(
        "/tenants/me", json={"primaryColor": "#112233", "secondaryColor": "#445566"}
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["primaryColor"] == "#112233"
    assert body["secondaryColor"] == "#445566"

    tenant = await admin_client.get("/tenants/me")
    settings = tenant.json()["settings"]
    assert settings["primary_color"] == "#112233"
    assert settings["secondary_color"] == "#445566"


async def test_tenant_update_accepts_snake_case_field_names(admin_client: AsyncClient) -> None:
    """The mobile app PATCHes snake_case (snakeizeKeys); aliases alone dropped it.

    Regression: without populate_by_name, Pydantic validated only the camelCase
    alias, so the app's primary_color / address / phone updates were silently
    ignored and branding changes never persisted.
    """
    response = await admin_client.patch(
        "/tenants/me",
        json={"primary_color": "#A1B2C3", "address": "1 Test Way", "phone": "07123456789"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["primaryColor"] == "#A1B2C3"
    assert body["settings"]["address"] == "1 Test Way"
    assert body["settings"]["phone"] == "07123456789"
