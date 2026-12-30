"""FastAPI dependencies."""

from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
from typing import Annotated, Any
from uuid import UUID

import structlog
from fastapi import Depends, Header, HTTPException, Request, status
from mtp_shared import get_settings
from sqlalchemy import String, case, func, select
from sqlalchemy import cast as sql_cast
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app import config as app_config
from app.alerting import send_alert
from app.database import get_db
from app.entitlements import latest_active_entitlement
from app.models import AiAlertState, AiCallEvent, Contact, Customer, Subscription, Tenant, User
from app.plans import (
    DEFAULT_PLAN_KEY,
    Plan,
    current_period,
    get_plan,
    lowest_plan_with_feature,
)
from app.rls import set_tenant_in_session
from app.security import AUTH_COOKIE_NAME, decode_access_token

logger = structlog.get_logger("api.dependencies")

settings = get_settings()

# 403 detail shared by every block-enforcement point so clients can key on the
# stable prefix and show a helpful message. Lives here (not in a router) so the
# auth dependency can raise it without importing router modules.
BLOCKED_CUSTOMER_DETAIL = (
    "customer_blocked: This customer has been blocked by the business and cannot "
    "log in, request quotes or send messages. Contact the business directly."
)


def _extract_token(request: Request) -> str | None:
    """Return the auth JWT from an ``Authorization: Bearer`` header (native
    clients) or the session cookie (web). Header takes precedence."""
    auth = request.headers.get("Authorization") or request.headers.get("authorization")
    if auth and auth.lower().startswith("bearer "):
        bearer = auth[7:].strip()
        if bearer:
            return bearer
    return request.cookies.get(AUTH_COOKIE_NAME)


def _extract_tenant_slug(host: str | None) -> str | None:
    """Return the subdomain slug from a Host header, or None for bare domains."""
    if not host:
        return None
    # Strip port if present
    host = host.split(":")[0]
    # Bare localhost / IP addresses have no subdomain
    if host in ("localhost", "127.0.0.1", "::1"):
        return None
    # Generated Railway domains (e.g. api-production.up.railway.app) are not
    # tenant subdomains — treat them as bare hosts so resolution falls back
    # to the default tenant. Real per-tenant subdomains require a custom domain.
    if host.endswith(".up.railway.app") or host.endswith(".railway.app"):
        return None
    if host.startswith("www."):
        host = host[4:]
    # The API's own custom domain is not a tenant subdomain either — without
    # this, api.<base-domain> resolves as the slug "api" and every bare login
    # through the branded API host 401s.
    from urllib.parse import urlparse

    from app.config import PUBLIC_API_BASE_URL

    if PUBLIC_API_BASE_URL:
        api_host = urlparse(PUBLIC_API_BASE_URL).hostname
        if api_host and host == api_host:
            return None
    parts = host.split(".")
    # e.g. demo.localhost, demo.mytradeportal.local, demo.mytradeportal.co.uk
    if len(parts) >= 2:
        return parts[0]
    return None


async def resolve_tenant(db: AsyncSession, slug: str | None) -> Tenant:
    """Look up a tenant by slug.

    Falls back to the configured default only when no subdomain was provided
    (e.g. bare localhost/127.0.0.1 in development). An explicit but unknown
    subdomain is treated as invalid.
    """
    if slug:
        result = await db.execute(select(Tenant).where(Tenant.slug == slug))
        tenant = result.scalar_one_or_none()
        # An explicit slug must resolve to an ACTIVE tenant — an offboarded
        # (is_active=False) tenant's subdomain must stop resolving everywhere,
        # exactly like an unknown slug.
        if tenant is not None and tenant.is_active:
            return tenant
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or inactive tenant",
        )
    # Fallback to default tenant for local development / bare hosts
    result = await db.execute(select(Tenant).where(Tenant.slug == settings.default_tenant_slug))
    tenant = result.scalar_one_or_none()
    if tenant is None or not tenant.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or inactive tenant",
        )
    return tenant


async def get_current_tenant(
    request: Request,
    x_tenant_id: Annotated[UUID | None, Header(alias="X-Tenant-ID")] = None,
    db: Annotated[AsyncSession, Depends(get_db)] = None,  # type: ignore[assignment]
) -> Tenant:
    """Resolve tenant from X-Tenant-ID header or Host subdomain, then set RLS.

    When the request carries an authenticated session cookie, the JWT's
    ``tenant_id`` claim MUST match the resolved tenant. This prevents a user
    logged in to tenant A from accessing tenant B by flipping the X-Tenant-ID
    header.
    """
    if x_tenant_id is not None:
        tenant = await db.get(Tenant, x_tenant_id)
    else:
        slug = _extract_tenant_slug(request.headers.get("host"))
        tenant = await resolve_tenant(db, slug)
    if tenant is None or not tenant.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or inactive tenant",
        )

    # Cross-check against the auth token (Bearer header or cookie) if one was
    # provided. We deliberately only enforce when a token is present and
    # decodable so anonymous endpoints (login, health, public webhooks)
    # continue to work.
    token = _extract_token(request)
    if token:
        claims = decode_access_token(token)
        if claims is not None:
            jwt_tenant_id = claims.get("tenant_id")
            if jwt_tenant_id and str(jwt_tenant_id) != str(tenant.id):
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Authenticated user does not belong to this tenant",
                )

    await set_tenant_in_session(db, tenant.id)
    return tenant


TenantDep = Annotated[Tenant, Depends(get_current_tenant)]
DbDep = Annotated[AsyncSession, Depends(get_db)]


async def get_current_user(
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> User | None:
    """Return the authenticated user from the Bearer token or session cookie."""
    token = _extract_token(request)
    if not token:
        return None
    claims = decode_access_token(token)
    if claims is None:
        return None
    # A customer token must never resolve as a staff user.
    if claims.get("subject_type") == "customer":
        return None
    try:
        user_id = UUID(claims.get("sub"))
        tenant_id = UUID(str(claims.get("tenant_id")))
    except (ValueError, TypeError):
        return None
    # Users are RLS tenant-scoped: establish the token's tenant context BEFORE
    # the lookup, mirroring get_current_customer. Without this, endpoints that
    # resolve the user without a TenantDep (e.g. /auth/me, /auth/tenant-status)
    # only authenticated when a pooled connection happened to carry the right
    # app.current_tenant GUC — an intermittent 401 under pool churn.
    await set_tenant_in_session(db, tenant_id)
    user = await db.get(User, user_id)
    if user is None or not user.is_active:
        return None
    return user


CurrentUserDep = Annotated[User | None, Depends(get_current_user)]


async def get_current_active_user(
    user: Annotated[User | None, Depends(get_current_user)],
) -> User:
    """Require an authenticated active user."""
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
        )
    return user


ActiveUserDep = Annotated[User, Depends(get_current_active_user)]


async def get_current_customer(
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Customer:
    """Resolve the authenticated homeowner (customer) from a customer token.

    Rejects staff-user tokens (``subject_type`` must be ``customer``), looks up
    the Customer, and sets the tenant RLS context from the token's tenant so
    subsequent tenant-scoped reads are correctly isolated.
    """
    token = _extract_token(request)
    if not token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated")
    claims = decode_access_token(token)
    if claims is None or claims.get("subject_type") != "customer":
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated")
    try:
        customer_id = UUID(claims.get("sub"))
        tenant_id = UUID(claims.get("tenant_id"))
    except (ValueError, TypeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token"
        ) from exc

    await set_tenant_in_session(db, tenant_id)
    customer = await db.get(Customer, customer_id)
    if customer is None or not customer.is_active or customer.tenant_id != tenant_id:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated")
    # A blocked CRM contact (N26) revokes the customer account's access, so any
    # bearer token minted before the block must stop authorizing here — not
    # only at login. One extra primary-key read per authenticated request, the
    # same cost as the Customer lookup above (no cache needed).
    if customer.contact_id is not None:
        contact = await db.get(Contact, customer.contact_id)
        if contact is not None and contact.tenant_id == tenant_id and contact.is_blocked:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN, detail=BLOCKED_CUSTOMER_DETAIL
            )
    return customer


CurrentCustomerDep = Annotated[Customer, Depends(get_current_customer)]


class RoleChecker:
    """Dependency factory that enforces one of the allowed roles."""

    def __init__(self, allowed_roles: set[str]) -> None:
        self.allowed_roles = allowed_roles

    async def __call__(self, user: ActiveUserDep) -> User:
        if user.role not in self.allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Insufficient permissions",
            )
        return user


RequireAdminDep = Annotated[User, Depends(RoleChecker({"admin"}))]
RequireManagerDep = Annotated[User, Depends(RoleChecker({"admin", "manager"}))]


async def get_current_platform_staff(user: ActiveUserDep) -> User:
    """Require an authenticated platform-staff (founder/ops) caller.

    Every other staff gate in the API is tenant-scoped (``RoleChecker`` on
    the caller's tenant role), but ops endpoints such as the per-org AI cost
    leaderboard are cross-tenant by definition and a tenant role can never
    authorise them. The back-office (Django admin) gates on Django
    superusers, which the API cannot reuse, so platform staff are identified
    by the ``PLATFORM_STAFF_EMAILS`` env allowlist instead: the caller must
    be an authenticated active user AND their email must be listed. An empty
    allowlist rejects everyone. Rejections mirror ``RoleChecker`` (403
    "Insufficient permissions") so the staff-gate contract is uniform.
    """
    allowed = {
        email.strip().lower()
        for email in app_config.PLATFORM_STAFF_EMAILS.split(",")
        if email.strip()
    }
    if user.email.lower() not in allowed:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Insufficient permissions",
        )
    return user


PlatformStaffDep = Annotated[User, Depends(get_current_platform_staff)]


async def _tenant_plan(tenant: Tenant, db: AsyncSession) -> Plan:
    """Resolve the active provider plan, falling back to the legacy subscription row."""
    entitlement = await latest_active_entitlement(db, tenant.id)
    if entitlement is not None and entitlement.plan_key:
        try:
            return get_plan(entitlement.plan_key)
        except KeyError:
            logger.warning(
                "entitlement_plan_unknown",
                tenant_id=str(tenant.id),
                plan_key=entitlement.plan_key,
            )
    sub = await db.scalar(select(Subscription).where(Subscription.tenant_id == tenant.id))
    return get_plan(sub.plan_key) if sub is not None else get_plan(DEFAULT_PLAN_KEY)


async def seats_in_use(db: AsyncSession, tenant_id: UUID) -> int:
    """Active users plus pending invites — the count the plan seat cap applies to."""
    used = await db.scalar(
        select(func.count(User.id)).where(
            User.tenant_id == tenant_id,
            # A pending invite holds a seat; a deactivated account does not.
            (User.is_active.is_(True)) | (User.invited_at.isnot(None)),
        )
    )
    return used or 0


async def single_active_user(db: AsyncSession, tenant_id: UUID) -> User | None:
    """The tenant's only active staff user, or None when there are zero or several.

    Single-seat plans (sole_trader) can only ever have one staff user, so a
    job/appointment create that omits ``assigned_user_id`` unambiguously means
    that person — the create routers default to them instead of leaving the
    record unassigned.
    """
    result = await db.execute(
        select(User).where(User.tenant_id == tenant_id, User.is_active.is_(True))
    )
    users = list(result.scalars().all())
    return users[0] if len(users) == 1 else None


async def tenant_has_feature(tenant: Tenant, db: AsyncSession, feature: str) -> bool:
    """Return plan capability; controlled comped/demo tenants can review every feature."""
    if bool((tenant.settings or {}).get("beta_comped")):
        return True
    return feature in (await _tenant_plan(tenant, db)).features


async def ensure_tier_feature(tenant: Tenant, db: AsyncSession, feature: str) -> None:
    """Reject a capability outside the effective plan with a consistent upgrade hint."""
    if bool((tenant.settings or {}).get("beta_comped")):
        return
    plan = await _tenant_plan(tenant, db)
    if feature in plan.features:
        return
    upgrade = lowest_plan_with_feature(feature)
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail={
            "detail": "feature_not_in_plan",
            "feature": feature,
            "current_plan": plan.key,
            "upgrade_hint": (
                f"Upgrade to {upgrade.name} to unlock this feature."
                if upgrade is not None
                else "This feature is not available on any current plan."
            ),
        },
    )


def require_tier_feature(feature: str) -> Callable[[Tenant, AsyncSession], Awaitable[Tenant]]:
    """Dependency factory gating an endpoint on a plan capability.

    Tiers differ by capability and seat count (flat pricing, unmetered AI).
    Active App Store and Paddle entitlements override the legacy plan row;
    without either, the legacy row or ``sole_trader`` applies. Missing
    capability → HTTP 403 with a structured ``feature_not_in_plan`` payload.
    """

    async def _enforce(tenant: TenantDep, db: DbDep) -> Tenant:
        await ensure_tier_feature(tenant, db, feature)
        return tenant

    return _enforce


def ai_action_key() -> Any:
    """One job attempt groups its image checks; chat and other calls stay atomic."""
    event_id = sql_cast(AiCallEvent.id, String)
    media_attempt = func.concat(
        AiCallEvent.trace_id,
        ":",
        sql_cast(AiCallEvent.attempt_no, String),
    )
    return case(
        (
            AiCallEvent.feature == "media_observation",
            func.coalesce(func.nullif(media_attempt, ":"), event_id),
        ),
        else_=event_id,
    )


async def monthly_fair_use_threshold(tenant: Tenant, db: AsyncSession) -> int:
    """Return the tenant's plan-specific soft review point.

    The catalog (``app.plans.PLAN_CATALOG``) owns the defaults:
    Sole Trader 500, Pro 750, Team 1,500. Operational env vars override the
    catalog when set to a positive value.
    """
    plan = await _tenant_plan(tenant, db)
    if plan.key == "team":
        return app_config.AI_FAIR_USE_MONTHLY_THRESHOLD_TEAM or plan.ai_fair_use_monthly_threshold
    if plan.key == "pro":
        return app_config.AI_FAIR_USE_MONTHLY_THRESHOLD_PRO or plan.ai_fair_use_monthly_threshold
    return app_config.AI_FAIR_USE_MONTHLY_THRESHOLD or plan.ai_fair_use_monthly_threshold


async def _fire_fair_use_alert_once(
    db: AsyncSession,
    tenant: Tenant,
    monthly_count: int,
    threshold: int,
) -> None:
    """Dispatch exactly one fair-use staff alert per org per month.

    Deduped by an ``ai_alert_state`` row inserted (in a savepoint, so a
    duplicate rolls back nothing else) BEFORE dispatch — a crashed or
    concurrent request can never double-fire. The unique constraint is on
    (period, threshold), so the tenant id is folded into the threshold key.
    """
    period = current_period()
    try:
        # Add inside the savepoint so a duplicate rollback expunges the
        # pending row — otherwise the request's later commit would re-attempt
        # the INSERT and fail the whole endpoint on the unique constraint.
        async with db.begin_nested():
            db.add(
                AiAlertState(
                    period=period,
                    threshold=f"fair_use:{tenant.id}",
                    payload={"tenant_id": str(tenant.id), "monthly_ai_actions": monthly_count},
                )
            )
            await db.flush()
    except IntegrityError:
        return  # already fired this month
    await send_alert(
        subject=f"AI fair-use threshold crossed ({tenant.slug})",
        text=(
            f"Tenant {tenant.slug} ({tenant.id}) has made {monthly_count} AI calls this "
            f"month, crossing the fair-use threshold of "
            f"{threshold}. The tenant has been switched to "
            "the cheap model route for the rest of the month. No customer action needed."
        ),
    )


async def fair_use_guard(tenant: TenantDep, db: DbDep) -> None:
    """Invisible fair-use guardrail for AI endpoints. Fail-open.

    Flat pricing means AI is unmetered for customers; this dependency protects
    cost without ever exposing a usage meter:

    - Burst limit: when the tenant's ``ai_call_events`` count for the current
      UTC hour reaches ``AI_BURST_LIMIT_PER_HOUR`` → HTTP 429 with a
      ``Retry-After`` header (seconds until the hour rolls over). This is
      plain rate protection for the API caller — never surface it as a quota.
    - Monthly threshold: once the tenant's current-month AI action count
      reaches the plan's soft review point (Sole Trader 500, Pro 750,
      Team 1,500 by default; env overrides in
      ``AI_FAIR_USE_MONTHLY_THRESHOLD*``), set
      ``tenant.settings["ai_cheap_route"] = True`` (generation reads it to
      pick cheaper models) and fire ONE staff alert per org per month.

    Any internal error (DB blip, alert failure) is logged and swallowed: the
    guardrail must never take down an AI endpoint.
    """
    try:
        now = datetime.utcnow()
        hour_start = now.replace(minute=0, second=0, microsecond=0)
        burst_count = await db.scalar(
            select(func.count(AiCallEvent.id)).where(
                AiCallEvent.tenant_id == tenant.id,
                AiCallEvent.created_at >= hour_start,
            )
        )
        if (burst_count or 0) >= app_config.AI_BURST_LIMIT_PER_HOUR:
            retry_after = max(1, int((hour_start + timedelta(hours=1) - now).total_seconds()))
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="rate_limited",
                headers={"Retry-After": str(retry_after)},
            )

        month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        monthly_count = await db.scalar(
            select(func.count(func.distinct(ai_action_key()))).where(
                AiCallEvent.tenant_id == tenant.id,
                AiCallEvent.created_at >= month_start,
                AiCallEvent.feature.not_in(["outcome", "embedding"]),
            )
        )
        threshold = await monthly_fair_use_threshold(tenant, db)
        if (monthly_count or 0) >= threshold:
            if not tenant.settings.get("ai_cheap_route"):
                tenant.settings = {**tenant.settings, "ai_cheap_route": True}
            await _fire_fair_use_alert_once(db, tenant, monthly_count or 0, threshold)
    except HTTPException:
        raise
    except Exception as exc:
        logger.warning(
            "fair_use_guard_failed_open",
            tenant_id=str(tenant.id),
            error_type=type(exc).__name__,
            error=str(exc)[:300],
        )


async def require_ai_allowance(tenant: TenantDep, db: DbDep) -> None:
    """Back-compat shim for routers still declaring ``allowance: AiAllowanceDep``.

    The hybrid quota/allowance model (HTTP 402 on block plans, 80% warnings,
    metered overage) was replaced by flat tiers with unmetered AI. Kept so
    ``app.routers.quotes`` works unmodified: it now applies only the invisible
    fair-use guardrail and returns None — handlers never consumed the old
    ``AllowanceInfo`` payload.
    """
    await fair_use_guard(tenant, db)


AiAllowanceDep = Annotated[None, Depends(require_ai_allowance)]
