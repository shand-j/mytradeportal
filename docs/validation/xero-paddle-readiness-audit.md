# Xero + Paddle readiness audit

Issue: #622
Base ref: main eb4fe25
Audit date: 2026-12-30

This document audits the codebase on main for the actions required to use Xero and Paddle. It reports only what is evidenced in the working tree, open draft PRs, or issue comments. No secret values are included. Owner/provider gates are listed explicitly and are not attempted by the agent.

## Scope and method

- Paddle: products/prices, webhook destinations and secret variable names, API key handling, account verification, checkout/subscription/trial extension/overage/entitlement/portal/cancel/refund paths, staging synthetic proof.
- Xero: app client ID/redirects/scopes requested in code, secret variable names, connect/sync/conflict/disconnect paths, staging synthetic acceptance evidence.
- Evidence sources: `services/api/app/plans.py`, `services/api/app/paddle_client.py`, `services/api/app/routers/billing.py`, `services/api/app/routers/webhooks.py`, `services/api/app/entitlements.py`, `services/api/app/trial.py`, `services/api/app/accounting/xero.py`, `services/api/app/accounting/xero_sync.py`, `services/api/app/routers/accounting.py`, `services/api/app/config.py`, `packages/shared/py/mtp_shared/config.py`, `.env.example`, `.railway/railway.ts`, `services/api/tests/test_billing.py`, `services/api/tests/test_entitlements.py`, `services/api/tests/test_xero_two_way.py`, `docs/runbooks/paddle-sandbox-setup.md`.

## Paddle readiness

### Environment variable names present

All required variable names are declared in `.env.example` and preserved in `.railway/railway.ts`:

- `PADDLE_API_KEY`
- `PADDLE_WEBHOOK_SECRET`
- `PADDLE_CLIENT_TOKEN`
- `PADDLE_SANDBOX` (default `true` in `.env.example`; IaC sets `true` in staging and `false` in production)
- `PADDLE_DEFAULT_CURRENCY_CODE` (default `GBP`)
- Per-interval tier price IDs: `PADDLE_PRICE_ID_SOLE_TRADER_MONTH`, `PADDLE_PRICE_ID_SOLE_TRADER_YEAR`, `PADDLE_PRICE_ID_PRO_MONTH`, `PADDLE_PRICE_ID_PRO_YEAR`, `PADDLE_PRICE_ID_TEAM_MONTH`, `PADDLE_PRICE_ID_TEAM_YEAR`
- Legacy monthly price IDs: `PADDLE_PRICE_ID_STARTER`, `PADDLE_PRICE_ID_PRO`, `PADDLE_PRICE_ID_BUSINESS`
- AI overage placeholder IDs: `PADDLE_PRICE_ID_AI_OVERAGE`, `PADDLE_PRODUCT_ID_AI_OVERAGE`

Evidence: `.env.example:202-227`, `.railway/railway.ts:295-319`.

### Product and price catalogue

The plan catalog in `services/api/app/plans.py` defines three flat tiers with public GBP list prices and the env var names that hold the Paddle price IDs:

- Sole Trader: £39/month, £390/year, 1 seat
- Pro: £59/month, £590/year, 5 seats
- Team: £119/month, £1,190/year, 15 seats

Evidence: `services/api/app/plans.py:95-132`.

The model is flat pricing: one subscription per business, no quantity or seat billing, AI unmetered on every tier. Evidence: `services/api/app/plans.py:3-9`, `services/api/app/routers/billing.py:5-10`.

### AI overage status on main

The following placeholder variables exist in `.env.example` and `.railway/railway.ts`:

- `PADDLE_PRICE_ID_AI_OVERAGE`
- `PADDLE_PRODUCT_ID_AI_OVERAGE`

Evidence: `.env.example:217-221`, `.railway/railway.ts:318-319`.

However, **main has no functional AI overage billing**. The billing code explicitly states there is no quantity or overage logic, and the webhook handler notes that `transaction.billed` renewals need no handler because AI is unmetered. Evidence: `services/api/app/routers/billing.py:5-10`, `services/api/app/routers/webhooks.py:374-375`.

### Open draft PR #625 overage rate mismatch

Per issue #622 comments, open draft PR #625 contains placeholder AI overage values of `AI_OVERAGE_RATE_GBP=0.06` and `MIN_CHARGE=5.00`. Issue #622 instead states the desired rate as £10 per 250 actions plus £5 per 100 actions. These two descriptions do not match. This is flagged for CTO decision; no rate change is made by this audit.

### Webhook destination and signature verification

The Paddle webhook endpoint is `POST /webhooks/paddle`. It verifies the `Paddle-Signature` header using `PADDLE_WEBHOOK_SECRET` via HMAC-SHA256, deduplicates on `event_id`, and routes subscription and transaction events. Evidence: `services/api/app/routers/webhooks.py:325-387`, `services/api/app/paddle_client.py:391-417`.

The documented webhook events to subscribe to in Paddle are listed in `docs/runbooks/paddle-sandbox-setup.md:75-85`.

### API key rotatability

Paddle authentication uses a single `Authorization: Bearer <PADDLE_API_KEY>` header. There is no OAuth scope negotiation; rotation is performed by replacing the `PADDLE_API_KEY` value in Railway. Evidence: `services/api/app/paddle_client.py:30-34`.

### Account verification status

No account verification status is evidenced in the repository. This is an owner/Paddle dashboard gate.

### Checkout path

`POST /billing/checkout` resolves the Paddle price ID from env vars, binds a Paddle customer, creates either a standard transaction checkout or a server-side cardless-trial subscription with a payment-method-update checkout, and returns `{transaction_id, checkout_url}`. Evidence: `services/api/app/routers/billing.py:338-433`.

The hosted checkout page at `GET /billing/checkout-page` initializes Paddle.js with the one-page variant and deep-links back to the app on `checkout.completed`. Evidence: `services/api/app/routers/billing.py:72-174`.

### Subscription read and entitlement

- `GET /billing/subscription` returns the current subscription with plan seats and seats in use. Evidence: `services/api/app/routers/billing.py:644-658`.
- `GET /billing/entitlement` returns the effective cross-channel entitlement, including Paddle and App Store rows. Evidence: `services/api/app/routers/billing.py:610-641`.
- `app/entitlements.py` implements Paddle entitlement status mapping and cross-channel effective selection. Evidence: `services/api/app/entitlements.py` (used in `test_entitlements.py`).

### Trial extension

Trial extension is implemented in `services/api/app/trial.py`:

- Base trial: 14 days (`TRIAL_DAYS` in `app/plans.py:33`).
- Extension trigger: 3 sent AI quotes (`TRIAL_EXTENSION_SENT_AI_QUOTES=3`).
- Extension target: 30 days total from original trial start (`TRIAL_EXTENSION_DAYS=30`).

Evidence: `services/api/app/plans.py:33-35`, `services/api/app/trial.py:60-101`.

### Portal, cancel and plan change

- `POST /billing/portal-session` mints a Paddle customer-portal URL. Evidence: `services/api/app/routers/billing.py:661-701`.
- `POST /billing/plan-change` changes the Paddle subscription price with immediate proration. Evidence: `services/api/app/routers/billing.py:435-508`.
- `POST /billing/cancel` and `POST /billing/cancel-at-period-end` schedule cancellation at period end. Evidence: `services/api/app/routers/billing.py:511-566`.

### Refund path

There is no explicit Paddle refund endpoint in the API. Refunds initiated in Paddle would be expected to arrive via the `subscription.canceled` webhook and be reflected in the entitlement model. App Store refunds are handled via the `POST /webhooks/app-store` endpoint. Evidence: `services/api/app/routers/webhooks.py`, `services/api/app/routers/webhooks_app_store.py` (implied by `test_entitlements.py`).

### Staging synthetic proof

A sandbox money-path proof exists in `services/api/tests/test_billing.py:506-617`: it mocks the Paddle transaction, creates an incomplete subscription row, forges a `subscription.activated` webhook signed with a test secret, and asserts that the subscription and Paddle entitlement become active and that the confirmation email fires once.

Additional synthetic webhook tests exist in `services/api/tests/test_entitlements.py` for replay, out-of-order events, cancellation, and cross-channel selection.

## Xero readiness

### App client ID, redirect and scopes

The Xero adapter requests the following OAuth scope:

```text
openid profile email accounting.transactions accounting.contacts accounting.settings offline_access
```

This covers invoices (`accounting.transactions`), contacts (`accounting.contacts`), settings (`accounting.settings`), and offline access. Evidence: `services/api/app/accounting/xero.py:25-28`.

The redirect URI defaults to `https://api.mytradeportal.co.uk/accounting/xero/callback`. Evidence: `services/api/app/config.py:274-276`, `.env.example:336`.

### Secret variable names present

- `XERO_CLIENT_ID`
- `XERO_CLIENT_SECRET`
- `XERO_WEBHOOK_KEY`
- `ACCOUNTING_TOKEN_ENCRYPTION_KEY`
- `ACCOUNTING_SYNC_ENABLED` (default `true`)
- `ACCOUNTING_SYNC_TICK_SECONDS` (default `300`)

Evidence: `.env.example:325-343`, `.railway/railway.ts:331-339`.

### Connect path

- `GET /accounting/{provider}/authorize` returns the Xero authorization URL and signed state.
- `GET /accounting/{provider}/callback` exchanges the code, fetches connections, stores encrypted tokens, and creates an `AccountingProvider` row with `status="connected"`.

Evidence: `services/api/app/routers/accounting.py:147-245`.

### Sync path

- `POST /accounting/{provider}/sync` runs `XeroSync.sync_all()` for Xero, pulling contacts, ACCREC invoices, payments, and ACCPAY supplier invoices, then pushing local changes with idempotency keys and conflict detection.

Evidence: `services/api/app/routers/accounting.py:278-331`, `services/api/app/accounting/xero_sync.py`.

### Conflict path

- `GET /accounting/{provider}/conflicts` lists mappings with `sync_state.status == "conflict"`.
- `POST /accounting/{provider}/conflicts/{kind}/{mapping_id}/resolve` resolves a conflict by applying either the remote version now or marking local pending for the next sync.

Evidence: `services/api/app/routers/accounting.py:457-532`.

### Disconnect path

- `POST /accounting/{provider}/disconnect` deletes the stored `AccountingProvider` row and tokens for the tenant.

Evidence: `services/api/app/routers/accounting.py:248-263`.

### Payment account selection

- `GET /accounting/{provider}/payment-accounts` lists active Xero bank/payment-enabled accounts.
- `PATCH /accounting/{provider}/payment-account` persists the selected account in the provider metadata.

Evidence: `services/api/app/routers/accounting.py:386-446`.

### Webhook receiver

`POST /webhooks/xero` verifies the raw-body HMAC-SHA256 signature using `XERO_WEBHOOK_KEY`, deduplicates on event ID, and enqueues events for async processing. Evidence: `services/api/app/routers/xero_webhooks.py` (used in `test_xero_two_way.py:343-391`).

### Staging synthetic acceptance

No live or staged synthetic Xero acceptance is evidenced in the repository. The issue comments explicitly state that John's live synthetic Xero acceptance is still required. This is an owner gate.

## Open draft PRs reported separately from main

### #625: AI overages

- Status: open draft PR (not merged into main eb4fe25).
- Evidence in issue comments: placeholder rate `AI_OVERAGE_RATE_GBP=0.06` / `MIN_CHARGE=5.00`.
- Mismatch with #622 requirement: issue states £10 per 250 actions plus £5 per 100 actions.
- Action: CTO decision required on correct rate and whether #625 should be updated before merge. No rate change made by this audit.

### #627: Extended trial mypy fix

- Status: open draft PR (not merged into main eb4fe25).
- Evidence in issue comments: CI all green.
- Action: merge recommendation is with John (human tech lead/CTO review) per standard PR review rules. No merge performed by this audit.

## Gaps: owner actions vs agent actions

### Owner actions

1. **Paddle staging webhook secret**: `PADDLE_WEBHOOK_SECRET` must be set in the staging Railway environment so the deployed write suite and staging E2E can verify Paddle webhook signatures. The variable name exists; the value is a secret and is not in the repo.
2. **Paddle price excludes-tax flag vs not-VAT position**: Decide whether Paddle prices should be created with the "excludes tax" flag to match the UK not-VAT-registered position. This affects how Paddle calculates and displays tax at checkout.
3. **Paddle account verification**: Confirm the Paddle account verification status in the Paddle dashboard. Not evidenced in code.
4. **AI overage rate decision**: Resolve the mismatch between #625 placeholder rate (£0.06/action, £5.00 min) and #622 stated rate (£10/250 + £5/100). No code change on main.
5. **Live synthetic Xero acceptance**: John's live synthetic Xero OAuth, sync, and webhook acceptance is still required per issue comments.
6. **Xero staging credentials**: `XERO_CLIENT_ID`, `XERO_CLIENT_SECRET`, `XERO_WEBHOOK_KEY`, and `ACCOUNTING_TOKEN_ENCRYPTION_KEY` must be set in the staging/production Railway environment.

### Agent actions

No actionable implementation gaps were found that are unblocked. All required code paths for checkout, subscription, entitlement, portal, cancellation, plan change, trial extension, Xero connect/sync/conflict/disconnect, and webhook handling exist and are covered by tests. The only work product for this issue is this audit report.

## Conclusion

On main eb4fe25:

- Paddle billing code is complete for the current flat-tier model: checkout, cardless trial, subscription webhooks, entitlement, portal, plan change, cancellation, and synthetic webhook proof all exist and are tested.
- Functional AI overage billing does not exist on main; only placeholder env var names are present. This must be resolved via #625 and the CTO rate decision.
- Xero integration code is complete: OAuth connect, two-way sync, conflict detection/resolution, disconnect, payment-account selection, and webhook verification all exist and are tested.
- Live/provider verification remains the outstanding owner gate for both Paddle and Xero.
