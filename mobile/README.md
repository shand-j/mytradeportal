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
| `production` | App Store / TestFlight | Store |

```bash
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

### Automatic builds with the EAS GitHub integration

The repo includes an Expo Workflows configuration at
`.eas/workflows/build.yml` that is picked up by the EAS GitHub integration.
On every push to `main` that touches the mobile app, shared TypeScript tokens,
or the API contract, it runs:

1. `build_ios_internal` — iOS build using the `preview` profile (internal
   distribution, QA install link).
2. `build_ios_testflight` — iOS build using the `production` profile.
3. `submit_testflight` — submits the production build to TestFlight via the
   `submit.production` profile in `eas.json`.

It can also be triggered manually from the Expo dashboard or with
`eas workflow:run` against a chosen profile.

To enable this, the CTO/owner must complete the Expo-side setup:

- Install the Expo GitHub App and link this repository to the
  `mytradeportal` EAS project.
- In the EAS project GitHub settings, set **Base directory** to `mobile`
  (because `eas.json` and `app.json` live in that subdirectory).
- Configure iOS App Store Connect credentials in the EAS project so the
  `production` build can sign for the App Store and `submit_testflight` can
  upload to TestFlight.
- Verify the `EXPO_PUBLIC_API_BASE_URL` EAS project environment variable is set
  for the `production`/`preview` environments; `eas.json` envs are build-time
  only, and OTA updates (`eas update`) do not inherit them.

Do not add a separate GitHub Actions workflow that uses `EXPO_TOKEN` to call
`eas build`; that would duplicate this pipeline.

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
