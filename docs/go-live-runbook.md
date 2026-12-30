# Go-Live Runbook — My Trade Portal GA

Audience: whoever drives the deployment on go-live morning. Every step is
copy-pasteable. Local prerequisites: Docker Desktop, pnpm, the repo `.venv`.

For the Stripe payments launch gate (issue #44), run the dedicated checklist:
`docs/runbooks/go-live-checklist.md`.
Current scope and release authority are in GitHub issue #454 and its launch
children. The release remains **no-go** until its gates pass. This runbook does
not authorise a release or replace live/device evidence.

---

## 1. What is shipping

- **Mobile iOS app** (`mobile/`) — trade + customer flows, AI quote intake,
  AI lead-triage chat, team invites + assignment on multi-seat plans, and
  Stripe Connect onboarding after its live gates pass.
- **Landing site and tenant portal** (`web/landing/new design/app`) — marketing,
  public intake, secure quote/invoice/payment pages, and customer portal.
- **Web back-office** (`web/app`) — available code, but its Railway deployment
  is parked and it is not a required GA surface.
- **Certificates:** Pro/Team include AI-assisted BS 7671:2018+A4:2026 EICR
  drafts, C1/C2 remedial quotes and reviewed A4 issue under #49. AI never
  establishes compliance or auto-issues/sends. Qualified template/device review
  remains a release gate. Offline launch support is limited to cached recent
  jobs and queued job edits; AI, payments, uploads and account/security changes
  require connectivity.
- **Accounting and job margins:** Xero two-way sync covers contacts, sales
  invoices, payments and itemised wholesaler bills under #24. Stable mutation
  keys, remote-ID mappings, replay-safe signed webhooks, scheduled reconciliation
  and explicit conflict choices protect against duplicate entries. Mobile job
  costs, ex-VAT margins, allocation, filtered reports and CSV export work with
  manual bills too. Live Xero organisation verification remains a release gate.
- **API** (`services/api`) — FastAPI, RLS-enforced multi-tenancy, structured
  JSON logs on stdout (request IDs, LLM call metrics), `/health` + `/ready`,
  the reminder scheduler (email quote/invoice chasers + SMS Works SMS appointment
  reminders), and dispatch guardrails on every assignment path.
- **AI features** — Quote Agent (guide-priced drafts from free text, catalogue
  grounding via Qdrant when embedding keys are configured, confidence +
  warnings + assumptions surfaced in both apps, edit-feedback instrumentation)
  and Lead Triage Agent (see loop below).
- **The customer quote loop (WOW path)** — on public submission the backend
  instantly acknowledges, then in the background: drafts an AI quote
  automatically, opens triage chat that acknowledges the stated problem and
  asks precise layperson questions (with multiple-choice quick-replies),
  extracts stated facts into the request, re-drafts the quote when the triage
  closes, and always ends in a clear closure: confident → "quote sent once
  reviewed"; unconfident after the final turn → "the electrician will call" +
  the lead is flagged **Requires callback** with AI-suggested call questions
  for the electrician, captured details, and a tap-to-call button.
- **Admin** (`services/admin`) — Django back-office.
- **Approved legal surfaces** — `/terms`, `/privacy`, `/dpa` and `/subprocessors` are live after PR #531; company/contact details and signup/footer links are included. Tenant-portal legal verification still requires a valid review tenant.
- **Price comparison** — the web hero rotates between the AI demo and a compact calculator, with another compact calculator beside pricing and the full sourced comparison below.

Deliberately NOT in this release (follow-up scope): voice-to-quote, voice-to-EICR,
OCERP/BoQ (endpoints return 501), dashboard voice analytics, demand
forecasting. No UI path leads to any of these.

## 2. Environment variables to wire (production)

| Variable | Value / source | Service |
|---|---|---|
| `LLM_API_BASE` | `https://api.moonshot.ai/v1` | api |
| `LLM_API_KEY` | prod Kimi key (from 1Password) | api |
| `LLM_MODEL` | `openai/kimi-k3.1-pro` for flagship quote/certificate work; K2 is not a launch dependency | api |
| `LLM_TEMPERATURE` | leave UNSET/empty for kimi-k* — they 400 on any custom temperature (the code now also omits it automatically for `kimi-k*` models) | api |
| `LLM_TIMEOUT_SECONDS` | `180` — a full quote JSON from Kimi takes 60–120s; the 45s default times out mid-generation | api |
| `LLM_FOLLOWUP_MODEL` / `LLM_REFINE_MODEL` / `INTAKE_TRIAGE_MODEL` | `openai/kimi-k3.2-flash` for chat, extraction and constrained refinement, with explicit low reasoning | api |
| `LLM_REASONING_EFFORT` / `LLM_VISION_REASONING_EFFORT` | `high` for flagship/visual work; routine chat/extraction use `LLM_*_REASONING_EFFORT=low` | api |
| `LLM_VISION_API_BASE` / `LLM_VISION_API_KEY` / `LLM_VISION_PROCESSING_REGION` | Separate non-Moonshot UK/EEA open-weight vision endpoint and `uk_eu`. Empty/unconfirmed blocks customer-photo AI calls | api |
| `LLM_VISION_MODEL` | only if `LLM_MODEL` cannot take image input; powers photo captioning on AI quotes | api |
| `EMBEDDING_MODEL` / `EMBEDDING_API_KEY` / `EMBEDDING_API_BASE` | OpenAI text-embedding-3-small key — enables catalogue grounding; without it quotes are guide-priced only (`retrieval_status: skipped_no_key`) | api |
| `AUTH_SECRET_KEY` | generate: `openssl rand -hex 32` — **not** the dev default | api, admin |
| `ALLOWED_ORIGINS` | `https://<web-domain>` (no wildcard) | api |
| `DATABASE_URL` / `REDIS_URL` / `QDRANT_URL` | Railway reference vars | api |
| `MINIO_*` | Railway reference vars | api |
| `STRIPE_SECRET_KEY` / `STRIPE_WEBHOOK_SECRET` / `STRIPE_CONNECT_CLIENT_ID` / `STRIPE_PUBLISHABLE_KEY` | prod Stripe dashboard — customer→tradesperson card payments (Connect Express) | api |
| `SMSWORKS_API_TOKEN` (required) + optional `SMSWORKS_FROM_NUMBER` | SMS Works account JWT — tenant-name sender IDs; numeric sender only for reply-capable setups; unset degrades reminders to email/push | api |
| `SMSWORKS_DELIVERY_REPORT_URL` / `SMSWORKS_WEBHOOK_USERNAME` / `SMSWORKS_WEBHOOK_PASSWORD` | Delivery-report callback and optional Basic credentials for `POST /webhooks/smsworks`; partial Basic config returns 503 | api |
| `RESEND_FROM_EMAIL` / `RESEND_NO_REPLY_EMAIL` / `RESEND_WEBHOOK_SECRET` | see `docs/resend-config.md` — branded quotes@ sender, platform no-reply sender, bounce/failure webhook | api |
| `PUBLIC_DOCS_BASE_URL` / `PASSWORD_RESET_BASE_URL` | `https://www.mytradeportal.co.uk` — public token pages, Stripe bounce page, emailed reset/invite links | api |
| `CALENDAR_FEED_BASE_URL` | `https://api.mytradeportal.co.uk`; verify Apple Calendar subscription on device (#36/#181) | api |
| `paddle_billing` Railway Signal | Operational Paddle checkout switch. Enable only after #459 catalogue and sandbox acceptance; trial/subscription enforcement remains active in either state | api |
| Paddle keys / webhook secret / `PADDLE_PRICE_ID_*` | Production values for the reviewed £39/£59/£119 flat per-business catalogue; annual = 10x monthly. Sandbox setup steps are in `docs/runbooks/paddle-sandbox-setup.md` | api |
| `XERO_CLIENT_ID` / `XERO_CLIENT_SECRET` / `XERO_WEBHOOK_KEY` | Xero developer app and webhook subscription; enter only in Railway | api |
| `XERO_REDIRECT_URI` | `https://api.mytradeportal.co.uk/accounting/xero/callback` | api |
| `ACCOUNTING_TOKEN_ENCRYPTION_KEY` | Independent production token-encryption key; required before connecting Xero | api |
| `ACCOUNTING_SYNC_ENABLED` / `ACCOUNTING_SYNC_TICK_SECONDS` | `true` / `300` for scheduled reconciliation alongside webhooks | api |
| `APP_STORE_URL` / `VITE_APP_STORE_URL` | `https://apps.apple.com/gb/app/id6809771299` | api, landing |
| `VITE_API_BASE_URL` | `https://<api-domain>` (build arg) | web |
| `EXPO_PUBLIC_API_BASE_URL` | `https://<api-domain>` (EAS build) | mobile |
| `PLATFORM_STAFF_EMAILS` | comma-separated founder/ops emails allowed to read cross-tenant AI and product analytics; empty denies everyone | api |
| `POSTHOG_API_KEY` / `POSTHOG_HOST` | optional server-side mirror; product analytics work without a client SDK or key | api |
| `VITE_APP_VERSION` | optional release/version string attached to browser events | web, landing |

Current AI provider gate: production's OpenAI credential expired on 28 December
2026 and blocked both embeddings and public demo generation. Rotation and live
verification are tracked in #532. Do not mark AI demo/quote acceptance complete
until the replacement credential is applied and a synthetic generation succeeds.
Customer-photo analysis is separately gated by #461: first-party Moonshot vision
is blocked. Enable it only after a UK/EEA open-weight provider, its DPA/transfer
terms, sub-processor notice and synthetic device evidence are approved. All K3
routes must show explicit reasoning effort, and a synthetic long-JSON response
must fail with `llm_response_truncated` rather than producing a partial quote.

`settings.validate_production()` fails the API boot fast if dev secrets or
wildcard CORS survive — if the API won't boot, check its logs first.

### Source of truth for Railway variables

| Class | Where set | Examples | IaC behaviour |
|---|---|---|---|
| Infrastructure constants | `railway.ts` | `ENVIRONMENT`, `PORT`, `EMBEDDING_MODEL`, `EMBEDDING_DIMENSIONS`, `LLM_MODEL` routing, `ALLOWED_ORIGINS`, `CALENDAR_FEED_BASE_URL`, `PUBLIC_API_BASE_URL`, `PASSWORD_RESET_BASE_URL`, `XERO_REDIRECT_URI`, `ACCOUNTING_SYNC_ENABLED` | Hardcoded per environment; applied on deploy |
| Secrets and API keys | Railway dashboard | `OPENAI_API_KEY`, `LLM_API_KEY`, `LLM_API_BASE`, `MINIO_ACCESS_KEY`, `MINIO_SECRET_KEY`, `AUTH_SECRET_KEY`, `SETUP_TOKEN`, `RAILWAY_TOKEN`, `RESEND_API_KEY`, `SMSWORKS_API_TOKEN`, `METABASE_DB_PASSWORD`, `APP_ROLE_PASSWORD`, `SECRET_KEY` | Declared as `preserve()` in `railway.ts`; never overwritten or deleted by an apply |
| Paddle checkout | Railway dashboard | `PADDLE_API_KEY`, `PADDLE_WEBHOOK_SECRET`, `PADDLE_CLIENT_TOKEN`, all `PADDLE_PRICE_ID_*`, `PADDLE_PRODUCT_ID_AI_OVERAGE`, AI-overage price/toggle vars | Declared as `preserve()`; price IDs are environment-scoped and must match the Paddle catalogue |
| Stripe Connect | Railway dashboard | `STRIPE_SECRET_KEY`, `STRIPE_CONNECT_CLIENT_ID`, `STRIPE_PUBLISHABLE_KEY`, all Stripe webhook signing secrets | Declared as `preserve()` |
| Xero / QuickBooks | Railway dashboard | `XERO_CLIENT_ID`, `XERO_CLIENT_SECRET`, `XERO_WEBHOOK_KEY`, `ACCOUNTING_TOKEN_ENCRYPTION_KEY`, `QUICKBOOKS_CLIENT_ID`, `QUICKBOOKS_CLIENT_SECRET` | Declared as `preserve()`; redirect URIs are IaC-owned constants |
| OVHcloud photo AI | Railway dashboard | `LLM_VISION_API_BASE`, `LLM_VISION_API_KEY`, `LLM_VISION_PROCESSING_REGION`, `LLM_VISION_MODEL` | Declared as `preserve()`; remains inactive until a UK/EEA endpoint and DPA verification are in place |
| App Store Server Notifications | Railway dashboard | `APP_STORE_ROOT_CA_PEM`, `APP_STORE_NOTIFICATION_PUBLIC_KEY`, `APP_STORE_PRODUCT_PLAN_MAP` | Declared as `preserve()` |
| Portal / AI tunables | Railway dashboard | `PORTAL_MAGIC_TTL_DAYS`, `INTAKE_TRIAGE_MODEL`, `INTAKE_TRIAGE_TIMEOUT_SECONDS`, `GUEST_THREAD_TTL_MINUTES` | Declared as `preserve()`; code defaults apply while unset |
| Paddle environment | Derived by IaC | `PADDLE_SANDBOX` (api), `VITE_PADDLE_ENV` (landing) | Computed from `RAILWAY_ENVIRONMENT`: production = `false` / `production`, all other environments = `true` / `sandbox` |

A `railway config apply` removes undeclared variables, so every UI-managed
variable must be listed in `railway.ts` with `preserve()`. The staging config
script (`scripts/ci/configure_staging.py`) applies only its explicit allow-list
and never touches production secrets. `services/api/tests/test_staging_config.py`
statically verifies these rules.

## 3. Deploy order (Railway)

1. Infra services: `postgres`, `redis`, `qdrant`, `minio` (IaC in
   `.railway/railway.ts`).
2. `api` — its preDeploy runs `scripts/init_api.py` → `scripts/init_db.py`
   (schema create/reconcile + RLS; idempotent).
3. `web` (production Dockerfile target — nginx static bundle).
4. `admin`, then `data-pipeline` (catalogue scrape for grounding).
5. Set domains; verify CORS origin matches the web domain exactly.

### Post-deploy smoke (5 minutes)

```bash
curl -s https://<api-domain>/health   # {"status":"ok","environment":"production"}
curl -s https://<api-domain>/ready    # {"status":"ready"} (degraded if qdrant down)
```

Then in the browser: sign up a fresh tenant → grab the customer quote-request
link → submit a request as a customer → confirm the AI triage question arrives
in chat → answer it → log in as the electrician → generate the AI quote →
refine it → send. That is the full "WOW" path end to end.

### Xero synthetic-organisation acceptance

Use only a synthetic Xero organisation and tenant. Configure the OAuth callback
above, grant the requested accounting/offline scopes, then create a Xero webhook
for Contact, Invoice and Payment events at
`https://api.mytradeportal.co.uk/webhooks/xero`. Enter its webhook key in
Railway and complete Xero's intent-to-receive validation.

1. Connect the synthetic tenant from mobile Settings → Accounting and select the
   organisation's actual payment-enabled bank account.
2. Create the same customer/invoice in both systems before linking and run Sync
   now twice. Confirm one mapped record on each side, including after a repeated
   webhook and a simulated ambiguous retry.
3. Edit an invoice on each side independently, reconcile, and verify the
   conflict UI requires an explicit app/Xero choice.
4. Add an itemised wholesaler bill to a job and confirm its ex-VAT margin. Import
   a Xero ACCPAY bill without a job reference, allocate it in the app and confirm
   the same job margin and Xero bill reference after the next sync.
5. Record synthetic evidence in #24. A successful local test double is not live
   Xero evidence. Do not use real customer financial records.

### Staging deploy queue recovery (non-production only)

Use this when Railway shows API/landing deploys stuck in `QUEUED` ("Waiting for
deployment slot") and staging preDeploy appears hung in `scripts/init_db.py`.

1. **Find blocking sessions (read-only SQL):**
   ```sql
   SELECT pid, usename, state, wait_event_type, wait_event,
          now() - xact_start AS xact_age, now() - query_start AS query_age
   FROM pg_stat_activity
   WHERE datname = current_database()
   ORDER BY xact_start NULLS LAST;
   ```
   Treat `state = 'idle in transaction'` with very old `xact_age` as potentially
   stale; active deploy work typically has recent `xact_start` and a changing
   wait pattern. Do not print raw query text: role DDL can contain credentials.
2. **Confirm who blocks whom:**
   ```sql
   SELECT blocked.pid AS blocked_pid,
          pg_blocking_pids(blocked.pid) AS blocking_pids,
          blocked.wait_event, now() - blocked.xact_start AS xact_age
   FROM pg_stat_activity blocked
   WHERE blocked.wait_event_type = 'Lock';
   ```
3. **With owner approval, clear only confirmed stale non-production sessions**
   using `SELECT pg_terminate_backend(<pid>);` for sessions idle in transaction,
   or restart the affected **staging** Railway service. `pg_cancel_backend` only
   cancels an active query and does not close an idle transaction. Do not
   terminate active work or run production mutations from this runbook.
4. Redeploy staging, then re-run preview smoke (`/health`, API smoke, landing smoke).

## 4. Logs

Logs are one JSON object per line on stdout — point the New Relic log
forwarder at stdout, index on `request_id`, `tenant_id`, `event`.

Key events: `http_request` (method/path/status/duration_ms/tenant_id),
`http_request_failed` (5xx + traceback), `llm_quote_generated` (model,
duration_ms, line_items, catalogue_items), `llm_followup_generated`
(confidence, complete), `llm_error`, `retrieval_completed` (status:
grounded/no_index), `embedding_generated` (cache_hits).

Configuring or verifying operational alert delivery (#62 and related work) is
explicitly outside the current GA release gate. Do not add it to deploy
prerequisites.

### Product analytics

Product analytics are separate from operational alerts and require no third-party
service. Server journey events and batched client events are stored as
`analytics.*` rows in the tenant-scoped `events` table:

- `POST /analytics/events` accepts up to 50 events per authenticated staff or
  customer batch. Mobile and browser clients flush up to 20 every 15 seconds,
  in the background and on lifecycle exits where possible.
- `POST /public/{kind}/{token}/analytics` accepts the same constrained batch only
  after validating the secure document token. Anonymous writes to a tenant are
  otherwise rejected.
- Payload keys are allow-listed. UUIDs/long path segments become `:id`; query
  strings are removed. Credentials, tokens, free-text customer content, raw error
  messages and stack traces are not collected.
- Successful API timing is sampled at 10%; instrumented API failures are always
  emitted. Queues are memory-only, so offline or fatal-crash delivery is
  best-effort rather than guaranteed.

Set `PLATFORM_STAFF_EMAILS` before trying to read the cross-tenant summaries.
With an authenticated platform-staff session, use:

- `GET /staff/ops/product-analytics?days=30` for activation funnel conversion,
  active users/organisations/sessions, daily activity, top screens/actions,
  grouped errors, client performance and per-organisation activation.
- `GET /staff/ops/product-events?days=7&limit=200` for newest-first raw drill-down;
  optionally filter `tenant_id` and `event_type` (for example
  `event_type=screen_view` or `event_type=error`).
- `GET /staff/ops/ai-costs` for the existing AI unit-economics leaderboard.

Verify ingestion against these staff reads on every release, as required by
the launch acceptance evidence in #454. PostHog remains an optional server-side mirror;
there is no browser/mobile analytics SDK and no analytics secret in client builds.

## 5. Local bring-up for manual testing (morning)

```bash
docker compose up -d                 # full stack; web self-heals its node_modules
source .venv/bin/activate
python scripts/init_db.py            # if schema not yet applied
python scripts/seed_demo_estate.py   # idempotent; safe to re-run to reset
```

Note: the `admin` container runs gunicorn (no auto-reload) — after editing
anything under `services/admin/`, run `docker compose restart admin`.

Then open `docs/testing-accounts.md` — every login, the seeded-data map, and
the four prioritized test flows are there. Known local quirk: if a Homebrew
Postgres occupies `localhost:5432`, `localhost` connections land in the host
DB, not the Docker one (the seed script seeds both on this machine; see the
doc's caveat).

## 6. Tech-debt register (all measured in hours)

| Item | Impact | Effort |
|---|---|---|
| Amendment 4 EICR drafting is P0 under #49 | Qualified template review and physical-device evidence required | Release gate |
| Voice features deferred (post-launch) | none — no UI leads to them | scoped separately |
| OCERP/BoQ parked (501) | none — UI removed | product decision |
| `web/app` mock layer (`src/lib/mock`, `dataStore`) is dead code | bundle weight only | 1–2 h |
| Mobile e2e suite covers the regression journeys (G-series) against a live backend but native-only UX (date wheels, push, deep links) stays manual — see `docs/beta-test-plan.md` §3 | less regression safety on device-only paths | ongoing |
| Other mobile screens share the `ScrollView flex-1` + fixed-footer pattern that hid QuoteEditScreen's send button on web (`ManualLeadScreen`, `FollowUpSettingsScreen`, …) — fine today, fragile if content grows | future layout bugs on web builds | 1–2 h |
| Kimi flagship latency (60–120s) is routed around for the chatty paths — triage follow-ups use `LLM_FOLLOWUP_MODEL` and refine uses `LLM_REFINE_MODEL`; only full generation stays on the flagship | slow first draft if the fast models are left unset | set the env vars; monitor |
| Demo/marketing video scripts lost their voice segments | re-record marketing assets | n/a (marketing) |
| Eval harness confidence calibration only meaningful in `--live` mode | offline evals can't judge calibration | n/a |

## 7. Running the mobile e2e suite (isolated stack)

The mobile regression suite runs its OWN backend stack and never touches the
demo stack:

```bash
cd mobile
pnpm e2e:install   # first time only
pnpm test:e2e      # full 7-group suite, video always recorded
```

- The suite stack (`docker-compose.mobile.yml`) runs as compose project
  `mtp-mobile-e2e` on dedicated host ports: api :8002, postgres :5433,
  redis :6380, qdrant :6335/6336, minio :9002/9003, mailpit :1026/8026,
  admin :8003. The demo stack stays on :8000 et al. — both can run at once.
- **Never** point the suite at :8000 or run it without its compose file: the
  suite expects rate limits disabled (it bulk-creates tenants) and an
  unseeded database. If manual testers report failed logins, check
  `docker ps` for `mtp_mobile_*` containers squatting on :8000 — that means
  someone bypassed the isolation.
- Videos land in `mobile/test-results/<group>/video.webm`.

## 8. Rollback

Railway: redeploy the previous deployment from the dashboard. `init_db.py`
only ever ADDS columns, so a rolled-back API works against the newer schema.
