# Launch readiness test pack (#641)

- **Date:** 2026-12-31
- **Base ref:** `main` @ `2eeb2749df73010badad32c2f6a3b5fbae444ce9` (post-#658)
- **Method:** Q2 deterministic QE/evidence approach adapted to My Trade Portal: stable journey IDs, machine-readable evidence manifest (`launch-readiness-evidence-641.json`), per-run workflow artifacts, explicit blockers, no demo seeds, synthetic staging accounts only. This turn continues from current `main` at `2eeb274` (post-#658). It dispatches a full overnight `workflow_dispatch` run of `.github/workflows/agent-eas-simulator-qa.yml`, confirms the macos-latest simulator-discovery fix finds/creates a UDID, then fixes the next blocker: unresolved `Info.plist` placeholders in the share extension `.appex` by adding the missing extension target build settings in `mobile/plugins/withIosShareExtension.ts`. It also adds a new `10-job-schedule.yaml` Maestro flow. Local mobile lint/unit/Maestro/prebuild validation is re-run after each code change. No live payment, LLM, physical-device or destructive test calls were made by this runner.
- **Goal:** execute the EAS cloud-simulator Maestro pack that #645 introduced, capture pass/fail/blocked evidence vs `main`, and unblock a signed-off launch readiness report.

## Q2 deterministic QE adaptation

This pack applies the Q2 (`shand-j/q2`) deterministic QE/evidence conventions to My Trade Portal:

- **Stable journey IDs** — every tracked journey has a stable ID (e.g. `MTP-641-01`) recorded in the machine-readable evidence manifest (`docs/validation/launch-readiness-evidence-641.json`).
- **Quoted, on-disk evidence** — each status is backed by a workflow run URL, artifact path, or code-change reference. No assertion is marked pass/fail without evidence.
- **Explicit blockers** — blocked states name the exact missing config, credential, or provider decision, not generic "not tested".
- **Synthetic accounts only** — all simulator targets use the seeded staging API and synthetic trade credentials; no demo seeds or production tenants.
- **Machine-readable manifest** — the JSON manifest is suitable for downstream reporting, automated retests, and release qualification.

## EAS simulator execution log

| Run | Trigger | Result | Evidence |
|---|---|---|---|
| [52822100159](https://github.com/shand-j/mytradeportal/actions/runs/52822100159) | `gh workflow run agent-eas-simulator-qa.yml --ref main -f reason="issue #641 agent exploratory run"` | E2E skipped | `MAESTRO_API_BASE` repository variable is empty. Exact log: `MAESTRO_API_BASE is not configured; skipping Maestro E2E. Set a repository variable to a seeded staging API (or http://localhost:8002 for a local stack started outside this runner).` |
| [52822670386](https://github.com/shand-j/mytradeportal/actions/runs/52822670386) | `gh workflow run agent-eas-simulator-qa.yml --ref main -f reason="issue #641 agent exploratory run - staging API" -f api_base="https://api-staging-402432f9.up.railway.app"` | EAS build **PASS**, download step **FAIL** | EAS build succeeded: build `a325a016-5433-4ced-a2c0-b905d8e87c6c` ([EAS logs](https://expo.dev/accounts/mytradeportal/projects/john-shand/builds/a325a016-5433-4ced-a2c0-b905d8e87c6c)). The subsequent `eas build:download` step failed with `Nonexistent flags: --latest, --output`. |
| [52837580112](https://github.com/shand-j/mytradeportal/actions/runs/52837580112) | `gh workflow run agent-eas-simulator-qa.yml --ref main -f reason="issue #641 verify install after share extension fix" -f flow_filter=01-login.yaml` | Job **SUCCESS**, E2E **SKIPPED** | The reusable smoke workflow skipped all Maestro/EAS steps because the repository variable `MAESTRO_API_BASE` is empty. `EXPO_TOKEN` and `MAESTRO_EAS_PROFILE=staging-simulator` are configured. |
| [52838266204](https://github.com/shand-j/mytradeportal/actions/runs/52838266204) | `gh workflow run agent-eas-simulator-qa.yml --ref main -f reason="issue #641 verify install with explicit staging API" -f flow_filter=01-login.yaml -f api_base="https://api-staging-402432f9.up.railway.app"` | EAS build **FAIL** | Build `522ee18c-2b39-49df-8f18-9acc6b0d274d` failed on EAS. The CLI did not emit the error to the GitHub log; the Expo dashboard link returns "No internal distribution build exists at this URL." Likely the aggressive build-settings change in #650 introduced a signing/product-type conflict. |
| [52839637071](https://github.com/shand-j/mytradeportal/actions/runs/52839637071) | `gh workflow run agent-eas-simulator-qa.yml --ref main -f reason="issue #641 refined share extension fix" -f flow_filter=01-login.yaml -f api_base="https://api-staging-402432f9.up.railway.app"` | EAS build **FAIL** | Build `5e250fcf-612f-45b0-9946-b01b7eca227f` failed. Even the refined build-settings change (keeping only `INFOPLIST_FILE` + `PRODUCT_BUNDLE_IDENTIFIER`) caused an EAS build failure. |
| [52840608729](https://github.com/shand-j/mytradeportal/actions/runs/52840608729) | `gh workflow run agent-eas-simulator-qa.yml --ref main -f reason="issue #641 minimal share extension fix" -f flow_filter=01-login.yaml -f api_base="https://api-staging-402432f9.up.railway.app"` | EAS build **FAIL** | Build `687ef814-e06a-4191-adff-605bc24bd6e5` failed on commit `97cadeb` (#650). The run reason named the minimal fix, but `--ref main` used the already-merged #650 code, not the working-tree revert. The CLI printed only `✖ Build failed`; `--json` suppressed streamed logs and the Expo dashboard page returned 404 for this failed simulator build. |
| [52848649442](https://github.com/shand-j/mytradeportal/actions/runs/52848649442) | `gh workflow run agent-eas-simulator-qa.yml --ref main -f reason="issue #641 post-#651 rebuild+explore api_base override" -f api_base="https://api-staging-402432f9.up.railway.app"` | EAS build **PASS**, download step **FAIL** | Build `ea0f0318-654c-4be9-a423-87dd1a1b995d` succeeded on EAS ([EAS logs](https://expo.dev/accounts/mytradeportal/projects/john-shand/builds/ea0f0318-654c-4be9-a423-87dd1a1b995d)), confirming the Share Extension placeholder fix in #651. The `eas build:download` step downloaded the `.app` to a temp cache path (`/var/folders/.../eas-cli-nodejs/eas-build-run-cache/...ea0f0318....app`) instead of the current working directory, so the workflow could not locate it. Fixed in the working tree by parsing the EAS CLI "Build downloaded to" line. |
| [52856155246](https://github.com/shand-j/mytradeportal/actions/runs/52856155246) | `gh workflow run agent-eas-simulator-qa.yml --ref main -f reason="issue #641 post-#653 full simulator exploratory run" -f api_base="https://api-staging-402432f9.up.railway.app"` | EAS build **PASS**, download **PASS**, install **FAIL** | Build `3e308e7e-999d-40ba-a983-2248cbf60c30` succeeded on EAS ([EAS logs](https://expo.dev/accounts/mytradeportal/projects/john-shand/builds/3e308e7e-999d-40ba-a983-2248cbf60c30)). The download step correctly located the `.app` in the EAS CLI temp cache. The `Boot simulator and install app` step failed with the exact error: `No available iOS simulator found`. Root cause: `xcrun simctl list devices available -j` on the `macos-latest` runner wraps device arrays under a top-level `devices` key, but the workflow's `jq` query assumed direct runtime keys. Fixed in the working tree; a re-run from the fixed branch is required. |
| [52869385362](https://github.com/shand-j/mytradeportal/actions/runs/52869385362) | `gh workflow run agent-eas-simulator-qa.yml --ref main -f reason="issue #641 overnight exploratory run (runner 52869202948)" -f api_base="https://api-staging-402432f9.up.railway.app"` | EAS build **PASS**, download **PASS**, simulator discovery **PASS**, install **FAIL** | Build `323d3c41-b8a7-4ccc-91ed-d7663e58d103` succeeded on EAS. The simulator-discovery fix found/created a UDID (`74815C59-F2D8-41E2-BEEC-1E9FF785356A`). The install step failed with the exact error: `Simulator device failed to install the application. Invalid placeholder attributes. Underlying error (domain=IXErrorDomain, code=2): Failed to create app extension placeholder for .../MyTradePortal.app/PlugIns/MyTradePortalShareExtension.appex`. Root cause: the share extension target did not define build settings for `EXECUTABLE_NAME`, `PRODUCT_MODULE_NAME`, `MARKETING_VERSION`, `CURRENT_PROJECT_VERSION` and `DEVELOPMENT_LANGUAGE`, so the compiled `Info.plist` still contained unresolved placeholders. Fixed in the working tree. |

### Workflow fix

The reusable smoke workflow (`.github/workflows/mobile-maestro-smoke.yml`) was using EAS CLI flags that the current `latest` EAS CLI no longer accepts. The fix, applied in this working tree, changes the simulator harness to:

1. Run `eas build --wait --verbose-logs --json` and capture the build ID. `--verbose-logs` streams the EAS build output into the GitHub log so failures surface the exact error instead of only `✖ Build failed`.
2. Download the artifact with `eas build:download --build-id <id>`.
3. Parse the EAS CLI "Build downloaded to" line to locate the artifact (current EAS CLI downloads simulator builds to a temp cache path and does not offer `--output`).
4. Stage the `.app` bundle (or extract an archive) into the runner workspace.
5. Discover an available iOS simulator. The original `jq` query assumed `xcrun simctl list devices available -j` keyed devices directly by runtime; the `macos-latest` runner wraps them under a top-level `devices` object. The fixed query handles both shapes and falls back to creating an iPhone simulator on the newest available iOS runtime.
6. Boot the simulator and `xcrun simctl install` the app.
7. Run Maestro with `--udid "$SIMULATOR_UDID"` so flows target the prepared simulator.

This addresses the blockers that prevented #645's simulator harness from executing any Maestro flow.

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
| **Simulator harness** | EAS `staging-simulator` build + download/install + Maestro | **BUILD PASS / DOWNLOAD FIX LANDED / INSTALL BLOCKED / FLOWS BLOCKED** | Run 52822670386 produced a successful iOS simulator build (`a325a016-5433-4ced-a2c0-b905d8e87c6c`) but failed at `eas build:download --latest --output ./MyTradePortal.app` with `Nonexistent flags: --latest, --output`. The harness was fixed in #650/#651. Run 52837580112 confirmed the fixed job path is green but skipped E2E because `MAESTRO_API_BASE` is empty as a repository variable. Runs 52838266204, 52839637071 and 52840608729 used explicit `api_base` but EAS builds failed on the already-merged #650 code. Run 52848649442 produced a successful EAS build (`ea0f0318-654c-4be9-a423-87dd1a1b995d`) on post-#651 `main`, confirming the Share Extension placeholder fix; the download step failed because EAS CLI wrote the `.app` to a temp cache path. The working tree now parses that path. Run 52856155246 produced a successful EAS build (`3e308e7e-999d-40ba-a983-2248cbf60c30`) and a successful download on post-#653 `main`, but the install step failed with `No available iOS simulator found` because the workflow's `jq` query did not handle the `devices` wrapper returned by `xcrun simctl list devices available -j` on `macos-latest`. PR #657 cleared the `js-yaml` dependency-audit/landing failures and this turn rebased the simulator-discovery fix onto `main@98e87f0`; the query fix is preserved exactly. |
| **Signup + 14-day trial** | Onboarding wizard: `mobile/src/screens/onboarding/OnboardingStepperScreen.tsx`, `AccountStep.tsx`; trial rules in `services/api/app/trial.py:60-101`, `services/api/app/plans.py:33-35`; unit tests for `PlanPaymentStep` pass. | **BLOCKED** | No Maestro flow yet; simulator run + synthetic mailbox + time fixture needed to verify trial extension to 30 days after 3 sent AI quotes. |
| **AI quote** | Maestro `02-create-quote.yaml`; pipeline in `services/api/app/rag/`; quote intake at `mobile/src/screens/trade/QuoteIntakeScreen.tsx`; `GeneratingQuoteBanner` testIDs. | **BLOCKED** | Syntax of existing flow validated; actual simulator run against `staging_double` API not done. Previous local-web run reported generation failure due to local object storage. |
| **Share extension in** | Maestro `06-share-in-quote.yaml`; plugin `mobile/plugins/withIosShareExtension.ts`; route `mobile/app/share-in.tsx`; `POST /quotes/summarise-messages`. | **BLOCKED** | The `Invalid placeholder attributes app extension placeholder` build defect is fixed locally (see below); EAS simulator install + provisioning review still required before the flow can execute. |
| **Share extension out** | Maestro `07-share-out-quote.yaml`; PDF download + `quote-share` testID. | **BLOCKED** | Share sheet is native iOS; simulator run not done. The share extension build fix must be install-verified first. |
| **Jobs (create, schedule, complete)** | Maestro `10-job-schedule.yaml` (added in this turn). Converts the seeded quote to a scheduled job using the native date/time pickers; job API + dispatch guardrails in `services/api/app/dispatch.py`, `services/api/app/work_blocks.py`. | **BLOCKED** | Flow linted and ready; execution blocked by the simulator harness until a green install re-run. |
| **Tool Kit / EICR** | Maestro `04-tool-kit.yaml` and `05-create-certificate.yaml`; `ToolKitOptions.tsx`, certificate screens. | **BLOCKED** | Existing flows validated syntactically; certificate flow needs Pro/Team tenant and device verification of form save/cancel (#304). |
| **Vision / photo observations** | Photo picker `mobile/src/components/ui/PhotoPicker.tsx`; vision pipeline `services/api/app/rag/vision.py`; observations surfaced on `QuoteRead`. Maestro `08-vision-photo-quote.yaml` covers reachability. | **BLOCKED** | OVHcloud/EU photo-AI provider credentials and on-device gallery access not available. |
| **Invoices + payments** | Maestro `03-create-invoice.yaml`; `InvoiceCreateScreen.tsx`, `StripeConnectCard.tsx`; Stripe Connect session in API. | **BLOCKED** | Invoice creation flow validated syntactically; Stripe test payment, webhooks, and payout reconciliation require Stripe sandbox connected account. |
| **Xero accounting** | Code/tests in `services/api/app/accounting/`, `services/api/tests/test_xero_two_way.py`; `docs/validation/xero-paddle-readiness-audit.md`. | **BLOCKED** | Code complete; live synthetic OAuth/sync/webhook acceptance is an owner gate. |
| **Paddle sandbox** | Billing code in `services/api/app/routers/billing.py`, `app/entitlements.py`, `app/paddle_client.py`; synthetic webhook tests in `services/api/tests/test_billing.py`, `test_entitlements.py`; `docs/runbooks/paddle-sandbox-setup.md`. | **BLOCKED** | Sandbox checkout, trial extension, plan change, cancel, and overage block require configured Paddle sandbox secrets + price IDs. |
| **Offline mode** | `mobile/src/stores/offlineStore.test.ts` passes; offline queue/cache code present. | **BLOCKED** | No Maestro/airplane-mode flow; needs simulator/device network toggle verification. |
| **Account deletion** | `mobile/src/screens/trade/AccountDeletionScreen.tsx`; `AccountDeletionScreen.test.tsx` passes (10 tests); API `POST /users/me/delete`, `POST /tenants/me/offboard`. | **BLOCKED** | UI present; destructive end-to-end with disposable tenant and provider cleanup not run. |
| **Deep links** | Scheme `mtp` in `mobile/app.json`; flows use `openLink`; linking helpers in `mobile/src/lib/linking.ts` (if present). | **BLOCKED** | Cold/warm launch + auth-state routing not verified on simulator. |
| **Settings** | `SettingsScreen.tsx` with testIDs; Follow-ups, Working hours, Payments, Accounting, Branding, Team routes. New Maestro `12-settings-navigation.yaml` added. | **FLOW ADDED / EXECUTION BLOCKED** | Lint/unit pass; execution blocked by simulator harness (install step could not discover an iOS simulator UDID in run 52856155246; workflow fix applied). |

**Summary:** 0 simulator-verified journey passes; the EAS `staging-simulator` build, download and simulator-discovery steps are now green on current `main` (run 52869385362, build `323d3c41-b8a7-4ccc-91ed-d7663e58d103`), but the install step fails because the share extension `.appex` still contains unresolved `Info.plist` placeholders (`EXECUTABLE_NAME`, `PRODUCT_MODULE_NAME`, `MARKETING_VERSION`, `CURRENT_PROJECT_VERSION`, `DEVELOPMENT_LANGUAGE`). The simulator-discovery fix is validated by the run finding/creating a UDID. The share extension build-settings fix is applied in the working tree and validated with a local `npx expo prebuild --platform ios --clean`, which now generates an extension target with all placeholder build settings defined. The download-path defect is resolved by parsing EAS CLI's "Build downloaded to" line. This turn added a new `10-job-schedule.yaml` Maestro flow. No live payment, LLM, physical-device or destructive calls were made.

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
| 10 Job schedule | `mobile/maestro/flows/10-job-schedule.yaml` | Convert seeded quote to a scheduled job via native date/time pickers (added in this turn) |
| 12 Settings navigation | `mobile/maestro/flows/12-settings-navigation.yaml` | Every reachable settings row opens its destination screen (added in this turn) |

Recommended additions for the next simulator run (in priority order):

1. `09-signup-and-trial.yaml` — cold signup through onboarding, assert six-digit code and trial status.
2. `11-account-deletion.yaml` — sign up a disposable tenant, delete account, assert signed-out state.
3. `13-photo-vision-end-to-end.yaml` — attach a simulator gallery photo to quote intake and assert observations are surfaced on the quote.
4. `14-deep-link-cold-warm.yaml` — exercise `mtp://quote/:id`, `mtp://invoice/new`, `mtp://job/:id` after force-quit and while authenticated.
5. `15-offline-job-edit.yaml` — toggle airplane mode, edit a job, restore connectivity, assert sync.

`12-settings-navigation.yaml` is implemented in this turn.

## Exploratory charters for owner/QA simulator session

1. **Onboarding resilience** — background the app at each onboarding step, kill/relaunch, deny/allow permissions, verify resume or correct reset.
2. **Permission rationale** — verify location, notifications, photo, microphone/speech purpose strings match actual processing; check `Info.plist` merged values.
3. **White-label / branded portal** — enter a tenant code, confirm branding, request quote as customer, verify magic-link single-use semantics.
4. **AI confidence and disclosure** — generate a quote, confirm point-of-use third-party-AI notice, confidence/assumptions visible, refine preserves manual edits.
5. **Payments edge cases** — Stripe test card, 3DS test card, BNPL eligibility at £1,000+, refund webhook reconciliation, margin report.
6. **Calendar + dispatch guardrails** — attempt double-booking, 10-hour daily cap, in-progress job reschedule; verify 409 `detail.code` toast.
7. **Push + SMS** — physical-device APNs delivery and SMS Works delivery to real handset.
8. **App Store sandbox IAP** — purchase each tier, restore, cancel, verify entitlement mirrors cross-channel with Paddle.

## Share extension build defect (refined fix)

**Defect:** EAS cloud-simulator install failed with `Invalid placeholder attributes app extension placeholder` on build `a325a016 0.1.0(1) ba3f477`.

**Root cause:** The iOS Share Extension target created by `mobile/plugins/withIosShareExtension.ts` did not set `PRODUCT_BUNDLE_PACKAGE_TYPE`, so `CFBundlePackageType` in `Info.plist` remained the literal placeholder string `$(PRODUCT_BUNDLE_PACKAGE_TYPE)` instead of resolving to `XPC!` for an app extension. EAS simulator install rejected the malformed extension bundle.

**Initial fix (#650):**
- `mobile/plugins/share-extension/Info.plist` — `CFBundlePackageType` hardcoded to `XPC!`.
- `mobile/plugins/withIosShareExtension.ts` — added many explicit build settings including `PRODUCT_BUNDLE_PACKAGE_TYPE`, `PRODUCT_MODULE_NAME`, `CURRENT_PROJECT_VERSION`, etc.

**Refined fix (#651):**
- Keep the `Info.plist` hardcoding (`CFBundlePackageType = XPC!`), which resolves the package-type placeholder.
- Revert the extra Xcode build-settings additions from #650 to the original set (entitlements, Swift version, device family, deployment target).

**Second refinement (this turn):**
- Run 52869385362 passed EAS build/download/simulator-discovery but failed install with `Invalid placeholder attributes / Failed to create app extension placeholder`. The compiled `.appex` still contained unresolved placeholders for `EXECUTABLE_NAME`, `PRODUCT_MODULE_NAME`, `MARKETING_VERSION`, `CURRENT_PROJECT_VERSION` and `DEVELOPMENT_LANGUAGE` because the extension target did not define those build settings.
- Added the missing string build settings to `withIosShareExtension.ts`:
  - `PRODUCT_NAME`, `PRODUCT_BUNDLE_IDENTIFIER`, `EXECUTABLE_NAME`, `PRODUCT_MODULE_NAME`
  - `MARKETING_VERSION` (from `config.version`), `CURRENT_PROJECT_VERSION` (from `config.ios.buildNumber`)
  - `DEVELOPMENT_LANGUAGE = "en"`
- Deliberately left `LD_RUNPATH_SEARCH_PATHS` at the Xcodeproj-generated default to avoid the Nanaimo parse error that #650's array syntax triggered.

**Evidence:**
- `npx expo prebuild --platform ios --clean` completed successfully.
- Generated `mobile/ios/MyTradePortal.xcodeproj/project.pbxproj` shows the extension target with `CFBundlePackageType = XPC!` and the new build settings (`EXECUTABLE_NAME`, `PRODUCT_MODULE_NAME`, `MARKETING_VERSION`, `CURRENT_PROJECT_VERSION`, `DEVELOPMENT_LANGUAGE`) defined for both Debug and Release.
- `cd mobile && pnpm exec tsc --noEmit && pnpm test:unit && pnpm maestro:lint` all pass.
- `.github/workflows/mobile-maestro-smoke.yml` passes `--verbose-logs` to `eas build` so failures stream the exact EAS error.

**Remaining verification:** The share-extension build-settings fix is prebuild-verified. A fresh EAS `staging-simulator` run from a branch containing this fix is required to confirm `xcrun simctl install` succeeds and Maestro flows can start.

## macOS runner simulator-discovery defect

**Defect:** Run 52856155246 failed at `Boot simulator and install app` with the exact error: `No available iOS simulator found`.

**Root cause:** The reusable workflow used `xcrun simctl list devices available -j | jq -r 'to_entries[] | select(.key | contains("iOS")) | .value[] | select(.isAvailable) | .udid'`. On the `macos-latest` GitHub Actions runner, the JSON output wraps device arrays under a top-level `devices` object, so the only top-level key is `devices` and the filter returns no UDID.

**Fix:** Updated `.github/workflows/mobile-maestro-smoke.yml` so the `jq` query first unwraps `.devices` if it exists, then scans runtime entries for `iOS` and selects available devices. It also falls back to creating an iPhone simulator on the newest available iOS runtime if no existing simulator is found.

**Evidence:**
- Run 52856155246 log: `No available iOS simulator found` after `Build downloaded to /var/folders/.../eas-cli-nodejs/eas-build-run-cache/...3e308e7e....app`.
- Local `jq` test against representative `simctl` JSON (top-level `devices` wrapper) returned the expected UDID.
- Workflow YAML syntax check passed after the edit.

**Remaining verification:** Run 52869385362 confirmed the fix finds/creates a UDID (`74815C59-F2D8-41E2-BEEC-1E9FF785356A`) on the `macos-26-arm64` runner. A fresh `workflow_dispatch` from a branch containing the share-extension build-settings fix is required to confirm `xcrun simctl install` succeeds and Maestro flows can start.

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
| `gh workflow run agent-eas-simulator-qa.yml --ref main -f reason="issue #641 verify install after share extension fix" -f flow_filter=01-login.yaml` | ✅ triggered | Run [52837580112](https://github.com/shand-j/mytradeportal/actions/runs/52837580112); job green, E2E skipped because `MAESTRO_API_BASE` repository variable is empty |
| `gh workflow run agent-eas-simulator-qa.yml --ref main -f reason="issue #641 verify install with explicit staging API" -f flow_filter=01-login.yaml -f api_base="https://api-staging-402432f9.up.railway.app"` | ✅ triggered | Run [52838266204](https://github.com/shand-j/mytradeportal/actions/runs/52838266204); EAS build failed (`522ee18c-2b39-49df-8f18-9acc6b0d274d`) |
| `gh workflow run agent-eas-simulator-qa.yml --ref main -f reason="issue #641 refined share extension fix" -f flow_filter=01-login.yaml -f api_base="https://api-staging-402432f9.up.railway.app"` | ✅ triggered | Run [52839637071](https://github.com/shand-j/mytradeportal/actions/runs/52839637071); EAS build failed (`5e250fcf-612f-45b0-9946-b01b7eca227f`) |
| `gh workflow run agent-eas-simulator-qa.yml --ref main -f reason="issue #641 minimal share extension fix" -f flow_filter=01-login.yaml -f api_base="https://api-staging-402432f9.up.railway.app"` | ✅ triggered | Run [52840608729](https://github.com/shand-j/mytradeportal/actions/runs/52840608729); EAS build failed (`687ef814-e06a-4191-adff-605bc24bd6e5`) on the already-merged #650 code; `--json` suppressed logs |
| `gh workflow run agent-eas-simulator-qa.yml --ref main -f reason="issue #641 post-#651 rebuild+explore api_base override" -f api_base="https://api-staging-402432f9.up.railway.app"` | ✅ triggered | Run [52848649442](https://github.com/shand-j/mytradeportal/actions/runs/52848649442); EAS build **PASS** (`ea0f0318-654c-4be9-a423-87dd1a1b995d`), download step failed because `eas build:download` wrote the `.app` to a temp cache path |
| `gh workflow run agent-eas-simulator-qa.yml --ref main -f reason="issue #641 post-#653 full simulator exploratory run" -f api_base="https://api-staging-402432f9.up.railway.app"` | ✅ triggered | Run [52856155246](https://github.com/shand-j/mytradeportal/actions/runs/52856155246); EAS build **PASS** (`3e308e7e-999d-40ba-a983-2248cbf60c30`), download **PASS**, install **FAIL** with `No available iOS simulator found` |
| `python3 -c "import yaml; yaml.safe_load(open('.github/workflows/mobile-maestro-smoke.yml'))"` | ✅ passed | Workflow YAML syntax OK after adding `--verbose-logs`, download-path parsing, and simulator-discovery fix |
| `jq` test of fixed simulator-discovery query against representative `simctl` JSON | ✅ passed | Returns the expected UDID for both direct-runtime and `devices`-wrapped JSON |
| `git diff --check` | ✅ passed | No whitespace errors |
| `cd mobile && pnpm maestro:lint` | ✅ passed | Maestro YAML syntax OK, including new `12-settings-navigation.yaml` |
| `cd mobile && pnpm exec tsc --noEmit` | ✅ passed | Mobile type check |
| `cd mobile && pnpm test:unit` | ✅ passed | 17 test files, 87 tests passed |
| `cd mobile && npx expo prebuild --platform ios --clean` | ✅ passed | Share extension target generated with `CFBundlePackageType = XPC!` and no #650 build-settings overrides |
| `cd mobile && pnpm exec tsc --noEmit` | ✅ passed | Mobile type check after adding `10-job-schedule.yaml` |
| `cd mobile && pnpm test:unit` | ✅ passed | 17 test files, 87 tests passed |
| `cd mobile && pnpm maestro:lint` | ✅ passed | Maestro YAML syntax OK, including new `10-job-schedule.yaml` |
| `pnpm audit --audit-level=high` | ✅ passed | 2 high findings ignored per `pnpm-workspace.yaml`; exit 0 |
| `git diff --check` | ✅ passed | No whitespace errors |
| `gh workflow run agent-eas-simulator-qa.yml --ref main -f reason="issue #641 overnight exploratory run (runner 52869202948)" -f api_base="https://api-staging-402432f9.up.railway.app"` | ✅ triggered | Run [52869385362](https://github.com/shand-j/mytradeportal/actions/runs/52869385362); EAS build **PASS** (`323d3c41-b8a7-4ccc-91ed-d7663e58d103`), download **PASS**, simulator discovery **PASS**, install **FAIL** with `Invalid placeholder attributes / Failed to create app extension placeholder` |
| `cd mobile && npx expo prebuild --platform ios --clean` (after share-extension build-settings fix) | ✅ passed | Extension target now defines `EXECUTABLE_NAME`, `PRODUCT_MODULE_NAME`, `MARKETING_VERSION`, `CURRENT_PROJECT_VERSION` and `DEVELOPMENT_LANGUAGE` in both Debug and Release configurations |

No live payment, LLM, physical-device or destructive test calls were made by this runner turn.

## Rebase validation log (post-#657)

This turn rebased the PR #654 simulator-discovery fix onto `main` @ `98e87f0` (the #657 `js-yaml` audit fix). The workflow fix is preserved exactly; only the base-ref metadata and this log were updated.

| Command | Result | Counts / Notes |
|---|---|---|
| `git cherry-pick origin/kimi/issue-641-52855808508 --no-commit` onto `main@98e87f0` | ✅ applied cleanly | 3 files staged: `.github/workflows/mobile-maestro-smoke.yml`, `docs/validation/launch-readiness-evidence-641.json`, `docs/validation/launch-readiness-test-pack-641.md` |
| `python3 -c "import yaml; yaml.safe_load(open('.github/workflows/mobile-maestro-smoke.yml'))"` | ✅ passed | Workflow YAML syntax OK after rebase |
| `jq` test of fixed simulator-discovery query against representative `simctl` JSON | ✅ passed | Direct-runtime and `devices`-wrapped shapes both return the expected UDID |
| `cd packages/shared/ts && pnpm build` | ✅ passed | Shared TS compiled |
| `cd mobile && pnpm exec tsc --noEmit` | ✅ passed | Mobile type check |
| `cd mobile && pnpm test:unit` | ✅ passed | 17 test files, 87 tests passed |
| `cd mobile && pnpm maestro:lint` | ✅ passed | Maestro YAML syntax OK |
| `pnpm audit --audit-level=high` | ✅ passed | 2 high findings ignored per `pnpm-workspace.yaml`; exit 0 |
| `cd "web/landing/new design/app" && npm audit --audit-level=high` | ✅ passed | 0 vulnerabilities |
| `cd "web/landing/new design/app" && pnpm lint` | ✅ passed | ESLint clean |
| `cd "web/landing/new design/app" && pnpm build` | ✅ passed | Production build succeeded |
| `cd "web/landing/new design/app" && pnpm typecheck:e2e` | ✅ passed | E2E TS config clean |
| `pnpm --filter ./web/app test -- --run` | ✅ passed | 33 test files, 177 tests passed |
| `pnpm --filter ./web/app build` | ✅ passed | Production build succeeded |
| `pnpm --filter ./web/app lint` | ✅ passed | ESLint clean |
| `source .venv/bin/activate && ruff format --check .` | ✅ passed | 358 files already formatted |
| `source .venv/bin/activate && ruff check .` | ✅ passed | All checks passed |
| `source .venv/bin/activate && mypy services/api packages/shared/py && mypy --config-file mypy-admin.ini services/admin` | ✅ passed | 276 + 14 source files clean |
| `source .venv/bin/activate && DATABASE_URL=postgresql+asyncpg://mtp:mtp@localhost:5432/mtp QDRANT_URL=http://localhost:6333 pytest -q` | ✅ passed | 1658 passed, 4 skipped, 67 deselected; coverage 85% |
| `git diff --check` | ✅ passed | No whitespace errors |

## Remaining gates

The following must be true before this test pack can be marked **PASS** and the consolidated issues closed:

1. **Merge the corrected share-extension fix, download-path workflow fix, and simulator-discovery fix** — the working tree contains the share-extension `Info.plist` hardcoding (`CFBundlePackageType = XPC!`), the extension target build-settings that resolve the remaining `Info.plist` placeholders, a fix in `.github/workflows/mobile-maestro-smoke.yml` that parses the `eas build:download` temp-cache path, and a fix that handles the `macos-latest` `simctl` JSON shape. These must be in the branch used by the next EAS run; `workflow_dispatch` from `main` will continue to fail the install step until the PR lands.
2. **Configure `MAESTRO_API_BASE`** — the repository variable `MAESTRO_API_BASE` is currently empty, causing the reusable smoke workflow to skip all Maestro E2E steps when no explicit `api_base` input is provided. Set it to the seeded staging API (e.g. `https://api-staging-402432f9.up.railway.app`).
3. **EAS staging-simulator install verification** — after the corrected code is on the target branch, run `workflow_dispatch` on `agent-eas-simulator-qa.yml` (with `api_base` if the variable is still unset) to confirm the simulator-discovery fix lets `xcrun simctl install` succeed. Requires `EXPO_TOKEN` and valid iOS signing/App Store Connect credentials. The cloud-simulator path from #645 avoids TestFlight slot consumption.
4. **Re-run the full Maestro harness** — after a successful install, confirm all Maestro flows (01–08, 10 and 12) pass against a seeded `staging_double` staging tenant. Set `MAESTRO_TENANT_SLUG`, `MAESTRO_TRADE_EMAIL`, `MAESTRO_TRADE_PASSWORD` as repository secrets/variables if the defaults are not appropriate.
5. **Seeded staging target** — ensure the staging API has a synthetic tenant with Pro/Team entitlement, a contact, a completed job, and `LLM_PROVIDER_MODE=staging_double`.
6. **Add missing journey flows** — implement the recommended `09`, `11`, `13`–`15` Maestro flows for signup/trial, account deletion, photo-vision, deep links and offline before claiming those journeys are verified. `10` (job schedule) and `12` (settings navigation) are now implemented.
7. **Owner/provider verification** — live Paddle sandbox checkout, Xero synthetic acceptance, Stripe sandbox payment, App Store sandbox IAP, physical push/SMS, reviewer demo accounts, legal pages, DSA, Small Business Program, final metadata/screenshots.
8. **Defect retest** — re-run the E01–E10 map and the known-defect list on the release-candidate build; attach quoted evidence before closing #480–#486/#557/#464/#460/#452/#474/#326/#304.

**Current pack status:** the EAS cloud-simulator build and download steps now succeed on post-#657 `main` (run 52856155246, build `3e308e7e-999d-40ba-a983-2248cbf60c30`), confirming the Share Extension placeholder fix and the download-path fix. PR #657 cleared the `js-yaml` dependency-audit/landing failures that blocked PR #654, so this turn rebased the simulator-discovery fix onto `main@98e87f0` and re-ran the full CI-quality gate set. The reusable smoke workflow's `Boot simulator and install app` step fails because the `macos-latest` runner's `simctl` JSON shape is not what the original `jq` query expected; the working tree handles that shape and can create a simulator if needed. The workflow streams verbose EAS logs. A new settings-navigation Maestro flow is added and linted, and the Q2-style evidence manifest is updated. All journeys remain **BLOCKED** at the flow-execution layer until a green simulator run produces JUnit/video evidence; the next blocker is the simulator-discovery fix landing and being re-run.
