# MyTradePortal App Store Launch QA Report

- Date: 2026-12-24
- Branch: `qa/launch-verification`
- Audited base: `647a36cd10de5e67821eb2a7a5a8674fe88502bd` (`origin/main`)
- Issues: #460, #461, #462, #463, #464; local retest #480, #481, #482, #483, #484, #485, #486; supporting #457/#459 and PRD #450
- Method: static source, configuration, asset, documentation and issue review. No TestFlight build, production account, live provider, purchase, enrolment, submission, or destructive operation was used.
- Original static result: **NOT READY / E2E NOT RUN**. At audited base `647a36c`, there was no IAP implementation or in-app deletion UI, no trial-expiry email path, and no implemented certificate/deposit journey to review. Owner-only fields remain **BLOCKED** below. See the appended independent verification for the current local E2E result and later head.
- Preservation: sanitized copy of `/tmp/qa-launch-report.md`; local account credentials and the local customer identifier were intentionally removed. Independent verification results are appended below.

## Post-audit release updates — 28 December 2026

These updates supersede the status of resolved findings without changing the historical evidence below:

- PR #531 published the approved Terms, DPA, Privacy Notice and sub-processor register in production. Production deployment/readiness and nine public browser checks passed. Tenant-portal legal rendering still needs a valid review/demo tenant fixture.
- AI-assisted Amendment 4 EICR drafting and C1/C2 remedial quotes are P0 under #49, with competent-electrician review and immutable signed issue. Deposits/partial payments remain excluded. Offline mode is P0 under #48: cached recent jobs and queued job edits with visible sync state. Trial terms are final: 14 days standard, extending to 30 days in total after three AI-drafted quotes are generated and sent.
- The current rotating hero includes an interactive price comparison and a compact pricing calculator. Legal/ASA approval of comparison claims remains separate under #479.
- Production AI demo verification is blocked by an expired OpenAI credential under #532 until rotation and live verification complete.
- The current required screenshot list, Apple dimensions, existing-asset disposition and evidence manifest are in `docs/app-store/screenshot-inventory.md`.
- Final edited iPhone 6.3" and 6.9" screenshot sets were committed to the repo on 2026-12-29 (commits `550e45f` and `cfb1806`, #539) after the #528 UK-only iPhone-only decision; the iPad set was archived and must not be submitted. The App Store Connect upload slot-verification gate remains open.
- Human decisions and manual release actions are consolidated in #528.

## Reviewer Demo Accounts

### Required reviewer estate specification

Use a dedicated, synthetic tenant on the same backend and release build that App Review will exercise. Do not reuse a customer tenant or the local-only demo password in production.

| Item | Required value / state | Status and exact owner action |
|---|---|---|
| Trading business | Name `App Review Electrical`, slug `app-review`, active, Pro features, two active staff users so assignment can be reviewed | **BLOCKED — OWNER:** create this isolated review tenant and record its real slug in App Store Connect → App Review Information. |
| Tradesperson login | Proposed mailbox `appreview@mytradeportal.co.uk`; owner role; unique review-only password; active/pre-verified | **BLOCKED — OWNER:** create the mailbox and staff account, set a unique password, and enter the real email/password in App Store Connect. Do not put the production password in Git or issue comments. |
| Customer login | Proposed mailbox `appreview.customer@mytradeportal.co.uk`; active customer linked to the review tenant; unique review-only password | **BLOCKED — OWNER:** create the mailbox/customer account and enter its credentials in App Store Connect. Password login needs no email-verification bypass. |
| Customer magic link | Web portal at `https://app-review.mytradeportal.co.uk`; request link, then consume the single-use link at `/auth/magic` | **BLOCKED — OWNER:** provide App Review access to the review mailbox or a monitored link-retrieval method. Magic links inherently require email delivery; there is no mobile magic-link login or verification-bypass route. |
| Six-digit business code | Tenant-generated `Tenant.code`, displayed under Settings → Customer code | **BLOCKED — OWNER:** read the real code from the review tenant and enter it in App Review notes. A code must not be invented: seed codes regenerate on reseed (`scripts/seed_demo_estate.py:425-428`). |
| Seeded leads | At least 3: pending, in AI triage, converted to quote | **BLOCKED — OWNER:** provision these in the review environment and retain stable synthetic records throughout review. |
| Seeded quotes | At least 5: AI draft, sent AI+manual, approved, rejected, invoiced | **BLOCKED — OWNER:** provision and verify these states in the release environment. |
| Seeded jobs/appointments | At least 3 jobs: scheduled, in progress, completed; appointments today/tomorrow/next week | **BLOCKED — OWNER:** provision and verify on device. |
| Seeded invoices/payments | Draft, sent, and paid synthetic invoices; a Stripe test-mode sent invoice for the payment test | **BLOCKED — OWNER:** configure a Stripe **test/sandbox** connected account and seed the invoices. Do not seed fake `acct_seed_*` state against a live payment environment. |
| Certificates | One draft and one issued synthetic certificate, if certificates are in the submitted feature set | **BLOCKED — ENGINEERING + OWNER:** implement/enable the certificate journey, then seed examples. Current API/mobile source contains only plan vocabulary/references, not a certificate workflow; historic screenshots are not runtime evidence. |
| Subscription unlocked | Preferred: server-owned entitlement with `plan_key=pro`, `status=active`, and valid current period; alternatively an explicitly comped review tenant via `tenant.settings.beta_comped=true` | **BLOCKED — OWNER/BACKEND:** provision the entitlement through a controlled review fixture/admin operation and verify `GET /auth/tenant-status` returns `access=active`. Never ask Apple to pay and never run the local wipe-and-reseed script in production. |
| Account for deletion | Separate disposable tenant and staff/customer accounts, never the main reviewer tenant | **BLOCKED — OWNER:** create only after an in-app deletion flow ships; run deletion solely in a test environment. |

Local reference only: `scripts/seed_demo_estate.py` and `docs/testing-accounts.md` provide synthetic local staff/customer accounts for tenant `sparks`. Credentials and the customer identifier are intentionally omitted from this preserved report; use the local documentation only in a local environment. The estate has 3 leads, 5 quotes, 3 jobs and 3 invoices per tenant, but **no subscription row and no certificates**. These are not production/App Review credentials.

### Draft App Store review notes — use only after the gated features ship

> **Current-base warning:** the following is target copy for the IAP-enabled release. It is not an accurate description of commit `647a36c` and must not be pasted unchanged for that build.

1. **Sign-in and free review access**
   - Trade: use the email/password supplied in App Review Information. The tenant slug is `app-review` (replace with the real value). The account is active and requires no email verification.
   - Customer: choose Customer, enter the supplied six-digit business code, then sign in with the supplied customer email/password. The customer can also use the branded web portal and the single-use magic link sent to the review mailbox.
   - The tenant has a complimentary active Pro entitlement for review. No purchase, card, or email-verification step is required to access seeded leads, quotes, jobs, invoices, calendar, messages, branding, team and settings. Certificate/deposit instructions must be added only if those features are actually present.
   - Main navigation: Dashboard; Quotes (lead → Generate AI quote → review/refine → Send); Customers; Calendar; Messages; Settings (invoices, team, branding, payments, follow-ups and subscription). Use the sent quote/invoice to test customer acceptance/payment. Use the separate disposable tenant for deletion.

2. **Multiplatform subscription billing**
   - The same business subscription is available as an auto-renewable in-app purchase and on the web through Paddle. A web subscriber signs into the app and the server-side entitlement unlocks the same plan. An IAP subscriber can use the same account on the web.
   - Subscription management follows the purchase channel: Apple subscriptions use Apple’s manage/cancel interface; Restore Purchases restores eligible Apple transactions through the server entitlement. Web subscriptions use the Paddle customer portal. The UK app contains no external-purchase steering unless a separately approved region rule permits it.
   - Review access is comped; Apple is not expected to buy a subscription to reach features.

3. **Stripe job payments are separate**
   - Stripe Connect processes a customer’s payment to their electrician for real-world electrical work. These invoice/deposit payments are not purchases of MyTradePortal digital subscriptions and do not unlock app features. Paddle/Apple handle only the tradesperson’s platform subscription. Card details remain with Stripe.

4. **AI function and limits**
   - AI produces guide-priced drafts, triage replies, refinements and photo observations. Job context and photo content may be processed by the configured third-party LLM provider. Output may be wrong; the electrician must review/edit every quote before sending. It does not replace design, testing, certification or professional judgement.
   - Authenticated AI is subject to burst/fair-use protection (source defaults: 60 calls/hour; at 500/month the tenant moves to cheaper models, not a hard stop). The anonymous marketing demo is separate: one successful generation per visitor, endpoint limits 5/minute and 50/day for generation and 10/minute and 100/day for refinement. Review the authenticated tenant, not the anonymous website demo.

5. **Deletion and restoration**
   - Target deletion path: Settings → Delete account → export data if desired → type the tenant slug to confirm. Tenant-admin deletion revokes staff/customer access and document links, detaches payment providers as applicable, and anonymises personal data while retaining required financial records. It is permanent; there is no self-service account-restoration path.
   - Target purchase restoration path: Settings → Subscription → Restore Purchases. This restores subscription entitlement only; it does not reverse account deletion.
   - App Review must use the disposable deletion tenant. Backup restoration is disaster recovery, not an account-undo feature.

### #460 current blockers

- **BLOCKED — ENGINEERING:** add StoreKit IAP subscribe/restore/cancel management and server entitlement before claiming multiplatform IAP. No IAP SDK, StoreKit flow, or App Store server-notification handler exists in this base; mobile billing is explicitly read-only (`mobile/src/api/billing.ts:6-10`).
- **BLOCKED — ENGINEERING:** add an in-app tenant-admin deletion path. The only current route is `POST /tenants/me/offboard`; Settings ends at Log out (`mobile/src/screens/trade/SettingsScreen.tsx:242`). There is no account-restoration route.
- **BLOCKED — ENGINEERING:** implement or remove certificates/deposits from the launch/reviewer scope. Deposits are explicitly out of scope in `services/api/app/routers/invoices.py:942` despite appearing in plan features.
- **BLOCKED — OWNER:** provision real review credentials, code, mailbox, entitlement and seeded release-environment records above.

## Privacy & Permissions Audit

### Configuration and SDK evidence

`mobile/app.json` sets `supportsTablet:false`, declares `ITSAppUsesNonExemptEncryption=false`, and configures photo-library, location, microphone and speech-recognition strings. No generated `mobile/ios/**/Info.plist` exists in this worktree, so the final archive’s merged plist still requires inspection.

Relevant dependencies/flows: Expo SecureStore (credentials), ImagePicker (library uploads), Location (permission only), Notifications (Expo push token), SpeechRecognition, Stripe React Native, WebView/in-app browser, Expo Updates, TanStack Query/Zustand, and first-party analytics. The backend sends necessary AI context to an OpenAI-compatible provider and may pass analytics to PostHog. No mobile advertising, attribution, IDFA, AppTrackingTransparency, Sentry, Mixpanel, Amplitude, Firebase Analytics or direct PostHog SDK was found in `mobile/package.json` or the lockfile.

| Permission / area | Actual source behaviour | Audit result / required resolution |
|---|---|---|
| ATT / `NSUserTrackingUsageDescription` | No ATT key or tracking SDK found. First-party analytics sends random session IDs, normalised routes, actions, errors, performance, app/build/OS version with authenticated tenant/user context (`mobile/src/lib/analytics.ts`). | **No ATT prompt indicated by the audited source.** **BLOCKED — OWNER/PRIVACY:** confirm no downstream processor uses this data for cross-company tracking, targeted advertising, data brokerage or ad attribution before answering “No” to tracking. Add ATT and reassess labels if that changes. |
| Photo library | String present: attaching photos to jobs/quote requests (`mobile/app.json:46-49`). Multiple pickers upload selected images. | Appropriate purpose; declare Photos under User Content. Ensure AI photo-caption disclosure is visible before upload/generation. |
| Camera | No camera purpose string; all audited pickers call `launchImageLibraryAsync`, not `launchCameraAsync`. | Camera string is not required for current source. If capture is added, add `NSCameraUsageDescription` before using it and re-audit labels. |
| Location | Purpose string present, but the only Location call is `requestForegroundPermissionsAsync`; there is no read/watch/geocode call. Permission is requested after login for both roles (`mobile/src/lib/pushNotifications.ts:93-110`). | **GAP:** unnecessary/misleading prompt and “plan visits” purpose. Remove the plugin/request until location is used, or implement a clear contextual feature. Current source supports “location not collected”; do not declare precise location merely because permission is requested. |
| Notifications | Expo notification permission and Expo push-token registration exist. iOS has no custom `NSUserNotificationsUsageDescription` purpose key. | Declare Device ID/push token and notification usage. Add an in-app rationale before the system prompt as UX hardening; validate APNs delivery on a physical device. |
| Microphone / speech | Both strings exist, but the speech string says “on-device”. After an error, code silently retries with `requiresOnDeviceRecognition:false` (`mobile/src/components/ui/VoiceInputButton.tsx:59-73`). | **GAP:** audio may use Apple server-assisted recognition despite the on-device promise. Change the purpose string and show a just-in-time disclosure before fallback; disclose Apple speech processing and the resulting transcript data flow. Declare Audio Data conservatively and User Content for stored transcripts/job text. |
| AI processing | Privacy notice linked from Settings and required customer consent explains third-party LLM processing, mistakes and human review (`Privacy.tsx:52-68`). Quote UI labels AI and exposes confidence/assumptions. | **GAP:** no concise point-of-use notice that job/contact/photo data leaves the app for third-party AI before Generate/Refine/triage/photo analysis. Add “Job details, contact context and selected photos are sent to our AI provider to create this draft. Output may be wrong; review before sending.” Link the privacy notice and name the actual production provider in the subprocessor record. |
| Payments/financial data | Stripe handles card fields; app/backend handles invoice/payment metadata and business bank details. | Declare Financial Info and Purchases/payment history as applicable. Full PAN/CVV is not collected by MyTradePortal. Add IAP purchase history once IAP ships. |
| Analytics/diagnostics | Product interaction, user/tenant identifiers, device/push identifiers, crash type and performance are collected; optional server-side PostHog passthrough exists. | Declare Identifiers, Usage Data and Diagnostics linked to the user for app functionality/analytics. Confirm production PostHog configuration and retention. |
| Legal/privacy surface | Privacy page exists. Terms page says approved Terms are pending publication. | **BLOCKED — OWNER/LEGAL:** publish approved Terms and a working privacy/support contact before submission. Update privacy speech/IAP disclosures and effective date. |

### Proposed App Privacy label mapping

This is a source-based draft for App Store Connect, not a submitted declaration. “Linked” means associated with the tenant/user identity.

| Data category | Examples and use | Proposed answer |
|---|---|---|
| Contact Info | Name, email, phone, business/site address; account and service delivery | Collected; linked; app functionality |
| Financial Info | Business bank details, invoice/payment references and amounts; payment/reconciliation | Collected; linked; app functionality |
| Purchases | Subscription status and Apple/Paddle transaction references | Collected once billing ships; linked; app functionality |
| User Content | Photos, job descriptions, notes, messages, AI prompts/responses and transcripts | Collected; linked; app functionality |
| Audio Data | Microphone audio when dictation, including server-assisted fallback, is used | Collected by the speech processor; app functionality; owner/privacy confirm exact Apple data handling |
| Identifiers | User/tenant IDs, random session ID, Expo push token | Collected; linked; app functionality/analytics |
| Usage Data | Screens, actions, API performance and product interactions | Collected; linked; analytics/app functionality |
| Diagnostics | Error type, fatal/non-fatal outcome, app start/API timings, OS/build data | Collected; linked; analytics/app functionality |
| Location | Permission requested but no coordinates read in source | Not collected by current source; remove unused prompt and reconfirm archive behaviour |
| Tracking | No advertising/attribution flow found | No tracking, conditional on owner’s downstream-processor confirmation |

**Final privacy gate — BLOCKED — OWNER + QA:** inspect the built IPA’s merged `Info.plist` and bundled SDKs, complete every App Privacy answer in App Store Connect, and compare against the production LLM/PostHog/Stripe/Expo configuration. Static source review alone cannot sign off the shipped binary.

## App Store Connect Metadata Checklist

Owner-only App Store Connect actions are marked **BLOCKED**. Proposed copy deliberately excludes unsourced ratings, savings, certificates, deposits and offline claims.

### Product page copy

- [ ] **App name:** `My Trade Portal` — proposed, matches `mobile/app.json`. **BLOCKED — OWNER:** enter/confirm in App Store Connect.
- [ ] **Subtitle:** `AI Quotes, Jobs & Invoices` — proposed. **BLOCKED — OWNER:** enter/confirm.
- [ ] **Keywords:** `electrician,quotes,invoices,jobs,CRM,schedule,estimates,AI,contractor,UK` — proposed; avoid competitor names and unsupported claims. **BLOCKED — OWNER:** enter within Apple’s current field limit.
- [ ] **Description:** proposed:

  ```text
  My Trade Portal helps UK electricians manage enquiries, quotes, jobs, customers and invoices from one iPhone app.

  Create AI-assisted, guide-priced quote drafts from a job description, then review and edit every line before sending. Add selected photos, manage customer messages, schedule work, and give customers a branded portal for quotes, bookings and invoices.

  Features include:
  • Customer enquiries and AI-assisted quote drafting
  • Editable quotes, VAT and optional job-summary line styles
  • Jobs, appointments and calendar sharing
  • Branded customer portal and six-digit business code
  • Invoices, bank-transfer details and optional Stripe card payments
  • Staff invites, assignment and business branding

  AI output can contain mistakes and is provided as a drafting aid. You remain responsible for pricing, technical decisions, testing and certification.

  A My Trade Portal business subscription is required after any applicable free trial. Subscription options and terms are shown before purchase. Customer card payments for electrical work are processed separately through the electrician’s Stripe account.
  ```

  **BLOCKED — OWNER:** validate the final feature list against the submitted binary and enter the text.

### URLs and support

- [ ] **Marketing URL:** `https://www.mytradeportal.co.uk/` — source route exists. **BLOCKED — OWNER/QA:** confirm the production page and current launch (not beta/TestFlight) copy before entry.
- [ ] **Privacy policy URL:** `https://www.mytradeportal.co.uk/privacy` — substantive page exists. **BLOCKED — OWNER/LEGAL:** approve updated AI/speech/IAP disclosures and provide a functioning contact route; QA must return HTTP 200 in production.
- [ ] **Support URL:** proposed `https://www.mytradeportal.co.uk/help`. Guides exist, but the privacy page only points vaguely to support/Help and no monitored support address is evidenced. **BLOCKED — OWNER:** publish a monitored support contact and response route, then enter the final URL.
- [ ] **Terms:** `https://www.mytradeportal.co.uk/terms` currently contains a pending-publication placeholder. **BLOCKED — OWNER/LEGAL:** publish legally approved subscription, deletion and billing terms before launch.

### Screenshots and device support

- [x] **iPhone screenshots:** final edited iPhone 6.3" (1179×2556) and iPhone 6.9" (1320×2868) sets are committed in `docs/app-store/screenshots/iphone-6.3/` and `docs/app-store/screenshots/iphone-6.9/` (2026-12-29, commits `550e45f` and `cfb1806`, #539). Six scenes are supplied (dashboard, AI quote, invoice, payments, chat, quote requests) per the #528 UK-only iPhone-only decision. **BLOCKED — OWNER/QA:** upload to the correct App Store Connect display-size slots and verify the rebuilt binary’s device family remains iPhone-only.
- [x] **iPad screenshots:** `supportsTablet:false` (`mobile/app.json:11`). iPad support is deliberately disabled; only iPhone screenshots are required. **DONE — ENGINEERING:** updated `mobile/app.json` and documentation. **BLOCKED — OWNER/DESIGN + QA:** capture and upload the required iPhone scenes only; verify the rebuilt binary’s device family is iPhone-only.
- [ ] **Help screenshots:** 14 `shot` placeholders remain. **BLOCKED — OWNER/DESIGN:** replace with current captures or remove the frames before using Help as the support URL.
- [ ] **App icon/content rights:** icon is configured. **BLOCKED — OWNER:** confirm icon and all image/font/device-frame licences, including Mockuuups assets, permit App Store and marketing use.

### Declarations and review information

- [ ] **Age rating:** proposed lowest suitable rating based on audited utility content; no gambling, sexual content, violence, alcohol or unrestricted web browser was identified. Customer messaging/AI is present and must be answered accurately in Apple’s questionnaire. **BLOCKED — OWNER:** complete Apple’s current age-rating questionnaire against the release build and record the assigned rating; do not rely on this proposal.
- [ ] **Export compliance:** source declares `ITSAppUsesNonExemptEncryption=false`. Standard HTTPS/platform crypto is used. **BLOCKED — OWNER:** confirm the final binary uses no non-exempt encryption and complete the export-compliance questions for this submission.
- [ ] **Content rights:** **BLOCKED — OWNER:** declare that MyTradePortal Ltd owns or has permission for all app content, screenshots, logos, testimonials and third-party assets; retain evidence/licences.
- [ ] **DSA trader declaration / EU distribution:** legal entity shown on the site is `MyTradePortal Ltd`, but no verified legal address, phone, email, company number or VAT number is published in the audited footer/privacy page. **BLOCKED — OWNER:** choose distribution:
  - For EU distribution, select “trader” in App Store Connect and complete Apple’s DSA verification using the exact legal name, registered address, phone and email for MyTradePortal Ltd, then display the verified details as Apple requires; or
  - For UK-only distribution, restrict every storefront to the United Kingdom and record that decision in the release checklist. Reassess DSA before enabling any EU storefront.
- [ ] **App Review contact and credentials:** **BLOCKED — OWNER:** enter a monitored contact, real demo credentials/code, seeded-state notes and any mailbox access in App Review Information.
- [ ] **Small Business Program:** **BLOCKED — OWNER:** enrol the Apple Developer account and confirm acceptance before first sale. No enrolment action was attempted.
- [ ] **Submission:** **BLOCKED — OWNER:** complete all fields and manually approve/submit. No App Store submission was made.

## Marketing Claims Audit

The audit covered `web/landing/new design/app/src` and `web/app/src`. Findings below remain in source; “resolution” is the required correction, not a code change already applied. `web/app` hits were principally labelled mock/test data and computed dashboard metrics, not public testimonial evidence.

| Finding / evidence | Assessment | Required resolution |
|---|---|---|
| `HelpBody.tsx:71-86` renders **“Screenshot to come”**; 14 `shot` blocks in `content/help/articles.ts` | Launch placeholder | Replace every frame with an accurate current-build capture and alt text, or remove the `shot` block. Keep no placeholder renderer on the public support site. Re-grep for `Screenshot to come`. |
| `Problem.tsx:5-18`: **78% hire first responder**, **6hrs weekly admin**, **9/10 read reviews** | No citation, sample, date or methodology found | Add an adjacent verifiable source/date and ensure the claim matches the study population, or replace with qualitative pain-point copy without numbers. |
| `Testimonials.tsx:1-24`: three named testimonials, 14→60 reviews in four months, **5.0 average**, two **5 mins** claims, **24/7 AI** | No testimonial consent/source, rating dataset, timing study or uptime evidence found | Remove until evidence exists. For retention, obtain written consent and underlying records, identify incentivisation, scope/date the rating sample, and avoid representative-outcome framing without substantiation. Replace 24/7 with “AI-assisted enquiry triage”. |
| `Showcase.tsx:49`: **“real screens, no staged renders”** | Images are composites under `/mockups`; `scripts/mockup-device-frame.py` explicitly creates App-Store-style Mockuuups device renders | Replace with “Screens from our iOS app, shown in device frames. Illustrative data.” Ensure each depicted control matches the release build. |
| Setup time: `Hero.tsx:25-28` and `HowItWorks.tsx:25` say **5 minutes**; `HowItWorks.tsx:10` says couple of minutes; help says **about fifteen minutes** and includes 12 steps/Stripe | Contradictory and unmeasured | Use one measured claim with study method/date, or remove numbers everywhere: “Guided business setup; save and resume at any time.” |
| AI accuracy/review: Showcase and help correctly say review every line; privacy says output may contain mistakes | Quote guidance is broadly consistent | Retain and surface the same warning at AI point of use. Do not add accuracy percentages without eval methodology. |
| FAQ `articles.ts:408`: AI sends **“job descriptions, not your customer list”** | Conflicts with privacy notice: prompts may contain names, addresses, phone numbers and photo observations | Replace with “We send only the job context needed, which can include contact details and selected photos, to our approved AI provider. Your full customer list is not sent as a list.” |
| `FairUse.tsx`: “no allowances”, around 500 actions; FAQ says no allowances; code has 60/hour default and 500/month cheap-model route | “No credits” is accurate; “no allowances/no counting” obscures actual rate/fair-use controls | Standardise: “No credits or per-quote charges. Burst rate protection applies; sustained high usage may be routed to lower-cost models under fair use. We do not hard-stop normal use without review.” Confirm policy matches implementation. |
| `Showcase.tsx:4`: own App Store listing “add-on” with no price | Unpriced offer | Remove the sentence or publish the price, scope, requirements and availability before launch. |
| `articles.ts:238`: Stripe payout timing and “We don’t take a cut”; fees described but not quantified | Commercial/fee claim needs current agreement support | Publish the applicable Stripe processing/dispute fee amounts or a direct current fee link and clarify platform fee treatment. Owner/finance must verify against the live Connect setup. |
| Hero says customers download the app; FAQ correctly says no app is required | Can confuse availability | Use “Customers can use your branded web portal or the optional app with your six-digit code.” |
| Pricing `£25/£39/£69`, annual `£250/£390/£690` in landing/mobile/API | Contradicts PRD #450 and #459 target | Replace with £39/£59/£119 monthly and £390/£590/£1,190 annual, 1/5/15 seats, annual=10× monthly, explicitly ex VAT on web. See Price Matrix Verification. |
| Trial copy: launch surfaces say 14-day/no card; beta surfaces say free beta/no trial; 30-day extension is omitted from public copy | Mode-specific statements need one launch policy | Publish everywhere: “14-day free trial, no card. Send 3 AI quotes during the trial to extend it to 30 days in total from the original trial start.” Ensure Paddle/Apple trial presentation agrees. |
| `HowItWorks.tsx:5`: choose plan/create account in app; mobile says subscriptions set up on website | Contradicts target multiplatform IAP and current web-only flow | For the IAP release use “Create your business account, then choose an available subscription in-app; existing web subscribers sign in.” Obey regional external-purchase rules. |
| `Terms.tsx:20-24`: approved Terms pending | Public legal placeholder | Publish approved Terms and remove the placeholder before submission. |

**#463 acceptance result: FAIL / OPEN.** Zero placeholders and sourced-or-removed claims have not been achieved in this base. **BLOCKED — OWNER/MARKETING + ENGINEERING:** apply the resolutions, attach sources/consents where retained, then QA must re-run both scoped greps and a rendered desktop/mobile review.

## Clean-Device TestFlight E2E Script

**Original static execution status: NOT RUN.** No physical-device TestFlight session or live provider was used in that review. The appended independent run used local web builds, not TestFlight; native/provider steps remain blocked. Record build number, iOS version, device, storefront, backend release, tester, timestamps, screenshots and sanitized logs for each executed device run.

### Preconditions — all BLOCKED

1. **BLOCKED — OWNER:** distribute the release-candidate TestFlight build to a clean Apple sandbox tester and supply the build number, review accounts/code/mailbox and comped entitlement.
2. **BLOCKED — OWNER:** configure the release-candidate backend with test-mode Stripe/Paddle and non-production AI/email credentials; supply a monitored Mailpit/review inbox. Never point this script at live cards or customer data.
3. **BLOCKED — ENGINEERING:** ship IAP subscribe/restore/manage, in-app deletion, trial-expiry email and the launch feature set. Current base cannot complete those steps.
4. Reset the device by removing prior app installs/profiles for this app and sign into the sandbox Apple Account only when prompted. Do not erase the device or destroy backend data.

### Test cases

| ID / status | Steps | Expected evidence |
|---|---|---|
| E01 Signup/verification — **BLOCKED: TestFlight + review mailbox** | Launch; choose Set up my business; create a new synthetic staff account with unique email/password; complete account step; check inbox if prompted; cold-close/relaunch and sign in. | Account created, session persists, no unexpected verification dead end. If no verification gate exists, record that fact rather than inventing one. Save screenshot and auth result. |
| E02 Onboarding — **BLOCKED: TestFlight** | Complete identity, address/service area, VAT, compliance, services, branding, review, bank details, card-payment choice and plan step. Background/resume once. Decline unnecessary permissions; later test photo/notification/speech permission rationales independently. | Tenant and six-digit code created; all values persist; no forced payment; final dashboard reachable; plist prompt text matches actual processing. |
| E03 AI quote — **BLOCKED: configured non-production LLM + TestFlight** | Create a synthetic lead; add job text and a non-sensitive photo; tap Generate AI quote; inspect third-party AI notice; refine one AI line and manually edit another; verify totals/VAT; send to review customer. | Point-of-use AI disclosure present; draft/refine succeeds or fail-open message is accurate; manual line preserved; confidence/assumptions visible; guide-price/human-review warning present; no real customer data used. |
| E04 Customer code/magic link — **BLOCKED: live test email + physical browser/device** | Note code in Settings. In a clean customer session enter it; verify correct business branding. Register/sign in with synthetic customer password. On the tenant web portal request a magic link; consume the emailed single-use link; retry the consumed link. | Correct tenant only; password session works without email-verification bypass; magic link opens portal, reaches quotes, and reused link is rejected with resend option. |
| E05 Quote acceptance — **BLOCKED: E03/E04** | As customer open the sent quote via portal/email token; choose date preferences if offered; accept; as staff inspect quote and draft job; adopt/convert and schedule around existing jobs. | Status becomes approved; customer/staff views agree; no duplicate jobs; tentative draft does not block calendar; confirmed job/notifications are correct. |
| E06 Invoice + Stripe test payment — **BLOCKED: Stripe test configuration; deposit journey unimplemented** | Create/send invoice from accepted quote. Open customer pay link in the test environment. Use Stripe’s documented test card `4242 4242 4242 4242`, future expiry/CVC only in Stripe test mode. Verify webhook/payment/paid state. Separately attempt the specified deposit flow only if implemented. | Correct amount and connected account; no PAN reaches app backend; webhook is idempotent; customer and staff see paid receipt/status. Deposit expected result cannot be executed on current base. No live card used. |
| E07 Trial extension/expiry email → Paddle — **BLOCKED: missing email implementation + sandbox/time fixture** | On a separate test tenant verify initial 14-day/no-card trial. Send 3 AI quotes and verify one 30-day extension from the third send. On another tenant advance the controlled test clock beyond trial end (never edit production data); run scheduler; inspect email; follow its Paddle sandbox link and complete only a sandbox checkout. | Status changes `trialing`→`trial_expired`; paywall appears; exactly one localized expiry email with correct plan/Paddle link is delivered; sandbox webhook reactivates the same subscription row. Current source only flips status and has no expiry email, so this is a known failure prerequisite. |
| E08 IAP subscribe/restore/cancel — **BLOCKED: IAP not implemented + Apple sandbox/owner** | With sandbox Apple Account, purchase each auto-renewable plan only in Sandbox; force webhook/notification sync; reinstall/cold launch; tap Restore Purchases; cancel via Apple sandbox subscription management; verify entitlement through period end and expiration using Apple’s accelerated sandbox timing. Test a Paddle-bought account separately for multiplatform unlock. | Apple transaction and server entitlement agree; no duplicate subscription; restore works on clean device; manage/cancel uses Apple; Paddle and Apple unlock same business features; no UK external-purchase steering. Not executable on current base. |
| E09 Account deletion — **BLOCKED: no in-app flow + disposable test tenant/owner** | On disposable tenant export data first; choose Settings → Delete account; test wrong slug cancellation, then correct slug confirmation; try old staff JWT, customer login, magic link and public quote/invoice links; inspect sanitized audit/retention evidence. | Access/tokens revoked; tenant inactive; PII anonymised; required financial rows retained; provider cleanup result surfaced/reconciled; app returns to signed-out state. No restore promised. Current base has API only, so UI step is not executable. |
| E10 Final clean-session smoke — **BLOCKED: all above** | Delete/reinstall the TestFlight build; restore staff and customer sessions with credentials; restore IAP; exercise iPhone layouts only (`supportsTablet:false`); test denied permissions and offline/error messaging. | No stale Keychain data crosses accounts incorrectly; core navigation works; iPhone layout is usable; denied permissions leave a usable typed/manual path. |

### Exit criteria for #464

All E01–E10 executed on the exact release-candidate build with evidence attached, no open P0/P1 defect, payment tests confirmed sandbox-only, and owner sign-off attached to PRD #450. Current result is **NO-GO / NOT SIGNED OFF**.

## Price Matrix Verification

### PRD #450 target versus current source

| Plan | Seats | PRD web monthly / annual | Current API, landing fallback and mobile fallback | Verification |
|---|---:|---|---|---|
| Sole Trader | 1 | £39 / £390 | £25 / £250 (`plans.py:98-108`, `pricing-tiers.ts:38`, `PlanPaymentStep.tsx:29-42`) | **MISMATCH** |
| Pro | 5 | £59 / £590 | £39 / £390 (`plans.py:109-119`, `pricing-tiers.ts:58`, `PlanPaymentStep.tsx:43-55`) | **MISMATCH** |
| Team | 15 | £119 / £1,190 | £69 / £690 (`plans.py:120-130`, `pricing-tiers.ts:79`, `PlanPaymentStep.tsx:56-68`) | **MISMATCH** |

PRD rule confirmed: flat per business, annual = 10× monthly, 14 days/no card, extension to 30 days after 3 sent AI quotes. Actual extension is **30 days from the third send**, not merely 30 days from original signup (`services/api/app/trial.py:10-17`). Web prices must state **ex VAT**; current pricing, subscribe and mobile plan surfaces have no ex-VAT wording.

### IAP arithmetic check (15% Small Business Program assumption)

These are arithmetic illustrations before any storefront tax/VAT adjustment, not final Apple tier approval.

| Plan | PRD suggested monthly IAP | Monthly × 85% vs £ web net target | Minimum annual gross at annual/0.85 | Annual tier status |
|---|---|---|---|---|
| Sole | £44.99 | £38.24 vs £39 → **£0.76 short** | £458.82 | **BLOCKED — choose final tier** |
| Pro | £69.99 | £59.49 vs £59 → £0.49 above | £694.12 | **BLOCKED — choose final tier** |
| Team | £139.99 | £118.99 vs £119 → approximately equal | £1,400.00 | **BLOCKED — choose final tier** |

The PRD’s £44.99 Sole suggestion does **not** meet exact “net the same” arithmetic at 85%; £45.88 is the mathematical gross threshold before tax treatment. Annual prices must not be guessed from monthly prices.

- **BLOCKED — OWNER (#457):** enrol and confirm acceptance into Apple’s Small Business Program before first sale; record the acceptance date/evidence privately.
- **BLOCKED — OWNER/FINANCE (#457):** select actual available Apple monthly/annual tiers using App Store Connect proceeds by storefront, confirm UK VAT treatment, and document final customer-facing gross IAP prices and net proceeds. Do not use the simple 85% illustration as tax advice.
- **BLOCKED — ENGINEERING (#459):** update `services/api/app/plans.py`, landing `pricing-tiers.ts`, mobile `PlanPaymentStep.tsx`, subscribe/paywall/FAQ/guides and Paddle catalogue together; make ex-VAT web wording and launch trial copy consistent. Verify dynamic `/billing/plans` and Paddle prices resolve to the same final catalogue.
- **BLOCKED — OWNER/LEGAL (#459):** approve UK B2B ex-VAT web wording and IAP consumer-price wording before publication.

Supporting grep outcomes are listed in Marketing Claims Audit: setup times, account/subscribe location, beta versus paid-trial wording, optional customer app, unquantified Stripe fees and unpriced own-listing add-on all require resolution. #457/#459 remain **OPEN / NOT VERIFIED IN APP STORE CONNECT OR PADDLE**.

## Release evidence required next

1. Engineering supplies the IAP/deletion/trial-email/feature-complete release candidate and removes launch-scope contradictions.
2. Owner completes every **BLOCKED — OWNER** action above, including credentials, legal/DSA, support/privacy/terms, Small Business Program, final tiers and declarations.
3. QA inspects the final merged plist/SDK inventory, repeats scoped greps, captures valid iPhone screenshots only, and executes E01–E10 on physical TestFlight devices with sandbox providers.
4. Only after those results are attached can this report’s **NOT READY / NOT RUN** status be changed and the issues be considered for closure.


---

## Independent local verification — 2026-12-25

- Run: `reports/qa/2026-12-25T00-05-02/`; machine-readable results: `metadata.json`; detailed summary: `summary.md`.
- Targets: mobile Expo web build at `http://localhost:8090`, production-built landing/portal SPA at `http://localhost:3000`, local FastAPI at `http://localhost:8000`, and local Mailpit.
- Method: fresh synthetic tenant/customer, browser interactions with screenshots and fresh accessibility snapshots, quoted API/Mailpit output, and focused API integration tests. No production account, live provider, real card, purchase, submission, or physical-device operation was used.
- The original static audit was `647a36c`. The worktree advanced externally to `90e59d0` during the run; that head includes the preserved report and newer trial-email/pricing changes. E07 is therefore **BLOCKED**, rather than failed against the obsolete missing-email finding. No merge was performed by QA.
- **Current result: NO-GO. PASS 1 / FAIL 5 / BLOCKED 4 / UNVERIFIED 0.** The only scenario-level pass is the local E05 quote-acceptance journey using a manual quote fixture.

### Updated E01–E10 matrix

| ID | Status | Quoted evidence | Notes |
|---|---|---|---|
| E01 Signup/verification — #482 | **FAIL** | `generic [ref=f4e36]: Invalid email or password.` ([snapshot](../../reports/qa/2026-12-25T00-05-02/evidence/step-24-then-signin-resume.yml)) | Uninterrupted signup and post-completion sign-in pass (`Dashboard`, [step 39](../../reports/qa/2026-12-25T00-05-02/evidence/step-39-then-dashboard.yml); [step 46](../../reports/qa/2026-12-25T00-05-02/evidence/step-46-then-relogin.yml)). Reload after the Account step reset the wizard and sign-in returned 401 because provisioning occurs later at Review. No verification gate was presented. TestFlight remains unexecuted. |
| E02 Onboarding — #482 | **FAIL** | `generic [ref=f2e30]: "Step 1 of 12: Welcome"` ([snapshot](../../reports/qa/2026-12-25T00-05-02/evidence/step-17-then-onboarding-resume.yml)) | All 12 wizard steps completed and Settings showed the six-digit code `420656` ([step 40](../../reports/qa/2026-12-25T00-05-02/evidence/step-40-when-settings.yml)). Reload at Tax returned to Welcome and reopened Account with empty fields, so resume fails. Native permission checks remain device-blocked. |
| E03 AI quote — #483 | **FAIL** | `Quote generation failed` and `Please try again, or build the quote manually.` ([snapshot](../../reports/qa/2026-12-25T00-05-02/evidence/step-78-then-ai-started.yml)); `Could not store file: Could not connect to the endpoint URL` ([upload response](../../reports/qa/2026-12-25T00-05-02/evidence/photo-upload-response.txt)) | Lead `799214CD` and job details reached staff. AI fail-open messaging is accurate. Photo selection raised an uncaught `removeChild` browser error and upload returned 503 while local object storage was down. No point-of-use third-party AI notice was present in the full intake snapshot. AI refine/manual-line preservation was unverified because no draft was produced. The customer request still said `1 quote generating` after failure ([step 102](../../reports/qa/2026-12-25T00-05-02/evidence/step-102-then-ipad-customer.yml)). |
| E04 Customer code/magic link — #480, #481 | **FAIL** | `[POST] http://localhost:8000/customer/auth/magic => [200] OK` ([clean replay requests](../../reports/qa/2026-12-25T00-05-02/evidence/magic-replay-requests.txt)) | Code lookup, password registration, Mailpit delivery and first consumption pass. The same consumed token succeeded again in a separate clean browser and rendered the customer Quotes page ([step 61](../../reports/qa/2026-12-25T00-05-02/evidence/step-61-then-magic-replay-clean.yml)); expected single-use rejection/resend did not occur. The authenticated portal analytics 403 tracked by #481 is separately quoted below. |
| E05 Quote acceptance | **PASS** | `Accepted` ([customer snapshot](../../reports/qa/2026-12-25T00-05-02/evidence/step-87-then-quote-accepted.yml)); `2026-12-29, 09:00 – 13:00` ([job snapshot](../../reports/qa/2026-12-25T00-05-02/evidence/step-90-then-booking-confirmed.yml)); `"linkedCount":1` ([API output](../../reports/qa/2026-12-25T00-05-02/evidence/quote-job-count.txt)); `1 booking` ([calendar snapshot](../../reports/qa/2026-12-25T00-05-02/evidence/step-94-then-calendar-29.yml)) | Manual £600 quote used because no LLM draft was available. Staff/customer totals agree. Ranked dates `2026-12-29, 2026-12-30` persisted; first choice became the confirmed four-hour job. Exactly one linked job appears. Mailpit records quote, acceptance, booking and invoice emails, including `Date Tuesday 29 December 2026 Time 09:00 - 13:00` ([email evidence](../../reports/qa/2026-12-25T00-05-02/evidence/my-customer-emails.json)). This is a local web pass, not a TestFlight or live-AI pass. |
| E06 Invoice + Stripe test payment — #484, #485 | **FAIL** | `[GET] http://localhost:8000/customer/invoices/b9ef3d1d-0a2f-46aa-ae6e-d9d43a8c86e4 => [401] Unauthorized` ([requests](../../reports/qa/2026-12-25T00-05-02/evidence/invoice-detail-requests.txt)) | Job-linked `INV-001` mirrored the £600 quote and the customer portal showed the correct bank-transfer reference. Staff invoice detail stayed blank and incorrectly called the customer endpoint with a staff session ([blank screenshot](../../reports/qa/2026-12-25T00-05-02/evidence/step-97-then-invoice-created.png)). The create-invoice deep-link failure tracked by #485 is separately quoted below. Stripe test card/webhook and deposit steps were not run. No live card was used. |
| E07 Trial extension/expiry email → Paddle | **BLOCKED** | `14 passed, 1 warning in 7.20s` ([pytest output](../../reports/qa/2026-12-25T00-05-02/evidence/trial-tests.txt)) | Trial creation, three-sent-AI-quote extension, expiry state and access gates pass integration tests. Head `90e59d0` now contains trial-expiry email code, but no controlled scheduler/email delivery run was performed. Paddle sandbox checkout/reactivation requires provider configuration. |
| E08 IAP subscribe/restore/cancel | **BLOCKED** | `mobile/app/(trade)/billing.tsx` declares `no purchase surface in-app`; `mobile/src/api/billing.ts` describes web-managed subscriptions | StoreKit/IAP purchase, restore, cancel and Apple server entitlement are absent. Apple sandbox owner/device and Paddle multiplatform verification were not available. |
| E09 Account deletion | **BLOCKED** | `7 passed in 4.04s` ([offboarding pytest output](../../reports/qa/2026-12-25T00-05-02/evidence/offboarding-tests.txt)) | API offboarding integration tests pass. Settings ends at `Log out` with no `Delete account` control ([snapshot](../../reports/qa/2026-12-25T00-05-02/evidence/step-40-when-settings.yml)), so the in-app flow remains unexecutable. The open `feat/launch-entitlement-deletion` PR has no mobile diff from `origin/main`; its backend changes do not unblock this UI step. Disposable-tenant owner/provider reconciliation is not signed off. |
| E10 Final clean-session smoke — #486 | **BLOCKED** | `QA Launch Electrical 000502` ([iPad staff snapshot](../../reports/qa/2026-12-25T00-05-02/evidence/step-101-then-ipad-staff.yml)); `Consumer unit` ([iPad customer snapshot](../../reports/qa/2026-12-25T00-05-02/evidence/step-102-then-ipad-customer.yml)) | Fresh staff/customer sessions and 390px/1024px web layouts render core data. **iPad app support was disabled after this run (`mobile/app.json` `supportsTablet:false` on 29 Dec 2026); final verification targets iPhone layouts only.** The #486 frozen-lockfile/web-image retest passed at `c67517f` (below), but physical TestFlight reinstall, stale Keychain, IAP restore, native denied permissions, offline/error behaviour and APNs checks remain unexecuted; earlier E01–E06 failures also block final sign-off. |

### Fix-branch and issue retest — 2026-12-25

- **#486 root-cause retest: PASS.** On `qa/launch-verification@c67517f`, `pnpm install --frozen-lockfile` returned `Lockfile is up to date, resolution step is skipped` ([install log](../../reports/qa/2026-12-25T01-30-07/evidence/step-01-then-frozen-install.txt)). `docker compose build web` completed its own frozen install with `+ vite 7.3.8` and finished `Image launch-qa-web Built` ([build log](../../reports/qa/2026-12-25T01-30-07/evidence/step-02-then-docker-web-build.txt)). A fresh-clone full `docker compose up -d` was not run; this targeted pass does not change E10's device/provider blockers.
- **#480–#485: no pushed fix was available to retest.** The local `fix/launch-mobile-qa-regressions` and `fix/launch-web-qa-regressions` refs remained at base `71e0046`, with no corresponding remote branches or issue-specific commits. Their original failures and matrix verdicts therefore stand.
- `origin/feat/launch-entitlement-deletion` was at `ada8f85`; its diff from `origin/main` is backend-only. Settings still ends at `Log out`, so E09 remains **BLOCKED** on the in-app flow and disposable-tenant/provider checks.
- Retest artifacts: `reports/qa/2026-12-25T01-30-07/metadata.json` and `summary.md` (gitignored). The latest E01–E10 result remains **PASS 1 / FAIL 5 / BLOCKED 4 / UNVERIFIED 0**.

### Newly observed failures and blockers

1. **#482 Mid-signup persistence:** reload after Account returned to `Step 1 of 12: Welcome` ([snapshot](../../reports/qa/2026-12-25T00-05-02/evidence/step-17-then-onboarding-resume.yml)), discarded entered values, and the credentials returned `Invalid email or password.` ([snapshot](../../reports/qa/2026-12-25T00-05-02/evidence/step-24-then-signin-resume.yml)) because tenant provisioning happens at Review.
2. **#480 Magic-link replay:** two independent clean browser sessions exchanged the same token successfully; the replay log quotes `[POST] http://localhost:8000/customer/auth/magic => [200] OK` ([requests](../../reports/qa/2026-12-25T00-05-02/evidence/magic-replay-requests.txt)), contradicting the single-use requirement.
3. **#483 Photo pipeline:** Expo web selection raised `Failed to execute 'removeChild' on 'Node': The node to be removed is not a child of this node.` ([snapshot](../../reports/qa/2026-12-25T00-05-02/evidence/step-70-then-photo-added.yml)); the staged upload returned 503 while local RustFS/MinIO was unavailable. The request could continue despite `Consumer unit photo required` copy.
4. **#483 AI state/disclosure:** the intake lacked a point-of-use third-party AI notice; after generation failure, staff saw the correct failure banner but the customer request still said `1 quote generating` ([snapshot](../../reports/qa/2026-12-25T00-05-02/evidence/step-102-then-ipad-customer.yml)).
5. **#484 Staff invoice detail:** blank screen plus `[401] Unauthorized` from `/customer/invoices/{id}` under a valid staff session ([requests](../../reports/qa/2026-12-25T00-05-02/evidence/invoice-detail-requests.txt)).
6. **#485 Invoice-create deep link:** `/invoice/new?jobId=…` emitted a React render-time navigation warning and did not render the form; the resulting snapshot instead contains `The action 'GO_BACK' was not handled by` and the Dashboard navigation ([snapshot](../../reports/qa/2026-12-25T00-05-02/evidence/step-96-when-invoice-new.yml)). The API creation path succeeded with required `contact_id` + `job_id`.
7. **#481 Portal analytics:** authenticated portal quote detail emitted `POST /analytics/events => 403 Forbidden` while the quote itself loaded with 200 ([preserved run summary](../../reports/qa/2026-12-25T00-05-02/summary.md)).
8. **#486 Local full-stack build:** the original run records `^7.3.7` versus `^7.2.4` and frozen-lockfile rejection ([preserved run summary](../../reports/qa/2026-12-25T00-05-02/summary.md)). The current-head install and web-image retest passed; see above.
9. **Local object storage:** existing `mtp_minio` (RustFS) repeatedly logged `[FATAL] Server runtime failed: File access denied`; this is a local infrastructure blocker contributing to the photo 503.
10. **Local magic-link harness:** Vite dev and preview both proxied `/auth/magic` to FastAPI, producing a JSON 404. Serving the production-built SPA with a plain static SPA server allowed the real browser flow to run; this was a test-harness workaround, not a product-code change.

### Owner/provider/legal gates still BLOCKED

| Gate | Why it remains blocked |
|---|---|
| Real-card payment against live Stripe keys | No live key, real card, or owner/provider verification was used. Even the Stripe test-mode payment remains unexecuted. |
| Live SMS delivery to a real handset | No provisioned SMS Works delivery and physical handset verification occurred. |
| Background push on a physical device | No TestFlight/APNs physical-device run occurred. |
| Legal pages with final owner details and solicitor approval | [Production Terms](https://www.mytradeportal.co.uk/terms) still says `The approved Terms of Service are pending publication.` [Privacy](https://www.mytradeportal.co.uk/privacy) exists, but final legal/company/contact approval is not evidenced. |
| App Store submission/approval | No owner submission or Apple approval occurred. Review estate, final binary metadata, screenshots, declarations and IAP also remain open. |

### Verification audit

The original run metadata was reopened and audited programmatically. All **15 passed Then steps** have existing on-disk evidence containing the exact quoted text; there are **0 violations and 0 downgrades**. Grouped step totals are **23 passed / 6 failed / 2 unverified / 10 skipped** across 41 steps. The #486 retest metadata was also reopened and audited: **2 passed Then steps, 0 violations, 0 downgrades**. Thus **17 passed Then steps** across the preserved run and targeted retest have exact on-disk quotes. The matrix still computes to **PASS 1 / FAIL 5 / BLOCKED 4 / UNVERIFIED 0**, and all seven issues #480–#486 are linked to scenario rows and quoted evidence. `BLOCKED` in this matrix covers the four scenarios whose remaining work is dominated by provider/device prerequisites; no owner-only gate is marked passed from code completion or green tests.
