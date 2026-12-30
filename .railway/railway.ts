/**
 * Railway Infrastructure as Code for My Trade Portal V2.
 *
 * Usage (from the repository root, after `railway login` + `railway link`):
 *
 *   railway config plan    # preview the diff against the linked environment
 *   railway config apply   # apply after confirmation
 *
 * Layout (9 resources + staging Mailpit) — mobile-only GA stack:
 *   postgres + redis      — native Railway database plugins
 *   qdrant, minio         — Docker-image services with mounted volumes
 *   api, admin, data-pipeline — built from this GitHub repo
 *   landing               — Vite marketing site (www.mytradeportal.co.uk),
 *                             built from this GitHub repo via Railpack
 *   mailpit               — staging-only test email capture; never production
 *
 * Not deployed for the mobile GA (parked as commented blocks):
 *   ocerp — BoQ engine, superseded by the LLM quote pipeline
 *   web   — Vite SPA back-office, superseded by the mobile app + Django admin
 *
 * Things this file CANNOT do (Railway IaC GA limitations):
 *   - Generate public service domains. After the first apply, generate domains
 *     in the dashboard for: api, admin. (MinIO is deliberately private-only;
 *     devices never talk to it — file traffic is proxied through the API.)
 *     Until then the `*_RAILWAY_PUBLIC_DOMAIN` references below stay empty.
 *   - Register custom domains (dashboard only, then `railway config pull`).
 *     Production has `api.mytradeportal.co.uk` attached to `api` (2026-10-09)
 *     and `mytradeportal.co.uk` + `*.mytradeportal.co.uk` attached to
 *     `landing`; the wildcard is intentional — it powers the tenant portal
 *     subdomains (ADR-004) and must NOT be removed to "fix" api.*.
 *     Railway routes each hostname by its own CNAME target, so api.* serves
 *     the api service once its DNS records (CNAME + ownership TXT) land.
 *
 * Secrets use preserve(): they are set once in the dashboard and are never
 * overwritten by applies.
 */

import {
  defineRailway,
  github,
  image,
  postgres,
  preserve,
  project,
  redis,
  service,
  volume,
} from "railway/iac";

// GitHub repo deployed via the Railway GitHub App.
const GITHUB_REPO = process.env.MTP_GITHUB_REPO ?? "shand-j/mytradeportal";

const QDRANT_URL = "http://${{qdrant.RAILWAY_PRIVATE_DOMAIN}}:6333";
// RustFS is private-network-only. The private DNS name carries no implied
// port, and its S3-compatible API serves on 9000 — the port is mandatory here or
// boto3 dials 80 and uploads 503.
const MINIO_ENDPOINT = "${{minio.RAILWAY_PRIVATE_DOMAIN}}:9000";
// OCERP / BoQ engine is parked for the mobile-pivot MVP.
// const OCERP_URL = "http://${{ocerp.RAILWAY_PRIVATE_DOMAIN}}:8000";
const ADMIN_PUBLIC_URL = "https://${{admin.RAILWAY_PUBLIC_DOMAIN}}";
// Hardcoded rather than ${{landing.RAILWAY_PUBLIC_DOMAIN}}: that reference
// resolves to the service's *custom* domain once one is attached, not the
// generated *.up.railway.app origin the GA is viewed on until DNS lands.
const LANDING_PUBLIC_URL = "https://landing-production-e043.up.railway.app";

const TARGET_REGION = "europe-west4-drams3a"; // EU West Metal (Amsterdam) — closest Railway region to the UK market.
const IS_STAGING = process.env.RAILWAY_ENVIRONMENT === "staging";
// Only the production environment talks to live Paddle; everything else
// (staging, PR previews, local plans) stays in sandbox so test checkouts and
// webhook replay keep working with the sandbox catalogue.
const PADDLE_ENV = process.env.RAILWAY_ENVIRONMENT === "production" ? "production" : "sandbox";
const PADDLE_SANDBOX_FLAG = process.env.RAILWAY_ENVIRONMENT === "production" ? "false" : "true";

export default defineRailway(() => {
  // ---------------------------------------------------------------------
  // Databases (native plugins)
  // ---------------------------------------------------------------------
  const db = postgres("db", { region: TARGET_REGION });
  const cache = redis("redis", { region: TARGET_REGION });

  // ---------------------------------------------------------------------
  // Infrastructure services (Docker images + volumes)
  // ---------------------------------------------------------------------
  const qdrantStorage = volume("qdrant-storage", { sizeMB: 5000, region: TARGET_REGION });
  const minioData = volume("minio-data", { sizeMB: 5000, region: TARGET_REGION });

  const qdrant = service("qdrant", {
    source: image("qdrant/qdrant:v1.11.5"),
    healthcheck: "/healthz",
    volumeMounts: { "/qdrant/storage": qdrantStorage },
    regions: { [TARGET_REGION]: 1 },
    env: {
      // Qdrant listens on 6333; Railway uses $PORT to target healthchecks.
      PORT: "6333",
    },
  });

  const minio = service("minio", {
    // The reviewed, digest-pinned wrapper only fixes mount ownership as root,
    // then drops to the upstream rustfs uid/gid before exec'ing its entrypoint.
    source: github(GITHUB_REPO),
    build: {
      builder: "DOCKERFILE",
      dockerfilePath: "docker/rustfs/Dockerfile",
      watchPatterns: ["docker/rustfs/**"],
    },
    healthcheck: "/health",
    volumeMounts: { "/mnt/data": minioData },
    regions: { [TARGET_REGION]: 1 },
    env: {
      // Keep existing MINIO_* keys for compatibility: RustFS maps these to
      // RUSTFS_* equivalents at startup.
      MINIO_ROOT_USER: preserve(),
      MINIO_ROOT_PASSWORD: preserve(),
      // Preserve the existing object path on persistent volumes. The wrapper
      // fixes only the mountpoint's ownership, recursively changing no data.
      RUSTFS_VOLUMES: "/mnt/data",
      // S3-compatible API listens on 9000; Railway uses $PORT for healthchecks.
      PORT: "9000",
    },
  });

  // Shared staging Mailpit captures all test email without relaying it. Keep it
  // out of production and preserve credentials across IaC applies.
  const mailpit = service("mailpit", {
    source: image("axllent/mailpit:latest"),
    regions: { [TARGET_REGION]: 1 },
    env: {
      MP_UI_AUTH: preserve(),
      MP_SMTP_AUTH: preserve(),
      MP_SMTP_AUTH_ALLOW_INSECURE: "true",
    },
  });

  // ---------------------------------------------------------------------
  // Application services (built from this repo via the GitHub App)
  // ---------------------------------------------------------------------
  // OCERP / BoQ engine is parked for the mobile-pivot MVP.
  // const ocerp = service("ocerp", {
  //   source: github(GITHUB_REPO),
  //   build: { builder: "DOCKERFILE", dockerfilePath: "services/ocerp/Dockerfile" },
  //   healthcheck: "/health",
  //   regions: { [TARGET_REGION]: 1 },
  //   env: {
  //     ENVIRONMENT: "production",
  //     PORT: "8000",
  //     DATABASE_URL: db.env.DATABASE_URL,
  //     QDRANT_URL,
  //     QDRANT_COLLECTION_NAME: "cost_items",
  //     QDRANT_KNOWLEDGE_COLLECTION_NAME: "quoting_knowledge",
  //     OPENAI_API_KEY: preserve(),
  //     EMBEDDING_MODEL: "text-embedding-3-small",
  //     LLM_MODEL: "gpt-4o-mini",
  //     LLM_TIMEOUT_SECONDS: "300",
  //     LOG_LEVEL: "INFO",
  //     APP_ROLE_NAME: "mtp_app",
  //     APP_ROLE_PASSWORD: preserve(),
  //   },
  // });

  const api = service("api", {
    source: github(GITHUB_REPO),
    build: {
      builder: "DOCKERFILE",
      dockerfilePath: "services/api/Dockerfile",
      watchPatterns: ["services/api/**", "packages/shared/py/**", "scripts/**", "pyproject.toml"],
    },
    healthcheck: "/health",
    // Staging sets SEED_DEMO_ESTATE=true in configure_staging.py.  The seed is
    // idempotent and the script refuses production, so every staging redeploy
    // restores the fixture estate without changing production behavior.
    preDeployCommand: "python scripts/init_api.py && if [ \"${SEED_DEMO_ESTATE:-false}\" = \"true\" ]; then python scripts/seed_demo_estate.py; fi",
    regions: { [TARGET_REGION]: 1 },
    env: {
      ENVIRONMENT: "production",
      LOG_LEVEL: "INFO",
      // No public domain yet → pin PORT so the healthcheck targets the port
      // uvicorn actually listens on (Dockerfile uses ${PORT:-8000}).
      PORT: "8000",
      DATABASE_URL: db.env.DATABASE_URL,
      REDIS_URL: cache.env.REDIS_URL,
      QDRANT_URL,
      QDRANT_COLLECTION_NAME: "cost_items",
      QDRANT_KNOWLEDGE_COLLECTION_NAME: "quoting_knowledge",
      // OCERP_URL,
      // RustFS is private-network-only (no public domain — avoids egress fees
      // and public exposure). All file traffic from devices is proxied through
      // the API (POST /files/upload, GET /files/download), which reaches object
      // storage over the private network. Never hand storage URLs to clients.
      MINIO_ENDPOINT,
      MINIO_USE_SSL: "false",
      MINIO_BUCKET: "mtp-uploads",
      // These secrets are required for production startup. They are set as
      // environment-level variables in Railway, but IaC must reference them with
      // preserve() so they are not deleted on apply/teardown.
      MINIO_ACCESS_KEY: preserve(),
      MINIO_SECRET_KEY: preserve(),
      OPENAI_API_KEY: preserve(),
      // Embedding config must match the data-pipeline service exactly — both
      // read/write the same Qdrant collections. Dimensions are pinned
      // explicitly so an EMBEDDING_MODEL bump can never silently drift from
      // the indexed vector size (3-small=1536 vs 3-large=3072); a mismatch
      // now fails loudly instead of wiping the index.
      EMBEDDING_MODEL: "text-embedding-3-large",
      EMBEDDING_DIMENSIONS: "3072",
      // Current Moonshot K3 migration: K3.1 Pro for flagship generation,
      // K3.2 Flash for high-volume chat/extraction/refinement. K2 is retired
      // from new accounts and planned for full retirement in December 2026.
      LLM_MODEL: "openai/kimi-k3.1-pro",
      LLM_FOLLOWUP_MODEL: "openai/kimi-k3.2-flash",
      LLM_REFINE_MODEL: "openai/kimi-k3.2-flash",
      LLM_REASONING_EFFORT: "high",
      LLM_CHAT_REASONING_EFFORT: "low",
      LLM_EXTRACTION_REASONING_EFFORT: "low",
      LLM_VISION_REASONING_EFFORT: "high",
      LLM_API_BASE: preserve(),
      LLM_API_KEY: preserve(),
      // Customer photos require a separate explicitly confirmed UK/EEA route.
      // Empty disables vision calls; text redaction still applies to every call.
      LLM_VISION_API_BASE: preserve(),
      LLM_VISION_API_KEY: preserve(),
      LLM_VISION_PROCESSING_REGION: preserve(),
      // Vision model for the photo-captioning step (AI quote image evidence,
      // #198). Empty = fall back to LLM_MODEL; must be a vision-capable model
      // or photo captioning silently skips (fail-open by design).
      LLM_VISION_MODEL: preserve(),
      // OVHcloud AI Endpoints (EU datacentres; not France-guaranteed and no
      // region choice) — optional UK/EEA photo-AI. Empty disables the route;
      // credentials are set in Railway only.
      OVHCLOUD_AI_ENDPOINT_URL: preserve(),
      OVHCLOUD_AI_ENDPOINT_TOKEN: preserve(),
      OVHCLOUD_VISION_MODEL: preserve(),
      OVHCLOUD_VISION_TIMEOUT_SECONDS: "60",
      OVHCLOUD_VISION_MAX_RETRIES: "2",
      LLM_TEMPERATURE: "",
      LLM_MAX_RETRIES: "3",
      LLM_TIMEOUT_SECONDS: "300",
      // Email delivery. Resend is preferred; SMTP is only used if
      // RESEND_API_KEY is unset (there is no SMTP host in prod).
      RESEND_API_KEY: preserve(),
      RESEND_FROM_EMAIL: preserve(),
      // Transactional sender (password resets etc.): platform-branded no-reply.
      RESEND_NO_REPLY_EMAIL: preserve(),
      // Svix signing secret for the Resend bounce webhook (/webhooks/resend).
      RESEND_WEBHOOK_SECRET: preserve(),
      // SMS appointment reminders (The SMS Works API). Only the JWT is
      // required; tenant names supply sender IDs. Numeric sender, per-message
      // callback override and Basic webhook credentials are optional.
      SMSWORKS_API_TOKEN: preserve(),
      SMSWORKS_FROM_NUMBER: preserve(),
      SMSWORKS_DELIVERY_REPORT_URL: "https://api.mytradeportal.co.uk/webhooks/smsworks",
      SMSWORKS_WEBHOOK_USERNAME: preserve(),
      SMSWORKS_WEBHOOK_PASSWORD: preserve(),
      // Password for the mtp_metabase BI role — init_db keeps the prod role
      // in sync with this on every deploy.
      METABASE_DB_PASSWORD: preserve(),
      // Supabase Auth (staff identity). New-style keys: sb_publishable_ →
      // ANON, sb_secret_ → SERVICE_ROLE. Blank URL = local bcrypt auth.
      SUPABASE_URL: preserve(),
      SUPABASE_ANON_KEY: preserve(),
      SUPABASE_SERVICE_ROLE_KEY: preserve(),
      // Back-office (admin) origin only — NOT used for customer-facing
      // links: portal emails use magic links on {slug}.PORTAL_BASE_DOMAIN,
      // Stripe onboarding returns bounce through PUBLIC_DOCS_BASE_URL, and
      // calendar feeds use CALENDAR_FEED_BASE_URL. Remaining use is
      // staff-facing fallback links (invites, set-password).
      APP_PUBLIC_URL: preserve(),
      // Calendar feed (webcal/.ics) links must resolve to THIS service's
      // public origin — APP_PUBLIC_URL points at the back office, where the
      // feed path 404s as HTML and iOS rejects the subscription.
      // Branded API custom domain (issue #181). Attached to the api service in
      // production and verified live (https://api.mytradeportal.co.uk/health
      // → 200, 2026-11-19).
      CALENDAR_FEED_BASE_URL: "https://api.mytradeportal.co.uk",
      // Absolute public base for API-served asset URLs (tenant logo
      // settings.logo_url) — branded domain, same origin as the feed URL.
      PUBLIC_API_BASE_URL: "https://api.mytradeportal.co.uk",
      // Where password-reset email links point: the landing site's
      // /reset-password page (NOT the back office).
      PASSWORD_RESET_BASE_URL: "https://www.mytradeportal.co.uk",
      APP_STORE_URL: "https://apps.apple.com/gb/app/id6809771299",
      APP_STORE_BUNDLE_ID: "com.mytradeportal.mobile",
      // Empty accepts both Sandbox and Production signed notifications during
      // sandbox acceptance and after launch.
      APP_STORE_ENVIRONMENT: "",
      APP_STORE_ROOT_CA_PEM: preserve(),
      APP_STORE_NOTIFICATION_PUBLIC_KEY: preserve(),
      APP_STORE_PRODUCT_PLAN_MAP: preserve(),
      // JWT lifetime for staff + customer sessions: 90 days (129600 min).
      AUTH_ACCESS_TOKEN_EXPIRE_MINUTES: "129600",
      // Public browser origins: the Django admin and the marketing landing
      // (which hosts the no-login AI quote demo calling /demo/*). The native
      // app sends no Origin header, so it needs no entry.
      ALLOWED_ORIGINS: `${ADMIN_PUBLIC_URL},${LANDING_PUBLIC_URL},https://www.mytradeportal.co.uk,https://mytradeportal.co.uk`,
      // Keep production strict: exact allowed origins are defined explicitly
      // by ALLOWED_ORIGINS (set per environment).
      ALLOWED_ORIGIN_REGEX: "",
      // Mandatory in production (validate_production refuses dev defaults).
      AUTH_SECRET_KEY: preserve(),
      // Gates POST /tenants, which bootstraps the first tenant + admin user.
      SETUP_TOKEN: preserve(),
      // Lets GET /feature-flags read this project's Railway Signals registry
      // (RAILWAY_PROJECT_ID is injected natively by Railway). Without it all
      // flags serve their default (off).
      RAILWAY_TOKEN: preserve(),
      // Payments are wired in code but out of alpha scope; set when enabling.
      PADDLE_API_KEY: preserve(),
      PADDLE_WEBHOOK_SECRET: preserve(),
      // Client-side token (test_.../live_...) for the hosted Paddle.js
      // checkout page served at /billing/checkout-page. Public by design.
      PADDLE_CLIENT_TOKEN: preserve(),
      PADDLE_SANDBOX: PADDLE_SANDBOX_FLAG,
      // Paddle Billing catalog IDs. Created via the paddle-sandbox MCP; wire
      // once, keep in the dashboard, IaC picks them up via preserve().
      // Legacy single monthly prices — still live for existing
      // subscribers; used as fallback by the API plan mapping.
      PADDLE_PRICE_ID_STARTER: preserve(),
      PADDLE_PRICE_ID_PRO: preserve(),
      PADDLE_PRICE_ID_BUSINESS: preserve(),
      // W2-B catalog (2026-09): per-interval prices for the new tiers
      // (sole_trader/pro/team, month+year) plus the metered AI-overage
      // reference price/product. Billing code falls back to the legacy vars
      // while these are unset.
      PADDLE_PRICE_ID_SOLE_TRADER_MONTH: preserve(),
      PADDLE_PRICE_ID_SOLE_TRADER_YEAR: preserve(),
      PADDLE_PRICE_ID_PRO_MONTH: preserve(),
      PADDLE_PRICE_ID_PRO_YEAR: preserve(),
      PADDLE_PRICE_ID_TEAM_MONTH: preserve(),
      PADDLE_PRICE_ID_TEAM_YEAR: preserve(),
      PADDLE_PRICE_ID_AI_OVERAGE: preserve(),
      PADDLE_PRICE_ID_AI_OVERAGE_100: preserve(),
      PADDLE_PRODUCT_ID_AI_OVERAGE: preserve(),
      AI_OVERAGE_BILLING_ENABLED: preserve(),
      AI_OVERAGE_BLOCK_250_GBP: preserve(),
      AI_OVERAGE_BLOCK_100_GBP: preserve(),
      AI_OVERAGE_MONTHLY_CAP_GBP: preserve(),
      AI_OVERAGE_WARNING_ENABLED: preserve(),
      // Stripe Connect (ADR-003): customer → tradie invoice card payments via
      // Express destination charges. Paddle stays subscription-only. Blank
      // defaults; set once in the Railway dashboard, preserved across applies.
      STRIPE_SECRET_KEY: preserve(),
      // Webhook signing secrets: platform endpoint (payment_intent/charge)
      // and Connect endpoint (account.updated/payout.paid) — the verifier
      // accepts either. STRIPE_WEBHOOK_SECRET is the legacy platform name.
      STRIPE_PLATFORM_WEBHOOK_SECRET: preserve(),
      STRIPE_WEBHOOK_SECRET: preserve(),
      STRIPE_CONNECT_WEBHOOK_SECRET: preserve(),
      STRIPE_CONNECT_CLIENT_ID: preserve(),
      // Xero two-way accounting + wholesaler bills (#24). OAuth/webhook/token
      // secrets stay in Railway; the payment account is chosen per tenant.
      XERO_CLIENT_ID: preserve(),
      XERO_CLIENT_SECRET: preserve(),
      XERO_WEBHOOK_KEY: preserve(),
      XERO_REDIRECT_URI: "https://api.mytradeportal.co.uk/accounting/xero/callback",
      ACCOUNTING_TOKEN_ENCRYPTION_KEY: preserve(),
      ACCOUNTING_SYNC_ENABLED: "true",
      ACCOUNTING_SYNC_TICK_SECONDS: "300",
      QUICKBOOKS_CLIENT_ID: preserve(),
      QUICKBOOKS_CLIENT_SECRET: preserve(),
      QUICKBOOKS_REDIRECT_URI: "https://api.mytradeportal.co.uk/accounting/quickbooks/callback",
      // Publishable key (pk_live_...) served to clients that init Stripe.js /
      // Stripe mobile SDKs — public by design. Lives in the dashboard.
      STRIPE_PUBLISHABLE_KEY: preserve(),
      // Tenant portal (ADR-004): customer-facing pages at
      // https://{slug}.mytradeportal.co.uk. Literal product constant, like
      // PASSWORD_RESET_BASE_URL.
      PORTAL_BASE_DOMAIN: "mytradeportal.co.uk",
      // Portal magic-link lifetime, guest-thread TTL, and the intake-triage
      // model/timeout. Set once in the dashboard; preserve() keeps applies
      // from overwriting them. While unset, the code defaults apply
      // (30 days, gpt-4o-mini, 12s, 120 min).
      PORTAL_MAGIC_TTL_DAYS: preserve(),
      INTAKE_TRIAGE_MODEL: preserve(),
      INTAKE_TRIAGE_TIMEOUT_SECONDS: preserve(),
      GUEST_THREAD_TTL_MINUTES: preserve(),
      // New Relic observability (free tier). Set NEW_RELIC_LICENSE_KEY to enable APM.
      NEW_RELIC_LICENSE_KEY: preserve(),
      NEW_RELIC_APP_NAME: "mytradeportal-api",
      // The API connects as a lower-privilege role so RLS policies are enforced.
      APP_ROLE_NAME: "mtp_app",
      APP_ROLE_PASSWORD: preserve(),
    },
  });

  // Marketing landing (www.mytradeportal.co.uk) — Vite SPA with the no-login
  // AI quote demo, Paddle pricing, blog. Railpack detects Vite; the SPA output
  // dir gives client-side-route fallback (/blog/:slug deep links).
  const landing = service("landing", {
    source: github(GITHUB_REPO, { rootDirectory: "web/landing/new design/app" }),
    build: { builder: "RAILPACK", watchPatterns: ["web/landing/new design/**"] },
    healthcheck: "/",
    regions: { [TARGET_REGION]: 1 },
    env: {
      RAILPACK_SPA_OUTPUT_DIR: "dist",
      // Public by design (present in every browser bundle); values live in the
      // dashboard, picked up here via preserve().
      // API origin for browser calls (demo quote endpoints, password reset).
      // Per-environment reference: each environment's landing calls its OWN
      // api — a hardcoded host means PR preview landings call the stale
      // staging api (which wedged and failed every pr-env-verify run).
      VITE_API_URL: "https://${{api.RAILWAY_PUBLIC_DOMAIN}}",
      VITE_PADDLE_ENV: PADDLE_ENV,
      // Live Paddle price preview on the pricing page (set once the W2-B
      // catalog went live; false falls back to static prices).
      VITE_PADDLE_LIVE_PRICING: "true",
      VITE_PADDLE_CLIENT_TOKEN: preserve(),
      // Stripe.js key (pk_...) for the tenant portal invoice /pay page.
      // Public by design (browser-side); set in the dashboard.
      VITE_STRIPE_PUBLISHABLE_KEY: preserve(),
      // Legacy price vars kept until the pricing page cutover is fully rolled
      // out; the landing reads the SOLE_TRADER/PRO/TEAM names below.
      VITE_PADDLE_PRICE_STARTER_MONTH: preserve(),
      VITE_PADDLE_PRICE_PRO_MONTH: preserve(),
      VITE_PADDLE_PRICE_BUSINESS_MONTH: preserve(),
      // W2-B tier price IDs read by the landing pricing page
      // (web/landing pricing-tiers.ts).
      VITE_PADDLE_PRICE_SOLE_TRADER_MONTH: preserve(),
      VITE_PADDLE_PRICE_SOLE_TRADER_YEAR: preserve(),
      // PRO_MONTH is declared with the legacy vars above and is shared by W2-B.
      VITE_PADDLE_PRICE_PRO_YEAR: preserve(),
      VITE_PADDLE_PRICE_TEAM_MONTH: preserve(),
      VITE_PADDLE_PRICE_TEAM_YEAR: preserve(),
      VITE_APP_STORE_URL: "https://apps.apple.com/gb/app/id6809771299",
      // The hero demo calls the public demo endpoints on the api service.
      VITE_DEMO_API_URL: "https://${{api.RAILWAY_PUBLIC_DOMAIN}}",
    },
  });

  // Vite SPA back-office — parked for the mobile GA (the Django admin covers
  // support ops for now). Uncomment + rerun `railway config apply` to bring it
  // back. When re-adding, restore the api service's ALLOWED_ORIGINS to include
  // ${{web.RAILWAY_PUBLIC_DOMAIN}}.
  // const web = service("web", {
  //   source: github(GITHUB_REPO, { rootDirectory: "web/app" }),
  //   build: { builder: "DOCKERFILE", dockerfilePath: "Dockerfile" },
  //   healthcheck: "/",
  //   regions: { [TARGET_REGION]: 1 },
  //   env: {
  //     // Route browser API calls through web's /api reverse proxy, which then
  //     // uses Railway private networking to reach the API service.
  //     VITE_API_BASE_URL: "/api",
  //     API_UPSTREAM_URL: "http://${{api.RAILWAY_PRIVATE_DOMAIN}}:8000",
  //     // Match nginx template ${PORT}; Railway overrides $PORT otherwise.
  //     PORT: "80",
  //   },
  // });

  const admin = service("admin", {
    source: github(GITHUB_REPO),
    build: {
      builder: "DOCKERFILE",
      dockerfilePath: "services/admin/Dockerfile",
      watchPatterns: ["services/admin/**", "packages/shared/py/**", "scripts/init_db.py", "scripts/init_api.py"],
    },
    healthcheck: "/health",
    preDeployCommand: "sh -c 'python manage.py migrate --noinput && python scripts/ensure_superuser.py'",
    regions: { [TARGET_REGION]: 1 },
    env: {
      // Django uses psycopg2, so the plugin's plain postgresql:// URL is correct.
      DATABASE_URL: db.env.DATABASE_URL,
      SECRET_KEY: preserve(),
      DEBUG: "False",
      ALLOWED_HOSTS: "${{admin.RAILWAY_PUBLIC_DOMAIN}},${{admin.RAILWAY_PRIVATE_DOMAIN}},localhost,127.0.0.1",
      CSRF_TRUSTED_ORIGINS: ADMIN_PUBLIC_URL,
      // Match Dockerfile EXPOSE and gunicorn bind port; Railway overrides $PORT otherwise.
      PORT: "8001",
      // Deploy with a Django superuser for tenant creation and admin maintenance.
      // Set these values in Railway/GitHub secrets before first deploy.
      DJANGO_SUPERUSER_USERNAME: preserve(),
      DJANGO_SUPERUSER_EMAIL: preserve(),
      DJANGO_SUPERUSER_PASSWORD: preserve(),
      // New Relic observability (free tier). Set NEW_RELIC_LICENSE_KEY to enable APM.
      NEW_RELIC_LICENSE_KEY: preserve(),
      NEW_RELIC_APP_NAME: "mytradeportal-admin",
      APP_ROLE_NAME: "mtp_app",
      APP_ROLE_PASSWORD: preserve(),
    },
  });

  const dataPipeline = service("data-pipeline", {
    source: github(GITHUB_REPO),
    build: {
      builder: "DOCKERFILE",
      dockerfilePath: "services/data-pipeline/Dockerfile",
      watchPatterns: ["services/data-pipeline/**", "packages/shared/py/**"],
    },
    start: "newrelic-admin run-program python -m data_pipeline.scheduler",
    healthcheck: "/health",
    regions: { [TARGET_REGION]: 1 },
    env: {
      DATABASE_URL: db.env.DATABASE_URL,
      QDRANT_URL,
      QDRANT_COLLECTION_NAME: "cost_items",
      QDRANT_KNOWLEDGE_COLLECTION_NAME: "quoting_knowledge",
      OPENAI_API_KEY: preserve(),
      // Must match the api service's embedding model AND dimensions — both
      // read/write the same Qdrant collections, and 3-small (1536 dims) vs
      // 3-large (3072 dims) would silently break retrieval. Keep
      // EMBEDDING_DIMENSIONS pinned in both services.
      EMBEDDING_MODEL: "text-embedding-3-large",
      EMBEDDING_DIMENSIONS: "3072",
      APIFY_API_TOKEN: preserve(),
      PIPELINE_DEMO_MODE: "false",
      SCREWFIX_START_URL: "https://www.screwfix.com/c/electrical-lighting/cat840780",
      SCREWFIX_MAX_ITEMS: "10000",
      SCREWFIX_SCRAPE_DETAILS: "false",
      SCREWFIX_MAX_TOTAL_CHARGE_USD: "50",
      SCREWFIX_TIMEOUT_SECONDS: "600",
      TOOLSTATION_ENABLED: "false",
      SCRAPE_FREQUENCY: "monthly",
      PORT: "8000",
      // New Relic observability. Set NEW_RELIC_LICENSE_KEY to enable APM; the
      // start command above wraps the scheduler with newrelic-admin (the IaC
      // start overrides the Dockerfile CMD, so the wrapper lives here).
      NEW_RELIC_LICENSE_KEY: preserve(),
      NEW_RELIC_APP_NAME: "mytradeportal-data-pipeline",
      APP_ROLE_NAME: "mtp_app",
      APP_ROLE_PASSWORD: preserve(),
    },
  });

  return project("mytradeportal", {
    resources: [
      db,
      cache,
      qdrant,
      minio,
      api,
      admin,
      dataPipeline,
      landing,
      qdrantStorage,
      minioData,
      ...(IS_STAGING ? [mailpit] : []),
    ],
  });
});
