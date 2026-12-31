# App Store Connect metadata

Fill remaining `[OWNER: ...]` fields before submission. Legal URLs and public copy were verified in production after PR #531 on 28 December 2026.

## App Information

| Field | Value |
|-------|-------|
| Name | My Trade Portal |
| Subtitle | AI Quotes, Jobs & Invoices |
| Category | Business |
| Secondary Category | Productivity |
| Content Rights | [OWNER: confirm all screenshots/content rights and asset/font/device-frame licences] |

## Pricing and Availability

| Field | Value |
|-------|-------|
| Price | Free app with in-app subscriptions |
| Apple account conversion | Individual-to-organisation request submitted for My Trade Portal Limited; awaiting Apple |
| Small Business Program | [OWNER: enrol after conversion/agreements and record approval/effective date] |
| Territories | **UK only** at launch. EU DSA trader registration is deferred until EU demand is evidenced (#528, STORE-METADATA-013, 2026-12-30) |

## App Review Information

| Field | Value |
|-------|-------|
| Sign-in required? | Yes |
| Demo account | See `reviewer-accounts.md`; real credentials remain unconfigured |
| Contact information | John Shand · compliance@mytradeportal.co.uk · [OWNER: monitored phone if required] |
| Notes | See `review-notes.md` |

## App Store Screenshots

Use `screenshot-inventory.md` as the required shot list, capture manifest and acceptance gate. Current-release iPhone assets are committed in-repo; the upload gate is placing each file in the correct App Store Connect display-size slot.

| Device class | Current Apple target | Committed scene set | Repository path | Status |
|------------|----------------------|--------------------|-----------------|--------|
| iPhone 6.3" (Dynamic Island, medium) | 1179 × 2556 px portrait (`1206 × 2622` also accepted) | Six scenes: dashboard, AI quote, invoice, payments, chat, quote requests | `docs/app-store/screenshots/iphone-6.3/` (commit `550e45f`, #539) | **IN REPO** — upload to 6.3" slot |
| iPhone 6.9" (Dynamic Island, large) | 1320 × 2868 px portrait | Same six scenes at large size | `docs/app-store/screenshots/iphone-6.9/` (commit `cfb1806`, #539) | **IN REPO** — upload to 6.9" slot |
| iPad 13-inch | Not required — `supportsTablet: false` in `mobile/app.json` | N/A | Archived outside repo | iPhone-only launch; verify rebuilt binary device family is iPhone-only before upload |

Apple allows one to ten PNG/JPEG screenshots per required device size and prohibits alpha/transparency. The committed PNGs are 8-bit RGB, non-interlaced, with no alpha channel. Historical 787 × 1635 mockups and September 2026 `docs/screenshots/` captures are not submission evidence.

## App Description (max 4,000 chars)

```text
My Trade Portal helps UK electricians manage enquiries, quotes, jobs, customers and invoices from one iPhone app.

Create AI-assisted, guide-priced quote drafts from a job description, then review and edit every line before sending. Add selected photos, manage customer messages, schedule work, and give customers a branded portal for quotes, bookings and invoices.

Features include:
• Customer enquiries and AI-assisted quote drafting
• Editable quotes, VAT and optional job-summary line styles
• Jobs, appointments and calendar sharing
• Branded customer portal and six-digit business code
• AI-assisted Amendment 4 EICR drafts and C1/C2 remedial quotes on Pro/Team
• Invoices, bank-transfer details and optional Stripe card payments
• Staff invites, assignment and business branding

AI output can contain mistakes and is provided as a drafting aid. You remain responsible for pricing, technical decisions, testing and certification.

A My Trade Portal business subscription is required after any applicable free trial. Subscription options and terms are shown before purchase. Customer card payments for electrical work are processed separately through the electrician’s Stripe account.
```

## Keywords (max 100 chars)

```text
electrician,quotes,invoices,jobs,CRM,schedule,estimates,AI,contractor,UK
```

## Public URLs

| Field | Value | Production status |
|-------|-------|-------------------|
| Support URL | https://www.mytradeportal.co.uk/help | Live; mailbox evidence remains #529 |
| Marketing URL | https://www.mytradeportal.co.uk | Live |
| Privacy Policy URL | https://www.mytradeportal.co.uk/privacy | Published and browser-verified 28 Dec 2026 |
| Terms of Use URL (EULA) | https://www.mytradeportal.co.uk/terms | Published and browser-verified 28 Dec 2026 |
| Data Processing Agreement | https://www.mytradeportal.co.uk/dpa | Published and browser-verified 28 Dec 2026 |
| Sub-processor register | https://www.mytradeportal.co.uk/subprocessors | Published and browser-verified 28 Dec 2026 |

## App Privacy Details

| Data type | Used for | Linked to user | Used to track |
|-----------|----------|----------------|---------------|
| Contact Info | App functionality, account management | Yes | No |
| User Content | Photos, job descriptions | Yes | No |
| Identifiers | Account security | Yes | No |
| Usage Data | Product analytics | Yes | No |
| Diagnostics | Crash reporting | No | No |

Location is not requested in the current build. Photo library access is used, not camera.

Optional photo-AI analysis of job photos is performed by **OVHcloud AI Endpoints (EU datacentres; not France-guaranteed and no region choice)** using Qwen vision models. OVHcloud was confirmed as the launch photo-AI provider under #528 / AI-PRIVACY-023 (2026-12-29); first-party Moonshot vision remains blocked. Photo-AI is active only after Art. 28 DPA verification and explicit UK/EEA endpoint configuration in Railway. Photo inputs are processed in real time, not retained, and not used for model training.

[OWNER: reconcile with the final release IPA, merged Info.plist, SDK privacy report and App Store Connect privacy questionnaire]
