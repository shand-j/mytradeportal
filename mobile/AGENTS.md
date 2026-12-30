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

CI: `.github/workflows/mobile-build.yml` runs the same lint + unit-test gates on
mobile-affecting pushes to `main`, then builds the iOS `production` profile and
auto-submits to TestFlight via EAS when `EXPO_TOKEN` is configured. Use
`workflow_dispatch` to request a `preview`, `staging` or `production` build; the
`staging` profile points the app at `https://api-staging-402432f9.up.railway.app`,
submits to TestFlight, and displays as **My Trade Portal Staging** on the home
screen.

## Maestro smoke E2E

`maestro/` holds YAML black-box flows for the PR smoke gate on the iOS
simulator. The spike flows are `01-login.yaml`, `02-create-quote.yaml`,
`03-create-invoice.yaml`, `04-tool-kit.yaml`, `05-create-certificate.yaml` and
`06-job-vision.yaml`. Flows use deep
links (`mtp://...`) where possible so they do not depend on prior navigation state.

The settings **Tool Kit** row navigates directly to the inline Tool Kit menu.
Items are enabled when the menu is opened from a job with the right context
(EICR requires a completed job; costs require a job); from settings they are
clearly labelled as unavailable.

`.github/workflows/mobile-maestro-smoke.yml` runs the flows in CI: lint +
unit tests, an EAS iOS simulator build, Maestro install, API data seed, then
`maestro test maestro/flows`. It skips the E2E steps gracefully when
`EXPO_TOKEN`, `MAESTRO_API_BASE` or `MAESTRO_EAS_PROFILE` are not configured.
Set those repository variables/secrets to target a seeded staging environment.
The target API should use `LLM_PROVIDER_MODE=staging_double` so quote and
certificate generation is deterministic, quota-free and safe for PR gates.
The `05-create-certificate.yaml` flow requires a Pro or Team-tier tenant
because certificates are a Pro capability.

### Adding a Maestro flow when shipping a journey

1. Add stable `testID`s to any new interactive elements the flow touches.
   Prefer `testID` over text matching; text selectors break when copy changes.
2. Create a new YAML file under `maestro/flows/` named `<NN>-<journey>.yaml`.
   Start the flow from a deep link or from a known logged-in state.
3. If the flow needs seeded data, extend `maestro/scripts/seed.mjs` and make
   the seed idempotent (safe to run twice in a row). The `06-job-vision.yaml`
   flow expects a completed job with a real uploaded photo; the seed script
   creates both and exports `MAESTRO_JOB_ID`.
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
