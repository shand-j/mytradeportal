"""AI overage billing above the plan's fair-use threshold.

Metered billing is strictly opt-in and live-gated:

* ``AI_OVERAGE_BILLING_ENABLED`` defaults to ``false``. While disabled the
  system records pending charges and alerts ops, but never calls Paddle.
* The tenant must have explicitly consented (``ai_overage_consented_at`` in
  ``tenant.settings``) before any customer money moves.
* Charges are computed in two block sizes: a 250-action block at
  ``AI_OVERAGE_BLOCK_250_GBP`` and a 100-action block at
  ``AI_OVERAGE_BLOCK_100_GBP``. John approved the defaults
  (``£10.00`` / ``£5.00``) on 2026-12-30.
* Both Paddle price IDs (``PADDLE_PRICE_ID_AI_OVERAGE`` for the 250-block and
  ``PADDLE_PRICE_ID_AI_OVERAGE_100`` for the 100-block) must be configured
  before live charging.
* Usage is measured in the same distinct-action unit as the fair-use guard
  (``AiCallEvent`` rows excluding ``outcome``/``embedding``), so the overage
  invoice exactly matches the threshold crossing.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import TYPE_CHECKING, Any

import structlog
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app import config as app_config
from app.alerting import send_alert
from app.dependencies import ai_action_key, monthly_fair_use_threshold
from app.models import AiAlertState, AiCallEvent, AiOverageCharge, Subscription, Tenant
from app.paddle_client import create_overage_transaction

if TYPE_CHECKING:
    from uuid import UUID

    from sqlalchemy.ext.asyncio import AsyncSession

logger = structlog.get_logger("api.ai_overage")

_BLOCK_250_SIZE = 250
_BLOCK_100_SIZE = 100


def _decimal_env(value: str, default: Decimal) -> Decimal:
    try:
        parsed = Decimal(value) if value else default
    except InvalidOperation:
        parsed = default
    return parsed if parsed >= 0 else default


def _overage_config() -> dict[str, Decimal | None]:
    """Parse overage billing env vars into Decimal values, fail-open."""
    return {
        "block_250_gbp": _decimal_env(app_config.AI_OVERAGE_BLOCK_250_GBP, Decimal("10.00")),
        "block_100_gbp": _decimal_env(app_config.AI_OVERAGE_BLOCK_100_GBP, Decimal("5.00")),
        "cap_gbp": (
            _decimal_env(app_config.AI_OVERAGE_MONTHLY_CAP_GBP, Decimal("0"))
            if app_config.AI_OVERAGE_MONTHLY_CAP_GBP
            else None
        ),
    }


def _period_bounds(period: str) -> tuple[datetime, datetime]:
    """Return (month_start, next_month_start) UTC datetimes for ``YYYY-MM``."""
    year_str, month_str = period.split("-")
    year, month = int(year_str), int(month_str)
    month_start = datetime(year, month, 1)
    next_start = datetime(year + 1, 1, 1) if month == 12 else datetime(year, month + 1, 1)
    return month_start, next_start


async def monthly_ai_actions(db: AsyncSession, tenant_id: UUID, period: str) -> int:
    """Count distinct AI actions for a tenant in a calendar period.

    Uses the same action-aggregation key as the fair-use guard so that
    multi-image uploads count once and chat messages count per turn.
    """
    month_start, next_start = _period_bounds(period)
    count = await db.scalar(
        select(func.count(func.distinct(ai_action_key()))).where(
            AiCallEvent.tenant_id == tenant_id,
            AiCallEvent.created_at >= month_start,
            AiCallEvent.created_at < next_start,
            AiCallEvent.feature.not_in(["outcome", "embedding"]),
        )
    )
    return count or 0


def _compute_blocks(
    overage_units: int,
    block_250_gbp: Decimal,
    block_100_gbp: Decimal,
    cap_gbp: Decimal | None,
) -> tuple[int, int, int, Decimal]:
    """Return (block_250_count, block_100_count, covered_units, charge_gbp).

    The 100-action block is the cost floor: 1-100 overage units are charged as
    one 100-block. Above 100 units we use 250-blocks as the primary unit and
    fill the remainder with 100-blocks, rounding the remainder up to the next
    250-block when that is cheaper (201-249 unit remainders).
    """
    if overage_units <= 0:
        return 0, 0, 0, Decimal("0.00")

    if overage_units <= _BLOCK_100_SIZE:
        block_250 = 0
        block_100 = 1
    else:
        block_250 = overage_units // _BLOCK_250_SIZE
        remainder = overage_units % _BLOCK_250_SIZE
        if block_250 == 0:
            # 101-249 units: one 250-block is cheaper/equal to multiple
            # 100-blocks and is the primary billing unit.
            block_250 = 1
            block_100 = 0
        elif remainder == 0:
            block_100 = 0
        elif remainder <= _BLOCK_100_SIZE:
            block_100 = 1
        elif remainder <= 2 * _BLOCK_100_SIZE:
            block_100 = 2
        else:
            # 201-249 remainder: one extra 250-block is cheaper than three
            # 100-blocks and covers the remainder.
            block_250 += 1
            block_100 = 0

    covered_units = block_250 * _BLOCK_250_SIZE + block_100 * _BLOCK_100_SIZE
    charge = block_250 * block_250_gbp + block_100 * block_100_gbp

    if cap_gbp is not None and charge > cap_gbp:
        block_250, block_100, covered_units, charge = _apply_cap(
            overage_units, block_250, block_100, block_250_gbp, block_100_gbp, cap_gbp
        )

    return block_250, block_100, covered_units, charge.quantize(Decimal("0.01"))


def _apply_cap(
    overage_units: int,
    block_250: int,
    block_100: int,
    block_250_gbp: Decimal,
    block_100_gbp: Decimal,
    cap_gbp: Decimal,
) -> tuple[int, int, int, Decimal]:
    """Reduce block counts so the total charge does not exceed ``cap_gbp``."""
    # Max 250-blocks that fit under the cap.
    max_250 = int((cap_gbp / block_250_gbp).to_integral_value(rounding="ROUND_FLOOR"))
    block_250 = min(block_250, max(max_250, 0))
    remaining_cap = cap_gbp - (block_250 * block_250_gbp)

    max_100 = int((remaining_cap / block_100_gbp).to_integral_value(rounding="ROUND_FLOOR"))
    remaining_overage = max(0, overage_units - block_250 * _BLOCK_250_SIZE)
    needed_100 = (
        (remaining_overage + _BLOCK_100_SIZE - 1) // _BLOCK_100_SIZE if remaining_overage else 0
    )
    block_100 = min(max_100, needed_100)

    covered_units = block_250 * _BLOCK_250_SIZE + block_100 * _BLOCK_100_SIZE
    charge = block_250 * block_250_gbp + block_100 * block_100_gbp
    # Guard against fractional-pound rounding pushing us a penny over.
    if charge > cap_gbp and block_100 > 0:
        block_100 -= 1
        covered_units -= _BLOCK_100_SIZE
        charge -= block_100_gbp
    return block_250, block_100, covered_units, charge.quantize(Decimal("0.01"))


def _tenant_consented(tenant: Tenant) -> bool:
    """True when the tenant has recorded overage-billing consent."""
    return bool((tenant.settings or {}).get("ai_overage_consented_at"))


async def _fire_overage_warning_once(
    db: AsyncSession, tenant: Tenant, period: str, usage: int, threshold: int
) -> None:
    """Alert ops once per tenant per month when usage passes 80% of threshold."""
    if not app_config.AI_OVERAGE_WARNING_ENABLED:
        return
    try:
        async with db.begin_nested():
            db.add(
                AiAlertState(
                    period=period,
                    threshold=f"ovg_warn_80:{tenant.id}",
                    payload={
                        "tenant_id": str(tenant.id),
                        "usage": usage,
                        "threshold": threshold,
                    },
                )
            )
            await db.flush()
    except IntegrityError:
        return

    pct = int((usage / threshold) * 100) if threshold else 0
    await send_alert(
        subject=f"AI overage warning ({tenant.slug})",
        text=(
            f"Tenant {tenant.slug} ({tenant.id}) has used {usage} AI actions "
            f"({pct}% of the {threshold}/month fair-use threshold) in {period}. "
            "No charge has been issued yet; this is the 80% heads-up."
        ),
    )


async def evaluate_tenant_overages(
    db: AsyncSession,
    tenant: Tenant,
    period: str,
    *,
    force_charge: bool = False,
) -> AiOverageCharge | None:
    """Record (and optionally charge) one month's AI overage for a tenant.

    Returns the ``AiOverageCharge`` row. If a row already exists for this
    tenant/period, it is returned unchanged so the call is idempotent.

    The charge is only sent to Paddle when ``AI_OVERAGE_BILLING_ENABLED`` is
    true, the tenant has consented, and both Paddle overage price ids are
    configured. Otherwise the row is created in ``pending_approval`` status
    and an ops alert is fired so John can review before any live money moves.
    """
    existing = await db.scalar(
        select(AiOverageCharge).where(
            AiOverageCharge.tenant_id == tenant.id, AiOverageCharge.period == period
        )
    )
    if existing is not None:
        return existing

    usage = await monthly_ai_actions(db, tenant.id, period)
    threshold = await monthly_fair_use_threshold(tenant, db)

    if usage > 0 and threshold > 0 and usage >= int(threshold * 0.8):
        await _fire_overage_warning_once(db, tenant, period, usage, threshold)

    if usage <= threshold:
        return None

    overage_units = usage - threshold
    cfg = _overage_config()
    block_250_gbp = cfg["block_250_gbp"] or Decimal("10.00")
    block_100_gbp = cfg["block_100_gbp"] or Decimal("5.00")
    cap_gbp = cfg["cap_gbp"]

    block_250_count, block_100_count, chargeable_units, charge_gbp = _compute_blocks(
        overage_units, block_250_gbp, block_100_gbp, cap_gbp
    )

    price_250_id = app_config.settings.paddle_price_id_ai_overage
    price_100_id = app_config.settings.paddle_price_id_ai_overage_100
    status = "pending_approval"
    transaction_id: str | None = None
    error: str | None = None
    charged_at: datetime | None = None

    billing_enabled = app_config.AI_OVERAGE_BILLING_ENABLED
    consented = _tenant_consented(tenant)

    if billing_enabled and not consented:
        error = "Tenant has not consented to AI overage billing"
    elif billing_enabled and not price_250_id:
        error = "Paddle 250-action overage price id is not configured"
    elif billing_enabled and not price_100_id:
        error = "Paddle 100-action overage price id is not configured"
    elif billing_enabled:
        sub = await db.scalar(
            select(Subscription).where(
                Subscription.tenant_id == tenant.id,
                Subscription.status == "active",
                Subscription.paddle_subscription_id.isnot(None),
                Subscription.paddle_customer_id.isnot(None),
            )
        )
        if sub is None:
            error = "No active Paddle subscription to charge"
        else:
            assert sub.paddle_customer_id is not None
            items: list[dict[str, Any]] = []
            if block_250_count > 0:
                items.append({"price_id": price_250_id, "quantity": block_250_count})
            if block_100_count > 0:
                items.append({"price_id": price_100_id, "quantity": block_100_count})
            try:
                transaction_id = await create_overage_transaction(
                    items=items,
                    customer_id=sub.paddle_customer_id,
                    tenant_id=str(tenant.id),
                    period=period,
                    postal_code=tenant.postcode,
                )
                status = "charged"
                charged_at = datetime.utcnow()
            except Exception as exc:
                logger.error(
                    "overage_charge_failed",
                    tenant_id=str(tenant.id),
                    period=period,
                    error_type=type(exc).__name__,
                    error=str(exc)[:300],
                )
                error = f"Paddle error: {exc}"[:255]
                status = "failed"

    if not billing_enabled and status == "pending_approval":
        await send_alert(
            subject=f"AI overage pending approval ({tenant.slug})",
            text=(
                f"Tenant {tenant.slug} ({tenant.id}) used {usage} AI actions in "
                f"{period}, {overage_units} above the {threshold} threshold. "
                f"Proposed charge: £{charge_gbp} ({block_250_count}x250 + "
                f"{block_100_count}x100 blocks). Billing is disabled; no Paddle "
                "charge was created. Enable billing and configure both Paddle "
                "price IDs before live charging."
            ),
        )

    charge = AiOverageCharge(
        tenant_id=tenant.id,
        period=period,
        included_allowance=threshold,
        usage=usage,
        overage_units=overage_units,
        chargeable_units=chargeable_units,
        block_250_count=block_250_count,
        block_100_count=block_100_count,
        block_250_gbp=block_250_gbp,
        block_100_gbp=block_100_gbp,
        cap_gbp=cap_gbp,
        charge_gbp=charge_gbp,
        price_250_id=price_250_id or None,
        price_100_id=price_100_id or None,
        transaction_id=transaction_id,
        status=status,
        error=error,
        charged_at=charged_at,
    )
    db.add(charge)
    await db.flush()
    return charge


async def charge_monthly_overages(
    db: AsyncSession, period_date: datetime | None = None
) -> dict[str, Any]:
    """Evaluate overages for the period containing ``period_date``.

    Called by the nightly rollup job. Iterates active tenants with a Paddle
    subscription and creates one charge row per tenant/period.
    """
    now = period_date or datetime.utcnow()
    period = now.strftime("%Y-%m")
    # Look at the previous month when we are called on the first day of a new
    # month, so the just-closed period is billed.
    if now.day == 1 and now.hour < 4:
        previous = now.replace(day=1) - timedelta(days=1)
        period = previous.strftime("%Y-%m")

    tenants = (
        (
            await db.execute(
                select(Tenant).where(
                    Tenant.is_active.is_(True),
                    Tenant.id.in_(
                        select(Subscription.tenant_id).where(
                            Subscription.status.in_(["active", "past_due"]),
                            Subscription.paddle_subscription_id.isnot(None),
                            Subscription.paddle_customer_id.isnot(None),
                        )
                    ),
                )
            )
        )
        .scalars()
        .all()
    )

    processed: list[str] = []
    for tenant in tenants:
        try:
            charge = await evaluate_tenant_overages(db, tenant, period)
            if charge is not None:
                processed.append(str(tenant.id))
        except Exception as exc:
            logger.error(
                "overage_evaluation_failed",
                tenant_id=str(tenant.id),
                period=period,
                error_type=type(exc).__name__,
                error=str(exc)[:300],
            )

    return {"period": period, "tenants_evaluated": len(tenants), "charged_or_pending": processed}


async def tenant_overage_status(
    db: AsyncSession, tenant: Tenant, period: str | None = None
) -> dict[str, Any]:
    """Public-ish read model for the tenant's current overage position."""
    period = period or datetime.utcnow().strftime("%Y-%m")
    usage = await monthly_ai_actions(db, tenant.id, period)
    threshold = await monthly_fair_use_threshold(tenant, db)
    overage_units = max(0, usage - threshold)
    cfg = _overage_config()
    block_250_count, block_100_count, chargeable_units, charge_gbp = _compute_blocks(
        overage_units,
        cfg["block_250_gbp"] or Decimal("10.00"),
        cfg["block_100_gbp"] or Decimal("5.00"),
        cfg["cap_gbp"],
    )

    row = await db.scalar(
        select(AiOverageCharge).where(
            AiOverageCharge.tenant_id == tenant.id, AiOverageCharge.period == period
        )
    )

    return {
        "period": period,
        "threshold": threshold,
        "usage": usage,
        "overage_units": overage_units,
        "chargeable_units": chargeable_units,
        "block_250_count": block_250_count,
        "block_100_count": block_100_count,
        "projected_charge_gbp": str(charge_gbp),
        "block_250_gbp": str(cfg["block_250_gbp"] or Decimal("10.00")),
        "block_100_gbp": str(cfg["block_100_gbp"] or Decimal("5.00")),
        "cap_gbp": str(cfg["cap_gbp"]) if cfg["cap_gbp"] is not None else None,
        "billing_enabled": app_config.AI_OVERAGE_BILLING_ENABLED,
        "consented": _tenant_consented(tenant),
        "charged": row.status if row is not None else None,
        "transaction_id": row.transaction_id if row is not None else None,
        "price_250_id": app_config.settings.paddle_price_id_ai_overage or None,
        "price_100_id": app_config.settings.paddle_price_id_ai_overage_100 or None,
    }


def record_overage_consent(tenant: Tenant) -> None:
    """Stamp tenant consent for AI overage billing."""
    tenant.settings = {
        **(tenant.settings or {}),
        "ai_overage_consented_at": datetime.utcnow().isoformat(),
    }
