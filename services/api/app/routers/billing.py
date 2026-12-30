"""Subscription / billing endpoints for the tenant paywall.

Flat pricing model: one subscription per business, three flat tiers that
differ by capability plus a staff seat cap (``Plan.seats``), AI unmetered on
every tier within the fair-use soft limits. Optional AI overage billing is
exposed via ``/billing/ai-overage*`` endpoints: it is gated, consent-required,
and disabled by default so in-threshold usage stays flat-priced. The
subscription read model exposes the plan's seat count and current usage so
clients can gate team-only UI. The 14-day trial is handled by Paddle /
``app.trial``. This module owns the checkout-URL creation, the subscription
read model, and the AI overage read/consent/evaluate paths; subscription state
mutations happen exclusively via webhooks (:mod:`app.routers.webhooks`).
"""

import os
from datetime import datetime, timedelta
from typing import Annotated, Any
from uuid import UUID

import httpx
import structlog
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import HTMLResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai_overage import evaluate_tenant_overages, record_overage_consent, tenant_overage_status
from app.config import settings
from app.database import get_db
from app.dependencies import ActiveUserDep, CurrentUserDep, TenantDep, _tenant_plan, seats_in_use
from app.entitlements import (
    entitlement_is_active,
    latest_active_entitlement,
    select_effective_entitlement,
)
from app.feature_flags import paddle_billing_enabled
from app.models import Subscription, SubscriptionEntitlement, Tenant
from app.paddle_client import (
    await_transaction_subscription_id,
    create_cardless_trial_transaction,
    create_customer_address,
    create_customer_portal_session,
    create_subscription_transaction,
    get_or_create_customer,
    get_payment_method_update_transaction,
    get_price,
    schedule_subscription_cancellation,
    update_subscription,
    update_subscription_custom_data,
)
from app.plans import PLAN_CATALOG, get_plan, plan_to_public_dict
from app.rls import set_tenant_in_session
from app.routers.webhooks import _upsert_subscription
from app.schemas import (
    AiOverageConsentCreate,
    AiOverageRead,
    BillingCheckoutCreate,
    BillingCheckoutRead,
    BillingPlanChangeCreate,
    EntitlementChannelRead,
    EntitlementRead,
    SubscriptionRead,
)

router = APIRouter(prefix="/billing", tags=["Billing"])
DbDep = Annotated[AsyncSession, Depends(get_db)]
logger = structlog.get_logger("api.billing")


def _paddle_disabled_error() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail="paddle_billing_disabled",
    )


_CHECKOUT_PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>My Trade Portal — Checkout</title>
<script src="https://cdn.paddle.com/paddle/v2/paddle.js"></script>
<style>
  body { font-family: -apple-system, Segoe UI, Roboto, sans-serif; color: #0f172a;
         max-width: 560px; margin: 0 auto; padding: 24px; text-align: center; }
  .muted { color: #64748b; font-size: 14px; }
  .return-btn { display: none; margin: 24px auto 0; padding: 14px 28px;
    background: #2563EB; color: #fff; border-radius: 10px; text-decoration: none;
    font-weight: 600; font-size: 16px; }
</style>
</head>
<body>
<h1 id="status">Loading secure checkout…</h1>
<p class="muted" id="hint">Secure payment processed by Paddle.</p>
<a class="return-btn" id="return-btn" href="mtp://">Return to the app</a>
<script>
  var PADDLE_TOKEN = "__PADDLE_CLIENT_TOKEN__";
  var PADDLE_ENV = "__PADDLE_ENV__";
  var txn = new URLSearchParams(location.search).get("_ptxn");
  function fail(msg) {
    document.getElementById("status").textContent = msg;
    document.getElementById("hint").textContent =
      "Close this page and try again from the app.";
  }
  if (!txn) {
    fail("Missing checkout transaction.");
  } else {
    // Paddle.js auto-opens a checkout for the _ptxn query parameter at
    // Initialize time — with DEFAULT settings (variant "multi-page"), which
    // cardless-trial payment-method transactions reject ("only supported by
    // one-page checkout variant"). Strip _ptxn before initializing so the
    // only open is the explicit one below, and set the one-page variant as
    // the Initialize-level default too, so any open on this page — auto or
    // explicit — uses it.
    if (window.history.replaceState) {
      var params = new URLSearchParams(location.search);
      params.delete("_ptxn");
      var cleaned = location.pathname +
        (params.toString() ? "?" + params.toString() : "") + location.hash;
      window.history.replaceState(null, "", cleaned);
    }
    // paddle.js v2 initialization: the page loads /paddle/v2/paddle.js, whose
    // entry point is Paddle.Initialize (Paddle.Setup is the retired v1 API —
    // initializing v1-style leaves the checkout session half-initialized, the
    // transaction-checkout request 403s, and cardless-trial transactions are
    // rejected with "only supported by one-page checkout variant" even though
    // settings.variant is one-page). The sandbox switch is Paddle.Environment.set
    // BEFORE Initialize — passing environment inside Initialize is rejected by
    // the sandbox build ("Unknown option parameter 'environment'") and poisons
    // the whole initialization.
    if (PADDLE_ENV === "sandbox") { Paddle.Environment.set("sandbox"); }
    var init = {
      token: PADDLE_TOKEN,
      checkout: { settings: { variant: "one-page" } },
      eventCallback: function (event) {
        if (event.name === "checkout.completed") {
          document.getElementById("status").textContent = "You're all set!";
          document.getElementById("hint").textContent =
            "Your plan is active.";
          // Deep-link back into the app (mtp:// scheme) so the user lands on
          // the dashboard instead of being stranded in the browser.
          document.getElementById("return-btn").style.display = "inline-block";
          window.location.href = "mtp://";
        } else if (event.name === "checkout.error") {
          fail("Checkout couldn't load. Please try again.");
        }
      }
    };
    Paddle.Initialize(init);
    Paddle.Checkout.open({ transactionId: txn, settings: { variant: "one-page" } });
  }
</script>
</body>
</html>
"""


@router.get("/checkout-page", include_in_schema=False)
async def checkout_page() -> HTMLResponse:
    """Hosted Paddle.js page the mobile app opens for subscription checkout.

    Paddle Billing has no fully hosted checkout page: transactions return
    ``checkout.url`` = your default payment link + ``?_ptxn=<txn>``, and the
    page at that URL must run Paddle.js to render the overlay. This endpoint
    is that page; the mobile app passes its absolute URL as ``success_url``
    when creating the checkout. Public by design — the only secret in the
    URL is the transaction id the caller just received.
    """
    if not await paddle_billing_enabled():
        raise _paddle_disabled_error()
    if not settings.paddle_client_token:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Checkout is not configured",
        )
    html = _CHECKOUT_PAGE.replace("__PADDLE_CLIENT_TOKEN__", settings.paddle_client_token)
    html = html.replace("__PADDLE_ENV__", "sandbox" if settings.paddle_sandbox else "production")
    return HTMLResponse(html)


def _legacy_price_id_for_plan(plan_key: str) -> str:
    """Beta-era single-price env vars, keyed on the resolved current tier."""
    legacy: dict[str, str] = {
        "sole_trader": settings.paddle_price_id_starter,
        "pro": settings.paddle_price_id_pro,
        "team": settings.paddle_price_id_business,
    }
    return legacy.get(plan_key, "")


def _price_id_for_plan(plan_key: str, interval: str = "month") -> str:
    """Resolve the Paddle price id for a plan key and billing interval.

    Reads the per-interval env vars declared on the plan catalog
    (``PADDLE_PRICE_ID_{SOLE_TRADER,PRO,TEAM}_{MONTH,YEAR}`` — the settings
    object predates them, so they are read from the process environment
    directly). Monthly checkouts retain the legacy beta-era fallback
    (``PADDLE_PRICE_ID_STARTER``/``PRO``/``BUSINESS``). Annual checkouts
    require an annual price ID and never substitute a monthly legacy price.
    Legacy plan keys (``starter``/``business``) resolve through the catalog.
    """
    try:
        plan = get_plan(plan_key)
    except KeyError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unknown or unconfigured plan: {plan_key}",
        ) from None
    env_name = plan.monthly_price_env if interval == "month" else plan.annual_price_env
    legacy_price_id = _legacy_price_id_for_plan(plan.key) if interval == "month" else ""
    price_id = os.environ.get(env_name, "").strip() or legacy_price_id
    if not price_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unknown or unconfigured plan: {plan_key}",
        )
    return price_id


async def _get_or_create_subscription(
    db: AsyncSession, tenant_id: UUID, plan_key: str
) -> Subscription:
    existing = await db.scalar(select(Subscription).where(Subscription.tenant_id == tenant_id))
    if existing is None:
        existing = Subscription(tenant_id=tenant_id, plan_key=plan_key, status="incomplete")
        db.add(existing)
        await db.flush()
    else:
        existing.plan_key = plan_key
    return existing


async def _price_is_cardless_trial(price_id: str) -> bool:
    """True when the Paddle price carries a trial that needs no payment method.

    Paddle rejects a rendered checkout for such prices ("Cardless trial
    transaction is not linked to a subscription"), so these go through the
    server-side cardless-trial flow instead of a standard transaction.
    """
    price = await get_price(price_id)
    trial_period = price.get("trial_period") or {}
    return bool(trial_period) and trial_period.get("requires_payment_method") is False


async def _cardless_trial_checkout(
    *,
    price_id: str,
    tenant_id: UUID,
    plan_key: str,
    subscription: Subscription,
    customer_id: str,
    tenant_row: Tenant | None,
    postcode: str | None = None,
) -> dict[str, str]:
    """Hosted checkout for a cardless-trial plan.

    Paddle never renders a signup checkout for a cardless-trial price. The
    supported lifecycle (per Paddle's cardless-trials docs):

    - A live-but-unpaid subscription already exists in Paddle (``trialing``, or
      ``past_due`` while dunning) → hand the client the subscription-linked
      payment-method-update transaction (zero-value; must be opened with the
      one-page Paddle.js variant, which the checkout page does). The stored
      payment method takes over billing at trial end.
    - No usable Paddle subscription yet (local trial only, or a canceled one
      being reactivated) → create the subscription server-side (a ``billed``
      transaction auto-completes and Paddle creates the trialing subscription),
      stamp it with our ``tenant_id`` custom_data so webhook events key onto
      our mirror row, then build the payment-method-update checkout for it.

    Returns the same ``{transaction_id, checkout_url}`` contract as a standard
    checkout; the transaction id is the one the checkout page opens.
    """
    paddle_subscription_id = subscription.paddle_subscription_id
    if paddle_subscription_id and subscription.status in ("trialing", "past_due"):
        return await get_payment_method_update_transaction(paddle_subscription_id)

    # Paddle requires postal_code for GB addresses, so a cardless-trial
    # checkout cannot be created for a tenant with no postcode — fail fast
    # with a stable 400 code (same style as "subscription_required") so
    # clients can collect a postcode and retry, instead of Paddle's 400
    # surfacing as an opaque 502 retry loop. A postcode supplied with the
    # checkout request is persisted into the tenant settings so later
    # checkouts don't ask again.
    billing_postcode = (postcode or "").strip() or (
        str((tenant_row.settings or {}).get("postcode") or "").strip() if tenant_row else ""
    )
    if not billing_postcode:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="postcode_required",
        )
    if tenant_row is not None and (tenant_row.settings or {}).get("postcode") != billing_postcode:
        tenant_row.settings = {**(tenant_row.settings or {}), "postcode": billing_postcode}
    try:
        address_id = await create_customer_address(
            customer_id,
            postal_code=billing_postcode,
        )
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code == 400:
            # Paddle rejected the postcode itself — a client-fixable input
            # problem, not a provider outage.
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="postcode_invalid",
            ) from exc
        raise
    transaction_id = await create_cardless_trial_transaction(
        price_id=price_id,
        tenant_id=str(tenant_id),
        plan_key=plan_key,
        customer_id=customer_id,
        address_id=address_id,
    )
    paddle_subscription_id = await await_transaction_subscription_id(transaction_id)
    await update_subscription_custom_data(
        paddle_subscription_id,
        {"tenant_id": str(tenant_id), "plan_key": plan_key},
    )
    subscription.paddle_subscription_id = paddle_subscription_id
    subscription.paddle_customer_id = customer_id
    return await get_payment_method_update_transaction(paddle_subscription_id)


@router.get("/plans")
async def list_plans() -> list[dict[str, Any]]:
    """Return the subscription tier catalog for clients (mobile onboarding).

    Public by design — the onboarding plan step renders before checkout and
    must never be blocked by auth/tenant state. Each tier carries its key,
    display name, flat monthly/annual GBP list prices (per business — not per
    seat), staff seat cap, the env var NAMES that hold the Paddle
    price IDs (the IDs themselves stay server-side), the capability list, the
    featured flag, and trial terms. There are deliberately no AI-usage
    numbers: AI is unmetered on every tier. Mobile renders from this and
    falls back to a static copy of the same numbers if the fetch fails.
    """
    return [plan_to_public_dict(plan) for plan in PLAN_CATALOG]


@router.post("/checkout")
async def create_checkout(
    data: BillingCheckoutCreate,
    tenant: TenantDep,
    current_user: CurrentUserDep,
    db: DbDep,
) -> BillingCheckoutRead:
    """Create a Paddle checkout URL for the requested plan.

    One flat subscription per business: there is no seat or quantity logic —
    the Paddle price itself is the whole tier. The URL is Paddle-hosted; the
    mobile app opens it in the system browser and Paddle bounces back to
    ``success_url`` (or the app default) on completion. Subscription state is
    written by the webhook, not here.

    Prices with a cardless trial (``requires_payment_method: false``) cannot
    use a rendered signup checkout — Paddle rejects it at render time. For
    those, the subscription is created (or continued) server-side and the
    returned URL is a subscription-linked payment-method-update checkout
    (see :func:`_cardless_trial_checkout`).
    """
    if not await paddle_billing_enabled():
        raise _paddle_disabled_error()
    price_id = _price_id_for_plan(data.plan_key, data.interval)
    if current_user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
        )
    await set_tenant_in_session(db, tenant.id)

    subscription = await _get_or_create_subscription(db, tenant.id, data.plan_key)

    tenant_row = await db.get(Tenant, tenant.id)
    customer_email = tenant_row.email if tenant_row and tenant_row.email else current_user.email

    try:
        # Bind the checkout to a Paddle customer so the hosted page prefills
        # the account email and keeps it non-editable.
        customer_id = await get_or_create_customer(
            customer_email, name=current_user.full_name or None
        )
        if await _price_is_cardless_trial(price_id):
            # Prices whose trial needs no card can't go through a rendered
            # signup checkout at all — create/continue the subscription
            # server-side and hand back the payment-method-update checkout.
            checkout = await _cardless_trial_checkout(
                price_id=price_id,
                tenant_id=tenant.id,
                plan_key=data.plan_key,
                subscription=subscription,
                customer_id=customer_id,
                tenant_row=tenant_row,
                postcode=data.postcode,
            )
        else:
            checkout = await create_subscription_transaction(
                price_id=price_id,
                tenant_id=str(tenant.id),
                plan_key=data.plan_key,
                customer_email=customer_email,
                success_url=data.success_url,
                customer_id=customer_id,
            )
    except HTTPException:
        # Client-fixable failures raised deliberately (e.g. postcode_required)
        # must keep their status — the catch-all below is for Paddle failures.
        raise
    except Exception as exc:
        logger.error(
            "billing_checkout_failed",
            tenant_id=str(tenant.id),
            plan_key=data.plan_key,
            error_type=type(exc).__name__,
            error=str(exc)[:300],
        )
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Payment provider is unavailable. Try again shortly.",
        ) from exc

    subscription.paddle_transaction_id = checkout["transaction_id"]
    subscription.paddle_price_id = price_id
    await db.commit()

    logger.info(
        "billing_checkout_created",
        tenant_id=str(tenant.id),
        plan_key=data.plan_key,
        transaction_id=checkout["transaction_id"],
    )
    return BillingCheckoutRead(
        transaction_id=checkout["transaction_id"],
        checkout_url=checkout["checkout_url"],
    )


@router.post("/plan-change")
async def change_plan(
    data: BillingPlanChangeCreate,
    tenant: TenantDep,
    current_user: CurrentUserDep,
    db: DbDep,
) -> SubscriptionRead:
    """Change the tenant's plan mid-cycle with immediate proration.

    One flat subscription per business, so a plan change is a single-item
    replace on the Paddle subscription (the new tier's price at the chosen
    interval), billed ``prorated_immediately``: Paddle charges or credits the
    difference for the rest of the current period and the new plan applies
    now. The response entity is mirrored through the same
    :func:`app.routers.webhooks._upsert_subscription` path the webhooks use,
    so the plan key / tier entitlements re-derive from the new price id and
    stay consistent with the paywall gate. If the prorated charge fails
    Paddle keeps the old plan (``prevent_change``) and this surfaces as 502.
    """
    if not await paddle_billing_enabled():
        raise _paddle_disabled_error()
    if current_user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
        )
    tenant_id = tenant.id  # capture before any rollback expires the ORM object
    await set_tenant_in_session(db, tenant_id)
    sub = await db.scalar(select(Subscription).where(Subscription.tenant_id == tenant_id))
    if sub is None or not sub.paddle_subscription_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No active Paddle subscription for this business",
        )
    price_id = _price_id_for_plan(data.plan_key, data.interval)

    # Downgrades are non-destructive: existing staff and assignments remain
    # intact, while POST /users/invite blocks additions above the new seat cap.
    try:
        updated = await update_subscription(sub.paddle_subscription_id, price_id)
    except Exception as exc:
        logger.error(
            "billing_plan_change_failed",
            tenant_id=str(tenant.id),
            plan_key=data.plan_key,
            paddle_subscription_id=sub.paddle_subscription_id,
            error_type=type(exc).__name__,
            error=str(exc)[:300],
        )
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Payment provider is unavailable. Try again shortly.",
        ) from exc

    # Mirror through the webhook upsert so plan/status/period re-derive from
    # the price id exactly as they do for a subscription.updated event.
    await _upsert_subscription("subscription.updated", updated)

    # The upsert commits on its own engine session; this request session's
    # snapshot predates it. Roll back (nothing of ours to keep) and re-read.
    await db.rollback()
    sub = await db.scalar(select(Subscription).where(Subscription.tenant_id == tenant_id))
    if sub is None:  # pragma: no cover - defensive; the upsert just wrote it
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Subscription failed to sync. Try again shortly.",
        )
    logger.info(
        "billing_plan_change_applied",
        tenant_id=str(tenant_id),
        plan_key=sub.plan_key,
        paddle_subscription_id=sub.paddle_subscription_id,
    )
    return await _subscription_read(db, sub)


@router.post("/cancel-at-period-end")
@router.post("/cancel")
async def cancel_at_period_end(
    tenant: TenantDep,
    current_user: CurrentUserDep,
    db: DbDep,
) -> SubscriptionRead:
    """Schedule cancellation at the end of the current Paddle billing period.

    Cancellation remains available for existing subscriptions even while new
    Paddle checkouts are disabled.
    """
    if current_user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
        )

    tenant_id = tenant.id
    await set_tenant_in_session(db, tenant_id)
    sub = await db.scalar(select(Subscription).where(Subscription.tenant_id == tenant_id))
    if sub is None or not sub.paddle_subscription_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No active Paddle subscription for this business",
        )

    try:
        updated = await schedule_subscription_cancellation(sub.paddle_subscription_id)
    except Exception as exc:
        logger.error(
            "billing_cancel_scheduled_failed",
            tenant_id=str(tenant_id),
            paddle_subscription_id=sub.paddle_subscription_id,
            error_type=type(exc).__name__,
            error=str(exc)[:300],
        )
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Payment provider is unavailable. Try again shortly.",
        ) from exc

    await _upsert_subscription("subscription.updated", updated)
    await db.rollback()
    sub = await db.scalar(select(Subscription).where(Subscription.tenant_id == tenant_id))
    if sub is None:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Subscription failed to sync. Try again shortly.",
        )
    logger.info(
        "billing_cancellation_scheduled",
        tenant_id=str(tenant_id),
        paddle_subscription_id=sub.paddle_subscription_id,
    )
    return await _subscription_read(db, sub)


async def _subscription_read(db: AsyncSession, sub: Subscription) -> SubscriptionRead:
    """Serialise a subscription with its plan's seat context.

    ``seats`` comes from the plan catalog (legacy plan keys resolved), so it
    is never stored on the row; ``seats_in_use`` counts active users plus
    pending invites — the same number ``POST /users/invite`` gates on.
    """
    tenant = await db.get(Tenant, sub.tenant_id)
    plan = await _tenant_plan(tenant, db) if tenant is not None else get_plan(sub.plan_key)
    entitlement = await latest_active_entitlement(db, sub.tenant_id)
    trial_extended_at = None
    if tenant is not None:
        marker = tenant.settings.get("trial_extended_at")
        if marker:
            try:
                trial_extended_at = datetime.fromisoformat(marker)
            except (ValueError, TypeError, OSError):
                trial_extended_at = None
    return SubscriptionRead.model_validate(
        {
            **sub.__dict__,
            "plan_key": plan.key if entitlement is not None else sub.plan_key,
            "seats": plan.seats,
            "seats_in_use": await seats_in_use(db, sub.tenant_id),
            "trial_extended_at": trial_extended_at,
        }
    )


def _entitlement_channel_read(entitlement: SubscriptionEntitlement) -> EntitlementChannelRead:
    return EntitlementChannelRead.model_validate(
        {
            "plan": entitlement.plan_key or entitlement.product_id,
            "channel": entitlement.channel,
            "product_id": entitlement.product_id,
            "subscription_id": entitlement.subscription_id,
            "status": entitlement.status,
            "is_active": entitlement_is_active(entitlement),
            "auto_renew_enabled": entitlement.auto_renew_enabled,
            "expires_at": entitlement.expires_at,
            "started_at": entitlement.started_at,
            "canceled_at": entitlement.canceled_at,
            "local_access_revoked_at": entitlement.local_access_revoked_at,
            "cancellation_pending_at": entitlement.cancellation_pending_at,
            "provider_error": entitlement.provider_error,
            "updated_at": entitlement.updated_at,
        }
    )


@router.get("/entitlement")
async def get_entitlement(
    tenant: TenantDep,
    current_user: ActiveUserDep,
    db: DbDep,
) -> EntitlementRead | None:
    if current_user.tenant_id != tenant.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User does not belong to this tenant",
        )
    await set_tenant_in_session(db, tenant.id)
    entitlements = list(
        (
            await db.scalars(
                select(SubscriptionEntitlement).where(
                    SubscriptionEntitlement.tenant_id == tenant.id
                )
            )
        ).all()
    )
    effective = select_effective_entitlement(entitlements)
    if effective is None:
        return None
    channels = [_entitlement_channel_read(row) for row in entitlements]
    return EntitlementRead.model_validate(
        {
            **_entitlement_channel_read(effective).model_dump(),
            "is_active": any(channel.is_active for channel in channels),
            "channels": channels,
        }
    )


@router.get("/subscription")
async def get_subscription(
    tenant: TenantDep,
    db: DbDep,
) -> SubscriptionRead | None:
    """Return the tenant's current subscription state (or ``null`` if none).

    Carries the plan's seat count and current seat usage so clients can gate
    team-only UI (assignee pickers, team invites) without a second request.
    """
    await set_tenant_in_session(db, tenant.id)
    sub = await db.scalar(select(Subscription).where(Subscription.tenant_id == tenant.id))
    if sub is None:
        return None
    return await _subscription_read(db, sub)


@router.post("/portal-session")
async def create_portal_session(
    tenant: TenantDep,
    current_user: CurrentUserDep,
    db: DbDep,
) -> dict[str, str]:
    """Mint a Paddle customer-portal URL for the tenant's subscription.

    The mobile app opens the returned URL in the system browser so the user
    can manage their payment method, download Paddle invoices, or cancel.
    Only the short-lived overview URL crosses the wire.
    """
    if not await paddle_billing_enabled():
        raise _paddle_disabled_error()
    if current_user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
        )
    await set_tenant_in_session(db, tenant.id)
    sub = await db.scalar(select(Subscription).where(Subscription.tenant_id == tenant.id))
    if sub is None or not sub.paddle_customer_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No Paddle customer is linked to this subscription yet",
        )
    try:
        portal_url = await create_customer_portal_session(sub.paddle_customer_id)
    except Exception as exc:
        logger.error(
            "billing_portal_session_failed",
            tenant_id=str(tenant.id),
            error_type=type(exc).__name__,
            error=str(exc)[:300],
        )
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Payment provider is unavailable. Try again shortly.",
        ) from exc
    logger.info("billing_portal_session_created", tenant_id=str(tenant.id))
    return {"portal_url": portal_url}


@router.get("/ai-overage")
async def get_ai_overage_status(
    tenant: TenantDep,
    current_user: ActiveUserDep,
    db: DbDep,
) -> AiOverageRead:
    """Return the tenant's current-month AI overage position.

    Shows usage against the plan's fair-use threshold, the projected charge,
    and whether overage billing is enabled and consented. No quota or cap
    vocabulary is exposed outside this billing endpoint.
    """
    await set_tenant_in_session(db, tenant.id)
    overage_status = await tenant_overage_status(db, tenant)
    return AiOverageRead.model_validate(overage_status)


@router.post("/ai-overage/consent")
async def consent_to_ai_overage(
    data: AiOverageConsentCreate,
    tenant: TenantDep,
    current_user: ActiveUserDep,
    db: DbDep,
) -> AiOverageRead:
    """Record the tenant's consent to AI overage billing."""
    if not data.accepted_terms:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="terms_not_accepted",
        )
    await set_tenant_in_session(db, tenant.id)
    record_overage_consent(tenant)
    await db.flush()
    overage_status = await tenant_overage_status(db, tenant)
    return AiOverageRead.model_validate(overage_status)


@router.post("/ai-overage/evaluate")
async def evaluate_ai_overage_now(
    tenant: TenantDep,
    current_user: ActiveUserDep,
    db: DbDep,
) -> AiOverageRead:
    """Ops/admin endpoint: re-evaluate overage for the current period now.

    Idempotent: a charge row for the current period is returned unchanged if
    one already exists. Useful for sandbox proofs and support overrides.
    """
    await set_tenant_in_session(db, tenant.id)
    charge = await evaluate_tenant_overages(db, tenant, datetime.utcnow().strftime("%Y-%m"))
    overage_status = await tenant_overage_status(db, tenant)
    if charge is not None:
        overage_status["charged"] = charge.status
        overage_status["transaction_id"] = charge.transaction_id
    return AiOverageRead.model_validate(overage_status)


# Re-exported for tests / other modules that want the same "still-good" gate.
ACTIVE_STATUSES = frozenset({"trialing", "active", "past_due"})

# Past-due grace: while a failed payment is in dunning (Paddle retrying in
# the background, our dunning emails going out) the tenant keeps app access.
# The grace is anchored on the failed period's end (the date the payment came
# due) and after it expires the C22 paywall re-engages (402 until resolved).
PAST_DUE_GRACE_DAYS = 7


def is_subscription_active(subscription: Subscription | None) -> bool:
    """Return whether the subscription currently grants staff app access.

    Excludes missing, locally revoked, ``paused`` and ``canceled`` access.
    ``past_due`` passes only within :data:`PAST_DUE_GRACE_DAYS` of the failed
    period's end date. A past-due row with no known period end keeps access
    rather than locking a tenant out on incomplete provider data.
    """
    if subscription is None:
        return False
    if subscription.local_access_revoked_at is not None:
        return False
    if subscription.status not in ACTIVE_STATUSES:
        return False
    if subscription.status == "past_due":
        if subscription.current_period_end is None:
            return True
        return datetime.utcnow() <= subscription.current_period_end + timedelta(
            days=PAST_DUE_GRACE_DAYS
        )
    if subscription.trial_ends_at is not None and subscription.status == "trialing":
        return subscription.trial_ends_at > datetime.utcnow()
    return True
