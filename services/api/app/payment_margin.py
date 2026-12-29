"""Payment-margin policy for Stripe Connect destination charges (issue #478).

The platform application fee is computed from a versioned tier schedule based
on the tenant's trailing 30-day successful card volume. Fee metadata is stored
on every PaymentIntent so webhook reconciliation never recomputes historical
payments at a new tier.

Live application fees are gated by an explicit env flag. Test/sandbox mode may
exercise fees while live mode stays disabled until owner/Legal/Stripe-cost
approval (Muse PAYMENT-MARGIN-018).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import TYPE_CHECKING, Any

from app import config

if TYPE_CHECKING:
    from uuid import UUID

    from sqlalchemy.ext.asyncio import AsyncSession


MARGIN_SCHEDULE_VERSION = "2026-12-29-478"

# BNPL merchant-borne rates approved 29 Dec 2026 (owner comments 8185410764/
# 8185424375). Any change needs owner sign-off via Muse PAYMENT-MARGIN-018.
BNPL_MIN_INVOICE_GBP = Decimal("1000")
BNPL_KLARNA_RATE_PERCENT = Decimal("5.49")
BNPL_KLARNA_FIXED_PENCE = 35
BNPL_CLEARPAY_RATE_PERCENT = Decimal("6.50")
BNPL_CLEARPAY_FIXED_PENCE = 30
BNPL_RATES: dict[str, tuple[Decimal, int]] = {
    "klarna": (BNPL_KLARNA_RATE_PERCENT, BNPL_KLARNA_FIXED_PENCE),
    "clearpay": (BNPL_CLEARPAY_RATE_PERCENT, BNPL_CLEARPAY_FIXED_PENCE),
}

# Tradify reference pricing used only in the total-cost comparison; these are
# market figures from issue #478, not MTP revenue assumptions.
TRADIFY_STANDARD_RATE_PERCENT = Decimal("1.7")
TRADIFY_PER_USER_PRICE_GBP = Decimal("37")


@dataclass(frozen=True)
class MarginTier:
    label: str
    lower_bound_inclusive: Decimal
    upper_bound_exclusive: Decimal | None
    rate_percent: Decimal
    fixed_pence: int


# Tiers ordered lowest-to-highest. Boundaries are inclusive at the lower bound
# and exclusive at the upper bound so a single volume maps to exactly one tier.
MARGIN_TIERS: tuple[MarginTier, ...] = (
    MarginTier(
        label="under_5000",
        lower_bound_inclusive=Decimal("0"),
        upper_bound_exclusive=Decimal("5000"),
        rate_percent=Decimal("2.2"),
        fixed_pence=20,
    ),
    MarginTier(
        label="5000_to_15000",
        lower_bound_inclusive=Decimal("5000"),
        upper_bound_exclusive=Decimal("15000"),
        rate_percent=Decimal("2.0"),
        fixed_pence=20,
    ),
    MarginTier(
        label="15000_to_40000",
        lower_bound_inclusive=Decimal("15000"),
        upper_bound_exclusive=Decimal("40000"),
        rate_percent=Decimal("1.8"),
        fixed_pence=20,
    ),
    MarginTier(
        label="40000_plus",
        lower_bound_inclusive=Decimal("40000"),
        upper_bound_exclusive=None,
        rate_percent=Decimal("1.7"),
        fixed_pence=20,
    ),
)


@dataclass(frozen=True)
class ApplicationFeeResult:
    fee_pence: int
    tier_index: int
    tier_label: str
    rate_percent: Decimal
    fixed_pence: int
    volume_gbp: Decimal
    effective_rate_percent: Decimal
    provider_cost_delta_pence: int
    schedule_version: str


@dataclass(frozen=True)
class TradifyComparison:
    our_subscription_pence: int
    our_card_fees_pence: int
    our_total_cost_pence: int
    tradify_subscription_pence: int
    tradify_card_fees_pence: int
    tradify_total_cost_pence: int
    monthly_saving_pence: int
    tradify_user_count: int
    tradify_rate_percent: Decimal


def margin_enabled_for_mode(livemode: bool) -> bool:
    """Return whether application fees should be applied for the given mode.

    Test/sandbox payments are enabled by default so the feature can be
    exercised; live payments remain disabled until explicit approval.
    """
    if not config.PAYMENT_MARGIN_ENABLED:
        return False
    if livemode:
        return config.PAYMENT_MARGIN_LIVE_ENABLED
    return config.PAYMENT_MARGIN_TEST_MODE_ENABLED


def _is_live_secret_key() -> bool:
    """Infer whether the configured Stripe key is live from its prefix."""
    return config.STRIPE_SECRET_KEY.startswith("sk_live_")


def margin_enabled_for_current_key() -> bool:
    """Convenience wrapper using the configured Stripe secret key prefix."""
    return margin_enabled_for_mode(_is_live_secret_key())


def bnpl_enabled_for_mode(livemode: bool) -> bool:
    """Return whether BNPL payment methods should be offered for the given mode.

    Merchant opt-in is enforced separately per tenant; this is the global
    mode gate. Live BNPL stays disabled until explicit owner approval.
    """
    if not config.BNPL_ENABLED:
        return False
    if livemode:
        return config.BNPL_LIVE_ENABLED
    return config.BNPL_TEST_MODE_ENABLED


def bnpl_enabled_for_current_key() -> bool:
    """Convenience wrapper using the configured Stripe secret key prefix."""
    return bnpl_enabled_for_mode(_is_live_secret_key())


def invoice_qualifies_for_bnpl(invoice_total_gbp: Decimal) -> bool:
    """BNPL is only offered on invoices of £1,000 or more."""
    return invoice_total_gbp >= BNPL_MIN_INVOICE_GBP


def calculate_bnpl_application_fee(amount_pence: int, provider: str) -> ApplicationFeeResult:
    """Compute the merchant-borne platform fee for a BNPL payment.

    The approved rates are Klarna 5.49% + 35p and Clearpay 6.50% + 30p.
    """
    if amount_pence < 1:
        raise ValueError("amount_pence must be >= 1")
    if provider == "klarna":
        rate_percent = BNPL_KLARNA_RATE_PERCENT
        fixed_pence = BNPL_KLARNA_FIXED_PENCE
    elif provider == "clearpay":
        rate_percent = BNPL_CLEARPAY_RATE_PERCENT
        fixed_pence = BNPL_CLEARPAY_FIXED_PENCE
    else:
        raise ValueError(f"Unsupported BNPL provider: {provider}")

    amount_gbp = Decimal(amount_pence) / Decimal("100")
    fee_gbp = (amount_gbp * (rate_percent / Decimal("100"))) + Decimal(fixed_pence) / Decimal("100")
    fee_pence = int((fee_gbp * Decimal("100")).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    fee_pence = min(fee_pence, amount_pence)

    effective_rate = (
        (Decimal(fee_pence) / Decimal(amount_pence)) * Decimal("100")
        if amount_pence > 0
        else Decimal("0")
    )
    return ApplicationFeeResult(
        fee_pence=fee_pence,
        tier_index=-1,
        tier_label=f"bnpl_{provider}",
        rate_percent=rate_percent,
        fixed_pence=fixed_pence,
        volume_gbp=Decimal("0"),
        effective_rate_percent=effective_rate.quantize(Decimal("0.001"), rounding=ROUND_HALF_UP),
        provider_cost_delta_pence=0,
        schedule_version=MARGIN_SCHEDULE_VERSION,
    )


def tier_for_volume(volume_gbp: Decimal) -> tuple[int, MarginTier]:
    """Select the tier for a trailing-volume amount.

    The matching rule is: lower_bound_inclusive <= volume < upper_bound.
    The top tier has no upper bound.
    """
    for index, tier in enumerate(MARGIN_TIERS):
        if tier.upper_bound_exclusive is not None:
            if tier.lower_bound_inclusive <= volume_gbp < tier.upper_bound_exclusive:
                return index, tier
        elif volume_gbp >= tier.lower_bound_inclusive:
            return index, tier
    # Defensive fallback to the top tier for any overflow/negative edge.
    return len(MARGIN_TIERS) - 1, MARGIN_TIERS[-1]


def calculate_application_fee(
    amount_pence: int,
    volume_gbp: Decimal,
    *,
    provider_cost_delta_pence: int = 0,
) -> ApplicationFeeResult:
    """Compute the platform application fee for a charge.

    The scheduled fee is ``amount * tier_rate + fixed_20p``. Any premium/Amex
    cost delta from Stripe is passed through at cost while the tier margin
    point is retained.
    """
    if amount_pence < 1:
        raise ValueError("amount_pence must be >= 1")

    tier_index, tier = tier_for_volume(volume_gbp)
    amount_gbp = Decimal(amount_pence) / Decimal("100")
    scheduled_fee_gbp = (amount_gbp * (tier.rate_percent / Decimal("100"))) + Decimal(
        tier.fixed_pence
    ) / Decimal("100")
    scheduled_fee_pence = int(
        (scheduled_fee_gbp * Decimal("100")).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    )

    total_fee_pence = scheduled_fee_pence + provider_cost_delta_pence
    # Never allow the fee to exceed the charge itself.
    total_fee_pence = min(total_fee_pence, amount_pence)

    if amount_pence > 0:
        effective_rate = (Decimal(total_fee_pence) / Decimal(amount_pence)) * Decimal("100")
    else:
        effective_rate = Decimal("0")

    return ApplicationFeeResult(
        fee_pence=total_fee_pence,
        tier_index=tier_index,
        tier_label=tier.label,
        rate_percent=tier.rate_percent,
        fixed_pence=tier.fixed_pence,
        volume_gbp=volume_gbp,
        effective_rate_percent=effective_rate.quantize(Decimal("0.001"), rounding=ROUND_HALF_UP),
        provider_cost_delta_pence=provider_cost_delta_pence,
        schedule_version=MARGIN_SCHEDULE_VERSION,
    )


def next_tier_threshold(volume_gbp: Decimal) -> Decimal | None:
    """Return the upper bound of the current tier, or None if already top."""
    _, tier = tier_for_volume(volume_gbp)
    return tier.upper_bound_exclusive


def next_tier_rate_percent(volume_gbp: Decimal) -> Decimal | None:
    """Return the rate of the next tier, or None if already top."""
    current_index, _ = tier_for_volume(volume_gbp)
    next_index = current_index + 1
    if next_index >= len(MARGIN_TIERS):
        return None
    return MARGIN_TIERS[next_index].rate_percent


def volume_to_next_tier(volume_gbp: Decimal) -> Decimal:
    """Volume needed to reach the next tier (0 if already top)."""
    threshold = next_tier_threshold(volume_gbp)
    if threshold is None:
        return Decimal("0")
    return Decimal("0") if volume_gbp >= threshold else threshold - volume_gbp


# Card-brand/funding delta *rates* over the standard UK consumer card cost.
# These are *pass-through* percentage points, not margin points: the scheduled
# tier margin is retained and any extra Stripe cost for premium/Amex cards is
# added to the application fee. The exact delta values come from Stripe's
# pricing and are loaded from env; defaults are illustrative and must be
# verified before live use. We never hard-code an unverified ~1.6% base cost.
PREMIUM_CARD_DELTA_PERCENT = Decimal(config.STRIPE_PREMIUM_CARD_DELTA_PERCENT or "0.4")
AMEX_CARD_DELTA_PERCENT = Decimal(config.STRIPE_AMEX_CARD_DELTA_PERCENT or "1.75")


def provider_cost_delta_percent_for_payment_method(
    payment_method: dict[str, Any] | None,
) -> Decimal:
    """Return the Stripe cost-delta rate for a payment method.

    The returned value is an additional percentage point amount (e.g. 0.4 for
    +0.4%) applied to the charge amount. This maps Stripe's brand/funding
    surcharges to our pass-through model without baking in an unverified base
    cost.

    Live acceptance residue: real Stripe Connect pricing for premium/Amex must
    be verified and the env vars ``STRIPE_PREMIUM_CARD_DELTA_PERCENT`` and
    ``STRIPE_AMEX_CARD_DELTA_PERCENT`` set before live manual-capture deltas
    are enabled. Test mode uses the defaults above.
    """
    if not payment_method:
        return Decimal("0")
    card: dict[str, Any] | None = payment_method.get("card")
    if not isinstance(card, dict):
        return Decimal("0")
    brand = str(card.get("brand") or "").lower()
    funding = str(card.get("funding") or "").lower()
    if brand in {"amex", "american_express"}:
        return AMEX_CARD_DELTA_PERCENT
    if funding in {"credit", "premium"} or brand in {"visa_premium", "mastercard_premium"}:
        return PREMIUM_CARD_DELTA_PERCENT
    return Decimal("0")


def flat_provider_cost_delta_pence(
    amount_pence: int,
    payment_method: dict[str, Any] | None,
) -> int:
    """Convert a payment-method delta rate into a flat pence amount for a charge."""
    delta_percent = provider_cost_delta_percent_for_payment_method(payment_method)
    if delta_percent <= 0:
        return 0
    return int(
        (Decimal(amount_pence) * (delta_percent / Decimal("100"))).quantize(
            Decimal("1"), rounding=ROUND_HALF_UP
        )
    )


def calculate_tradify_comparison(
    *,
    our_monthly_subscription_pence: int,
    net_card_volume_pence: int,
    active_user_count: int,
    our_net_card_fees_pence: int,
) -> TradifyComparison:
    """Total-cost comparison vs Tradify Pro-style per-user + card pricing.

    Uses the issue #478 reference numbers: Tradify Pro £37/user/month and a
    1.7% card rate. Card fees in the worked examples omit the 20p fixed, so the
    Tradify card-fee estimate uses the percentage only to match those fixtures.
    MTP's own card fees use the real tiered schedule (including the 20p fixed).
    """
    tradify_subscription_pence = int(TRADIFY_PER_USER_PRICE_GBP * Decimal("100")) * max(
        active_user_count, 1
    )
    tradify_card_fees_pence = int(
        (
            Decimal(net_card_volume_pence) * (TRADIFY_STANDARD_RATE_PERCENT / Decimal("100"))
        ).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    )
    tradify_total = tradify_subscription_pence + tradify_card_fees_pence
    our_total = our_monthly_subscription_pence + our_net_card_fees_pence
    return TradifyComparison(
        our_subscription_pence=our_monthly_subscription_pence,
        our_card_fees_pence=our_net_card_fees_pence,
        our_total_cost_pence=our_total,
        tradify_subscription_pence=tradify_subscription_pence,
        tradify_card_fees_pence=tradify_card_fees_pence,
        tradify_total_cost_pence=tradify_total,
        monthly_saving_pence=tradify_total - our_total,
        tradify_user_count=max(active_user_count, 1),
        tradify_rate_percent=TRADIFY_STANDARD_RATE_PERCENT,
    )


async def rolling_card_volume(
    db: AsyncSession,
    tenant_id: UUID,
    *,
    as_of: datetime | None = None,
) -> Decimal:
    """Trailing 30-day net successful Stripe *card* volume for a tenant.

    Net volume = sum(completed payment amounts) - sum(refunded amounts) over
    the trailing 30 days. Refund adjustments live on the Payment row so the
    value is consistent even when a refund arrives after the 30-day window.
    BNPL (Klarna/Clearpay) payments are excluded from the card-tier volume.
    """
    from sqlalchemy import func, or_, select

    from app.models import Payment

    cutoff = (as_of or datetime.utcnow()) - timedelta(days=30)
    result = await db.scalar(
        select(func.coalesce(func.sum(Payment.net_volume), Decimal("0"))).where(
            Payment.tenant_id == tenant_id,
            Payment.provider == "stripe",
            Payment.status == "completed",
            Payment.paid_at >= cutoff,
            or_(
                Payment.payment_method_type.is_(None),
                Payment.payment_method_type == "card",
            ),
        )
    )
    return Decimal(result or Decimal("0"))
