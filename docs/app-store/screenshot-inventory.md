# App Store screenshot inventory and capture plan

Status: **required current-release assets are not ready**. This is the capture and acceptance list for #462 and the clean-device evidence in #464. Do not mark either issue complete from the presence of historical images.

## Apple's current requirements

Checked against Apple's [Screenshot specifications](https://developer.apple.com/help/app-store-connect/reference/app-information/screenshot-specifications/) on 28 December 2026.

- Supply at least one and no more than ten PNG/JPEG screenshots for each required device class. This plan uses eight.
- Images cannot contain alpha channels/transparency.
- **Required iPhone target:** iPhone with Dynamic Island, medium display. Capture the paired iPhone 17 Pro at **1206 × 2622 px portrait**. Apple also accepts 1179 × 2556 px for this class. The app is portrait-only.
- **Required iPad target while `mobile/app.json` has `supportsTablet: true`:** iPad 13-inch at **2064 × 2752 px portrait**; Apple also accepts 2048 × 2732 px. Capture the same eight scenes in iPad portrait and check both the app and its text at that size.
- Supplying the required highest-resolution assets allows Apple to scale for other displays. Upload additional sizes only if the scaled output fails visual review.
- App previews are optional and are outside this screenshot inventory.

If iPad support is disabled deliberately, rebuild and rerun the native audit before removing the iPad requirement.

## Existing assets and their disposition

| Existing asset group | Current use | Submission disposition |
|---|---|---|
| `web/landing/new design/app/public/assets/mockups/app-store-*.png` | Seven device-framed 787 × 1635 composites | Copy/layout references only. Wrong submission dimensions and not current-release evidence. |
| `docs/screenshots/mobile/` and `docs/screenshots/web/` | Historical visual record captured 1 September 2026 | Do not submit. They predate the current UI and include removed certificate/deposit/offline scope. |
| `docs/journey-proof/` | Feature-specific historical QA evidence | Retain as QA history. Do not treat it as the current App Store set. |
| Current TestFlight release captures | Required final source | **Missing. Capture all scenes below from one reviewed build.** |

## Capture prerequisites

- Record the release source SHA, TestFlight build number, device model, iOS/iPadOS version, storefront, backend release and capture timestamp.
- Use the exact submission candidate and the isolated synthetic review estate from #460. Do not use real customer data.
- Use a complete but plausible business: App Review Electrical, logo, brand colour, bank details, active Pro entitlement, one staff owner, customers, quotes, jobs and invoices.
- Use realistic UK dates (`dd/mm/yyyy`), GBP values to two decimals and plausible working-hour appointments. No raw enum values, loading indicators, empty-error states, debug controls or placeholder text.
- No passwords, bearer tokens, magic-link tokens, card details, provider credentials, personal email addresses or real customer details may appear.
- Do not show deposits/partial payments. Certificate imagery must be limited to the actual Amendment 4 EICR draft/review flow under #49, with no automated-compliance claim. Offline claims are limited to recent-job viewing and queued job edits under #48; do not imply offline AI, payments or uploads.
- Do not add unsourced ratings, savings, setup-time or performance claims. Any comparison claim remains gated by #479.
- Keep all eight scenes in the same order for iPhone and iPad. Capture cleanly at the listed native size, without cropping the UI to fit a device frame.

## Required App Store product-page set

| Order | Scene and route | Required visible state | Suggested caption | Filename | Status |
|---:|---|---|---|---|---|
| 1 | Trade dashboard — `/(trade)/dashboard` | Business name, accurate today/scheduled work, quotes and invoice summaries; no stale completed job shown as upcoming | Your business, today | `01-dashboard.png` | REQUIRED — capture current build |
| 2 | AI quote intake — `/(trade)/quote-intake` | Filled synthetic job description, customer, optional site details and the AI-processing/photo notices | From job details to a draft quote | `02-quote-intake.png` | REQUIRED — capture current build |
| 3 | AI quote review — `/(trade)/quote/[id]` | Generated line items, GBP totals, AI confidence/assumptions and the mandatory electrical-draft verification warning | AI drafts. You check every line | `03-ai-quote-review.png` | REQUIRED — capture current build |
| 4 | Jobs — `/(trade)/calendar` | Jobs List view plus Week view evidence; fixed filters, ISO week label and scheduled synthetic jobs | Work organised around your day | `04-jobs-calendar.png` | REQUIRED — capture current build |
| 5 | Branded customer enquiry — tenant portal `/` | Tenant logo/colours, synthetic customer details and job description, photo/privacy guidance | Your branded customer portal | `05-customer-enquiry.png` | REQUIRED — capture current build |
| 6 | Customer quote review/acceptance — tenant portal `/quotes/[id]` | Quote lines, totals, availability-aware date choices and accept action | Easy quote review and date choices | `06-customer-quote.png` | REQUIRED — capture current build |
| 7 | Invoice and branded PDF — `/(trade)/invoice/[id]` and its PDF view | Invoice number, UK dates, wrapped line items, logo/brand colour, total and tenant payment details | Branded invoices, ready to send | `07-branded-invoice.png` | REQUIRED — capture current build |
| 8 | StoreKit subscription paywall — `/paywall` | Real App Store product names/prices, duration, trial and auto-renewal disclosure, Restore Purchases and Terms/Privacy links | Clear plans and a 14-day trial | `08-subscription.png` | REQUIRED — capture after StoreKit products are configured |

Captions above are capture guidance, not approved marketing overlay copy. If captions are added to images, keep them legible and substantiated. Raw screenshots without captions are acceptable.

### Conditional screenshot rules

- If card payments are not configured and verified for the review tenant, show bank-transfer details and omit card-payment claims from the invoice caption.
- If StoreKit products cannot return real prices, the paywall shot is blocked; do not substitute mocked StoreKit prices.
- Do not use the removed certificate screens found in the historical September set.
- Accounting sync may appear only if the final release includes working provider OAuth and the listing claims it. Otherwise it is not required in this set.

## Additional review and clean-device evidence

These are evidence captures, not extra App Store product-page shots. Store them in the QA evidence pack with the build/device metadata above.

| Evidence | Required capture | Gate |
|---|---|---|
| Signup/onboarding | New synthetic business creation, unticked B2B consent and plan selection; session survives cold relaunch | #464 |
| StoreKit purchase lifecycle | Sandbox purchase, entitlement activation, Restore Purchases, manage/cancel and expiry states | #452/#464 |
| Failed AI generation | Recoverable failed draft and link/action to open it; include only as QA evidence, never as a product-page shot | #464 |
| Amendment 4 EICR | Dictated results, consumer-unit photo, C1/C2 draft quote, review attestation and final A4 output; qualified review remains mandatory | #49/#464 |
| Customer magic link | Customer reaches the intended object with tenant branding; redact the token | #464 |
| Quote acceptance and booking | Accepted quote, selected dates and the resulting draft/confirmed job | #464 |
| Payment | Authorised Stripe test evidence and correct invoice status; no real card unless the separate live-payment gate explicitly requires it | #32/#464 |
| Staff account deletion | Disclosure, required acknowledgements and synthetic-account completion | #474/#464 |
| Customer account deletion | Fresh mailbox verification and synthetic-account completion; redact the verification code | #474/#464 |
| Native permissions | Photo library, microphone/speech and notification prompts with their actual purpose strings | #461/#464 |
| Final binary privacy | Merged `Info.plist`, privacy manifest and final SDK/privacy report | #461 |
| iPad decision | Same core scenes on iPad, or the rebuilt app configuration with iPad deliberately disabled | #462/#464 |

## Output layout and acceptance record

```text
docs/evidence/app-store/<release-build>/
  capture-manifest.json
  iphone/
    01-dashboard.png
    02-quote-intake.png
    03-ai-quote-review.png
    04-jobs-calendar.png
    05-customer-enquiry.png
    06-customer-quote.png
    07-branded-invoice.png
    08-subscription.png
  ipad/
    01-dashboard.png
    ...same eight filenames...
```

The manifest must record source SHA, build, device, OS, dimensions, backend release, reviewer tenant identifier (non-secret), capture time and SHA-256 for each file. Review every image visually at full size and at scaled-store size before upload. Attach the manifest and any issue links to #462/#464; only then mark screenshot capture complete.
