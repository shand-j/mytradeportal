# ADR-001 — Flat, unmetered pricing (AI included on every tier)

| | |
|---|---|
| **Status** | Accepted (amended 2026-09-19 — see note) |
| **Date** | 2026-09-13 |
| **Reference** | [docs/mytradeportal-research/PRD-Pricing-and-Billing.md](../mytradeportal-research/PRD-Pricing-and-Billing.md) |

> **Amendment (2026-09-19, issue #190):** the founder reversed the "no seats"
> clause for multi-user invites: each tier now carries a hard **seat cap**
> (`Plan.seats` — sole_trader 1, pro 5, team 15) enforced by
> `POST /users/invite`. Pricing stays flat per business — seats are a limit,
> not a meter: no per-seat charges, no seat quantities in Paddle, and AI
> remains unmetered on every tier. Everything else in this ADR stands.

> **Amendment (2026-12-24, issue #459):** launch prices are now **£39 / £59 /
> £119 per business per month**, or **£390 / £590 / £1,190 per year**, all ex
> VAT. Annual billing is ten times the monthly price. The 14-day full-feature
> trial requires no card and extends to 30 days in total after 3 sent
> AI-drafted quotes. Paid checkout remains gated during the free beta.
>
> **Amendment (2026-12-30, issue #621):** optional metered AI overage billing
> may be charged through Paddle for usage above the fair-use soft limits
> (Sole Trader 500, Pro 750, Team 1,500 actions/month). It is off by default,
> requires explicit tenant consent, and is gated by ``AI_OVERAGE_BILLING_ENABLED``.
> The approved rate is £10.00 per 250-action block plus £5.00 per 100-action
> block. In-threshold usage remains unmetered and flat-priced.

## Context

We needed a pricing model that survives flat-rate AI costs. The research report
(`MyTradePortal-AI-Cost-Observability-Pricing-Strategy.md`) recommended a hybrid
per-seat + metered-overage model, and that hybrid was briefly implemented in
this repo (commits `c37f481` / `8f0ea11` / `ba4e52c`). On review it was
rejected: seat pricing punishes exactly the growing trade businesses we want,
and metering makes AI feel like a tax at the moment it should feel like the
product. Competitor evidence (Tradify gating AI behind Plus at ~£46/user with a
fair-usage throttle) showed the hybrid model is the thing we should be
attacking, not copying.

## Decision

- **Flat per-business subscription. Unlimited users. No seats.**
- **AI included unmetered on every tier** — no credits, no allowances, no
  overage, no customer-visible counters.
- **Tiers differ by capability, never capacity** — higher tiers unlock
  expensive/advanced features; they never buy "more of the same".
- **Fair-use guardrails protect the cost tail** — anti-abuse framing, generous
  threshold, human review before any restriction, invisible to normal users.
- Launch prices are set by the 2026-12-24 amendment above; future changes require
  a new amendment and a coordinated update to the site and billing catalogue.

## Consequences

- Paddle holds **three flat recurring subscriptions** as the default — no seat
  quantities, no quota counters in the plan catalog.
- An **optional metered AI overage** path exists for usage above the fair-use
  soft limits; it is gated, consent-required, and off by default. It does not
  change the flat in-threshold experience.
- The hybrid implementation from `c37f481` / `8f0ea11` / `ba4e52c` is
  superseded; old metering scaffolding is removed, not dormant.
- Margin safety comes from observability (cost rollups, budget/anomaly alerts)
  plus invisible fair-use guardrails — never from charging for in-threshold
  usage.
- Requests to reintroduce metering or seat quotas are closed against this ADR
  unless accompanied by new evidence (see Backlog-Management, locked-decision
  filter).
- Economics guardrails: p95 org AI cost ≤ 10% of tier price; IER ≥ 8:1 at p50;
  reviewed monthly.
