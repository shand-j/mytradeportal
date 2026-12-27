# AI fair-use limits and margin guardrails

These values are owner inputs. They define the per-plan thresholds that power the fair-use guard (`app.dependencies.fair_use_guard`) and the public `/fair-use` page. Do not invent limits without owner sign-off.

## Current placeholder

The public fair-use page currently states “around 500 uses” per business per month. Replace this with the final plan-specific values below once confirmed.

## Proposed per-plan thresholds

| Plan | Monthly AI operations | Soft-limit warning | Hard-limit behavior | Overage action |
|------|----------------------:|-------------------:|---------------------|----------------|
| Sole Trader | [OWNER: e.g. 200] | [OWNER: e.g. 80%] | Block further AI generations | Show upgrade prompt |
| Pro | [OWNER: e.g. 500] | [OWNER: e.g. 80%] | Block further AI generations | Show upgrade prompt |
| Team | [OWNER: e.g. 1,500] | [OWNER: e.g. 80%] | Block further AI generations | Show upgrade prompt |

An “AI operation” is one of: quote generation, quote refinement, photo caption, customer chat assistant reply, or triage follow-up message.

## Margin guardrails

| Guardrail | Current | Target | Owner decision |
|-----------|---------|--------|----------------|
| Max AI cost per active user per month | [OWNER: input] | [OWNER: input] | |
| Preferred model routing when near threshold | [OWNER: e.g. cheaper fast models] | [OWNER: input] | |
| Alert channel (email/Slack/PagerDuty) | [OWNER: input] | [OWNER: input] | |

## Implementation notes

- The API catalog in `services/api/app/plans.py` is currently “AI unmetered on every tier.”
- To enforce plan-specific limits, add the thresholds to each `Plan` and update `fair_use_guard` to read them.
- The mobile app and landing page should read the thresholds from `GET /billing/plans` so they stay in sync.
- Keep a manual override path for support so a genuine monster month does not block a customer.
