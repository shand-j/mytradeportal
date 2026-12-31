# Issue #454 launch-readiness reconciliation

- **Date:** 2026-12-31
- **Base ref:** `main` @ `be0a0aa`
- **Source issue:** [#454 — [P0] App Store launch readiness: current app and landing release](https://github.com/shand-j/mytradeportal/issues/454)
- **Trigger:** Tech Lead dispatch comment (31 Dec 04:55) asking for a gate-by-gate reconciliation against current `main` and the linked issues, with a docs-only update if the checklist is stale.
- **Scope:** This document updates the #454 tracking checklist. It does not close any gate without evidence, change code/workflows/payment/legal copy, or handle credentials.

## Summary

Several engineering gates listed in #454's "Remaining launch gates" are now implemented on `main`, so the checklist text is stale. The remaining work is dominated by owner, manual-device, live-provider and App Store Connect actions that are already tracked in their own issues. This reconciliation records the current evidence for each checkbox and the exact blocker for anything still open.

## Gate-by-gate reconciliation

| #454 checkbox | Linked issue(s) | Current status vs `main` | Evidence | Remaining blocker |
|---|---|---|---|---|
| Deliver P0 AI-assisted Amendment 4 EICR drafting, C1/C2 remedial quotes, reviewed A4 issue and qualified-device evidence | #49 | **Code complete — device/App Review evidence pending** | `services/api/app/routers/certificates.py`, `services/api/app/rag/certificates.py`, `services/api/app/certificate_pdf.py`, `services/api/tests/test_certificates.py`; mobile screen `mobile/src/screens/trade/CertificateIntakeScreen.tsx`; Maestro flow `mobile/maestro/flows/05-create-certificate.yaml`; recent merges `cb37e5e`, `982f907`, `a936a81` (#619, #618, #616). Review notes at `docs/app-store/review-notes.md` describe the A4 flow. | Qualified-device verification and App Review evidence (#464). The competent-electrician attestation step is present in the UI but not exercised on a physical device. |
| Deliver P0 offline recent-job cache and queued-edit sync slice, including physical-device evidence | #48 | **Code complete — physical-device evidence pending** | `mobile/src/stores/offlineStore.ts`, `mobile/src/components/OfflineBanner.tsx`, `mobile/src/components/OfflineLifecycle.tsx`, `mobile/src/stores/offlineStore.test.ts`; offline support is documented in `mobile/AGENTS.md`. | Airplane-mode / network-toggle verification on a physical device or EAS simulator (#464 / #641). |
| Consolidate all locally built/deployed changes into reviewed PRs and `main` | #455 / launch provenance | **Ongoing — changes continue to land via reviewed PRs** | Current `main` is `be0a0aa`; recent merges include #687 (`feat: address issue #326`), #685 (#50), #686 (#539), #684 (#460), #682 (#26), #681 (#77), #679 (#580), #680 (#304), #677 (#641). `docs/runbooks/launch-provenance.md` maps the earlier #455 consolidation. | This is a process gate, not a one-time checkbox. Each new fix ships through its own reviewed PR. |
| Complete App Store Connect listing, screenshots, privacy declarations, review notes, demo account and age/export responses | #460, #462, #463, #528 | **Partially evidenced — owner actions remain** | Final iPhone 6.3" and 6.9" screenshot sets are committed in `docs/app-store/screenshots/` (#539, commits `550e45f` and `cfb1806`); metadata draft is in `docs/app-store/app-store-connect-metadata.md`; review notes are in `docs/app-store/review-notes.md`; reviewer account template is in `docs/app-store/reviewer-accounts.md`; legal pages (Terms, Privacy, DPA, sub-processor register) were published in production after #531 and are listed as live in `docs/app-store/app-store-connect-metadata.md`. | Upload screenshots to the correct App Store Connect slots, enter real demo credentials, complete age-rating/export-compliance questionnaires, confirm content rights, and submit — all owner/App Store Connect actions. |
| Verify current TestFlight build on physical devices: cold/warm auth, jobs views, maps handoff, native PDF viewer/back control, logo replacement, subdomain rename and lead closure | #464 | **Blocked — physical device / owner** | No TestFlight physical-device run has been performed. The EAS cloud-simulator harness is now installing successfully (`docs/validation/launch-readiness-test-pack-641.md`, run `52874641637` on `main` @ `bd1d4be`), but Maestro flows could not execute because staging synthetic credentials are not configured. | Owner must provide a clean Apple sandbox tester device, review accounts/code/mailbox and comped entitlement, then run the E01–E10 script from `docs/validation/launch-qa-report.md`. |
| Run a production customer-submission smoke proving auto-draft persistence and direct review without duplicate AI spend | (no separate issue) | **Blocked — production / owner** | No production customer-submission smoke has been run. The code paths (quote auto-draft from forwarded messages, `POST /quotes/summarise-messages`, share-in route `mobile/app/share-in.tsx`) are on `main`. | Requires a non-destructive production tenant and an owner-approved smoke plan; tracked within #464 scope. |
| Verify Apple Pay presentation on an eligible Apple device and complete live payment gates | #32, #44, #45 | **Code complete — live device/provider verification blocked** | Issue #454 body states "Apple Pay is enabled for the live Stripe Payment Method Domain and existing destination-charge Payment Element flow"; `docs/runbooks/go-live-checklist.md` defines the sandbox → live smoke for #44. Stripe Connect and payment-element code are on `main`. | Live-card payment against production Stripe keys, physical Apple Pay device presentation, and provider/legal sign-off remain owner/provider gates. |
| Complete P0 Xero two-way sync and live wholesaler-invoice job margins, including duplicate/replay/conflict tests and synthetic live-Xero evidence | #24 | **Code complete — live synthetic acceptance blocked** | `services/api/app/accounting/xero_sync.py`, `services/api/app/accounting/quickbooks.py`, `services/api/app/accounting/tasks.py`, `services/api/tests/test_xero_two_way.py`; `docs/validation/xero-paddle-readiness-audit.md` records the code/test evidence. | Live Xero OAuth, webhook, synthetic-organisation verification and job-margin reconciliation require owner/provider configuration and a controlled Xero test organisation. |
| Decide whether native iOS Share Extension forwarding and custom tenant home-screen icons are launch scope or follow-up scope | #528 | **Decision recorded** | Native iOS Share Extension is **launch scope**: implemented in `mobile/plugins/withIosShareExtension.ts`, route `mobile/app/share-in.tsx`, Maestro flow `mobile/maestro/flows/06-share-in-quote.yaml`, and documented in `mobile/AGENTS.md`. The EAS simulator now installs the extension successfully (`docs/validation/launch-readiness-test-pack-641.md`). Custom tenant home-screen icons are **follow-up scope**: no implementation exists and they are not required for launch; this is consistent with the #528 UK-only iPhone-only launch decision. | Share Extension remains pending physical-device/EAS Maestro flow execution; home-screen icons are deferred. |
| Run current app and landing regression suites against the exact release candidate and attach evidence to #102/#105 | #102, #105 | **Superseded by current launch QA** | #102 and #105 are historical beta regression trackers (`docs/beta-readiness.md`, `docs/beta-test-plan.md`). Current launch regression evidence is tracked in `docs/validation/launch-readiness-test-pack-641.md` (#641) and the staging E2E workflow. | Attach the next green simulator/TestFlight run evidence to #464 / #641 instead of the historical beta issues. |
| Product/design sign-off for the latest app and landing changes | #450 / PRD | **Blocked — owner/product** | No product/design sign-off evidence is recorded in the repository. | Owner/product must review the release candidate and record sign-off. |

## Key evidence on `main`

| Capability | Location on `main` | Notes |
|---|---|---|
| StoreKit IAP purchase/restore/manage | `mobile/src/lib/storeKit.ts`, `mobile/src/store/subscriptionStore.ts`, `mobile/src/screens/trade/PaywallScreen.tsx` | IAP surface is implemented; live Apple sandbox verification is blocked. |
| In-app account deletion | `mobile/src/screens/trade/AccountDeletionScreen.tsx`, `mobile/src/screens/customer/CustomerDeletionScreen.tsx`, `services/api/app/routers/users.py` `POST /users/me/delete`, `POST /tenants/me/offboard` | UI and API are present; destructive end-to-end with disposable tenant is blocked. |
| Launch pricing (£39/£59/£119) | `services/api/app/plans.py:101-130` | API catalog matches PRD; web/mobile surfaces also aligned per recent merges. |
| Share Extension install | `mobile/plugins/withIosShareExtension.ts`, `mobile/plugins/share-extension/Info.plist` | EAS simulator install passes on `main` @ `bd1d4be` (run `52874641637`); Maestro seed step is blocked by missing staging synthetic credentials. |
| App Store screenshots | `docs/app-store/screenshots/iphone-6.3/`, `docs/app-store/screenshots/iphone-6.9/` | Committed 2026-12-29; upload to App Store Connect is the remaining owner step. |
| Legal/public pages | `docs/legal/08_Legal_Pack_Published_2026-12-29.md` | Terms, Privacy, DPA and sub-processor register published and browser-verified 28 Dec 2026. |

## Stale checklist items

The following statements in the #454 "Remaining launch gates" list are no longer accurate against `main` and are clarified above:

- "Deliver P0 AI-assisted Amendment 4 EICR drafting, C1/C2 remedial quotes" — the feature is implemented; the remaining work is qualified-device/App Review evidence, not delivery.
- "Deliver P0 offline recent-job cache and queued-edit sync slice" — the feature is implemented; the remaining work is physical-device evidence.
- "Decide whether native iOS Share Extension forwarding ... is launch scope or follow-up scope" — the decision is made: Share Extension is launch scope, custom home-screen icons are follow-up scope.
- "Run current app and landing regression suites ... and attach evidence to #102/#105" — these issues are historical beta trackers; current regression evidence belongs in #464 / #641.

## Remaining gates

The gates that remain genuinely open are the same owner/manual/provider/external items already tracked in their own issues:

1. **App Store Connect owner actions** — upload screenshots, enter demo credentials, complete declarations, confirm content rights, enrol in Small Business Program (#457), submit (#460 / #462 / #528).
2. **Physical-device / TestFlight verification** — run the E01–E10 clean-device script and capture evidence (#464).
3. **Live provider verification** — production Apple Pay, live Stripe card payment, live Xero synthetic organisation, App Store sandbox IAP purchase/restore/cancel (#24, #32, #44, #45, #452).
4. **Product/design sign-off** — owner review and recorded approval of the release candidate.
5. **Regression evidence attachment** — attach the next green simulator/TestFlight run to #464 / #641, not to the historical #102/#105.

No code, workflow, payment, legal-copy or credential changes were made by this reconciliation.
