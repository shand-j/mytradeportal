# AGENTS.md — My Trade Portal Mobile

## Scope

This directory contains the React Native + Expo iOS app for the pivot.

## Tech stack

- React Native (via Expo SDK 57)
- TypeScript 5
- Expo Router v6 for file-based navigation
- NativeWind v4 for Tailwind styling
- Zustand for global state (auth, business theme)
- Shared theme tokens from `@mtp/shared-ts`

## Commands

```bash
cd mobile
pnpm install
pnpm start        # Expo dev server
pnpm ios          # iOS simulator (macOS only)
pnpm lint         # tsc --noEmit
pnpm test:unit    # Vitest unit tests
```

CI: `.github/workflows/mobile-build.yml` runs the same lint + unit-test gates,
then builds via EAS only on conservative triggers (issue #633):

- `workflow_dispatch` (manual) — choose `preview`, `staging` or `production`.
- `workflow_call` — reusable hook for #635 (EAS cloud simulators) and future callers.
- Tag pushes: `rc*`/`v*` build `production`; `staging-candidate*` builds `staging`.
- A weekly Monday 03:00 UTC scheduled `staging` build keeps TestFlight visibility
  for functional UI journeys.

Ordinary pushes to `main` no longer trigger EAS builds, and docs/tests-only
changes never start this workflow. `EXPO_TOKEN` is required for the EAS steps;
they are skipped gracefully when absent. The `staging` profile points the app at
`https://api-staging-402432f9.up.railway.app`, submits to TestFlight, and displays
as **My Trade Portal Staging** on the home screen.

## Quote intake and share-out

Quote intake is lead-less: the electrician selects (or creates) a customer,
enters a plain-English job description, and optionally attaches photos. The
old "Forwarded messages" paste box was removed in favour of the iOS Share
Extension.

### iOS Share Extension (share in)

The `mobile/plugins/withIosShareExtension.ts` config plugin adds an iOS Share
Extension target and the `group.com.mytradeportal.mobile` App Group. The
extension accepts shared text, URLs and images from other apps, writes them to
the shared container, and opens `mtp://share-in`. The `app/share-in.tsx` route
reads the shared manifest via the local `share-in` Expo Module, uploads any
photos, summarises text via `POST /quotes/summarise-messages`, and redirects to
`/(trade)/quote-intake` with the editable AI summary pre-filled. Shared images
are attached as quote photos and observed by the existing vision pipeline during
generation.

> **CTO-gated:** the Share Extension target, App Group entitlement, and EAS
> provisioning profile change require review and a physical-device or EAS build
> verification before merge.

### Quote share-out

The quote review screen (`QuoteEditScreen`) offers a native **Share quote**
button that downloads the quote PDF (`GET /quotes/{id}/pdf`) and presents the
iOS share sheet so the electrician can send it via WhatsApp, Messages, email,
etc. The button is hidden on web builds.

## Maestro smoke E2E

`maestro/` holds YAML black-box flows for the PR smoke gate on the iOS
simulator. The spike flows are `01-login.yaml`, `02-create-quote.yaml`,
`03-create-invoice.yaml`, `04-tool-kit.yaml`, `05-create-certificate.yaml`,
`06-share-in-quote.yaml`, `07-share-out-quote.yaml`,
`08-vision-photo-quote.yaml`, `10-job-schedule.yaml`, and
`12-settings-navigation.yaml`. Flows use deep
links (`mtp://...`) where possible so they do not depend on prior navigation
state.

The settings **Tool Kit** row navigates directly to the inline Tool Kit menu.
Items are enabled when the menu is opened from a job with the right context
(EICR requires a completed job; costs require a job); from settings they are
clearly labelled as unavailable.

Pipeline order (CTO 2027-01-01): **Compile > Test > Build > Test > Sim >
Test > Expo > TestFlight** — prove in the simulator before spending an
Expo/EAS build. `.github/workflows/mobile-maestro-smoke.yml` runs the flows
in CI on a macOS runner: typecheck + unit tests + Maestro lint, then
`expo prebuild` + `pod install` + `xcodebuild` (Release, iphonesimulator,
app pointed at `MAESTRO_API_BASE`), simulator install, API data seed, then
Maestro flows from the workspace root. **PR smoke never calls EAS.** An EAS
simulator build is opt-in only (`use_eas_build=true` on dispatch/reusable
calls, for TestFlight-parity checks). Fork PRs skip (no secrets); a missing
`MAESTRO_API_BASE` fails the run so an unconfigured target never reports
green.
The target API should use `LLM_PROVIDER_MODE=staging_double` so quote and
certificate generation is deterministic, quota-free and safe for PR gates.
The `05-create-certificate.yaml` flow requires a Pro or Team-tier tenant
because certificates are a Pro capability.

### Agent simulator QA (GitHub Actions)

.github/workflows/agent-eas-simulator-qa.yml` is the agent entry point for
simulator validation. It is `workflow_dispatch` only, builds on the GitHub
Actions macOS runner by default (no Expo credits; `use_eas_build=true` opts
into EAS), targets the staging API by default, and calls
`mobile-maestro-smoke.yml` with cost-tracking metadata.
A `flow_filter` input lets agents run a single Maestro journey instead of the
whole suite. Concurrency is set to cancel superseded runs so only one simulator
build is in flight at a time.

Invoke it from the GitHub CLI:

```bash
gh workflow run agent-eas-simulator-qa.yml \
  --ref main \
  -f reason="verify share extension after #641" \
  -f flow_filter=06-share-in-quote.yaml
```

Required repository config: `MAESTRO_API_BASE` (variable) and synthetic
trade credentials via `MAESTRO_TRADE_EMAIL` / `MAESTRO_TRADE_PASSWORD`
(secrets). `EXPO_TOKEN` is only needed for the opt-in EAS path / TestFlight. The full invocation runbook, evidence
capture rules and cost guardrails are in the `mtp-qa-eas-simulator` skill
(`.agents/skills/mtp-qa-eas-simulator/SKILL.md`).

### Adding a Maestro flow when shipping a journey

1. Add stable `testID`s to any new interactive elements the flow touches.
   Prefer `testID` over text matching; text selectors break when copy changes.
2. Create a new YAML file under `maestro/flows/` named `<NN>-<journey>.yaml`.
   Start the flow from a deep link or from a known logged-in state.
3. If the flow needs seeded data, extend `maestro/scripts/seed.mjs` and make
   the seed idempotent (safe to run twice in a row).
4. Run `pnpm maestro:lint` to validate YAML syntax.
5. Run the flow locally against a dev-client simulator build or an Android
   emulator with `maestro test maestro/flows/<NN>-<journey>.yaml`.
6. Update this section and `README.md` with the new flow name and any new
   environment variables.

## Architecture conventions

- `src/theme/` — theme provider + business branding override hooks (backed by Zustand `businessStore`).
- `src/contexts/` — thin compatibility wrappers around Zustand stores (keeps existing `useAuth` hook).
- `src/stores/` — Zustand stores (`authStore`, `businessStore`).
- `src/store/subscriptionStore.ts` — StoreKit products, entitlement, purchase and restore state; see `README.md` for launch configuration and mocked tests. The onboarding plan step requires an explicit tier before tenant registration, persists it with the trial/legal record, and can open the StoreKit paywall after setup with prices supplied by Apple.
- `src/hooks/` — reusable hooks including `useNavigationAdapter` (React Navigation-compatible API over Expo Router).
- `src/components/navigation/` — custom bottom tab bar used by trade and customer route groups.
- `src/components/ui/` — reusable themed components (`Text`, `Button`, `Screen`, `Header`, `CodeInput`).
- `src/components/ui/AiProcessingNotice.tsx` — just-in-time third-party AI and human-review disclosures for generation, refinement, intake triage and photo captioning. `VoiceInputButton` discloses Apple on-device/server-assisted speech processing before permission activation. Unused location permission requests are intentionally removed.
- `src/screens/` — one directory per user profile (trade, customer, onboarding).
- `src/lib/analytics.ts` — privacy-constrained batched product telemetry;
  `app/_layout.tsx` installs the route/session/error lifecycle. Use `trackAction`
  for user intent without free-text payloads; never route `/analytics/events`
  through `apiClient` (it reports API calls itself).
- `app/` — Expo Router routes. Group routes: `(trade)` and `(customer)`.

## Notes

- Light mode only at launch; dark mode is post-MVP.
- White-label branding is fetched live from the backend (`fetchPublicConfig` in `src/api/businesses.ts`) for the target business slug; there is no demo/mock-data mode. Offline support covers cached recent jobs/details and queued job edits, scoped to tenant and user, with visible pending/error state.
- Use shared theme tokens (`@mtp/shared-ts`) for colors, spacing, and typography.
- The old React Navigation navigators and `App.tsx` entry point were removed; the app now boots from `expo-router/entry` via `app/_layout.tsx`.
- **No Expo Go.** Development uses a dev-client build (`expo-dev-client` is a
  devDependency; `eas.json` has `development` / `development-simulator` /
  `preview` / `production` profiles). OTA hot fixes go through EAS Update
  (`eas update --branch production`).
- **Quota-free builds:** `eas build --platform ios --profile production --local`
  runs the build on your Mac via fastlane (requires full Xcode + fastlane) and
  consumes no EAS build minutes; submit the resulting `.ipa` with
  `eas submit --platform ios --path <ipa>`. See `mobile/README.md`.
- `EXPO_PUBLIC_API_BASE_URL` must be set in BOTH places: `eas.json` build
  profiles (used at `eas build` time) AND as an EAS project environment
  variable (used at `eas update` time — eas.json profile envs are NOT applied
  to OTA updates; an OTA published without it bricks the app's API connection).
  It is set on the `production`, `preview` and `development` EAS environments.
- pnpm: the repo root `.npmrc` pins `node-linker=hoisted` (required by Metro/Babel
  preset resolution — do not reintroduce an isolated linker or a `mobile/.npmrc`).
  Packages used by `babel.config.js` must be declared in `package.json`
  (e.g. `babel-preset-expo`).
- `react-native-gesture-handler` is pinned at 3.2.1, one major above SDK 57's
  expected ~2.32.0. Intentional — verify on device before downgrading.
