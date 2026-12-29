# Mobile E2E QA build inventory — issue #557

Evidence gathered 2026-12-29 from the checked-out workspace, GitHub API and repo
history. No credentials or live providers were accessed; no files were uploaded
anywhere. EAS cloud build metadata could not be queried because no authenticated
`eas-cli` session is available in the runner.

## 1. Current source-of-truth commit

| Item | Value |
|------|-------|
| Branch checked out | `main` |
| HEAD SHA | `bf88f4552943cd0056f9a5c873fb7a1e106085d0` |
| HEAD message | `Kimi: BNPL pass-through implementation (#478) (#555)` |
| Date | 2026-12-29 22:08:51 UTC (merge) |

The working tree is clean and up to date with `origin/main`.

## 2. Merge status of the named dependencies

| Feature | Issue / PR | Status on `main` @ bf88f45 | Evidence |
|---------|-----------|---------------------------|----------|
| BNPL pass-through | #478 / #555 | **MERGED** | `bf88f45` is the BNPL merge commit; `mobile/src/api/payments.ts`, `PaymentsSettingsScreen.tsx`, `services/api/app/payment_margin.py` etc. contain BNPL UI and API code |
| Sitemap + public account-deletion page | #547 / #558 | **MERGED** | `e673104` "feat: address issue #547 (#558)" — `web/landing/new design/app/public/sitemap.xml`, `AccountDeletion.tsx`, `Footer.tsx` updated |
| Help guides launch-reality fix | #549 / #560 | **NOT MERGED** | PR #560 `kimi/issue-549-52618387031` is OPEN against `main` |
| OVHcloud photo-AI integration | #545 / #546 | **NOT MERGED** | PR #546 `kimi/issue-545-52592701982` is OPEN against `main`, `mergeStateStatus: DIRTY`, `mergeable: CONFLICTING` |

So the current `main` contains **BNPL and sitemap**, does **not** contain help-guide
updates (#560), and does **not** contain OVHcloud vision (#546).

## 3. What #546 actually changes

PR #546 / branch `kimi/issue-545-52592701982` adds an optional server-side
OVHcloud AI Endpoints route for photo captioning in `services/api/app/rag/`:

- New file `services/api/app/rag/ovhcloud.py`
- Changes `services/api/app/rag/vision.py` to route to OVHcloud when
  `OVHCLOUD_AI_ENDPOINT_URL`, `OVHCLOUD_AI_ENDPOINT_TOKEN` and
  `OVHCLOUD_VISION_MODEL` are configured
- Adds env vars in `.env.example` and `.railway/railway.ts`
- Adds tests in `services/api/tests/test_vision.py`
- Updates legal/App Store privacy copy to name OVHcloud as optional sub-processor

**No mobile code changes are required for OVHcloud vision.** The mobile app
uploads photos to the existing `/files/upload` and quote-request media endpoints;
the backend decides whether to call Moonshot/OpenAI or OVHcloud for captioning.
The #546 branch does contain some mobile diffs (`mobile/app.json`,
`mobile/src/api/payments.ts`, `PaymentsSettingsScreen.tsx`), but those are
**merge conflicts / drift**, not vision features — they would revert BNPL UI if
merged as-is (`supportsTablet` flips back to `true`, BNPL toggle removed).

## 4. Build artifact inventory

### 4.1 EAS cloud builds

- Project ID: `9a36899b-76df-4faa-9067-8d6e3e8a5e76` (from `mobile/app.json`)
- `eas.json` profiles: `development`, `development-simulator`, `preview`,
  `production`
- `appVersionSource: "remote"` with `autoIncrement` on `production` — EAS owns
  build numbers remotely
- The repo does **not** contain a build-number ledger or recent EAS build JSON
- `eas-cli whoami` reports "Not logged in" in this runner, so the EAS build list
  cannot be fetched here. An owner with EAS access should run:

```bash
cd mobile
npx eas-cli build:list --platform ios --limit 50 --json
```

### 4.2 GitHub Actions artefacts

- The current `.github/workflows/ci.yml` does **not** build or upload mobile
  binaries; it only runs `pnpm lint` and `pnpm test:unit`
- No workflow in `.github/workflows/` uploads `.ipa` or `.app` artefacts
- Querying the most recent push CI run (`52624391569`) returned an empty
  artefacts list

### 4.3 Local worktree / repo references

- No `.ipa`, `.app` or build tarball exists in the worktree (searched 5 levels)
- The most recent TestFlight build range explicitly referenced in git history is
  **builds 34–38** from commit `64eb6d3` (`feat(mobile): consolidate TestFlight
  builds 34-38`)
- The issue comment says "TestFlight 48 is NOT latest"; build 48 is **not
  referenced anywhere in the repo docs or git history**. It may exist only in
  EAS / App Store Connect.

## 5. Exact route to a fresh staging .ipa

### 5.1 From current main (`bf88f45`) alone

This builds the mobile app exactly as it is on `main` and points it at the
staging API.

```bash
# 1. Check out main
git checkout main
git pull origin main          # should land on bf88f45 or later

# 2. Install workspace dependencies
cd /path/to/repo
pnpm install --frozen-lockfile
cd packages/shared/ts
pnpm build
cd ../../mobile

# 3. (macOS + Xcode + fastlane) local quota-free build
#    Produces a device-ready .ipa on your machine; no EAS build minutes used.
npx eas-cli build \
  --platform ios \
  --profile production \
  --local \
  --non-interactive

# EAS will print the .ipa path when done, e.g.
# /path/to/output/MyTradePortal-XXXX.ipa
```

To make the resulting binary staging-pointed, override the API base URL at build
time. The current `eas.json` hard-codes `EXPO_PUBLIC_API_BASE_URL` to the
production Railway origin for every profile. For a staging binary, either:

- Edit `mobile/eas.json` temporarily to set the profile's
  `EXPO_PUBLIC_API_BASE_URL` to the staging origin, or
- Pass the env var inline (supported by EAS CLI):

```bash
EXPO_PUBLIC_API_BASE_URL=https://api-staging.mytradeportal.co.uk \
  npx eas-cli build --platform ios --profile production --local --non-interactive
```

Do not commit the staging URL to `eas.json`; keep the file pointing at
production.

### 5.2 From `main` + #546 branch when vision is required for TestMu

Because #546 is **server-side only**, the mobile .ipa does not need any #546
code. The cleanest route is:

1. Build the .ipa from `main` (`bf88f45`) exactly as in section 5.1.
2. Deploy the **API** from the #546 branch to staging so the staging backend has
   the OVHcloud photo-AI route available.
3. Configure the staging API with the OVHcloud credentials
   (`OVHCLOUD_AI_ENDPOINT_URL`, `OVHCLOUD_AI_ENDPOINT_TOKEN`,
   `OVHCLOUD_VISION_MODEL`).

If a single provenance branch is required for traceability, you must first
resolve the #546 merge conflicts against `main`, because GitHub reports the PR
as `CONFLICTING` / `DIRTY`. The conflicted files include mobile payment settings
and `.env.example` (BNPL removal drift). After resolving:

```bash
git checkout main
git pull origin main
git fetch origin kimi/issue-545-52592701982
git checkout -b staging/vision-plus-bnpl
git merge origin/kimi/issue-545-52592701982   # resolve conflicts manually
# Then build as in section 5.1
npx eas-cli build --platform ios --profile production --local --non-interactive
```

### 5.3 TestMu / real-device upload requirements

TestMu (LambdaTest) real-device iOS testing generally requires an `.ipa` signed
with an **ad-hoc or enterprise provisioning profile** that includes the target
device UDIDs, or an unsigned `.ipa` that the cloud provider re-signs with a
wildcard profile. EAS `production` builds are App Store signed; for TestMu use
the cheaper route:

- Use `eas build --profile preview --local` (internal distribution / ad-hoc if
  configured) for a device-installable `.ipa`, or
- Use `--profile production --local` and let TestMu/LambdaTest re-sign, if the
  provider supports App Store .ipa re-signing.

The exact TestMu upload path is their web UI / CLI after account creation; the
runner does not have TestMu credentials.

## 6. What a "latest build" must include per the CTO request

| Requirement | Currently available on `main` @ bf88f45 | Requires #546 merge? |
|-------------|----------------------------------------|----------------------|
| BNPL | Yes | No |
| Help/sitemap launch merges | Sitemap yes; help (#560) no | No |
| Vision AI (OVHcloud photo captioning) | No | Yes (backend only) |

Therefore a mobile .ipa built from `bf88f45` already has BNPL + sitemap; to get
vision AI in a TestMu exploratory run you need the **staging API** to include
#546, not a different mobile binary.

## 7. Remaining gates / blockers

1. **EAS authentication required**: an owner must run `eas login` / set
   `EXPO_TOKEN` to list actual build numbers and confirm which unpublished build
   is newest.
2. **#546 merge conflicts**: the OVHcloud branch conflicts with current `main`
   and cannot be built as-is without conflict resolution.
3. **Help guides (#560)** are still open; they are not required for the TestMu
   build but are part of the issue's "help/sitemap merges" question.
4. **Staging API deployment**: a fresh staging .ipa is useless for vision-AI
   exploratory unless the staging backend is running #546 with OVHcloud
   credentials configured.
5. **TestMu account/credentials**: not present in the runner; exploratory upload
   remains a human/provider gate.
