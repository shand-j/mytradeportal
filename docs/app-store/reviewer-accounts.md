# App Store reviewer demo accounts

Provide these credentials in App Store Connect under **App Information → App Review Information**.
All accounts run against the production API. Do not reuse these passwords outside the review sandbox.

## Required owner inputs

- [ ] Reviewer Apple ID for sandbox testing (Apple does not use "test cards" for StoreKit sandbox).
- [ ] Final demo business slug, email and password.
- [ ] Confirmation that the demo tenant has an active/trialing subscription or that the paywall feature flag is enabled for review.
- [ ] Confirmation that Push / Photo library / Microphone permissions behave correctly for review.
- [ ] A safe, owner-approved reset procedure for the production reviewer estate (do not reuse `scripts/seed_demo_estate.py` against a production database).

## Local staging template

The local demo estate (`scripts/seed_demo_estate.py`) already implements the
reviewer shape: pre-verified staff and customer accounts, a valid 6-digit
customer-lookup code, seeded leads/quotes/jobs/invoices/certificates, and an
active subscription entitlement. The `sparks` tenant is Pro and
certificate-enabled, so it is the recommended local template for the production
reviewer estate.

Use it to validate the review journey locally; then create the production
reviewer tenant with review-only credentials (see below).

## Suggested demo accounts

Use the seeded demo estate from `docs/testing-accounts.md` as a template, but create review-specific credentials on the production reviewer tenant and rotate the passwords after review.
Replace placeholders before submission.

### Tradesperson (subscription purchaser)

| Field | Value |
|-------|-------|
| Login email | `[OWNER: review-only tradesperson email]` |
| Password | `[OWNER: review-only password]` |
| Tenant slug | `[OWNER: review-only tenant slug]` |
| Role | Owner |
| Purpose | Subscribe via StoreKit, create quotes, view dashboard |

### Customer (quote acceptor)

| Field | Value |
|-------|-------|
| Login email | `[OWNER: review-only customer email]` |
| Password | `[OWNER: review-only password]` |
| Tenant slug | `[OWNER: same reviewer tenant slug]` |
| Purpose | Submit quote request, use AI triage chat, approve quote |

## Review steps for Apple

1. Launch the app and choose **Tradesperson**.
2. Sign in with the tradesperson account above.
3. Tap **More** (bottom tab) → **Subscription** section → **View subscription plans**.
4. Choose a plan on the paywall, start the StoreKit purchase, and confirm with the Apple sandbox account.
5. Return to the dashboard and tap **New quote** to generate an AI draft.
6. Send the quote, then sign out.
7. Launch the app and choose **Customer**.
8. Sign in with the customer account above.
9. Submit a new quote request and exchange a few messages with the AI assistant.
10. Approve the quote sent from the tradesperson account.

## Review-only reset procedure

Do **not** run the local development seed script against production. For local
staging, re-run `scripts/seed_demo_estate.py` to wipe and re-create the demo
tenants. For production, the owner must define and document a reviewer-tenant
reset procedure that:

1. Targets a dedicated review tenant (not live customer data).
2. Cancels any prior App Store sandbox subscriptions for the reviewer Apple ID.
3. Resets the tenant to a known-good state (subscription, quotes, jobs, invoices, certificates) via an owner-approved support runbook.
4. Rotates review passwords after each review cycle.

## Notes

- The app is connected-mode only; reviewers must use the supplied accounts or create a new one through onboarding.
- StoreKit sandbox uses the reviewer's Apple sandbox account, not test card numbers.
- If a previous reviewer left the tenant in a non-trialing state, follow the owner-approved reset procedure above before the next review.
