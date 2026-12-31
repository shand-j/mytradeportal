# AGENTS.md — My Trade Portal

This file is written for AI coding agents who need to understand the project as it
exists in the working tree. The pivot is complete: the backend services
(`services/api`, `services/admin`, `services/data-pipeline`) are present, and the
old `services/pwa` Expo app has been replaced by the React Native + Expo iOS app
under `mobile/`. The only remaining references to deleted services are
commented-out `services/ocerp` blocks (see "Known issues"), so treat this document
as the source of truth for the *current* layout.

---

## Current GA launch authority and GitHub Actions Kimi delivery

- Issue #454 and its launch child issues own current App Store and GA execution
  state. Historical beta documents describe earlier cohorts and must not
  reintroduce waitlists, free-beta access or pre-launch pricing copy.
- Paid subscriptions use App Store IAP and the reviewed Paddle web journey.
  New businesses receive a 14-day no-card trial; explicitly comped demo and
  reviewer tenants are the only free-access exception. `POST /auth/signup` is
  the rate-limited public web signup: it creates the tenant/owner, records legal
  and displayed-plan acceptance, returns a bearer session, and emails the App
  Store link. Native onboarding also offers the StoreKit paywall after account
  creation. Annual web plans cost 10x monthly (two months free). The switching
  offer in #538 pairs annual plans with a human-checked weekend import of clients,
  job history and price lists; public deployment waits for the named operator,
  data-handling and tenant-price-list readiness gates. Provider configuration,
  legal approval and live transaction verification remain release gates.
- Use GitHub issues as self-contained Kimi assignments: context, exact
  implementation surface, acceptance tests, live/manual residue, and `Depends
  on` / `Blocks` references. Add issues to Project 4, create native dependency
  and parent/sub-issue links, then apply `agent:ready` only when implementation
  may start. Reuse existing issues rather than duplicating them.
- `.github/workflows/kimi-runner.yml` runs on `agent:ready`, manual dispatch or
  an owner (`shand-j`) issue comment, consolidating the earlier board-agent path.
  It uses pinned CLI `2.11.1`, `.github/kimi/config.toml`, the repository's
  `KIMI_CODE_KEY` secret and `KIMI_CODE_HOME` isolation. The agent edits/tests
  only; the workflow owns the isolated `kimi/issue-*` branch, commit and PR.
  PRs are opened as **drafts** for human review. Successful/failed runs move the
  issue through `agent:running` to `agent:needs-review`. Kimi never pushes
  directly to `main`.
- `.github/workflows/agent-auto-merge.yml` squash merges approved Kimi PRs when
  they are no longer draft, carry the `techlead-approved` label, and all
  required checks are green. PRs that touch workflow/runner/legal/payment-live
  paths also require the `cto-approved` label. See
  `docs/runbooks/agent-auto-merge.md` for the exact path list and operating
  procedure.
- Run Kimi jobs concurrently only when issues are independent and touch
  non-overlapping surfaces. Live providers, physical devices, restore drills,
  real-card payments, deployments and legal approval remain human gates.
- Review every Kimi PR locally before merge: inspect issue fit and diff,
  check required tests/evidence, check out the branch for verification, and
  push necessary fixes to that branch. Merge only with acceptance criteria met
  and required checks green; never auto-merge with red/missing checks. Rebase
  and retest dependent PRs after prerequisites merge.
- Never place secrets, customer PII, real card data, or production credentials
  in issues, plans, committed reports, or CI output. A missing credential,
  unexecuted test, or code inspection is not a live-verification pass.
- Do not add operational-alert work to launch tickets. Existing product
  notifications and webhook retry correctness are not operational-alert scope.
- **Standing review rule (CTO, 2026-12-30):** demo seeds must not mask missing
  functional/integration capability. Every UI journey PR must evidence real
  staging API integration with a real account; demo seeds must be clearly
  separated and marked as demo-only. Do not recommend merge until that evidence
  is present.

## Project overview

**My Trade Portal** is a field-service management product for UK electricians and
trade businesses. The current working tree contains:

- **`services/api/`** — the FastAPI backend (SQLAlchemy + asyncpg, RLS-enforced
  multi-tenancy). Includes the provider-agnostic LLM quote pipeline in
  `app/rag/` (retrieval, generation, validation) and the golden-set eval harness
  in `services/api/evals/` (see "AI quote pipeline" below).
- **`services/admin/`** — the Django admin back-office.
- **`services/data-pipeline/`** — the Apify/Screwfix cost-item scraper that feeds
  the Qdrant catalogue used by the quote pipeline.
- **`mobile/`** — the active React Native + Expo iOS app. It serves both the
tradesperson and homeowner/customer flows against the real FastAPI backend
(real FastAPI backend, with cached recent jobs and queued job edits offline;
the old in-app demo/mock-data mode has been removed),
and uses a white-label theme system.
- **`web/app/`** — a React + Vite back-office SPA. It implements the tradesperson
dashboard, CRM, quotes, jobs, invoices, calendar, reviews, AI insights, and settings.
- **`web/landing/`** — the marketing site (active app: Vite + React at
  `web/landing/new design/app`; the old Next.js directory is unused). One bundle,
  host-aware: `www`/apex serves marketing, pricing, the sourced cost-comparison calculator, blog, the interactive quote
  demo, and the secure token pages (`/quote/:token`, `/invoice/:token`,
  `/pay/:token`, `/fair-use`, `/reset-password`); **`{tenant-slug}.mytradeportal.co.uk`
  serves the tenant-branded customer portal** (portal mode, `src/portal/`) —
  invisible magic-link auth, quote-request form with inline AI triage check,
  quote accept/decline/discuss, bookings, invoice pay, branded password reset.
  See `docs/decisions/ADR-004-tenant-subdomain-portal.md`.
- **`packages/shared/ts/`** — shared TypeScript design tokens and utilities used by
`mobile/` and `web/app/`.
- **`packages/shared/py/mtp_shared/`** — shared Python primitives (Pydantic models,
settings, logging, tenancy helpers), installed as an editable package via
`pyproject.toml` and used by the Python services.
- **`security/`** — security testing harness (OWASP, multi-tenancy, SOC2 evidence).
It targets the FastAPI API, so it is most useful when run against a live deployed
backend.
- **`docs/`** — active documentation: the go-live runbook, testing
  accounts/seeded estate, payments money model, data retention, CI hard rules,
  the SOC2 controls catalogue, the RN stack report, and runbooks in
  `docs/runbooks/`. Issue #454 is the current GA launch authority. Historical
  beta documents describe earlier cohorts. Legacy docs remain in `docs/archived/`.

### AI quote pipeline

The Quote Agent (`services/api/app/rag/`) generates guide-priced, ex-VAT line
items from free-text job descriptions via LiteLLM against any OpenAI-compatible
endpoint (Kimi/Moonshot via `LLM_API_BASE`). Recent additions:

- `QuoteRead` now exposes AI metadata: `ai_generated`, `ai_confidence`,
`ai_warnings`, `ai_assumptions`, `ai_notes`, and `retrieval_status`
(derived from the per-line flag and `quote.extra_data["rag"]`).
- Photo observations (issue #186): photos attached to a quote request
(`MediaAsset`) are captioned by a vision call in `services/api/app/rag/vision.py`
(fail-open, model = `LLM_VISION_MODEL` or `LLM_MODEL`; MinIO objects are fetched
server-side and inlined as base64 data URLs since MinIO is private-network-only).
The captions are rendered into the generation prompt as confirmed site facts —
so the draft's assumptions must not contradict them — and stored on
`quote.extra_data["rag"]["observations"]`, surfaced on `QuoteRead` as
`ai_observations`.
- `POST /quotes/{id}/refine` accepts electrician instructions and regenerates the
AI-drafted line items, preserving any manually added/edited lines. Rate limited
like `/generate`.
- **Model routing** (issues #198/#217/#227): `LLM_MODEL` is the flagship model
used for full quote generation. Latency-sensitive paths route to cheaper fast
models via separate knobs — `LLM_REFINE_MODEL` for `/quotes/{id}/refine` and
`LLM_FOLLOWUP_MODEL` for the triage follow-up chat (each with its own
timeout/retry settings; empty inherits `LLM_MODEL`). `LLM_VISION_MODEL` covers
photo captioning (above), and `INTAKE_TRIAGE_MODEL` the portal form's inline
triage check.
- **K3 migration, response integrity and privacy (issues #461/#465/#532):**
  production uses `openai/kimi-k3.1-pro` for flagship generation and
  `openai/kimi-k3.2-flash` for chat, forwarded-message extraction and refinement.
  K3 always reasons, so routine routes explicitly use `low` reasoning and vision
  uses `high`; do not inherit Moonshot's `max` default. Every non-streaming call
  checks `finish_reason` through `app/rag/response.py`; length/max-token JSON is
  discarded with `llm_response_truncated`. Usage telemetry records reasoning
  tokens separately, and `app/ai_pricing.py` carries current K3 and historical K2
  price lists. Direct identifiers are redacted before prompts and Langfuse.
  Customer photos are blocked unless `LLM_VISION_API_BASE` is a non-Moonshot
  endpoint and `LLM_VISION_PROCESSING_REGION=uk_eu`; the first-party Moonshot
  vision route can never satisfy that guard. OVHcloud AI Endpoints (EU datacentres;
  not France-guaranteed and no region choice) is the approved optional photo-AI provider under #461/#528;
  production activation requires Art. 28 DPA verification and explicit
  credential configuration in Railway only.
- `services/api/evals/` is a golden-set eval harness: 15 representative UK
domestic jobs scored on kind coverage, keyword hit-rate, guide price band, and
line-count sanity. It is line-style aware: `--line-style job_summary` scores
the plain-English task-line style instead (kinds coverage becomes a style
conformance check, count bounds 1-8, grounding skipped) using its own canned
fixtures (`fixtures/canned_responses_job_summary.json`). Offline mode replays
canned fixtures (no API keys); `--live` calls the real LLM. Run it from
`services/api` with `python -m evals.run_evals`.
- Tenants can pick the AI quote line style via the `quote_line_style` tenant
setting (`itemised` default, or `job_summary` — one plain-English line per
task, e.g. "Install a double socket in the bedroom", priced as a whole-task
total; set from the mobile Follow-ups settings screen).
- Quote confidence is a mechanical rubric in `app/rag/validation.py`
(`_mechanical_confidence`): weighted deterministic checks over the validated
draft (line validity, request coverage, price plausibility, catalogue
grounding, estimated-hours consistency, intake completeness). The per-check
breakdown is stored on the quote at `extra_data["rag"]["confidence_checks"]`.
- Quotes carry `estimated_hours` (working hours): AI generation asks the LLM
for a quote-level estimate and falls back to summing time-billed line items
(hour/day units); manual quotes can set it via `POST/PATCH /quotes`.
`QuoteRead.is_multi_day` derives it against the tenant's daily working hours.
`services/api/app/work_blocks.py` is the shared planner: when the duration
exceeds the daily hours, job create/convert caps day 1 and books the
remaining consecutive working-day blocks as appointments; job reschedules
shift those block appointments by the same delta. `GET /jobs/suggest-schedule`
(`quote_id=` or `hours=`) returns the earliest start where the whole block
sequence fits around existing appointments and scheduled jobs.

### Quote acceptance date preferences and draft jobs (issue #179)

On the emailed quote page (`/quote/:token` on the landing site) the customer
picks up to 3 ranked date/time-window preferences against an
availability-aware calendar. The API behind it:

- `GET /public/quote/{token}/availability` — token-scoped free/busy summary
BY DATE (`available`/`partial`/`busy`/`closed` + the quote's
`estimated_hours`). Deliberately coarse: no booking details ever leave it.
- `POST /public/quote/{token}/preferences` — stores the ranked choices on
`quote.accepted_dates` ("YYYY-MM-DD" or "YYYY-MM-DD (morning)"; parser in
`app/preferred_dates.py`), usable before or after acceptance.
- Acceptance with preferences (`apply_quote_acceptance`) auto-creates a
tentative DRAFT job (`status="draft"`) pre-filled with the 1st choice;
`POST /convert-to-job` adopts and confirms it in place (other existing jobs
still 409). Draft jobs never block the calendar and never trigger the
booking-confirmed email — the free/busy math shared by staff and public
availability lives in `app/availability.py` and excludes them. The mobile
job-create screen shows the quote's preferences as tappable chips so the
electrician lands on the 2nd/3rd choice when the 1st doesn't fit.

### Team gating, invites and sole-staff auto-assignment (issues #190/#191/#192)

Plan tiers cap staff seats (`Plan.seats`: sole_trader 1, pro 5, team 15 —
enforced by `POST /users/invite`). Pro adds photo analysis, customer AI
follow-up and multi-user scheduling; Team adds role selection and team
reporting. Pro also includes AI-assisted Amendment 4 EICR drafting and C1/C2
remedial quotes under #49; a competent electrician must review and issue them.
Admins invite staff via `POST /users/invite` (403 when the seat cap
is reached); the invitee sets
their password from a single-use emailed link (`POST /users/accept-invite`,
links built on `PASSWORD_RESET_BASE_URL`, TTL `INVITE_TOKEN_TTL_DAYS`, and
requesting a fresh link via `POST /users/invite/magic-link` revokes earlier
ones). Invite emails embed the public App Store product page from
`APP_STORE_URL`. Assignment is only meaningful on multi-seat plans, so every
job-creation path (`POST /jobs`, quote convert-to-job, the acceptance-time
draft job) and `POST /appointments` defaults `assigned_user_id` to the
tenant's ONLY active user when none is supplied
(`app.dependencies.single_active_user`); explicit assignees are validated and
always win. Seat context reaches clients via `GET /billing/subscription`,
which now carries `seats` (plan catalog, legacy keys resolved) and
`seats_in_use` (active users + pending invites — the same count the invite
endpoint gates on). Downgrades never deactivate existing staff or assignments;
new invitations block until usage fits the new cap. The mobile app gates its
assignee pickers on the simpler equivalent signal: the pickers (job create, job detail) render only when
`GET /users` returns more than one active user, and the calendar shows its
All/Me assignee filter only on multi-seat plans ("Me" narrows server-side).

### SMS Works SMS appointment reminders (issues #169/#243)

`services/api/app/appointment_reminders.py` texts the customer AND the
assigned electrician before each appointment (default windows 24h and 2h) via
the SMS Works Messaging API (`app/sms.py` — fail-open like the email layer;
UK-aware E.164 normalisation, tenant business name as alphanumeric sender ID,
bodies kept to one SMS segment for the fair-use cost model). Env vars:
`SMSWORKS_API_TOKEN`; when unset, reminders degrade to email/push. Tenant names
supply sender IDs, falling back to MyTradePortal or the optional reply-capable
`SMSWORKS_FROM_NUMBER`. `SMSWORKS_DELIVERY_REPORT_URL` optionally points callbacks at
`POST /webhooks/smsworks`, secured with optional Basic credentials
(`SMSWORKS_WEBHOOK_USERNAME` / `SMSWORKS_WEBHOOK_PASSWORD`). It handles delivery receipts —
permanent customer-SMS failures page staff once per day via
`app/sms_alerts.py` (sharing the email-failure dedupe ledger) — and inbound
CTIA keywords: STOP opts the number out (`sms_opt_out` on the contact, sweep
falls back to email), START/UNSTOP re-enables.

### Dispatch guardrails (issue #237)

`services/api/app/dispatch.py` is the single server-side gate every
assignment path (job/appointment create/update, quote convert-to-job) passes
through. Three rules, each a structured 409 (`detail.code` +
human-toastable `detail.reason`): `schedule_conflict` (assignee already has
a blocking booking overlapping the window — shared `app.availability` math,
so drafts/cancellations never block and back-to-back slots are fine),
`daily_hours_cap` (more than `DAILY_SCHEDULE_CAP_HOURS` = 10 scheduled hours
on one calendar day), and `job_locked` (in-progress/completed jobs refuse
reschedule/reassignment).

### Stripe Connect onboarding and the public URL surface (issues #204/#218/#220/#230)

Tradesperson receivables run on Stripe Connect Express (ADR-003). Current
mobile builds use Stripe's native embedded `account_onboarding` component,
driven by `POST /payments/connect/session`. Its optional `components` body
parameter defaults to `onboarding`; `dashboard` instead enables the web
`notification_banner`, `payouts` and `balances` components for
`/payments/dashboard` on the landing site (opened from Settings → Payments).
AccountSession secrets are short-lived, so clients fetch fresh sessions as
needed. New connected accounts are pre-filled from the tenant record —
including the tenant's customer-portal URL as the account's business website.
`GET /payments/status` re-syncs the mirrored account flags from Stripe on
every read after embedded onboarding exits (degrading to the last mirrored
flags on a Stripe outage).

The hosted AccountLink flow remains for older mobile builds: Stripe's
AccountLink API only accepts http(s) URLs, so the API substitutes the landing
site's `/payments/stripe-bounce` page (`PUBLIC_DOCS_BASE_URL`) which bounces
back into the app's `mtp://` deep link (mobile mirrors the helper in
`mobile/src/api/payments.ts::stripeBounceUrl`).

Issue #478 adds a versioned trailing-30-day card-fee schedule (2.2%/2.0%/1.8%/
1.7% + 20p), manual-capture card-cost deltas in margin-enabled test mode,
proportional refund-fee reversal, balance-transaction cost reconciliation and the
mobile `/payments/margin` report. `PAYMENT_MARGIN_LIVE_ENABLED` defaults to false:
no live application fee is permitted before verified provider-cost, legal and owner
approval under Muse `PAYMENT-MARGIN-018`. The configured premium/Amex deltas are
test placeholders until verified.

Issue #478 also adds BNPL (Klarna/Clearpay) pass-through: merchant opt-in, off by
default, invoices £1,000+ only, explicit `payment_method_types` per checkout so BNPL
is never enabled globally in Stripe, and merchant-borne fees (Klarna 5.49% + 35p,
Clearpay 6.50% + 30p). BNPL volume is excluded from the card-tier rolling volume and
BNPL fees are non-refundable on refunds. Live BNPL is gated by `BNPL_LIVE_ENABLED`
and remains disabled by default. See `docs/payments-model.md`.

`APP_PUBLIC_URL` is the back-office origin only — never used for
customer-facing links. The public URL surface resolves on
mytradeportal.co.uk via dedicated knobs: `PUBLIC_DOCS_BASE_URL` (quote/
invoice token pages and the Stripe bounce page), `PASSWORD_RESET_BASE_URL`
(`/reset-password`, `/accept-invite`), portal magic links on
`{slug}.PORTAL_BASE_DOMAIN`, and `CALENDAR_FEED_BASE_URL` (webcal/.ics feed
links — production uses `https://api.mytradeportal.co.uk`; empty falls back to
the request origin). Apple Calendar subscription still requires physical-device
verification under issues #36/#181.

### Xero accounting and live job margins (issue #24)

Xero is the P0 two-way provider for contacts, sales invoices, payments and
ACCPAY wholesaler bills. `app/accounting/xero_sync.py` pulls before pushing,
adopts existing records by remote ID/reference/natural key, persists
payload-specific mutation keys for safe retries and marks simultaneous edits as
conflicts for an explicit local/remote decision. Xero payment accounts are
selected per tenant; no bank code is assumed. `POST /webhooks/xero` verifies
raw-body HMAC-SHA256 and durably deduplicates event IDs, while
`app/accounting/tasks.py` reconciles every connected organisation every five
minutes by default. OAuth bearer credentials are encrypted and stripped from
provider metadata.

Itemised wholesaler invoices feed live ex-VAT job margins whether entered in the
mobile job-costing screen or imported from Xero. Unallocated bills are assigned
from Accounting → Wholesaler invoices. `/accounting/margins` supports job-status
and creation-date filters, and `/accounting/margins.csv` exports the same rows.
QuickBooks retains its outbound adapter until its two-way rollout; Sage follows
the same provider contract. Live Xero OAuth, webhook and synthetic-organisation
verification remain launch gates under #24/#528.

### Tenant branding logo and offboarding (issues #232/#244)

Staff upload the tenant logo via `POST /tenants/me/logo` (multipart,
type/size validated, stored in MinIO under `tenants/{id}/branding/`;
`DELETE /tenants/me/logo` removes it). It is served unauthenticated at
`GET /businesses/{slug}/logo` and `settings.logo_url` carries the absolute
URL (built on `PUBLIC_API_BASE_URL` when set) so portal/landing pages render
it as a plain `<img>` src.

Tenant offboarding is self-service for the tenant admin:
`POST /tenants/me/offboard` with a `confirm_slug` body deletes the Stripe
connected account, deactivates all staff/customer accounts, revokes
magic-link/invite/document/reset tokens, deactivates the tenant, and anonymises
PII in place while retaining financial records per `docs/data-retention.md`.
`POST /users/me/delete` provides the same deletion in-app with password
re-authentication, the channel-specific acknowledgements disclosed by
`GET /users/me/deletion-disclosure`, and a fail-open completion email. It requests
cancellation for active Paddle subscriptions; failures leave truthful provider state
plus durable cancellation-pending/provider-error fields while local access is revoked.
App Store subscriptions keep their provider state and require separate client-side
StoreKit/iOS cancellation. `POST /customer/me/delete` provides authenticated customer
self-service deletion with email/password confirmation and retention acknowledgement.
Back-office Paddle cancellation remains conditional on the `paddle_billing` operational
feature flag: while Paddle checkout is disabled, no Paddle call is made and any legacy
live subscription requires separately recorded provider cleanup.

Cross-channel subscription access (#453) is mirrored into the RLS-scoped
`subscription_entitlements` table (one current row per tenant and channel, latest event
per channel wins). `POST /webhooks/paddle` and `POST /webhooks/app-store` ingest Paddle
and App Store Server Notifications V2; `GET /billing/entitlement` derives effective
access from all channel rows and returns each channel's state. The staff paywall,
tenant-status endpoint, plan/seat lookup and feature gates use the latest active
provider entitlement too, so App Store access survives legacy trial expiry and
Pro/Team purchases apply the correct capabilities. Auto-renew OFF remains
active through the Apple expiry date. Apple notifications require the tenant UUID as
StoreKit `appAccountToken`, verify the outer and each nested JWS against its own x5c
chain with PyJWT, and use `APP_STORE_BUNDLE_ID`, `APP_STORE_ENVIRONMENT`,
`APP_STORE_ROOT_CA_PEM`, and `APP_STORE_PRODUCT_PLAN_MAP` in production. The configurable
`APP_STORE_NOTIFICATION_PUBLIC_KEY` is for local/test verification.

### Reminder scheduler and tenant scheduling settings

`services/api/app/scheduler.py` is an in-process asyncio scheduler started from
the FastAPI lifespan (`REMINDER_SCHEDULER_ENABLED` / `REMINDER_TICK_SECONDS` env
vars; first sweep one tick after startup). It emails quote reminders (default 3,
then stop) and invoice reminders (recur until paid) via `app/email.py`, records
each send in the `reminders` table, and notifies staff in-app. Each tick also
sweeps lapsed trials: `app/trial.py::expire_lapsed_trials` flips `trialing`
subscription rows past `trial_ends_at` to `trial_expired` so the stored status
matches what `is_subscription_active` enforces (the same UPDATE runs at deploy
time in `scripts/init_db.py::run_data_migrations` — idempotent data fixes for
existing rows belong there). `app/trial.py::send_pending_trial_expiry_emails`
then emails the active tenant admin a Paddle upgrade link, skipping comped and
inactive tenants. Row locks, durable delivery state and a stable Resend
idempotency key prevent duplicate sends across concurrent ticks and retries. Per-tenant
cadence lives in the tenant `settings` JSONB (`quote_reminders_enabled`,
`quote_reminder_max`, `quote_reminder_interval_days`,
`invoice_reminders_enabled`, `invoice_reminder_interval_days`) and is edited
from the mobile Follow-ups settings screen. Related tenant settings:
`quote_rounding` (0/5/10 — round quote totals up; `rounding_adjustment` column
on quotes/invoices carries the uplift) and `working_day_start` /
`working_day_end` / `working_days` (drive `/appointments/availability`).
Rounding flows through the quote → job → invoice chain by these rules: an
invoice created FROM a quote mirrors the quote's totals exactly (subtotal, VAT,
total, `rounding_adjustment` — never re-rounded, so a quote created before the
setting existed invoices unrounded); a scratch invoice (no quote) is rounded
once at creation; and editing a quote after invoice creation never
retro-changes the invoice. `POST /invoices` resolves the quote from
`job.quote_id` when only `job_id` is sent, so the invoice-from-job flow always
prefills the accepted quote lines (editable before send from the mobile
create-invoice page).
Per-document VAT opt-out (issue #110): `QuoteUpdate` and `InvoiceUpdate` accept
an optional `vat_rate` (a fraction, 0–1) so VAT-registered tenants can drop VAT
to 0 for zero-rated jobs (e.g. new builds), fulfilling the onboarding TaxVatStep
"you'll confirm per quote" promise. The override may only lower or remove VAT —
`vat_rate_within_tenant_limit` in `app/calculations.py` rejects (400) any rate
above the tenant's registered rate; for a non-registered tenant that means any
positive rate. Setting a rate re-runs the create-time totals math: quotes are
re-rounded via `apply_quote_rounding`, invoices keep their fixed creation-time
`rounding_adjustment`. The mobile QuoteEditScreen exposes this as a
"VAT x% / Zero-rated 0%" chip selector, shown only for VAT-registered tenants.
Electrician quote edits are captured as `quote_lines_edited` / `quote_refined`
rows in `events` (before/after snapshots) for AI fine-tuning; export via
`GET /quotes/training-events` or the SQL in that endpoint's docstring.

Deleted from the working tree:

- `services/ocerp` (OpenConstructionERP BoQ engine) — still referenced by the
commented-out block in `.railway/railway.ts`, the commented block in
`docker-compose.yml`, and a dead resource-limits block in
`docker-compose.prod-replica.yml`. The parked 501 BoQ path
(`services/api/app/clients/ocerp.py`) remains intentionally.
- `services/pwa` (old Expo app — replaced by `mobile/`); no config references
remain.
- `evals/` (old top-level golden-dataset evaluation — superseded by
`services/api/evals/`)
- `user-docs/` (Mintlify user docs)

> **Historical context:** most of the original specification, architecture diagram, and
> prior runbooks remain in `docs/archived/` or git history.

---

## Technology stack

### Active front-ends

| Concern | Mobile (`mobile/`) | Web (`web/app/`) |
|---|---|---|
| Framework | React Native 0.86.2 + Expo SDK 57 | React 19 + Vite 7 |
| Language | TypeScript 5 (target ~6.0.3) | TypeScript ~5.9.3 |
| Router | Expo Router v6 (file-based) | React Router v7 |
| Styling | NativeWind v4 (Tailwind CSS 3) | Tailwind CSS 3 + shadcn/ui |
| State | Zustand + TanStack Query | Zustand + TanStack Query |
| Forms | ad-hoc | React Hook Form + Zod |
| Icons | `@expo/vector-icons` | `lucide-react` |
| Charts | — | `recharts` |
| Test E2E | Playwright (drives web build) | Playwright |
| Test unit | Vitest | Vitest + jsdom |

### Active/inherited shared code

- **`packages/shared/ts`** — theme tokens (`colors`, `spacing`, `radii`, `typography`).
Imported by `mobile/` as `@mtp/shared-ts` directly from `src/` (no build step —
Metro/tsc consume the TypeScript source; `dist/` is gitignored, so EAS builds
would fail if the package pointed at built output). `pnpm build` in the package
still emits `dist/` if a compiled artifact is ever needed.
- **`packages/shared/py`** — `mtp_shared` Python package with Pydantic settings,
tenancy, logging, and OCERP contract models. Installed via `pyproject.toml`.

### Infrastructure

The `docker-compose.yml` defines the full local stack, and every application
service it references now has its Dockerfile and source in the tree:

| Container | Image | Port | Purpose |
|---|---|---|---|
| `mtp_postgres` | PostgreSQL 16 | `5432` | Operational database |
| `mtp_redis` | Redis 7 | `6379` | Cache / broker |
| `mtp_qdrant` | Qdrant v1.11.5 | `6333` / `6334` | Vector search |
| `mtp_minio` | MinIO | `9000` / `9001` | Object storage |
| `mtp_mailpit` | Mailpit | `1025` / `8025` | Dev email capture |
| `mtp_api` | FastAPI (`services/api/Dockerfile`) | `8000` | Backend API |
| `mtp_web` | Vite dev server | `3000` | Back-office SPA |
| `mtp_admin` | Django (`services/admin/Dockerfile`) | `8001` | Admin back-office |
| `mtp_data_pipeline` | Python scraper (`services/data-pipeline/Dockerfile`) | — | Catalogue ingestion |

Only the commented-out `ocerp` block references a service that no longer exists.

### Observability tooling

An opt-in compose profile `observability` adds local BI/tracing without
bloating the default stack — `docker compose up` stays lean; start it with
`docker compose --profile observability up -d`:

- **Metabase** (`metabase/metabase:latest`, http://localhost:3001) — BI
  dashboards over the operational database. Its metadata store is a dedicated
  `metabase` database (`MB_DB_DBNAME`, owned by the BI role — its Liquibase
  migrations ALTER tables by name and clash with the app schema, so it must
  never point at the application database). App data is queried via the
  dedicated read-only **`mtp_metabase`** role created by `scripts/init_db.py`
  (`BYPASSRLS` + `SELECT`-only, because RLS is `FORCE`d on every tenant table;
  password from `METABASE_DB_PASSWORD`, dev-only default) — add the app
  database as a data source in the Metabase UI with that role.
- **Langfuse** (`langfuse/langfuse:2`, http://localhost:3002) with its own
  `langfuse-postgres` (host port 5440) and `clickhouse` (host ports 8124/9003
  — 8123/9000 clash with MinIO). Named volumes `langfuse_postgres_data` and
  `clickhouse_data`. API-side emission is guarded and off unless
  `LANGFUSE_PUBLIC_KEY`/`LANGFUSE_SECRET_KEY` are set.
- **New Relic APM** — the Python services run under `newrelic-admin` when
  `NEW_RELIC_LICENSE_KEY` is set. Each service has a distinct app name
  (`mytradeportal-api`, `mytradeportal-admin`, `mytradeportal-data-pipeline`)
  and its own `newrelic.ini` with defense-in-depth PII redaction
  (`strip_exception_messages.enabled`, `transaction_tracer.record_sql = obfuscated`,
  `attributes.exclude = request.parameters.*`). Structured logs from all three
  services pass through `mtp_shared.redaction.redact_sensitive_processor`, which
  scrubs credentials, tokens, emails, phone numbers and card numbers.
  Deployment markers are recorded automatically on API and data-pipeline startup,
  and via the Django `record_newrelic_deployment` management command for admin,
  when `NEW_RELIC_API_KEY` is configured (#26).

Product analytics go through `app/analytics.py::track` (writes `analytics.*`
rows to the existing `events` table, fail-open, with an optional PostHog
passthrough when `POSTHOG_API_KEY` is set). Server-side events cover tenant and
customer signup/login, AI drafts, quotes, jobs, appointments, invoices, public
document views and payment outcomes. Authenticated mobile/web/portal clients
send batched screen/action/error/performance/session events to
`POST /analytics/events`; secure public document pages use the token-scoped
`POST /public/{kind}/{token}/analytics`. Client payloads are allow-listed and
routes/ids are normalised — no credentials, access tokens, free-text customer
content or raw error messages. Anonymous calculator events use
`POST /analytics/marketing-events` and the non-tenant `marketing_events` table;
only allow-listed event names and scalar comparison metrics are stored, never IP
addresses or free-text customer content. Platform staff can read cross-tenant
funnels, DAU/sessions, screens, actions, errors, client performance and
per-organisation activation via `GET /staff/ops/product-analytics`, with raw-event
drill-down at `GET /staff/ops/product-events` (both gated by
`PLATFORM_STAFF_EMAILS`).

### Deployment target

- **Railway** via Infrastructure as Code in `.railway/railway.ts`.
- The IaC provisions `postgres`, `redis`, `qdrant`, `minio` plus the `api`, `web`,
`admin`, and `data-pipeline` services from this repo (`ocerp` is commented out),
which matches the current working tree.

---

## Project structure

```
mytradeportal/
├── AGENTS.md                 # This file
├── .env.example              # Environment variable template
├── .editorconfig             # 2-space default, 4-space Python
├── .gitignore
├── package.json              # Root workspace: Supabase CLI scripts only
├── pnpm-workspace.yaml       # Workspace globs + pnpm overrides/audit allow-list
├── pnpm-lock.yaml
├── pyproject.toml            # Root Python packaging + ruff/mypy/pytest config
├── docker-compose.yml        # Local stack (all referenced app services present)
├── conftest.py               # pytest path setup
│
├── .github/workflows/        # CI/CD
│   ├── ci.yml                # Python + mobile gates, schema-sync, Railway deploy on main
│   ├── pr-verify.yml         # PR preview env (Railway fork) smoke + dependency audit gate
│   ├── staging-e2e.yml       # Staging E2E suites (incl. signed-sandbox Paddle webhooks)
│   └── security-audit.yml    # Weekly cron + manual-dispatch security audit
│
├── .railway/
│   ├── railway.ts            # IaC for legacy Railway services
│   └── package.json          # IaC runner deps
│
├── mobile/                   # Active React Native + Expo iOS app
│   ├── app/                  # Expo Router routes
│   │   ├── (trade)/          # Tradesperson route group
│   │   ├── (customer)/       # Customer route group
│   │   ├── onboarding/         # Business onboarding
│   │   ├── _layout.tsx
│   │   ├── index.tsx
│   │   ├── trade-login.tsx
│   │   └── customer-login.tsx
│   ├── src/
│   │   ├── api/              # API clients (auth, onboarding, quotes, jobs, ...)
│   │   ├── components/
│   │   │   ├── navigation/   # Bottom tab bar
│   │   │   ├── onboarding/
│   │   │   ├── trade/
│   │   │   └── ui/           # Themed primitives (Button, Screen, Text, etc.)
│   │   ├── contexts/         # AuthContext wrapper around Zustand
│   │   ├── data/             # Mock businesses, customers, jobs, quotes, etc.
│   │   ├── hooks/            # Reusable hooks
│   │   ├── lib/              # apiClient, queryClient, tokenStorage, case helpers
│   │   ├── navigation/       # Navigation helpers
│   │   ├── screens/          # Screen components
│   │   │   ├── customer/
│   │   │   ├── entry/
│   │   │   ├── onboarding/
│   │   │   └── trade/
│   │   ├── stores/           # Zustand stores (authStore, businessStore)
│   │   ├── theme/            # ThemeProvider (white-label wrapper)
│   │   ├── types/            # Domain TypeScript types
│   │   └── utils/
│   ├── e2e/                  # Playwright connected-mode smoke tests
│   ├── maestro/              # Maestro iOS simulator smoke flows
│   ├── scripts/              # iOS run scripts + demo video pipeline
│   ├── assets/
│   ├── ios/                  # Generated Xcode project (untracked)
│   ├── package.json
│   ├── app.json              # Expo config
│   ├── tailwind.config.js
│   ├── metro.config.js
│   ├── babel.config.js
│   └── tsconfig.json
│
├── packages/
│   └── shared/
│       ├── py/mtp_shared/    # Shared Python package
│       └── ts/               # Shared TypeScript theme tokens
│
├── scripts/                  # Python bootstrap scripts
│   ├── capture-screenshots.mjs # Playwright visual-record sweep into docs/screenshots/
│   ├── cleanup_test_data.py
│   ├── generate-prod-replica-env.sh
│   ├── green-deploy-check.sh
│   ├── init_api.py           # API preDeploy bootstrap wrapper
│   ├── init_db.py            # API schema + RLS + data migrations (single source of truth)
│   ├── prod-replica-up.sh
│   └── wait-for-local-prod.sh
│
├── security/                 # Security test suite (targets live backend)
│   ├── config.py
│   ├── conftest.py
│   ├── agents/
│   └── tests/
│
├── services/
│   ├── api/                  # FastAPI backend
│   │   ├── app/              # Application code (routers, models, rag/, ...)
│   │   ├── evals/            # AI quote golden-set eval harness
│   │   ├── tests/            # pytest integration tests
│   │   └── Dockerfile
│   ├── admin/                # Django admin back-office
│   └── data-pipeline/        # Apify/Screwfix cost-item scraper
│
├── supabase/                 # Supabase CLI local config
│   └── config.toml
│
├── web/
│   └── app/                  # Active React back-office SPA
│       ├── src/
│       │   ├── components/
│       │   │   ├── error/
│       │   │   ├── layout/
│       │   │   ├── shared/
│       │   │   └── ui/       # shadcn/ui primitives
│       │   ├── hooks/
│       │   ├── lib/
│       │   │   ├── api/      # API clients and TanStack Query hooks
│       │   │   ├── auth/
│       │   │   └── mock/     # Mock data and MSW-style handlers
│       │   ├── pages/          # Route pages
│       │   ├── stores/
│       │   ├── test/           # Test utilities
│       │   └── types/
│       ├── e2e/                # Playwright specs
│       ├── playwright/           # Auth fixtures
│       ├── public/
│       ├── dist/               # Built static assets (committed)
│       ├── package.json
│       ├── Dockerfile
│       ├── nginx.conf
│       └── playwright*.config.ts
│
├── docs/                     # Active documentation
│   ├── user-journeys.md      # Implemented user journeys map (per persona → screens + API)
│   ├── prd-beta.md           # Beta scope PRD (historical spec — see banner)
│   ├── beta-test-plan.md     # October-cohort verification map (historical)
│   ├── go-live-runbook.md    # Deploy/runbook for go-live and redeploys
│   ├── testing-accounts.md   # Seeded demo estate + logins
│   ├── payments-model.md     # Money-flow description (Stripe Connect + Paddle)
│   ├── data-retention.md     # Retention schedule + offboarding behaviour
│   ├── ci-hard-rules.md      # CI invariants (no live LLM/Paddle, schema-sync)
│   ├── soc2-controls.md      # SOC2 controls catalogue
│   ├── runbooks/             # Alert runbooks
│   └── archived/             # Legacy documentation moved here
```

---

## Build, test and run commands

### Workspace setup

```bash
# Install all workspace dependencies (mobile, web/app, shared/ts, root)
pnpm install
```

The root `.npmrc` pins `node-linker=hoisted` — Expo's recommended pnpm layout.
Metro and Babel resolve presets/plugins by walking up from `mobile/`, which
breaks under pnpm's default isolated linker (EAS's Xcode bundling phase fails
with `Cannot find module 'babel-preset-expo'` → `'transformFile' undefined`).
Because of this, babel packages used by `mobile/babel.config.js` must be
declared in `mobile/package.json` (e.g. `babel-preset-expo`).

### Mobile app (`mobile/`)

> **Note:** the app was moved from `services/pwa` to `mobile/`; the shell scripts
> inside `mobile/` now resolve their paths from the new location.

```bash
cd mobile

# Start the Expo dev server (dev-client mode — there is no Expo Go)
pnpm start

# Run on iOS Simulator (macOS + Xcode required)
pnpm ios

# Type check
pnpm lint

# Unit tests
pnpm test:unit

# Install Playwright browsers for E2E
pnpm e2e:install

# Run connected-mode E2E against a live backend
pnpm test:e2e
```

Distribution via EAS (profiles in `mobile/eas.json`):

EAS iOS builds are deliberately conservative (issue #633). `.github/workflows/mobile-build.yml`
runs the mobile quality gates and then builds/submits via EAS only on:

- `workflow_dispatch` (manual) — choose `preview`, `staging` or `production`.
- `workflow_call` — reusable hook for #635 (EAS cloud simulators) and future callers.
- Tag pushes: `rc*`/`v*` build `production` and auto-submit to TestFlight;
  `staging-candidate*` builds `staging` and auto-submits to TestFlight.
- A weekly Monday 03:00 UTC scheduled run that builds `staging` to keep
  TestFlight visibility for functional UI journeys.

Ordinary pushes to `main` no longer trigger EAS builds, and docs/tests-only
changes never start this workflow. The EAS step is skipped gracefully when
`EXPO_TOKEN` is absent. The `staging` profile points the app at
`https://api-staging-402432f9.up.railway.app` and submits to TestFlight. Manual
builds and submissions remain available:

```bash
# Production build → TestFlight
npx eas-cli build --platform ios --profile production
npx eas-cli submit --platform ios --profile production

# Staging build → TestFlight (points at staging API, displays as
# "My Trade Portal Staging" on the home screen)
npx eas-cli build --platform ios --profile staging
npx eas-cli submit --platform ios --profile staging

# Dev-client build for the simulator / QA device
npx eas-cli build --platform ios --profile development-simulator   # simulator
npx eas-cli build --platform ios --profile preview                 # device QA (internal)

# OTA hot fix (JS-only; no store resubmission)
npx eas-cli update --branch production --message "fix: ..."

# Quota-free local build (macOS + Xcode + fastlane; EAS runs the build on your
# machine via fastlane and prints the .ipa path — no EAS build minutes used)
npx eas-cli build --platform ios --profile production --local
npx eas-cli submit --platform ios --path <path-to>.ipa
```

Runtime modes:

- **Connected + offline field mode** — set `EXPO_PUBLIC_API_BASE_URL=http://localhost:8000`.
The app calls the real FastAPI backend and stores the bearer token in iOS Keychain via
`expo-secure-store`. Recently loaded jobs and job details are cached per tenant/user;
job edits queue locally and replay in order after reconnection. AI, payments, uploads
and account/security changes remain online-only. (The old in-app demo/mock-data mode was removed; the
`owner@demo.trade` / `demo123` accounts are real users seeded into the dev/e2e
backend, not client-side mocks.)
- **White-label** — set `EXPO_PUBLIC_BUSINESS_SLUG=<slug>` to fetch a tenant's public
config on launch.

### Web back-office (`web/app/`)

```bash
cd web/app

# Install dependencies
pnpm install

# Start Vite dev server
pnpm dev

# Type check + lint
pnpm lint

# Unit tests (Vitest)
pnpm test

# Build production bundle
pnpm build

# E2E tests against the Docker stack
pnpm test:e2e
```

### Shared TypeScript (`packages/shared/ts`)

```bash
cd packages/shared/ts
pnpm install
pnpm build      # compile src/ into dist/
pnpm dev        # watch mode
```

### Python (`services/api`, `services/data-pipeline`, `packages/shared/py`)

The Python virtual environment at `.venv` is present and the root package is
installed in editable mode.

```bash
source .venv/bin/activate

# Lint / format / type check
ruff check .
ruff format .
mypy services/api packages/shared/py

# API tests (require local Postgres: docker compose up -d postgres)
cd services/api && python -m pytest tests -q

# Offline eval-harness tests (fixtures only, marked `evals`)
cd services/api && python -m pytest tests/test_evals.py -q

# AI quote golden-set eval harness (offline by default; --live calls the LLM)
cd services/api && python -m evals.run_evals [--live] [--threshold 70]

pytest security/tests -v                  # subset that does not need services/api
```

### Local infrastructure

The whole stack builds and runs locally:

```bash
docker compose up -d postgres redis qdrant minio mailpit   # data infra only
docker compose up -d                                       # full stack
```

The `api`, `admin`, and `data-pipeline` services build from
`services/*/Dockerfile`; only the commented-out `ocerp` block cannot build.

---

## Code style guidelines

### General

- EditorConfig: `utf-8`, `lf`, 2-space indentation for most files, 4-space for
Python, 2-space for YAML.
- Keep comments and docstrings in English.
- Prefer small, incremental changes. The repository is in flux, so avoid large
refactors of deleted/legacy code.

### TypeScript / React

- Functional components and hooks.
- Server state via **TanStack Query**, client state via **Zustand**.
- Tailwind utility classes; use `cn()` from `clsx` + `tailwind-merge` where
available.
- API boundary: `web/app` uses `humps` to convert `camelCase` ↔ `snake_case`.
- Mobile app uses `snakeizeKeys`/`camelizeKeys` helpers in `mobile/src/lib/case.ts`.

### Mobile conventions

- `app/` — Expo Router file-based routes. Route groups: `(trade)`, `(customer)`,
`onboarding`.
- `src/screens/` — screen components grouped by audience (`trade/`, `customer/`,
`onboarding/`, `entry/`).
- `src/components/ui/` — themed primitives (`Button`, `Text`, `Screen`, `Header`,
`CodeInput`, etc.).
- `src/stores/` — Zustand stores (`authStore`, `businessStore`).
- `src/contexts/AuthContext.tsx` — compatibility wrapper that exposes the legacy
`useAuth()` hook backed by Zustand.
- Light mode only at launch; dark mode is post-MVP.
- Use shared theme tokens (`@mtp/shared-ts`) for colors, spacing, and typography.

### Python

- Python 3.11+; type hints everywhere.
- Formatting and linting by **ruff** (`target-version = "py311"`, line length 100,
double quotes, spaces).
- Static checking by **mypy** in strict mode.

---

## Testing instructions

### `web/app` — Vitest

```bash
cd web/app
pnpm test -- --run
```

Covers pages, components, hooks, API clients, and stores (the count grows
constantly — see `docs/test-coverage.md` for the journey map).

### `web/app` — Playwright E2E

```bash
cd web/app
pnpm exec playwright install chromium
pnpm test:e2e
```

The default config (`playwright.config.ts`) starts the Docker stack and runs the
local E2E suite. Additional configs exist for prod replica, prod smoke, and
video recording.

### `mobile/` — Vitest unit tests

```bash
cd mobile
pnpm test:unit
```

### `mobile/` — Playwright E2E

The mobile E2E suite drives the app as a web build. It is intended to run
against a live backend:

```bash
cd mobile
pnpm e2e:install
pnpm test:e2e
```

### `mobile/` — Maestro smoke E2E

`mobile/maestro/` holds YAML black-box flows for the iOS simulator PR smoke
gate (three spike flows: login, create quote, create invoice). CI runs them in
`.github/workflows/mobile-maestro-smoke.yml` on `macos-latest` after an EAS
iOS simulator build. Validate YAML syntax locally with `pnpm maestro:lint`;
run flows with `maestro test maestro/flows` against a dev-client simulator build.
The seeded API target must run `LLM_PROVIDER_MODE=staging_double` so quote
generation is deterministic, quota-free and safe for PR gates.

### Python tests

The API test suite lives in `services/api/tests/` and runs against a local
Postgres (start it with `docker compose up -d postgres`):

```bash
source .venv/bin/activate
cd services/api
python -m pytest tests -q          # full API suite
python -m pytest tests/test_evals.py -q   # offline eval-harness tests (marker: evals)
```

The root pytest config excludes the `eval` (legacy OCERP) and `security` markers
from default runs; the `evals` marker is offline-safe and runs by default.

### Agentic QA skills

Project skills under `.agents/skills/mtp-qa-*` support interactive, agentic
testing against the running stack (converted from the generic suite in
`skills/testing-sdk/`):

- **`mtp-qa-browser`** — drive Chromium via `npx -y @playwright/cli` against
  `http://demo.localhost:3000` / `:8000`, with login (cookie injection),
  Mailpit magic-link, and visual-review recipes.
- **`mtp-qa-verified-run`** — execute scenarios with mandatory per-step
  evidence: no assertion is `passed` without a quoted line from a snapshot
  read in the same turn; unverifiable steps are recorded `unverified`.
- **`mtp-qa-bug-hunt`** — charter-driven adversarial exploratory testing
  (dead links, state manipulation, boundary/invalid input, styling review,
  console/network errors), findings filed under `reports/bugs/`.
- **`mtp-qa-test-healer`** — classify a failing test as BROKEN TEST vs
  GENUINE BUG only after manually verifying the live app; never weaken a
  test to match broken behaviour.

Run artifacts go to `reports/qa/<runId>/` and bug reports to `reports/bugs/`
(`reports/` is gitignored). The guiding rule for all four: a green result
without quoted, on-disk evidence is not a result.

### Security tests

Security tests are marked with `pytest.mark.security` and are **not** run by
default. They require live target credentials for production/staging runs:

```bash
export SECURITY_API_BASE_URL=https://api-production-XXXX.up.railway.app
export SECURITY_TENANT_SLUG=demo
export SECURITY_ADMIN_EMAIL=admin@example.com
export SECURITY_ADMIN_PASSWORD=...
pytest -m security -v --no-cov
```

The suite also runs against a local/synthetic stack for harness validation.
Set `SECURITY_ENVIRONMENT=local` and point `SECURITY_API_BASE_URL` at a local
API (e.g. `http://localhost:8000`). HTTPS, Secure cookie, setup-token,
weak-password, rate-limiting and security-header assertions are skipped for
local HTTP targets because they are only meaningful against production/staging
configuration. Primary and secondary tenant credentials are still required for
cross-tenant isolation tests; create two test tenants via `POST /tenants`.

---

## Deployment and CI

### GitHub Actions

| Workflow | Status | Notes |
|---|---|---|
| `ci.yml` | Active | Python (ruff/mypy/pytest) + mobile typecheck and unit-test gates, schema-sync job, Railway IaC deploy on push to main; hard rules in `docs/ci-hard-rules.md` |
| `mobile-build.yml` | Active | Conservative EAS iOS builds (issue #633): manual dispatch, reusable `workflow_call`, `rc*`/`v*`/`staging-candidate*` tags, and a weekly `staging` batch schedule; ordinary `main` pushes do not build; `staging` profile points at `https://api-staging-402432f9.up.railway.app`; skips EAS steps when `EXPO_TOKEN` is absent |
| `mobile-maestro-smoke.yml` | Active | PR smoke gate + manual dispatch + reusable `workflow_call`; EAS iOS simulator build + Maestro YAML flows on `macos-latest`; skips E2E steps when `EXPO_TOKEN`, `MAESTRO_API_BASE` or `MAESTRO_EAS_PROFILE` are absent |
| `agent-eas-simulator-qa.yml` | Active | Agent-invokable EAS cloud-simulator QA (issue #635): `workflow_dispatch` only, uses `staging-simulator` profile, calls `mobile-maestro-smoke.yml`; `flow_filter` input for single-journey runs; concurrency cancels superseded runs |
| `pr-verify.yml` | Active | Spins up a Railway PR preview env and smokes it (health, landing token pages, quote-request submit); `pnpm audit --audit-level=high` is a hard gate here |
| `staging-e2e.yml` | Active | Staging E2E suites; the write suite signs Paddle webhook payloads locally with the sandbox secret — never calls the live Paddle API |
| `security-audit.yml` | Weekly cron + manual | Runs the security suite against live backend |

### Railway IaC

`.railway/railway.ts` declares the Railway stack (`postgres`, `redis`, `qdrant`,
`minio`, plus `api`, `web`, `admin`, and `data-pipeline` built from this repo;
`ocerp` is commented out). It matches the current working tree.

Source of truth for environment variables:

- **IaC-owned values** — hardcoded in `railway.ts` (e.g. `ENVIRONMENT`, `PORT`,
  `EMBEDDING_MODEL`, `LLM_MODEL` routing, `ALLOWED_ORIGINS`, branded public URLs,
  `XERO_REDIRECT_URI`, `ACCOUNTING_SYNC_ENABLED`). These are environment-agnostic
  or intentionally environment-derived constants.
- **UI-owned values** — set once in the Railway dashboard and referenced in
  `railway.ts` with `preserve()`: all secrets/API keys, Paddle keys/webhook
  secret/client token/price IDs, Stripe Connect keys, Xero OAuth/webhook secrets,
  OVHcloud AI vision credentials (`LLM_VISION_*`), App Store notification keys,
  Django superuser credentials, `APP_ROLE_PASSWORD`, `NEW_RELIC_LICENSE_KEY`,
  `METABASE_DB_PASSWORD`, and tunable portal/AI-overage settings. `preserve()`
  ensures an apply never overwrites or deletes them.
- **Environment-derived** — `PADDLE_SANDBOX` and `VITE_PADDLE_ENV` are computed
  from `RAILWAY_ENVIRONMENT` so production uses live Paddle (`false` /
  `production`) and every other environment stays sandbox (`true` / `sandbox`).

`services/api/tests/test_staging_config.py` guards these rules: no duplicate env
var declarations, all UI-managed vars use `preserve()`, and the Paddle flags are
environment-aware.

---

## Security considerations

- **Secrets**: never commit API keys, database URLs, or payment/webhook
credentials. Use `.env` files (ignored by git) or a secrets manager.
- **Auth tokens**: the mobile app stores bearer tokens in `expo-secure-store`
(iOS Keychain). The web app uses cookie-based sessions.
- **Tenant header**: the web API client injects `X-Tenant-ID` on every request and
logs out on a tenant-mismatch 403.
- **Security suite**: `security/` contains read-only/code-analysis tests and an
agentic penetration-test orchestrator. It is safe to run but requires live target
credentials.
- **Dependency audits** (also run by the `dependency-audit` job in
`pr-verify.yml` — `pnpm audit` is a hard high/critical gate there, `pip-audit`
is report-only because it has no severity filter and some advisories against
our tree, e.g. ecdsa CVE-2024-23342, have no fixed release):

```bash
# Python (no severity filter; review output for high/critical)
pip-audit --desc

# Node (fails on high/critical; the only accepted advisories are the
# documented GHSA IDs in auditConfig.ignoreGhsas in pnpm-workspace.yaml)
pnpm audit --audit-level=high
```

Transitive Node packages with fixable advisories are pinned to patched
releases via `overrides` in `pnpm-workspace.yaml` — add new ones there rather
than bumping direct dependencies that aren't actually vulnerable.

---

## Environment variables

Key variables (see `.env.example` for the full template):

- `ENVIRONMENT`, `LOG_LEVEL`
- `DATABASE_URL`, `REDIS_URL`, `QDRANT_URL`
- `MINIO_ENDPOINT`, `MINIO_USE_SSL`, `MINIO_ACCESS_KEY`, `MINIO_SECRET_KEY`, `MINIO_BUCKET`
- `AUTH_SECRET_KEY`, `AUTH_COOKIE_SECURE`
- `OPENAI_API_KEY`, `LLM_MODEL`, `LLM_API_BASE`, `LLM_API_KEY`, `LLM_TEMPERATURE`,
  `LLM_TIMEOUT_SECONDS`
- `LLM_REFINE_MODEL`, `LLM_FOLLOWUP_MODEL` (+ per-route timeout/retry knobs),
  `LLM_VISION_MODEL`, `INTAKE_TRIAGE_MODEL` — fast/vision model routes (empty
  inherits `LLM_MODEL`)
- `LLM_REASONING_EFFORT`, `LLM_CHAT_REASONING_EFFORT`,
  `LLM_EXTRACTION_REASONING_EFFORT`, `LLM_VISION_REASONING_EFFORT` — explicit K3
  reasoning budgets; `LLM_VISION_API_BASE`, `LLM_VISION_API_KEY` and
  `LLM_VISION_PROCESSING_REGION=uk_eu` control the separate photo route
- `EMBEDDING_MODEL`, `EMBEDDING_API_BASE`, `EMBEDDING_API_KEY`
- `STRIPE_SECRET_KEY`, `STRIPE_WEBHOOK_SECRET`, `STRIPE_CONNECT_CLIENT_ID`,
  `STRIPE_PUBLISHABLE_KEY` — tradesperson receivables (Connect Express);
  `PAYMENT_MARGIN_ENABLED`, `PAYMENT_MARGIN_TEST_MODE_ENABLED`,
  `PAYMENT_MARGIN_LIVE_ENABLED`, `STRIPE_PREMIUM_CARD_DELTA_PERCENT` and
  `STRIPE_AMEX_CARD_DELTA_PERCENT` control the gated margin schedule and test-only
  card-cost adjustments (live fees default off); `BNPL_ENABLED`,
  `BNPL_TEST_MODE_ENABLED`, `BNPL_LIVE_ENABLED` gate BNPL (Klarna/Clearpay)
  payment methods and live enablement (live default off)
- `AI_FAIR_USE_MONTHLY_THRESHOLD` (Sole Trader default 500),
  `AI_FAIR_USE_MONTHLY_THRESHOLD_PRO` (Pro default 750) and
  `AI_FAIR_USE_MONTHLY_THRESHOLD_TEAM` (Team default 1,500) are soft review
  points; `AI_BURST_LIMIT_PER_HOUR` remains the independent burst guard
- `AI_OVERAGE_BILLING_ENABLED` (default false),
  `AI_OVERAGE_BLOCK_250_GBP` (default £10.00),
  `AI_OVERAGE_BLOCK_100_GBP` (default £5.00), `AI_OVERAGE_MONTHLY_CAP_GBP` and
  `AI_OVERAGE_WARNING_ENABLED` gate optional Paddle billing for AI usage above
  the fair-use threshold; both `PADDLE_PRICE_ID_AI_OVERAGE` (250-action block)
  and `PADDLE_PRICE_ID_AI_OVERAGE_100` (100-action block) must be configured
  before any live charge can be created
- `XERO_CLIENT_ID`, `XERO_CLIENT_SECRET`, `XERO_WEBHOOK_KEY`,
  `ACCOUNTING_TOKEN_ENCRYPTION_KEY`, `ACCOUNTING_SYNC_ENABLED`,
  `ACCOUNTING_SYNC_TICK_SECONDS` — Xero two-way sync and reconciliation
- `paddle_billing` Railway Signal — operational Paddle checkout kill switch;
  it does not bypass trial or subscription enforcement. `PADDLE_API_KEY`,
  `PADDLE_WEBHOOK_SECRET`, `PADDLE_CLIENT_TOKEN`, `PADDLE_SANDBOX`, and
  `PADDLE_PRICE_ID_*` configure the reviewed web checkout catalogue
  (the Railway IaC sets `PADDLE_SANDBOX=false` in production and `true`
  in staging; `VITE_PADDLE_ENV` follows the same environment)
- `SMSWORKS_API_TOKEN`, `SMSWORKS_FROM_NUMBER`, `SMSWORKS_DELIVERY_REPORT_URL`,
  `SMSWORKS_WEBHOOK_USERNAME`, `SMSWORKS_WEBHOOK_PASSWORD` — SMS appointment
  reminders + inbound webhook
- `RESEND_API_KEY`, `RESEND_FROM_EMAIL`, `RESEND_NO_REPLY_EMAIL`,
  `RESEND_WEBHOOK_SECRET` — transactional email + bounce/failure alerts
- New Relic: `NEW_RELIC_LICENSE_KEY` enables APM; `NEW_RELIC_APP_NAME`
  (per-service: `mytradeportal-api`, `mytradeportal-admin`, `mytradeportal-data-pipeline`)
  is set in IaC; `NEW_RELIC_API_KEY` (user API key) and optional
  `NEW_RELIC_API_BASE_URL` drive deployment markers (#26)
- Public URL knobs: `APP_PUBLIC_URL` (back-office origin only),
  `PUBLIC_DOCS_BASE_URL`, `PASSWORD_RESET_BASE_URL`, `PORTAL_BASE_DOMAIN`,
  `CALENDAR_FEED_BASE_URL`, `PUBLIC_API_BASE_URL`
- `INVITE_TOKEN_TTL_DAYS`, `APP_STORE_URL` — staff team invites
- `VITE_API_BASE_URL` — web app backend URL
- `EXPO_PUBLIC_API_BASE_URL` — mobile backend URL (required; there is no offline demo mode)
- `EXPO_PUBLIC_BUSINESS_SLUG` — white-label target business
- `EXPO_PUBLIC_SETUP_TOKEN` — tenant bootstrap token

---

## Known issues and follow-up

1. **Calendar feed branded domain (issue #181) — landed.** The branded API
domain `api.mytradeportal.co.uk` is attached and serving
(`/health` → 200, verified 2026-11-19); `CALENDAR_FEED_BASE_URL` is set to it
in IaC and flips on the next `railway config apply` (production previously
carried the generated `api-production-*` origin).
2. **Live-verification residue.** Code-complete but only verifiable against
live providers, tracked in launch issue #454: a real-card payment
against live Stripe keys (go-live gate), live SMS delivery to a real handset
(needs provisioned SMS Works number/keys), and background push delivery on a
physical device (APNs cannot be simulated).
3. **Dead ocerp overlay block.** `docker-compose.prod-replica.yml` carries a
resource-limits block for the deleted `services/ocerp` (the base compose
entry is commented out, so the overlay is inert); remove it when the file is
next touched.
4. **Mobile TypeScript install.** `pnpm install` in the mobile workspace may leave
a broken `typescript` symlink on some machines; a clean `rm -rf mobile/node_modules`
followed by `pnpm install` usually resolves it.

---

## Reference material

- `mobile/AGENTS.md` — mobile-specific conventions.
- `mobile/README.md` — setup, run, and EAS build/submit instructions for the iOS app.
- `web/app/README.md` — Vite template README.
- `security/README.md` — security test suite documentation.
- `docs/user-journeys.md` — implemented user journeys per persona, mapped to
  screens and API endpoints, with evidence status.
- GitHub issue #454 — current GA launch scope, evidence rules and release gates,
  and go/no-go authority.
- `docs/prd-beta.md` — Beta scope PRD (historical spec; see the status banner).
- `docs/beta-test-plan.md` — historical cohort verification map; use #454 for GA.
- `docs/go-live-runbook.md` — deploy order, production env wiring, rollback.
- `docs/testing-accounts.md` — seeded demo estate, logins, manual test flows.
- `docs/payments-model.md` — how money moves (Stripe Connect + Paddle + Apple IAP).
- `docs/data-retention.md` — retention schedule and tenant offboarding behaviour.
- `docs/ci-hard-rules.md` — CI invariants.
- `docs/runbooks/alerts.md` — alert runbooks.
- `docs/electrician-app-rn-stack-report.md` — React Native stack report.
- `docs/soc2-controls.md` — SOC2 controls catalogue.
- `docs/archived/` — legacy product specs, runbooks, and compliance docs.

---

*End of AGENTS.md*
