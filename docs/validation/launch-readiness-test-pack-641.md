# Launch readiness test pack (#641)

- **Date:** 2026-12-30
- **Base ref:** `main` @ `00c795d8fe3ffbd8244e028314c56f25fb545d7a`
- **Method:** Two `workflow_dispatch` runs of `.github/workflows/agent-eas-simulator-qa.yml` against the `staging-simulator` EAS profile, plus local mobile lint/unit/Maestro/prebuild validation, a workflow download fix, and a Share Extension build-settings fix. No live payment, LLM, physical-device or destructive test calls were made by this runner.
- **Goal:** execute the EAS cloud-simulator Maestro pack that #645 introduced, capture pass/fail/blocked evidence vs `main`, and unblock a signed-off launch readiness report.

## EAS simulator execution log

| Run | Trigger | Result | Evidence |
|---|---|---|---|
| [52822100159](https://github.com/shand-j/mytradeportal/actions/runs/52822100159) | `gh workflow run agent-eas-simulator-qa.yml --ref main -f reason="issue #641 agent exploratory run"` | E2E skipped | `MAESTRO_API_BASE` repository variable is empty. Exact log: `MAESTRO_API_BASE is not configured; skipping Maestro E2E. Set a repository variable to a seeded staging API (or http://localhost:8002 for a local stack started outside this runner).` |
| [52822670386](https://github.com/shand-j/mytradeportal/actions/runs/52822670386) | `gh workflow run agent-eas-simulator-qa.yml --ref main -f reason="issue #641 agent exploratory run - staging API" -f api_base="https://api-staging-402432f9.up.railway.app"` | EAS build **PASS**, download step **FAIL** | EAS build succeeded: build `a325a016-5433-4ced-a2c0-b905d8e87c6c` ([EAS logs](https://expo.dev/accounts/mytradeportal/projects/john-shand/builds/a325a016-5433-4ced-a2c0-b905d8e87c6c)). The subsequent `eas build:download` step failed with `Nonexistent flags: --latest, --output`. |

### Workflow fix

The reusable smoke workflow (`.github/workflows/mobile-maestro-smoke.yml`) was using EAS CLI flags that the current `latest` EAS CLI no longer accepts. The fix, applied in this working tree, changes the simulator harness to:

1. Run `eas build --wait --json` and capture the build ID.
2. Download the artifact with `eas build:download --build-id <id>`.
3. Extract the downloaded archive if needed and locate the `.app` bundle.
4. Boot an available iOS simulator and `xcrun simctl install` the app.
5. Run Maestro with `--udid "$SIMULATOR_UDID"` so flows target the prepared simulator.

This addresses the immediate blocker that prevented #645's simulator harness from executing any Maestro flow.

## Scope and EAS conservation

This pack follows the EAS conservation rules landed in #633 / `48e57db`:

- Build only on manual dispatch, `rc*`/`v*` (production) or `staging-candidate*` (staging) tags, reusable `workflow_call`, or the weekly Monday staging batch.
- Ordinary `main` pushes and docs/tests-only changes do **not** trigger EAS builds.
- Cancel superseded runs; do not burn quota on documentation-only changes.

The automation pack is the Maestro smoke suite under `mobile/maestro/flows`. It is designed to run against a **seeded staging API** with synthetic accounts (`MAESTRO_API_BASE`, `MAESTRO_TENANT_SLUG`, `MAESTRO_TRADE_EMAIL`, `MAESTRO_TRADE_PASSWORD`) and `LLM_PROVIDER_MODE=staging_double` so AI generation is deterministic and quota-free. It must not rely on demo-seed data or production tenants.

EAS cloud-simulator QA is available via the `agent-eas-simulator-qa.yml` dispatcher and the `staging-simulator` profile landed in #645 / `b305724`. This provides a quota-friendly path for agent QA that does not consume TestFlight slots or store submissions.

## Consolidated verification issues

The following issues contain verification work that is now tracked in this pack. They are not closed by this document; closure requires the simulator/staging evidence listed in the matrix below.

| Issue | Topic | Why it is consolidated here | Current status vs `main` |
|---|---|---|---|
| #557 | Mobile E2E QA in pipelines (Maestro + simulator) | Automation pack is the Maestro flows under `mobile/maestro/flows` | **INFRA FIX LANDED** — simulator harness bug in `mobile-maestro-smoke.yml` fixed; awaiting green re-run to execute the 8 flows |
| #464 | Clean-device TestFlight end-to-end pass | Contains the E01–E10 scenario map that this pack reuses/extends | **BLOCKED** — no TestFlight build/physical device/sandbox Apple account run |
| #460 | Reviewer demo accounts + review notes | Synthetic account strategy for App Review | **BLOCKED** — owner must provision isolated review tenant, mailboxes, codes, entitlements |
| #452 | StoreKit subscriptions, paywall, restore | In-app subscription journey | **BLOCKED** — Apple sandbox purchase/restore/cancel and server-notification verification require physical device + owner Apple account |
| #474 | In-app account-deletion flows | UI now exists; needs simulator/destructive verification | **BLOCKED** — UI present on `main`, no simulator/destructive test run |
| #326 | Mobile deep links cold/warm across auth states | Deep-link surface needs simulator verification | **BLOCKED** — no cold/warm deep-link simulator run |
| #304 | EICR circuit form save/cancel responsiveness | Tool Kit/EICR journey needs device verification | **BLOCKED** — form UI present, no physical-device check |
| #545 / #551 | Photo-AI / OVHcloud observations | Vision pipeline code present | **BLOCKED** — photo-AI provider credentials and on-device photo picker not available |
| #622 | Xero + Paddle readiness | Code/test evidence recorded in `docs/validation/xero-paddle-readiness-audit.md` | **BLOCKED** — live/provider synthetic acceptance not run |

Historical local-web verification from `docs/validation/launch-qa-report.md` (2026-12-24/25) is referenced where it remains the best available evidence, but it is **not** a simulator or TestFlight pass.

## Journey coverage matrix

| Journey | Automation / evidence | Status vs `main` | Notes and exact blocker |
|---|---|---|---|
| **Simulator harness** | EAS `staging-simulator` build + download/install + Maestro | **BUILD PASS / DOWNLOAD FAIL (fixed) / FLOWS BLOCKED** | Run 52822670386 produced a successful iOS simulator build (`a325a016-5433-4ced-a2c0-b905d8e87c6c`) but failed at `eas build:download --latest --output ./MyTradePortal.app` with `Nonexistent flags: --latest, --output`. The harness was fixed; no Maestro flow has executed yet. |
| **Signup + 14-day trial** | Onboarding wizard: `mobile/src/screens/onboarding/OnboardingStepperScreen.tsx`, `AccountStep.tsx`; trial rules in `services/api/app/trial.py:60-101`, `services/api/app/plans.py:33-35`; unit tests for `PlanPaymentStep` pass. | **BLOCKED** | No Maestro flow yet; simulator run + synthetic mailbox + time fixture needed to verify trial extension to 30 days after 3 sent AI quotes. |
| **AI quote** | Maestro `02-create-quote.yaml`; pipeline in `services/api/app/rag/`; quote intake at `mobile/src/screens/trade/QuoteIntakeScreen.tsx`; `GeneratingQuoteBanner` testIDs. | **BLOCKED** | Syntax of existing flow validated; actual simulator run against `staging_double` API not done. Previous local-web run reported generation failure due to local object storage. |
| **Share extension in** | Maestro `06-share-in-quote.yaml`; plugin `mobile/plugins/withIosShareExtension.ts`; route `mobile/app/share-in.tsx`; `POST /quotes/summarise-messages`. | **BLOCKED** | The `Invalid placeholder attributes app extension placeholder` build defect is fixed locally (see below); EAS simulator install + provisioning review still required before the flow can execute. |
| **Share extension out** | Maestro `07-share-out-quote.yaml`; PDF download + `quote-share` testID. | **BLOCKED** | Share sheet is native iOS; simulator run not done. The share extension build fix must be install-verified first. |
| **Jobs (create, schedule, complete)** | No dedicated Maestro flow. Job API + dispatch guardrails in `services/api/app/dispatch.py`, `services/api/app/work_blocks.py`; mobile job screens exist. Seed creates a completed job in `mobile/maestro/scripts/seed.mjs`. | **BLOCKED** | Add a job-schedule Maestro flow before next simulator run. |
| **Tool Kit / EICR** | Maestro `04-tool-kit.yaml` and `05-create-certificate.yaml`; `ToolKitOptions.tsx`, certificate screens. | **BLOCKED** | Existing flows validated syntactically; certificate flow needs Pro/Team tenant and device verification of form save/cancel (#304). |
| **Vision / photo observations** | Photo picker `mobile/src/components/ui/PhotoPicker.tsx`; vision pipeline `services/api/app/rag/vision.py`; observations surfaced on `QuoteRead`. Maestro `08-vision-photo-quote.yaml` covers reachability. | **BLOCKED** | OVHcloud/EU photo-AI provider credentials and on-device gallery access not available. |
| **Invoices + payments** | Maestro `03-create-invoice.yaml`; `InvoiceCreateScreen.tsx`, `StripeConnectCard.tsx`; Stripe Connect session in API. | **BLOCKED** | Invoice creation flow validated syntactically; Stripe test payment, webhooks, and payout reconciliation require Stripe sandbox connected account. |
| **Xero accounting** | Code/tests in `services/api/app/accounting/`, `services/api/tests/test_xero_two_way.py`; `docs/validation/xero-paddle-readiness-audit.md`. | **BLOCKED** | Code complete; live synthetic OAuth/sync/webhook acceptance is an owner gate. |
| **Paddle sandbox** | Billing code in `services/api/app/routers/billing.py`, `app/entitlements.py`, `app/paddle_client.py`; synthetic webhook tests in `services/api/tests/test_billing.py`, `test_entitlements.py`; `docs/runbooks/paddle-sandbox-setup.md`. | **BLOCKED** | Sandbox checkout, trial extension, plan change, cancel, and overage block require configured Paddle sandbox secrets + price IDs. |
| **Offline mode** | `mobile/src/stores/offlineStore.test.ts` passes; offline queue/cache code present. | **BLOCKED** | No Maestro/airplane-mode flow; needs simulator/device network toggle verification. |
| **Account deletion** | `mobile/src/screens/trade/AccountDeletionScreen.tsx`; `AccountDeletionScreen.test.tsx` passes (10 tests); API `POST /users/me/delete`, `POST /tenants/me/offboard`. | **BLOCKED** | UI present; destructive end-to-end with disposable tenant and provider cleanup not run. |
| **Deep links** | Scheme `mtp` in `mobile/app.json`; flows use `openLink`; linking helpers in `mobile/src/lib/linking.ts` (if present). | **BLOCKED** | Cold/warm launch + auth-state routing not verified on simulator. |
| **Settings** | `SettingsScreen.tsx` with testIDs; Follow-ups, Working hours, Payments, Accounting, Branding, Team routes. | **BLOCKED** | No dedicated Maestro flow; needs simulator verification of each settings row. |

**Summary:** 0 simulator-verified journey passes; the EAS build itself succeeds, but no Maestro flow has executed because the reusable workflow's download step was using obsolete CLI flags and the share extension target had unresolved build-settings placeholders. Both defects are fixed in this working tree.

## Existing Maestro automation inventory

| Flow | File | Journey covered |
|---|---|---|
| 01 Login | `mobile/maestro/flows/01-login.yaml` | Trade owner login |
| 02 Create quote | `mobile/maestro/flows/02-create-quote.yaml` | AI quote intake for seeded contact |
| 03 Create invoice | `mobile/maestro/flows/03-create-invoice.yaml` | Manual invoice creation |
| 04 Tool Kit menu | `mobile/maestro/flows/04-tool-kit.yaml` | Global Tool Kit menu from settings |
| 05 Create EICR certificate | `mobile/maestro/flows/05-create-certificate.yaml` | Amendment 4 EICR from completed job |
| 06 Share in quote | `mobile/maestro/flows/06-share-in-quote.yaml` | Share extension text into quote intake |
| 07 Share out quote | `mobile/maestro/flows/07-share-out-quote.yaml` | Quote share-out button reachability |
| 08 Vision photo quote | `mobile/maestro/flows/08-vision-photo-quote.yaml` | Photo/vision attachment UI reachable from quote intake (landed in #645) |

Recommended additions for the next simulator run (in priority order):

1. `09-signup-and-trial.yaml` — cold signup through onboarding, assert six-digit code and trial status.
2. `10-job-schedule.yaml` — create a job from a quote, schedule it, mark complete.
3. `11-account-deletion.yaml` — sign up a disposable tenant, delete account, assert signed-out state.
4. `12-settings-navigation.yaml` — tap each settings row and assert destination.
5. `13-photo-vision-end-to-end.yaml` — attach a simulator gallery photo to quote intake and assert observations are surfaced on the quote.
6. `14-deep-link-cold-warm.yaml` — exercise `mtp://quote/:id`, `mtp://invoice/new`, `mtp://job/:id` after force-quit and while authenticated.
7. `15-offline-job-edit.yaml` — toggle airplane mode, edit a job, restore connectivity, assert sync.

## Exploratory charters for owner/QA simulator session

1. **Onboarding resilience** — background the app at each onboarding step, kill/relaunch, deny/allow permissions, verify resume or correct reset.
2. **Permission rationale** — verify location, notifications, photo, microphone/speech purpose strings match actual processing; check `Info.plist` merged values.
3. **White-label / branded portal** — enter a tenant code, confirm branding, request quote as customer, verify magic-link single-use semantics.
4. **AI confidence and disclosure** — generate a quote, confirm point-of-use third-party-AI notice, confidence/assumptions visible, refine preserves manual edits.
5. **Payments edge cases** — Stripe test card, 3DS test card, BNPL eligibility at £1,000+, refund webhook reconciliation, margin report.
6. **Calendar + dispatch guardrails** — attempt double-booking, 10-hour daily cap, in-progress job reschedule; verify 409 `detail.code` toast.
7. **Push + SMS** — physical-device APNs delivery and SMS Works delivery to real handset.
8. **App Store sandbox IAP** — purchase each tier, restore, cancel, verify entitlement mirrors cross-channel with Paddle.

## Share extension build defect fixed in this runner turn

**Defect:** EAS cloud-simulator install failed with `Invalid placeholder attributes app extension placeholder` on build `a325a016 0.1.0(1) ba3f477`.

**Root cause:** The iOS Share Extension target created by `mobile/plugins/withIosShareExtension.ts` did not set the Xcode build settings required to resolve the placeholders in its `Info.plist`. In particular, `PRODUCT_BUNDLE_PACKAGE_TYPE` was unset, so `CFBundlePackageType` remained the literal placeholder string instead of resolving to `XPC!` for an app extension. EAS simulator install rejected the malformed extension bundle.

**Changes:**
- `mobile/plugins/share-extension/Info.plist` — `CFBundlePackageType` now hardcoded to `XPC!`.
- `mobile/plugins/withIosShareExtension.ts` — extension target build configurations now explicitly set:
  - `INFOPLIST_FILE`
  - `PRODUCT_BUNDLE_IDENTIFIER`
  - `PRODUCT_NAME`, `EXECUTABLE_NAME`, `PRODUCT_MODULE_NAME`
  - `PRODUCT_BUNDLE_PACKAGE_TYPE = XPC!`
  - `MARKETING_VERSION`, `CURRENT_PROJECT_VERSION`, `DEVELOPMENT_LANGUAGE`
  - `LD_RUNPATH_SEARCH_PATHS`

**Evidence:** `npx expo prebuild --platform ios --clean` completed successfully. Generated `mobile/ios/MyTradePortal.xcodeproj/project.pbxproj` shows the extension target with the above settings and `CFBundlePackageType = XPC!` in `MyTradePortalShareExtension-Info.plist`.

**Remaining verification:** An actual EAS simulator build/install must confirm the placeholder error no longer occurs.

## Known defects and blockers from prior evidence

These are carried forward from `docs/validation/launch-qa-report.md` unless a later fix is evidenced on `main`:

1. **Mid-signup persistence (#482)** — reloading after Account step reset the wizard; sign-in failed because tenant provisioning occurs at Review.
2. **Magic-link replay (#480)** — consumed customer magic link succeeded in a second browser session; single-use rejection not enforced.
3. **Photo pipeline / MinIO (#483)** — Expo web photo picker `removeChild` error; upload 503 when object storage is down.
4. **AI state after failure (#483)** — customer request still showed `1 quote generating` after staff generation failure.
5. **Staff invoice detail (#484)** — staff invoice screen called customer endpoint and returned 401/blank.
6. **Invoice-create deep link (#485)** — `/invoice/new?jobId=…` rendered dashboard instead of form.
7. **Portal analytics (#481)** — authenticated portal quote detail emitted `POST /analytics/events => 403`.

Before claiming any of these as fixed, a simulator or web regression run must quote fresh evidence from `main`.

## Local validation log

Commands run in this runner turn (all against the checked-out working tree only):

| Command | Result | Counts / Notes |
|---|---|---|
| `corepack enable && corepack prepare pnpm@latest --activate` | ✅ passed | pnpm 10.13.1 |
| `pnpm install --frozen-lockfile` | ✅ passed | 1549 packages |
| `cd packages/shared/ts && pnpm build` | ✅ passed | Shared TS compiled |
| `cd mobile && pnpm exec tsc --noEmit` | ✅ passed | Mobile type check |
| `cd mobile && pnpm test:unit` | ✅ passed | 17 test files, 87 tests passed |
| `cd mobile && pnpm maestro:lint` | ✅ passed | Maestro YAML syntax OK |
| `cd mobile && npx expo prebuild --platform ios --clean` | ✅ passed | Share extension target generated with resolved build settings and `CFBundlePackageType = XPC!` |
| `gh workflow run agent-eas-simulator-qa.yml --ref main -f reason="issue #641 agent exploratory run"` | ✅ triggered | Run [52822100159](https://github.com/shand-j/mytradeportal/actions/runs/52822100159) |
| `gh workflow run agent-eas-simulator-qa.yml --ref main -f reason="issue #641 agent exploratory run - staging API" -f api_base="https://api-staging-402432f9.up.railway.app"` | ✅ triggered | Run [52822670386](https://github.com/shand-j/mytradeportal/actions/runs/52822670386); EAS build `a325a016-5433-4ced-a2c0-b905d8e87c6c` produced, download step failed with `Nonexistent flags: --latest, --output` |
| `python3 -c "import yaml; yaml.safe_load(open('.github/workflows/mobile-maestro-smoke.yml'))"` | ✅ passed | Workflow YAML syntax OK after fix |
| `git diff --check` | ✅ passed | No whitespace errors |

No live payment, LLM, physical-device or destructive test calls were made by this runner turn.

## Remaining gates

The following must be true before this test pack can be marked **PASS** and the consolidated issues closed:

1. **EAS staging-simulator install verification** — run `workflow_dispatch` on `agent-eas-simulator-qa.yml` to confirm both the `mobile-maestro-smoke.yml` download fix and the share extension placeholder fix resolve the observed failures. Requires `EXPO_TOKEN` and valid iOS signing/App Store Connect credentials. The cloud-simulator path from #645 avoids TestFlight slot consumption.
2. **Re-run the full Maestro harness** — after a successful install, confirm all 8 Maestro flows pass against a seeded `staging_double` staging tenant. Set `MAESTRO_API_BASE`, `MAESTRO_TENANT_SLUG`, `MAESTRO_TRADE_EMAIL`, `MAESTRO_TRADE_PASSWORD` as repository secrets/variables so the first run does not skip E2E.
3. **Seeded staging target** — ensure the staging API has a synthetic tenant with Pro/Team entitlement, a contact, a completed job, and `LLM_PROVIDER_MODE=staging_double`.
4. **Add missing journey flows** — implement the recommended `09`–`15` Maestro flows for signup/trial, job scheduling, account deletion, settings, photo-vision, deep links and offline before claiming those journeys are verified.
5. **Owner/provider verification** — live Paddle sandbox checkout, Xero synthetic acceptance, Stripe sandbox payment, App Store sandbox IAP, physical push/SMS, reviewer demo accounts, legal pages, DSA, Small Business Program, final metadata/screenshots.
6. **Defect retest** — re-run the E01–E10 map and the known-defect list on the release-candidate build; attach quoted evidence before closing #480–#486/#557/#464/#460/#452/#474/#326/#304.

**Current pack status:** the EAS cloud-simulator build works, the reusable smoke workflow's download/install path is fixed, the share extension placeholder build defect is fixed locally and prebuild-verified, and the 8 Maestro flows are ready to run. All journeys remain **BLOCKED** at the flow-execution layer until the next green simulator run.
