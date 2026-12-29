# Mobile real-device QA on TestMu (LambdaTest)

Owner decision 2026-12-29: use the TestMu (LambdaTest) free trial for real-device exploratory QA of the iOS app. This runbook documents how to produce a staging-pointed, installable `.ipa` from current `main` without uploading credentials to the repo or to TestMu.

## Scope

- Build an iOS `.ipa` pointed at the staging API.
- Make it installable on TestMu real devices.
- Keep credentials and provisioning secrets out of git and out of this document.
- This is **exploratory QA**, not the full Maestro CI suite. The Maestro/device-farm pipeline decisions remain in issue #557.

## What changed

- `mobile/eas.json` — added a `testmu` build profile (internal distribution, staging channel, staging API URL).
- `mobile/scripts/build-testmu-ipa.sh` — convenience wrapper for EAS local/cloud builds and an unsigned xcodebuild path.
- This runbook.

## Staging API

The staging API referenced in the `testmu` profile is the same one used by the staging Playwright suites. The exact origin is recorded in `mobile/playwright.config.staging.ts` and `docs/e2e-coverage-gaps.md`.

If the staging origin rotates, update only `mobile/eas.json` (`testmu.env.EXPO_PUBLIC_API_BASE_URL`) and this runbook; do not scatter the URL elsewhere.

## Build options

### Option A — EAS local build (recommended, quota-free)

Requires: macOS + full Xcode + fastlane + EAS CLI login.

```bash
cd mobile
npx eas-cli build --platform ios --profile testmu --local --non-interactive
```

What happens:
- EAS drives the build on your Mac; no EAS build minutes are consumed.
- The JS bundle is inlined with `EXPO_PUBLIC_API_BASE_URL=https://api-staging-cced.up.railway.app` from the `testmu` profile.
- The binary is signed with the Apple credentials configured in EAS for this project.
- EAS prints the `.ipa` path when it finishes.

To copy the artefact to a predictable folder:

```bash
EAS_LOCAL_BUILD_ARTIFACTS="$PWD/build/testmu" \
  bash scripts/build-testmu-ipa.sh --local
```

Artefact location: `mobile/build/testmu/MyTradePortal-staging.ipa` (copy the EAS-produced file there).

### Option B — EAS cloud build

Use when the local Mac is unavailable or you need a clean CI-like environment.

```bash
cd mobile
npx eas-cli build --platform ios --profile testmu --non-interactive
```

This consumes EAS build minutes. Download the `.ipa` from the EAS dashboard and place it in `mobile/build/testmu/` before uploading to TestMu.

### Option C — Unsigned xcodebuild archive (for cloud re-signing)

Use when you do not want to use your Apple signing credentials, or TestMu will re-sign the app.

```bash
cd mobile
bash scripts/build-testmu-ipa.sh --unsigned
```

Output: `mobile/build/testmu/MyTradePortal-staging-unsigned.ipa`.

Manual equivalent:

```bash
npx expo prebuild -p ios --clean

xcodebuild \
  -workspace ios/MyTradePortal.xcworkspace \
  -scheme MyTradePortal \
  -configuration Release \
  -destination 'generic/platform=iOS' \
  -archivePath build/testmu/MyTradePortal.xcarchive \
  CODE_SIGN_IDENTITY="" \
  CODE_SIGNING_REQUIRED=NO \
  CODE_SIGNING_ALLOWED=NO \
  archive

# Package the unsigned .app into an .ipa for TestMu re-signing.
rm -rf build/testmu/Payload
mkdir -p build/testmu/Payload
cp -R build/testmu/MyTradePortal.xcarchive/Products/Applications/MyTradePortal.app build/testmu/Payload/
(cd build/testmu && zip -rq MyTradePortal-staging-unsigned.ipa Payload)
rm -rf build/testmu/Payload
```

The unsigned archive path is also documented in `mobile/scripts/build-testmu-ipa.sh`.

## Signing for TestMu real devices

TestMu/LambdaTest real iOS devices require a signed `.ipa`. You have three signing routes:

1. **Ad-hoc with TestMu device UDIDs** — Add TestMu's device UDIDs to your Apple Developer account and Ad Hoc provisioning profile, then use Option A or C with manual signing. This is the most controlled route because you sign with your own certificate.
2. **Let TestMu re-sign** — Upload the unsigned `.ipa` from Option C. TestMu re-signs with its enterprise certificate at install time. You do not need to manage device UDIDs, but you must trust TestMu's certificate chain for QA.
3. **Enterprise / internal distribution** — If your Apple Developer Program supports enterprise distribution, configure the enterprise provisioning profile in EAS and use Option A.

Never commit provisioning profiles, certificates, or App Store Connect API keys to git. Store them in EAS credentials, the local macOS keychain, or your password manager only.

## Environment variables baked into the build

`EXPO_PUBLIC_*` variables are inlined at Metro bundle time. The `testmu` profile sets:

| Variable | Source | Purpose |
|---|---|---|
| `EXPO_PUBLIC_API_BASE_URL` | `mobile/eas.json` | Staging API origin. |
| `EXPO_PUBLIC_SETUP_TOKEN` | EAS project environment variable (not in repo) | Enables the in-app business-registration flow on staging. Must match the staging API's `SETUP_TOKEN`. |

Set `EXPO_PUBLIC_SETUP_TOKEN` in the EAS project dashboard for the `testmu` profile's environment. Do not put the token value in this runbook or in `eas.json`.

## Uploading to TestMu

1. Go to the LambdaTest/TestMu dashboard.
2. Upload the `.ipa` from `mobile/build/testmu/`.
3. Select a real iPhone device and iOS version.
4. Start an exploratory session or upload Maestro flows if your trial supports them.

Do not store LambdaTest credentials in the repo. Use the dashboard or, in a future CI workflow, GitHub secrets (`TESTMU_USERNAME` / `TESTMU_ACCESS_KEY`) only.

## OTA / EAS Update considerations

The `testmu` profile uses channel `staging`. If the EAS Update URL in `mobile/app.json` points at the production project, a staging build may still pull a production OTA update if the runtime version and channel overlap. For TestMu exploratory sessions:

- Prefer a dedicated `staging` EAS Update branch, or
- Disable EAS Updates for the `testmu` build by setting `updates.enabled: false` in a staging-only `app.config.js` override (not implemented; decide when the trial expands into nightly runs).

For the current spike, verify after install that the app hits the staging API (check the staging API request logs or the app's About/Settings diagnostics).

## Verification checklist

- [ ] `mobile/eas.json` contains the `testmu` profile with the staging API URL.
- [ ] `mobile/scripts/build-testmu-ipa.sh` exists and is executable.
- [ ] EAS CLI is authenticated (`npx eas-cli whoami`).
- [ ] Apple signing credentials are configured in EAS (for Options A/B) or you have the unsigned `.ipa` (Option C).
- [ ] `EXPO_PUBLIC_SETUP_TOKEN` is set as an EAS environment variable and matches the staging API's `SETUP_TOKEN`.
- [ ] `.ipa` produced and placed in `mobile/build/testmu/`.
- [ ] Upload to TestMu succeeds and the app launches on a real iPhone.
- [ ] App network traffic hits `https://api-staging-cced.up.railway.app`, not production.

## Evidence to record in the issue

When the build is produced, attach to issue #557:

- The exact command used.
- The `.ipa` filename and SHA-256 (not the binary itself, which is too large).
- Screenshot of the TestMu session showing the app launching and the staging API hostname in network logs.
- Note any signing route chosen and whether TestMu re-signed the app.

## Related

- Issue #557 — Mobile E2E QA in pipelines (parent spike).
- `mobile/README.md` — general EAS build/submit instructions.
- `mobile/AGENTS.md` — mobile conventions and environment-variable rules.
- `docs/testing-accounts.md` — seeded local/demo accounts (not the staging reviewer estate).
