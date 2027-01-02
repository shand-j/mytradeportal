---
name: mtp-qa-eas-simulator
description: Run MyTradePortal iOS simulator QA on EAS cloud simulators against the real staging API. Use for agentic validation of native mobile journeys that need the iOS runtime (share extension, Tool Kit, certificates, photo/vision UI). Evidence is captured as screenshots, JUnit reports and Maestro video logs.
---

# EAS cloud-simulator QA for My Trade Portal iOS

This skill wires agent-driven iOS simulator QA through GitHub Actions and EAS
cloud simulators. It is the native counterpart to `mtp-qa-browser`; use it when
a journey needs the real iOS runtime (share extension, native share sheet,
StoreKit, camera/photo picker, certificates, vision UI).

## What it runs

The dispatcher workflow `.github/workflows/agent-eas-simulator-qa.yml` builds
and runs the Maestro smoke suite on an EAS cloud simulator:

- `01-login.yaml` — trade login
- `02-create-quote.yaml` — AI quote generation for an existing contact
- `03-create-invoice.yaml` — scratch invoice creation
- `04-tool-kit.yaml` — global Tool Kit menu
- `05-create-certificate.yaml` — Amendment 4 EICR from a completed job
- `06-share-in-quote.yaml` — share extension text → quote intake
- `07-share-out-quote.yaml` — quote PDF share-out affordance
- `08-vision-photo-quote.yaml` — photo picker / vision UI affordance

## How agents invoke it

1. Ensure the target staging API is seeded and running with
   `LLM_PROVIDER_MODE=staging_double` for deterministic, quota-free AI
   generation. The default target is the repository variable
   `MAESTRO_API_BASE`.

2. Trigger the dispatcher from the GitHub UI or CLI:

   ```bash
   gh workflow run agent-eas-simulator-qa.yml \
     --ref main \
     -f reason="verify share extension after #641" \
     -f flow_filter=06-share-in-quote.yaml
   ```

   Inputs:
   - `reason` (optional) — cost-tracking note, appears in the EAS build message.
   - `api_base` (optional) — overrides `vars.MAESTRO_API_BASE`.
   - `flow_filter` (optional) — run a single Maestro flow instead of the whole
     suite (saves EAS/Maestro time). Flows other than `01-login.yaml` assume an
     active auth session; use the filter for re-running a specific flow or for
     flows that establish their own login.

3. The dispatcher calls `.github/workflows/mobile-maestro-smoke.yml` with the
   `staging-simulator` EAS profile by default (`production-simulator` is
   available for synthetic-only prod exploratory pre-launch). The staging
   profile is a simulator-only internal build pointing at
   `https://api-staging-402432f9.up.railway.app`; no TestFlight slot or store
   submission is used.

4. Wait for the run to finish. A local iOS prebuild + xcodeproj parse check
   runs before EAS to fail fast on native project generation errors. Missing
   `EXPO_TOKEN` or `MAESTRO_EAS_PROFILE` skips the E2E steps and names the
   missing config (never values); a missing `MAESTRO_API_BASE` fails the run so
   an unconfigured target does not report green. Do not fake a pass: report the
   missing item and land only safe wiring/docs changes.

## Required repository configuration

| Config | Type | Purpose |
|---|---|---|
| `EXPO_TOKEN` | secret | EAS build access |
| `MAESTRO_API_BASE` | variable | Seeded staging API URL |
| `MAESTRO_EAS_PROFILE` | variable | Fallback EAS profile (agents should use `staging-simulator`) |
| `MAESTRO_TRADE_EMAIL` | secret | Trade owner email for the seeded tenant |
| `MAESTRO_TRADE_PASSWORD` | secret | Trade owner password for the seeded tenant |

The workflow falls back to `owner@demo.trade` / `demo123` for email/password, but
staging targets should use synthetic accounts configured via
`MAESTRO_TRADE_EMAIL` / `MAESTRO_TRADE_PASSWORD`.

## Cost and quota guardrails

- The dispatcher is `workflow_dispatch` only. No push, PR, or schedule trigger
  spends EAS quota automatically.
- Concurrency group `agent-eas-simulator-qa` with `cancel-in-progress: true`
  ensures only one agent simulator build runs at a time; superseded runs are
  cancelled.
- Use `flow_filter` to validate a single journey instead of the whole suite.
- The `staging-simulator` profile is internal/simulator-only; it does not
  consume TestFlight slots or store review time.
- Build artefacts are uploaded with 14-day retention.

## Evidence capture

Every run produces:

- JUnit XML report: `maestro-artefacts/maestro-test-report.xml`
- Maestro video logs: `maestro-artefacts/videos/`
- EAS build logs in the EAS dashboard (linked from the GitHub Actions log)

Download from the Actions run's "Upload Maestro artefacts" step. A green job
with no artefact evidence is not a pass.

## No demo seeds, real staging API

- The Maestro seed script (`mobile/maestro/scripts/seed.mjs`) creates/updates a
  single synthetic contact, a completed job and a quote on the target API.
- The app runs in connected mode against the real API; there is no offline demo
  mode.
- Do not run against customer tenants or production APIs.

## When to use a local dev-client build instead

Use `pnpm maestro:test` against a local `development-simulator` build when:

- You need interactive iteration on a new flow.
- You need to test photo-library media selection (the cloud simulator does not
  ship with a seeded photo library; the `08-vision-photo-quote.yaml` flow only
  verifies the picker affordance).
- EAS quota is unavailable or `EXPO_TOKEN` is missing.

See `mobile/AGENTS.md` and `mobile/README.md` for local Maestro setup.
