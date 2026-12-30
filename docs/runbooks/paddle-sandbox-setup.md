# Paddle sandbox setup — owner console steps

This checklist covers the steps that must be performed in the **Paddle sandbox dashboard** before the automated sandbox money-path tests can run against a real Paddle catalogue. CI never stores these values in the repo; they are entered as Railway variables (or local `.env` for manual runs).

**Prerequisite:** a Paddle sandbox account at https://sandbox-vendor.paddle.com/.

---

## 1. Create the catalogue

In **Catalogue → Products**, create one product per tier:

| Product name | Tax category | Billing type |
|---|---|---|
| My Trade Portal — Sole Trader | Software | Standard |
| My Trade Portal — Pro | Software | Standard |
| My Trade Portal — Team | Software | Standard |

For each product, create **two prices**:

| Tier | Monthly price | Annual price (10x monthly) |
|---|---|---|
| Sole Trader | £39.00 | £390.00 |
| Pro | £59.00 | £590.00 |
| Team | £119.00 | £1,190.00 |

Price settings:
- **Currency:** GBP
- **Billing cycle:** Monthly / Yearly
- **Quantity:** 1 (flat per business — the code enforces one unit)
- **Trial:** 14 days, **no payment method required** (cardless trial)

Record the six `pri_...` price IDs.

## 2. Map the price IDs to environment variables

Enter the six sandbox price IDs as Railway variables on the `api` service (or in the target `.env`):

```text
PADDLE_PRICE_ID_SOLE_TRADER_MONTH=pri_...
PADDLE_PRICE_ID_SOLE_TRADER_YEAR=pri_...
PADDLE_PRICE_ID_PRO_MONTH=pri_...
PADDLE_PRICE_ID_PRO_YEAR=pri_...
PADDLE_PRICE_ID_TEAM_MONTH=pri_...
PADDLE_PRICE_ID_TEAM_YEAR=pri_...
```

The code references these exact names in:
- `services/api/app/plans.py:99` (catalog definition)
- `services/api/app/routers/billing.py:205` (checkout price resolution)
- `services/api/app/routers/webhooks.py:61` (plan re-derivation from webhook price id)

## 3. Create API credentials

In **Developer Tools → Authentication**, generate a sandbox API key.

```text
PADDLE_API_KEY=<sandbox API key>
PADDLE_SANDBOX=true
```

## 4. Create a client token

In **Developer Tools → Authentication**, generate a client-side token for Paddle.js.

```text
PADDLE_CLIENT_TOKEN=<test_... or live_... token>
```

This is public by design — it is baked into the checkout page and the landing-site subscribe page.

## 5. Configure AI overage block prices (optional)

For sandbox proofs of the optional AI overage billing path (#621), create two
standard one-off prices under a single "AI Overage" product:

| Block size | Unit price | Env var |
|---|---|---|
| 250 actions | £10.00 | `PADDLE_PRICE_ID_AI_OVERAGE` |
| 100 actions | £5.00 | `PADDLE_PRICE_ID_AI_OVERAGE_100` |

Set the product ID on `PADDLE_PRODUCT_ID_AI_OVERAGE` if you need to match it
in downstream reporting. Keep `AI_OVERAGE_BILLING_ENABLED=false` until the
sandbox proof is complete and John has explicitly approved live charging.

## 6. Configure the webhook endpoint

In **Developer Tools → Notifications**, add a webhook endpoint:

- **URL:** `https://<api-domain>/webhooks/paddle`
- **Events:**
  - `subscription.activated`
  - `subscription.updated`
  - `subscription.canceled`
  - `subscription.past_due`
  - `transaction.completed`
  - `transaction.paid`
  - `transaction.payment_failed`

Copy the webhook signing secret:

```text
PADDLE_WEBHOOK_SECRET=<whsec_... or sandbox equivalent>
```

## 7. Enable the operational switch

The `paddle_billing` Railway Signal must be set to `true` for checkout and webhook processing to be active. Trial/subscription enforcement runs regardless of this switch.

```text
paddle_billing=true
```

## 8. Verify end-to-end (manual)

1. Create a synthetic tenant via the setup token or mobile/web signup.
2. Call `POST /billing/checkout` with `plan_key=pro` and `interval=month`.
3. Open the returned `checkout_url` in a browser with the sandbox client token.
4. Complete checkout with a Paddle test card.
5. Confirm the webhook reaches `/webhooks/paddle` and returns `{"status":"ok"}`.
6. Confirm `GET /billing/entitlement` shows an active Paddle entitlement and the tenant receives the `subscription_confirmed` email.

## 9. Gate to production

Do **not** copy sandbox values to production. Live values require:
- Paddle production account and KYC
- Production API key, client token and webhook secret
- Fresh production price IDs for the same £39/£59/£119 catalogue
- `PADDLE_SANDBOX=false` and `VITE_PADDLE_ENV=production` on the production environment (the IaC now sets both automatically per environment; staging stays `sandbox`)
- Explicit owner approval under Muse action `PADDLE-LIVE-010`
