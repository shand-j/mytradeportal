# My Trade Portal — iOS App

React Native + Expo mobile app for UK electricians and their customers.

## Setup

```bash
cd mobile
pnpm install
```

## Run

The app does not use Expo Go. Day-to-day development runs against a
development-client build (which includes the app's own native modules):

```bash
# One-time: install the dev-client build on your simulator
npx eas-cli build --platform ios --profile development-simulator
# (download the .app from the link EAS prints, then drag onto the simulator)

pnpm start   # Expo dev server (dev-client mode)
pnpm ios     # local debug build via Xcode (requires macOS + full Xcode)
```

### Build & run in Xcode

The native `ios/` project is generated (git-ignored). Generate it, then open the
workspace:

```bash
npx expo prebuild -p ios --clean          # regenerates ios/ + runs pod install
open ios/MyTradePortal.xcworkspace        # open in Xcode (use the .xcworkspace)
pnpm start                                # Metro must run for Debug builds
```

## EAS builds, submit & OTA

Profiles in `eas.json`:

| Profile | Purpose | Distribution |
|---|---|---|
| `development` | Dev client on a physical device | Internal (QR install) |
| `development-simulator` | Dev client on the iOS Simulator | Internal |
| `preview` | Release-mode QA build | Internal (QR install) |
| `staging` | TestFlight build pointing at the staging API (`https://api-staging-402432f9.up.railway.app`); shows as **My Trade Portal Staging** on the home screen | Store |
| `staging-simulator` | Simulator-only build pointing at the staging API; used by agent EAS cloud-simulator QA | Internal |
| `production` | App Store / TestFlight | Store |

EAS iOS builds are deliberately conservative (issue #633). `.github/workflows/mobile-build.yml`
runs the mobile type-check and unit-test gates, then builds via EAS only on:

- `workflow_dispatch` (manual) — choose `preview`, `staging` or `production`.
- `workflow_call` — reusable hook for #635 (EAS cloud simulators) and future callers.
- Tag pushes: `rc*`/`v*` build `production` and auto-submit to TestFlight;
  `staging-candidate*` builds `staging` and auto-submits to TestFlight.
- A weekly Monday 03:00 UTC scheduled run that builds `staging` to keep
  TestFlight visibility for functional UI journeys.

Ordinary pushes to `main` no longer trigger EAS builds, and docs/tests-only
changes never start this workflow. `EXPO_TOKEN` is required for the EAS steps;
they are skipped gracefully when absent.

```bash
# Staging build + TestFlight submit (points at staging API)
npx eas-cli build --platform ios --profile staging
npx eas-cli submit --platform ios --profile staging

# Production build + TestFlight submit
npx eas-cli build --platform ios --profile production
npx eas-cli submit --platform ios --profile production

# Quota-free local build (macOS + Xcode + fastlane): EAS drives the build on
# your machine via fastlane instead of a cloud worker — no EAS build minutes
# are consumed. It prints the .ipa path when done; submit that artifact:
npx eas-cli build --platform ios --profile production --local
npx eas-cli submit --platform ios --path <path-to>.ipa

# OTA hot fix (JS-only changes; no resubmission needed)
npx eas-cli update --branch production --message "fix: ..."
```

App version/build numbers are managed remotely by EAS
(`appVersionSource: "remote"`, `autoIncrement`); OTA updates use
`runtimeVersion: appVersion` policy, so bump `expo.version` in `app.json` when
native code changes between OTA updates.

## Backend connection (connected mode)

The release build runs in **connected mode** against a real `services/api` backend.
Set `EXPO_PUBLIC_API_BASE_URL` to a running API instance. Trade login then calls
`POST /auth/token`, stores the bearer token in the iOS Keychain
(`expo-secure-store`), and wired screens fetch live data. Recently loaded jobs
and details are cached per tenant/user, and job edits queue for ordered replay
after reconnection. AI, payments, uploads and account/security changes require
connectivity.

`EXPO_PUBLIC_*` variables are inlined by Metro at bundle time, so restart the dev
server after changing them.

### Local backend via Docker

The mobile backend stack is in `docker-compose.mobile.yml`. It brings up Postgres,
Redis, Qdrant, MinIO, Mailpit, the FastAPI service on `http://localhost:8000`,
and the Django admin service on `http://localhost:8001` with local bcrypt auth
(no Supabase required).

```bash
# From the repo root
docker compose -f docker-compose.mobile.yml up -d

# In another terminal, point the iOS Simulator at the local API
EXPO_PUBLIC_API_BASE_URL=http://localhost:8000 pnpm ios
```

Trade users are created and authenticated through the mobile onboarding/login
flow (`POST /tenants` then `POST /auth/token`). The Django admin at
`http://localhost:8001/admin` is available for back-office support tasks such as
resetting a user's password or inspecting tenant data.

> **Auth mode:** `docker-compose.mobile.yml` defaults `SUPABASE_URL` and the
> Supabase keys to empty, so local bcrypt/JWT auth is used. If your `.env` sets
> real Supabase credentials, make sure the Supabase instance is reachable, or
> blank those variables for local development.

## Lint

```bash
pnpm lint
```

## Connected-mode E2E

`e2e/` holds a Playwright smoke suite that drives the app (served as web) against
a real API stack — proving the wired flows end-to-end: trade login → live
dashboard/quotes/jobs, business onboarding → a real tenant, and white-label
branding from `/businesses/{slug}/public-config`.

```bash
# One-shot: bring up the API stack + seed, then run both suites (requires Docker)
pnpm test:e2e

# Or run a single suite against an already-running stack (see e2e/start-stack.sh)
pnpm test:e2e:trade
pnpm test:e2e:white-label
```

Notes:
- `e2e/start-stack.sh` starts the API in dev mode with local auth (Supabase
  disabled via `docker-compose.e2e.yml`) and seeds the demo tenant + owner
  (`owner@demo.trade` / `demo123`) plus a quote and a job.
- The web build is a test harness for the native app (which has no CORS), so
  Chromium runs with web security disabled.
- The trade and white-label suites use different `EXPO_PUBLIC_*` builds, so they
  run sequentially on the same port (never concurrently).

## Maestro native E2E (iOS simulator)

`maestro/` holds YAML black-box flows for the iOS simulator smoke gate. Spike
flows cover login, create quote, create invoice, tool kit, create EICR
certificate, share-in to quote intake, quote share-out, vision/photo picker
affordance, job schedule and settings navigation.

```bash
# Validate flow YAML syntax
pnpm maestro:lint

# Run against a dev-client simulator build (macOS + Xcode + iOS Simulator)
pnpm maestro:test

# Run one flow
maestro test maestro/flows/01-login.yaml
```

Local runs need:
- A dev-client simulator build (`eas build --platform ios --profile development-simulator`).
- A seeded API target (`MAESTRO_API_BASE`, default `http://localhost:8002`).
  The local Docker stack is `docker compose -f docker-compose.mobile.yml up -d api`
  followed by `bash e2e/start-stack.sh`.
- Maestro CLI (`curl -fsSL https://get.maestro.mobile.dev | bash`).

CI runs in `.github/workflows/mobile-maestro-smoke.yml` on `macos-latest`.
Pipeline order: Compile > Test > Build > Test > Sim > Test > Expo >
TestFlight. The simulator app is built on the runner (`expo prebuild` +
`pod install` + `xcodebuild`, pointed at `MAESTRO_API_BASE`) and proven in
the simulator before any Expo/EAS build is spent; PR smoke never calls EAS
(`use_eas_build=true` on dispatch is the explicit opt-in).

### Agent simulator QA (GitHub Actions)

.github/workflows/agent-eas-simulator-qa.yml` is the agent entry point for
simulator validation. It is `workflow_dispatch` only, builds on the macOS
runner by default (no Expo credits; `use_eas_build=true` opts into EAS),
targets staging by default (`production-simulator` = production API,
synthetic tenants only pre-launch), and calls `mobile-maestro-smoke.yml`. A `flow_filter` input lets agents
run a single Maestro journey instead of the whole suite, and concurrency cancels
superseded runs so only one simulator build is in flight at a time.

```bash
gh workflow run agent-eas-simulator-qa.yml \
  --ref main \
  -f reason="verify share extension after #641" \
  -f flow_filter=06-share-in-quote.yaml
```

See `.agents/skills/mtp-qa-eas-simulator/SKILL.md` for the full runbook,
required repository config and evidence capture rules.

## StoreKit subscriptions and region steering

The app uses `expo-iap` (StoreKit 2) for products, purchases, restore, storefront
country, and Apple's subscription-management sheet. `expo-in-app-purchases` was
not used because its StoreKit 1 API does not expose the storefront data required
for region-gated steering. Purchase listeners are installed once in
`app/_layout.tsx`; `src/store/subscriptionStore.ts` polls the reviewed
`GET /billing/entitlement` read model until the App Store Server Notification
has activated the matching product, then finishes the transaction.

`MyTradePortal.storekit` is a local-only catalog with six placeholder products in
`com.mytradeportal.launch.subscriptions`. Select it in the Xcode scheme under
**Product → Scheme → Edit Scheme → Run → Options → StoreKit Configuration**.
No Info.plist product-list key exists; `app.json` carries the same launch metadata
under `extra.storeKit` and enables the `expo-iap` config plugin.

Before App Store Connect testing, replace the launch placeholder product IDs and
group ID in all of these locations:

- `mobile/MyTradePortal.storekit`
- `mobile/app.json` (`extra.storeKit`)
- `mobile/src/lib/storekitProducts.ts`
- the API's `APP_STORE_PRODUCT_PLAN_MAP` from the server entitlement change

Create matching auto-renewable products in App Store Connect and configure their
real prices and introductory offers. Configure App Store Server Notifications V2
to send the tenant UUID as `appAccountToken` and point notifications at
`POST https://api.mytradeportal.co.uk/webhooks/app-store`. The server entitlement
change owns JWS verification and persistence; this app only reads the resulting
`GET /billing/entitlement` response.

External web checkout is shown only for a US storefront. The Railway Signal
`uk_external_purchase_steering` can additionally enable it for the UK; it never
enables EU steering. Unknown storefronts fail closed. Leave
`EXPO_PUBLIC_STOREFRONT_COUNTRY` and `extra.storefrontCountryOverride` empty in
production. `EXPO_PUBLIC_STOREKIT_MOCK=true` is reserved for mocked web E2E and
must not be set in native builds.

```bash
pnpm test:unit
EXPO_PUBLIC_STOREKIT_MOCK=true pnpm test:e2e paywall.spec.ts
```

The mocked E2E store never calls native purchase APIs or creates a real
transaction. Its entitlement reads are intercepted by Playwright.

## Structure

- `src/theme/` — theming and white-label branding.
- `src/contexts/` — auth and global state.
- `src/navigation/` — onboarding, trade, and customer navigators.
- `src/screens/` — screen components.
- `src/components/ui/` — themed UI primitives.
