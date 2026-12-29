# Payments Money Model — My Trade Portal

> **GA access model:** every new business receives a 14-day no-card trial.
> Continued access requires an active App Store or Paddle subscription, except
> for explicitly comped demo and reviewer accounts. Paddle checkout has a
> server-controlled operational kill switch; that switch never disables trial
> or subscription enforcement. Stripe Connect for customer→tradesperson payments
> is independent. Bank transfer is the explicit fallback.

This document describes, in factual terms, how money moves through My Trade
Portal. It is written for legal review and for incorporation into the platform
Terms & Conditions, tradesperson terms, and customer-facing payment pages. The
engineering decision record is
[ADR-003 — Stripe Connect Express](decisions/ADR-003-stripe-connect-express.md);
this document is the prose description of that model.

## 1. Two separate money flows

My Trade Portal involves exactly two money flows. Stripe handles trade-work
payments; Paddle or Apple handles the SaaS subscription, depending on where it
was purchased. The flows never mix.

| Flow | Provider | Who is paid | Provider's role |
|---|---|---|---|
| Customer → tradesperson (payment for trade work: quotes, jobs, invoices) | **Stripe Connect** | The tradesperson, into their own Stripe Express connected account | Stripe processes the payment and settles funds to the tradesperson |
| Tradesperson → My Trade Portal (SaaS subscription) | **Paddle** on web or **Apple** in-app | My Trade Portal | Paddle is merchant of record for web purchases; Apple processes App Store subscriptions |

A customer payment for trade work must never touch the platform's Paddle
balance or Apple's subscription flow, and subscription billing never touches
Stripe Connect.

## 2. Customer → tradesperson payments (Stripe Connect)

### 2.1 Structure

- Each tradesperson who accepts online card payments completes Stripe's
  identity verification (KYC) once, inside the app, via Stripe Connect
  **Express** onboarding. The contractual relationship for receiving card
  payments is between the tradesperson and Stripe.
- Payments are processed as **destination charges**: the customer is charged
  and the funds are destined for the tradesperson's connected account. The
  platform instructs the charge but the funds settle to the tradesperson's
  Stripe balance.
- **The platform never holds customer money.** Funds do not pass through a
  platform-owned account, and the platform takes no commission or percentage
  of customer payments (no take-rate). Because these are destination charges,
  Stripe processing fees and dispute fees are debited from the platform
  Stripe balance first (per Stripe Connect charge-type rules).
- The platform is not a party to the contract for the underlying trade work;
  that contract is between the tradesperson and their customer. The platform
  provides invoicing and payment-collection tooling only.
- Card details are entered into Stripe-hosted fields (Stripe Payment Element,
  Apple Pay / Google Pay). Card numbers never touch platform servers.

### 2.2 Embedded onboarding and account dashboard

- **Account creation and onboarding:** the iOS app mounts Stripe's embedded
  `account_onboarding` component. Tapping Connect Stripe asks
  `POST /payments/connect/session` for a short-lived AccountSession; the API
  creates or reuses the tradesperson's Accounts v2 recipient account and
  enables only the onboarding component by default. The app re-mints a session
  once if the initial secret has expired. Stripe owns the identity-verification,
  service-agreement and bank-details experience.
- **Ongoing compliance:** Stripe manages onboarding and subsequent account
  requirements. The account dashboard includes Stripe's `notification_banner`
  so new requirements and risk interventions are presented directly by Stripe;
  My Trade Portal does not build a parallel KYC or compliance workflow.
- **Dashboard:** Settings → Payments opens `/payments/dashboard` in the in-app
  browser. After trade login, connect-js renders Stripe's notification banner,
  balances and payouts components using the session endpoint's
  `{"components":"dashboard"}` variant. This is account access for real-world
  trade-payment services, not an app subscription or digital-goods purchase;
  it does not call or depend on Paddle subscription endpoints.
- The hosted AccountLink onboarding endpoint and bounce page remain available
  for older app builds. They are not used by the current embedded mobile flow.

### 2.3 Payout timing

- Stripe settles funds from each charge to the tradesperson's Stripe balance
  and pays out to the tradesperson's nominated UK bank account on Stripe's
  standard Express payout schedule for the UK (typically 2 business days on a
  rolling basis once the account is established; the first payout after
  onboarding can take longer — commonly 7–14 days — while Stripe completes
  account verification).
- Payout timing is controlled by Stripe and the tradesperson's account
  standing, not by the platform. The platform surfaces payout status
  (e.g. `payout.paid` webhook events) for reconciliation only.

### 2.4 Refunds

- Refunds of card-paid invoices are **initiated by the tradesperson** from the
  invoice view. The platform instructs Stripe to refund the original charge
  and requests destination-transfer reversal (`reverse_transfer=true`) so the
  refund principal is recovered from the connected account where available.
  If Stripe cannot recover funds from the connected account balance, the API
  keeps the invoice paid and returns an error for manual handling. Stripe's
  original processing fees are not returned on a refund, per Stripe's pricing.
- The platform supports full refunds of card-paid invoices. Partial refunds
  and deposits are out of scope for the current release.
- Payments made outside Stripe (bank transfer, cash) are refunded directly
  between tradesperson and customer; the platform has no involvement.

### 2.5 Disputes (chargebacks)

- For destination charges, Stripe debits the disputed amount and Stripe's
  dispute fee from the **platform** balance first, per Stripe's terms.
- Operationally, disputed principal is recovered from the connected account via
  Stripe transfer-recovery flows where available, and the tradesperson is still
  responsible for submitting dispute evidence in Stripe.
- The platform detects disputes (`charge.dispute.created` webhook) and alerts
  staff/tradesperson for follow-up, but does not adjudicate card-network
  outcomes.

### 2.6 Surcharging

- Consumer (B2C) card surcharging is banned in the UK and is disabled on the
  platform. Any B2B surcharging is off by default and would require legal
  review before being enabled.

## 3. Tradesperson → platform subscription (Paddle and App Store)

- New businesses receive a 14-day no-card trial of the tier selected during
  web or native signup. Sending 3 AI-drafted quotes during the trial extends
  app access to 30 days in total. No paid subscription starts automatically.
- Sole Trader (£39/£390), Pro (£59/£590) and Team (£119/£1,190) include 1/5/15
  staff seats. Pro adds photo analysis, AI-assisted EICR drafting, customer AI
  follow-up and multi-user scheduling; Team adds role selection and team reporting.
- The latest active Paddle or App Store entitlement controls staff access,
  effective plan and seats, including after the original trial expires. Comped
  reviewer/demo tenants retain their explicit access exception.
- Paddle annual checkout requires an annual price ID; a monthly legacy price
  is never substituted. Paddle plan changes apply immediately with proration.
- Downgrades never deactivate staff or delete assignments. Existing staff stay
  active, and new invitations are blocked until usage fits the new seat cap.
- Web purchases are billed by **Paddle as merchant of record**. Paddle is the
  seller for VAT and consumer-law purposes; Paddle's checkout, invoicing and
  dunning apply. The `paddle_billing` flag suppresses Paddle checkout, plan
  changes, portal sessions, previews and Paddle-initiated side effects when
  operations need to pause that channel. It does not grant free app access.
- In-app purchases are billed by **Apple** through StoreKit. Apple introductory
  offer eligibility, renewal and cancellation terms are shown at purchase, and
  users can restore or manage those subscriptions in the app.
- Subscription billing remains entirely separate from customer payments: no
  customer card details, payouts, refunds, or disputes for trade work ever
  involve Paddle.

## 4. No-card-payments fallback (bank transfer)

- Online card payments are optional per tradesperson. If a tradesperson has
  not connected Stripe, or turns off online payments for an invoice, the
  invoice (email, PDF, and customer portal view) instead presents the
  **tradesperson's own bank-transfer details** — account name, sort code, and
  account number, drawn from the tradesperson's settings — with the invoice
  number as the suggested payment reference.
- Bank transfers settle directly between the customer's bank and the
  tradesperson's bank. The platform does not process, hold, or reconcile
  these funds; the tradesperson marks the invoice as paid manually. Customers
  without access to card payment can always pay this way.

## 5. Compliance summary

- **FCA-regulated money flow:** handled by Stripe under its own permissions
  via Stripe Connect; the platform is not in the flow of funds.
- **PCI DSS:** Stripe-hosted payment fields only; no cardholder data is
  stored, processed, or transmitted by platform servers.
- **Data protection:** payment metadata (payer name, amount, invoice
  reference) is processed under the platform privacy notice and retention
  schedule. Stripe acts under its own terms for trade payments; Paddle and
  Apple act under their respective subscription terms.
- **Webhooks:** payment state (succeeded, refunded, disputed, payout paid) is
  ingested via signature-verified webhook handlers. GA acceptance requires
  failure-injection evidence that transient failures remain retryable and
  completed duplicates cannot repeat side effects (#30).
