# AI fair-use limits and margin guardrails

These values are owner inputs. They define the per-plan thresholds that power the fair-use guard (`app.dependencies.fair_use_guard`) and the public `/fair-use` page. Do not invent limits without owner sign-off.

## Current per-plan thresholds

| Plan | Monthly AI operations | Soft-limit warning | Above-limit behaviour | Overage action |
|------|----------------------:|-------------------:|-----------------------|----------------|
| Sole Trader | 500 | Internal ops alert at 80% | Cheaper model routing | Optional Paddle overage charge (gated, consent-required; disabled by default) |
| Pro | 750 | Internal ops alert at 80% | Cheaper model routing | Optional Paddle overage charge (gated, consent-required; disabled by default) |
| Team | 1,500 | Internal ops alert at 80% | Cheaper model routing | Optional Paddle overage charge (gated, consent-required; disabled by default) |

An “AI operation” is one of: quote generation, quote refinement, photo caption, customer chat assistant reply, or triage follow-up message. Multi-image uploads for a single quote attempt count as one operation.

These are soft review points, not credits or hard caps. A tenant is never cut off mid-job; crossing the threshold only switches model routing to cheaper models and triggers one internal ops alert per organisation per month.

## Owner decisions

- **2026-12-30 (AI-FAIR-USE-007, #528):** John approved Sole Trader 500/month, Pro 750/month (raised from the proposed 500), Team 1,500/month. Warn at 80%, never cut off mid-job, cheap-route above limit rather than block, cost-vs-revenue alert to owner. Implementation and boundary tests are tracked under #465.

## Overage billing

Optional Paddle billing for AI usage above the monthly fair-use threshold is
implemented behind these gates:

* ``AI_OVERAGE_BILLING_ENABLED`` defaults to ``false``. While disabled, overage
  rows are created in ``pending_approval`` and ops is alerted, but no Paddle
  transaction is created.
* A tenant must record consent (``POST /billing/ai-overage/consent``) before any
  customer money moves.
* The approved rate is £10.00 per 250-action block plus £5.00 per 100-action
  block (John, 2026-12-30). Both ``PADDLE_PRICE_ID_AI_OVERAGE`` and
  ``PADDLE_PRICE_ID_AI_OVERAGE_100`` must be configured before enablement.
* A hard monthly cap can be set via ``AI_OVERAGE_MONTHLY_CAP_GBP``.
* One-off overage transactions appear in the Paddle customer portal alongside
  the subscription invoices.

## Margin guardrails

| Guardrail | Current | Target | Owner decision |
|-----------|---------|--------|----------------|
| Max AI cost per active user per month | TBD | TBD | Pending #465 |
| Preferred model routing when near threshold | Cheaper fast models | Cheaper fast models | Approved |
| Alert channel (email/Slack/PagerDuty) | Owner email + optional Slack | Owner email + optional Slack | Approved |

## Implementation notes

- The API catalog in `services/api/app/plans.py` now stores per-plan thresholds (`ai_fair_use_monthly_threshold`: Sole Trader 500, Pro 750, Team 1,500).
- `app.dependencies.monthly_fair_use_threshold` reads the catalog default, with operational overrides via `AI_FAIR_USE_MONTHLY_THRESHOLD`, `AI_FAIR_USE_MONTHLY_THRESHOLD_PRO` and `AI_FAIR_USE_MONTHLY_THRESHOLD_TEAM`.
- The public `/fair-use` page (`web/landing/new design/app/src/pages/FairUse.tsx`) and the landing E2E test (`web/landing/new design/app/e2e/content.spec.ts`) must stay in sync with the catalog values.
- Keep a manual override path for support so a genuine monster month does not block a customer.
