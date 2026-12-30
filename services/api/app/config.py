"""API service configuration."""

import os

from mtp_shared import get_settings

settings = get_settings()

# Branded public base URL for calendar subscription links (webcal/.ics).
# Set this to the API's public origin in production. Empty falls back to the
# request origin (the API's own host) and only then to ``app_public_url`` —
# which points at the back office, where the feed path does not exist.
CALENDAR_FEED_BASE_URL: str = os.environ.get("CALENDAR_FEED_BASE_URL", "")

# Public base URL for the customer-facing quote/invoice web pages hosted on
# the landing site (``/{kind}/{token}``). Used when minting
# ``DocumentAccessToken`` links in quote/invoice emails.
PUBLIC_DOCS_BASE_URL: str = os.environ.get(
    "PUBLIC_DOCS_BASE_URL", "https://www.mytradeportal.co.uk"
).rstrip("/")

# Public origin of this API, used when minting absolute URLs into tenant
# settings that must render off-host (e.g. the tenant logo ``<img>`` src on
# portal/landing pages, which live on a different origin than the API). Empty
# falls back to the request origin (correct behind Railway's proxy headers).
PUBLIC_API_BASE_URL: str = os.environ.get("PUBLIC_API_BASE_URL", "").strip().rstrip("/")

# In-process reminder scheduler (quote/invoice follow-up emails). Runs as an
# asyncio task started from the app lifespan; no extra infra. Disable per
# environment (e.g. PR previews) with REMINDER_SCHEDULER_ENABLED=false.
REMINDER_SCHEDULER_ENABLED: bool = os.environ.get(
    "REMINDER_SCHEDULER_ENABLED", "true"
).strip().lower() in {"1", "true", "yes", "on"}
# Seconds between reminder sweeps. The first sweep runs one full interval
# after startup so a fresh deploy never immediately blasts customers.
REMINDER_TICK_SECONDS: int = int(os.environ.get("REMINDER_TICK_SECONDS", "3600"))

# --- SMS appointment reminders (SMS Works API) ------------------------
# Plan-included feature (``sms_reminders`` on every tier): the hourly reminder
# sweep texts the customer AND the assigned electrician before each appointment
# (windows below), falling back to the existing email/push channels when SMS is
# unconfigured or paused. Fair use (flat pricing: the guardrail is invisible to
# customers): when a tenant's current-UTC-month SMS reminder count reaches the
# monthly threshold, SMS degrades to email/push for the rest of the month and
# staff get ONE internal ops alert — never customer-visible.
SMS_REMINDERS_ENABLED: bool = os.environ.get("SMS_REMINDERS_ENABLED", "true").strip().lower() in {
    "1",
    "true",
    "yes",
    "on",
}
# Comma-separated hours-before-start at which a reminder fires (e.g. "24,2" =
# 24 hours and 2 hours before the appointment).
APPOINTMENT_REMINDER_WINDOWS_HOURS: str = os.environ.get(
    "APPOINTMENT_REMINDER_WINDOWS_HOURS", "24,2"
)
# A window fires when ``start_at - now`` is within this many minutes PAST the
# window edge (the sweep runs hourly, so 90 minutes covers the tick interval
# with margin without ever double-firing a window).
APPOINTMENT_REMINDER_PAD_MINUTES: int = int(
    os.environ.get("APPOINTMENT_REMINDER_PAD_MINUTES", "90")
)
SMS_FAIR_USE_MONTHLY_THRESHOLD: int = int(os.environ.get("SMS_FAIR_USE_MONTHLY_THRESHOLD", "500"))

# Fair-use AI guardrails (flat pricing: AI is unmetered for customers, so
# these protect cost without ever surfacing a usage meter). Per-org burst
# limit: ai_call_events counted for the current UTC hour; HTTP 429 +
# Retry-After when exceeded. Monthly soft threshold: when a tenant's
# current-month AI action count (ai_call_events excluding outcome rows)
# reaches it, the tenant is switched to the cheap model route and staff get
# ONE internal ops alert per org per month — never customer-visible.
AI_BURST_LIMIT_PER_HOUR: int = int(os.environ.get("AI_BURST_LIMIT_PER_HOUR", "60"))
AI_FAIR_USE_MONTHLY_THRESHOLD: int = int(os.environ.get("AI_FAIR_USE_MONTHLY_THRESHOLD", "500"))
# Per-plan overrides. When >0 they take precedence over the catalog defaults
# in ``app.plans.PLAN_CATALOG`` (Sole 500, Pro 750, Team 1,500).
AI_FAIR_USE_MONTHLY_THRESHOLD_PRO: int = int(
    os.environ.get("AI_FAIR_USE_MONTHLY_THRESHOLD_PRO", "0")
)
AI_FAIR_USE_MONTHLY_THRESHOLD_TEAM: int = int(
    os.environ.get("AI_FAIR_USE_MONTHLY_THRESHOLD_TEAM", "1500")
)

# --- AI overage billing (#621) -------------------------------------------------
# Optional metered billing for AI usage above the plan's fair-use threshold.
# Master switch: when false (default) the system records a pending charge and
# alerts ops, but never calls Paddle. John must approve the proposed rate and
# cost floor before this is flipped on in production.
AI_OVERAGE_BILLING_ENABLED: bool = os.environ.get(
    "AI_OVERAGE_BILLING_ENABLED", "false"
).strip().lower() in {"1", "true", "yes", "on"}
# Proposed per-action overage rate in GBP. This is a placeholder; the actual
# Paddle price ID must be configured with the same unit amount before live use.
AI_OVERAGE_RATE_GBP: str = os.environ.get("AI_OVERAGE_RATE_GBP", "0.06").strip()
# Minimum charge per monthly overage invoice (cost floor). If the computed
# overage amount is lower, one full block at the floor is charged instead.
AI_OVERAGE_MIN_CHARGE_GBP: str = os.environ.get("AI_OVERAGE_MIN_CHARGE_GBP", "5.00").strip()
# Hard monthly cap on the overage charge in GBP. Empty means no cap.
AI_OVERAGE_MONTHLY_CAP_GBP: str = os.environ.get("AI_OVERAGE_MONTHLY_CAP_GBP", "").strip()
# 80% warning threshold: internal ops alert fires once per tenant per month.
AI_OVERAGE_WARNING_ENABLED: bool = os.environ.get(
    "AI_OVERAGE_WARNING_ENABLED", "true"
).strip().lower() in {"1", "true", "yes", "on"}

# LLM/embedding list prices moved to ``app.ai_pricing`` (date-versioned price
# lists; ``estimate_llm_cost_usd`` in ``app.rag.generation`` delegates there).

# In-process nightly rollup scheduler (W1-C): folds ai_call_events into the
# ai_rollup_* tables, refreshes the weekly FX rate, and fires budget/anomaly
# alerts. Same asyncio-task-in-lifespan pattern as the reminder scheduler.
# Disable per environment with ROLLUP_SCHEDULER_ENABLED=false.
ROLLUP_SCHEDULER_ENABLED: bool = os.environ.get(
    "ROLLUP_SCHEDULER_ENABLED", "true"
).strip().lower() in {"1", "true", "yes", "on"}
# Seconds between loop ticks. Each tick only checks the clock; the actual fold
# runs once per UTC day at ROLLUP_RUN_HOUR_UTC:ROLLUP_RUN_MINUTE_UTC (default
# 02:30 UTC). On startup after the run time the missed fold runs immediately.
ROLLUP_TICK_SECONDS: int = int(os.environ.get("ROLLUP_TICK_SECONDS", "300"))
ROLLUP_RUN_HOUR_UTC: int = int(os.environ.get("ROLLUP_RUN_HOUR_UTC", "2"))
ROLLUP_RUN_MINUTE_UTC: int = int(os.environ.get("ROLLUP_RUN_MINUTE_UTC", "30"))
# Weekly FX refresh: the nightly tick fetches USD→GBP when the newest fx_rates
# row is older than this many days. Failures keep the last-known rate.
FX_REFRESH_MAX_AGE_DAYS: int = int(os.environ.get("FX_REFRESH_MAX_AGE_DAYS", "7"))

# AI spend budget + anomaly alerts (W1-C). Empty budget = budget alerts off.
# Anomaly alerts always evaluate but only dispatch when at least one channel
# (email or Slack) is configured; both are no-ops when unset.
AI_MONTHLY_BUDGET_GBP: str = os.environ.get("AI_MONTHLY_BUDGET_GBP", "").strip()
# Monthly cost-drift reconciliation (#60): the provider's invoiced USD total
# for the month just closed, compared on the month-boundary rollup tick
# against the platform-estimated spend summed from ai_rollup_feature_day
# (converted at the stored USD→GBP rate). Empty = drift check off; the manual
# scripts/reconcile_ai_costs.py run remains the fallback.
AI_MONTHLY_INVOICE_USD: str = os.environ.get("AI_MONTHLY_INVOICE_USD", "").strip()
ALERT_EMAIL_TO: str = os.environ.get("ALERT_EMAIL_TO", "").strip()
SLACK_ALERT_WEBHOOK_URL: str = os.environ.get("SLACK_ALERT_WEBHOOK_URL", "").strip()

# --- Staff ops endpoints (platform-level, cross-tenant) ----------------------
# Comma-separated email allowlist identifying platform staff (founders/ops)
# for cross-tenant endpoints such as GET /staff/ops/ai-costs. There is no
# platform-tenant staff account: the caller must be an authenticated active
# user AND their email must appear here. Empty = the gate rejects everyone
# (endpoint answers 403), so an unconfigured environment exposes nothing.
PLATFORM_STAFF_EMAILS: str = os.environ.get("PLATFORM_STAFF_EMAILS", "").strip()

# --- Stripe Connect (customer → tradie invoice card payments) --------------
# Destination charges on Express connected accounts, no platform application
# fee. Paddle remains for OUR SaaS subscription only — tradie receivables
# never touch Paddle (ADR-003). Empty STRIPE_SECRET_KEY disables the whole
# feature: staff endpoints answer 503 ``payments_not_configured`` and public
# invoice pages simply omit the Pay button.
STRIPE_SECRET_KEY: str = os.environ.get("STRIPE_SECRET_KEY", "").strip()
# Webhook signing secrets — two Stripe endpoints share the /webhooks/stripe
# URL: the platform channel (payment_intent/charge events from destination
# charges) and the Connect channel (account.updated + payout.paid from
# connected accounts). Each endpoint has its own signing secret; the verifier
# accepts either. STRIPE_WEBHOOK_SECRET is the legacy name for the platform
# secret — still read as a fallback so existing envs keep working.
STRIPE_PLATFORM_WEBHOOK_SECRET: str = os.environ.get(
    "STRIPE_PLATFORM_WEBHOOK_SECRET", os.environ.get("STRIPE_WEBHOOK_SECRET", "")
).strip()
STRIPE_WEBHOOK_SECRET: str = STRIPE_PLATFORM_WEBHOOK_SECRET  # legacy alias
STRIPE_CONNECT_WEBHOOK_SECRET: str = os.environ.get("STRIPE_CONNECT_WEBHOOK_SECRET", "").strip()
# Connect client id (ca_...) — reserved for future OAuth-style onboarding
# links; Express account links work without it.
STRIPE_CONNECT_CLIENT_ID: str = os.environ.get("STRIPE_CONNECT_CLIENT_ID", "").strip()
# Publishable key (pk_...) for the future Stripe.js /pay landing page. The API
# only ever hands out PaymentIntent client secrets; the publishable key is
# documented here so the landing site build can pick it up. Public by design.
STRIPE_PUBLISHABLE_KEY: str = os.environ.get("STRIPE_PUBLISHABLE_KEY", "").strip()

# --- Payment margin (issue #478) --------------------------------------------
# Destination-charge application fees are computed from a tiered schedule based
# on trailing 30-day card volume. Master switch, plus separate gates for live
# vs test/sandbox mode so test environments can exercise fees while live mode
# stays disabled until owner/Legal/Stripe-cost approval (Muse PAYMENT-MARGIN-018).
PAYMENT_MARGIN_ENABLED: bool = os.environ.get("PAYMENT_MARGIN_ENABLED", "true").strip().lower() in {
    "1",
    "true",
    "yes",
    "on",
}
PAYMENT_MARGIN_LIVE_ENABLED: bool = os.environ.get(
    "PAYMENT_MARGIN_LIVE_ENABLED", "false"
).strip().lower() in {"1", "true", "yes", "on"}
PAYMENT_MARGIN_TEST_MODE_ENABLED: bool = os.environ.get(
    "PAYMENT_MARGIN_TEST_MODE_ENABLED", "true"
).strip().lower() in {"1", "true", "yes", "on"}
# Pass-through card-brand cost deltas for the manual-capture flow. These are
# percentage *points* added to the application fee for premium/Amex cards.
# Defaults are illustrative; verify real Stripe Connect pricing before live use.
STRIPE_PREMIUM_CARD_DELTA_PERCENT: str = os.environ.get(
    "STRIPE_PREMIUM_CARD_DELTA_PERCENT", "0.4"
).strip()
STRIPE_AMEX_CARD_DELTA_PERCENT: str = os.environ.get(
    "STRIPE_AMEX_CARD_DELTA_PERCENT", "1.75"
).strip()

# --- BNPL pass-through (issue #478 BNPL model) ------------------------------
# Klarna/Clearpay are merchant-opt-in, off by default, invoices £1,000+ only.
# Live BNPL remains disabled until owner/Legal/Stripe-cost approval; test/sandbox
# mode may exercise the flow (Muse PAYMENT-MARGIN-018).
BNPL_ENABLED: bool = os.environ.get("BNPL_ENABLED", "true").strip().lower() in {
    "1",
    "true",
    "yes",
    "on",
}
BNPL_LIVE_ENABLED: bool = os.environ.get("BNPL_LIVE_ENABLED", "false").strip().lower() in {
    "1",
    "true",
    "yes",
    "on",
}
BNPL_TEST_MODE_ENABLED: bool = os.environ.get("BNPL_TEST_MODE_ENABLED", "true").strip().lower() in {
    "1",
    "true",
    "yes",
    "on",
}

# --- App Store Server Notifications V2 --------------------------------------
# StoreKit must send the tenant UUID as appAccountToken. A configured public key
# is intended for tests/local verification; production uses the notification's
# x5c chain anchored at Apple's configured root certificate (a public cert).
APP_STORE_BUNDLE_ID: str = os.environ.get("APP_STORE_BUNDLE_ID", "").strip()
APP_STORE_ENVIRONMENT: str = os.environ.get("APP_STORE_ENVIRONMENT", "").strip()
APP_STORE_NOTIFICATION_PUBLIC_KEY: str = (
    os.environ.get("APP_STORE_NOTIFICATION_PUBLIC_KEY", "").strip().replace("\\n", "\n")
)
APP_STORE_ROOT_CA_PEM: str = (
    os.environ.get("APP_STORE_ROOT_CA_PEM", "").strip().replace("\\n", "\n")
)
# JSON object mapping App Store product IDs to internal plan catalog keys.
APP_STORE_PRODUCT_PLAN_MAP: str = os.environ.get("APP_STORE_PRODUCT_PLAN_MAP", "").strip()

# --- Public intake: inline AI check + guest chat threads --------------------
# The sync intake check is a single cheap-model LLM call the public
# quote-request endpoint optionally awaits (sync_check=true). It must never
# block the submission: a hard asyncio timeout bounds it and every failure
# fails open to status "unavailable".
INTAKE_TRIAGE_MODEL: str = os.environ.get("INTAKE_TRIAGE_MODEL", "gpt-4o-mini").strip()
INTAKE_TRIAGE_TIMEOUT_SECONDS: float = float(os.environ.get("INTAKE_TRIAGE_TIMEOUT_SECONDS", "12"))
# Lifetime of the guest-scoped JWT that lets an unauthenticated homeowner
# answer AI triage questions inline on their quote-request thread.
GUEST_THREAD_TTL_MINUTES: int = int(os.environ.get("GUEST_THREAD_TTL_MINUTES", "120"))

# --- Customer portal (magic-link auth on per-tenant subdomains) --------------
# Base domain for tenant portal subdomains: ``https://{slug}.{PORTAL_BASE_DOMAIN}``.
PORTAL_BASE_DOMAIN: str = os.environ.get("PORTAL_BASE_DOMAIN", "mytradeportal.co.uk").strip()
# Days a customer portal magic-link token stays valid; re-issuing revokes the
# customer's earlier tokens so only the newest emailed link works.
PORTAL_MAGIC_TTL_DAYS: int = int(os.environ.get("PORTAL_MAGIC_TTL_DAYS", "30"))

# --- Staff team invites (POST /users/invite) -----------------------------------
# Days an invite token stays valid; re-issuing (fresh invite magic link)
# revokes the user's earlier tokens so only the newest emailed link works.
INVITE_TOKEN_TTL_DAYS: int = int(os.environ.get("INVITE_TOKEN_TTL_DAYS", "7"))
# Public App Store product page embedded in staff invite emails.
APP_STORE_URL: str = os.environ.get(
    "APP_STORE_URL", "https://apps.apple.com/gb/app/id6809771299"
).strip()

# --- Resend inbound webhooks (bounce/delivery-failure alerts) -----------------
# Svix signing secret (whsec_...) for POST /webhooks/resend. Empty disables
# the endpoint: it answers 503 so Resend keeps retrying until configured.
RESEND_WEBHOOK_SECRET: str = os.environ.get("RESEND_WEBHOOK_SECRET", "").strip()

# --- Expo push delivery (app.push) --------------------------------------------
# Optional Expo access token, sent as a Bearer header on push/receipt API
# calls. Only required when the EAS project has enhanced push security
# enabled; empty sends unauthenticated (the default).
EXPO_ACCESS_TOKEN: str = os.environ.get("EXPO_ACCESS_TOKEN", "").strip()
# Delay before the detached receipt checker asks Expo for delivery receipts —
# they are not ready immediately after a send. APNs-side failures
# (InvalidCredentials, DeviceNotRegistered) surface only in receipts, not in
# the per-message tickets inspected at send time.
PUSH_RECEIPT_CHECK_DELAY_SECONDS: float = float(
    os.environ.get("PUSH_RECEIPT_CHECK_DELAY_SECONDS", "300")
)

# --- Accounting integrations (Xero, QuickBooks Online) -----------------------
# OAuth client credentials and redirect URIs. Empty disables the corresponding
# provider: the staff endpoints answer 503 ``provider_not_configured``.
# ACCOUNTING_TOKEN_ENCRYPTION_KEY encrypts refresh/access tokens at rest.
# In development it may fall back to a hash of AUTH_SECRET_KEY; production
# deployments must set an explicit key.
ACCOUNTING_TOKEN_ENCRYPTION_KEY: str = os.environ.get("ACCOUNTING_TOKEN_ENCRYPTION_KEY", "").strip()
XERO_CLIENT_ID: str = os.environ.get("XERO_CLIENT_ID", "").strip()
XERO_CLIENT_SECRET: str = os.environ.get("XERO_CLIENT_SECRET", "").strip()
XERO_WEBHOOK_KEY: str = os.environ.get("XERO_WEBHOOK_KEY", "").strip()
ACCOUNTING_SYNC_ENABLED: bool = os.environ.get(
    "ACCOUNTING_SYNC_ENABLED", "true"
).strip().lower() in {"1", "true", "yes", "on"}
ACCOUNTING_SYNC_TICK_SECONDS: int = int(os.environ.get("ACCOUNTING_SYNC_TICK_SECONDS", "300"))
XERO_REDIRECT_URI: str = os.environ.get(
    "XERO_REDIRECT_URI", "https://api.mytradeportal.co.uk/accounting/xero/callback"
).strip()
QUICKBOOKS_CLIENT_ID: str = os.environ.get("QUICKBOOKS_CLIENT_ID", "").strip()
QUICKBOOKS_CLIENT_SECRET: str = os.environ.get("QUICKBOOKS_CLIENT_SECRET", "").strip()
QUICKBOOKS_REDIRECT_URI: str = os.environ.get(
    "QUICKBOOKS_REDIRECT_URI", "https://api.mytradeportal.co.uk/accounting/quickbooks/callback"
).strip()
