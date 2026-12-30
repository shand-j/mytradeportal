# Weekly UAT smoke on staging

This runbook maps the 9-item launch UAT smoke list from
[Dev-Test-Strategy.md §5](../../docs/mytradeportal-research/Dev-Test-Strategy.md)
to the automation that exercises it on staging.

## Cadence

The smoke list runs automatically on every push to `main` via
[`.github/workflows/staging-e2e.yml`](../../.github/workflows/staging-e2e.yml).
A weekly cron trigger (`0 6 * * 1`) also fires the same suite every Monday at
06:00 UTC as a standing reminder, even when no release push occurs that week.

The full in-process API suite (including tier-gating and ops-cost tests) runs
on every PR and push via [`ci.yml`](../../.github/workflows/ci.yml), so the
staging run is complemented by those checks on the same commit.

## Evidence source

The latest green staging run on `main` at the time of writing:

- **Run:** `shand-j/mytradeportal/actions/runs/51965050519`
- **Commit:** `d9fc9b717a506a035ca31b6d02bb1faa3d0bf52f`
- **Result:** `apply-staging-iac` ✅, `staging-verify` ✅,
  `deployed-write-suite` ✅

## Mapping

| # | UAT item | Where it is exercised on every staging run | Evidence |
|---|----------|--------------------------------------------|----------|
| 1 | Tradie: generate AI quote → edit → send (keep-rate event fires) | Mobile regression: `regression.spec.ts` › "C — AI quote generation and send" › "trade owner generates an AI quote and sends it" | `✓ 81 mobile/e2e/regression.spec.ts:359:7 › C — AI quote generation and send › trade owner generates an AI quote and sends it` |
| 2 | Customer: QR URL → submit request with photo → verify → see status | Mobile regression: `regression.spec.ts` › "B — Customer quote request + account creation" (photo add in C21); Landing smoke asserts public quote/pay pages | `✓ 77 mobile/e2e/regression.spec.ts:105:7 › B — Customer quote request + account creation › customer submits a quote request and creates an account`; `✓ 85 mobile/e2e/regression.spec.ts:245:7 › B — Customer quote request + account creation › customer adds a photo to an in-progress request (C21)` |
| 3 | Tradie: sees intake brief; responds | Mobile regression: `messages.spec.ts` › "C7: request-more-info from a quote opens the customer chat" and `jobs.spec.ts` lead-to-quote flows | `✓ 51 mobile/e2e/messages.spec.ts:80:7 › N — Messages › C7: request-more-info from a quote opens the customer chat` |
| 4 | Customer: magic link from notification → views quote → accepts | Mobile regression: `regression.spec.ts` › "D — Customer accept + book" › "customer accepts a sent quote and books a slot"; Deployed write suite `TestCustomerMagicLinks` | `✓ 82 mobile/e2e/regression.spec.ts:451:7 › D — Customer accept + book › customer accepts a sent quote and books a slot`; `services/api/tests_deployed/test_deployed_write_suite.py::TestCustomerMagicLinks::test_magic_request_exchange_and_claim PASSED` |
| 5 | Payments: invoice sent → customer "Pay securely now" (Stripe sandbox) → invoice auto-marked paid → tradie notified → `invoice_paid` event; full refund works | Deployed write suite `TestStripeConnectAndCardPayment::test_connect_onboard_pay_refund_chain` **is skipped in the current staging environment because `STRIPE_WEBHOOK_SECRET` is not configured there.** The in-process payment contract is covered by `services/api/tests/test_payments.py` in `ci.yml`. | `deployed-write-suite Deployed write suite (throwaway tenants) services/api/tests_deployed/test_deployed_write_suite.py::TestStripeConnectAndCardPayment::test_connect_onboard_pay_refund_chain SKIPPED`; `env_secrets: STRIPE_WEBHOOK_SECRET not set on api/staging — skipping` |
| 6 | Trial: org with ≥3 sent AI quotes gets extension | Deployed write suite `TestTrialExtension::test_three_sent_ai_quotes_extend_trial_once` | `services/api/tests_deployed/test_deployed_write_suite.py::TestTrialExtension::test_three_sent_ai_quotes_extend_trial_once PASSED` |
| 7 | Staff: ops cost view shows yesterday's org costs; alert test fires | In-process API tests in `ci.yml`: `services/api/tests/test_staff_ops.py` (leaderboard shape/gating) and `services/api/tests/test_fair_use.py` (monthly threshold + alert dedupe). These are not re-run inside `staging-e2e.yml` because they need seeded rollup data and platform-staff credentials; the endpoint and alert wiring are exercised on every PR/push. | `test_ai_costs_leaderboard_for_platform_staff`, `test_threshold_crossing_at_exactly_the_threshold`, etc. pass in CI. |
| 8 | Gates: Sole Trader org cannot access Pro feature; no customer-visible usage element anywhere | In-process API tests in `ci.yml`: `services/api/tests/test_tier_gates.py` (full feature matrix × every tier) and `services/api/tests/test_team_gating.py`. The regression guard also asserts no quota artifacts exist. | `test_gate_matrix_every_feature_every_tier`, `test_plans_module_exposes_no_quota_artifacts` pass in CI. |
| 9 | Parity spot-check: any Tradify Lite capability touched this release still matches Tradify-Parity-Checklist.md | Manual design-review checklist; deliberately not automated. | [`docs/mytradeportal-research/Tradify-Parity-Checklist.md`](../../docs/mytradeportal-research/Tradify-Parity-Checklist.md) |

## Manual residue

- **Item 5 (Stripe sandbox card payment end-to-end)** cannot run headlessly in
  staging until `STRIPE_WEBHOOK_SECRET` is configured there. The webhook path is
  exercised in-process in CI; the live sandbox card flow remains a manual UAT
  step or environment-config task.
- **Item 9 (Tradify parity)** stays manual by design — it is a product-review
  checklist, not an executable assertion.

## When this runbook changes

Update the mapping table when:
- A new UAT item is added to Dev-Test-Strategy.md §5.
- A test is renamed or moved.
- Item 5 becomes runnable in staging (remove the skip note and point to the
  passing deployed-write-suite test).
