# App Store screenshot inventory and capture plan

Status: **iPhone 6.3" and 6.9" assets are committed in-repo** (#528 UK-only iPhone-only launch decision, 2026-12-29). The iPad 13" set is archived outside the repo and must not be submitted. This inventory now records the committed set and remaining upload/verification gates for #462 and the clean-device evidence in #464.

## Apple's current requirements

Checked against Apple's [Screenshot specifications](https://developer.apple.com/help/app-store-connect/reference/app-information/screenshot-specifications/) on 28 December 2026.

- Supply at least one and no more than ten PNG/JPEG screenshots for each required device class. This launch supplies six scenes per required size.
- Images cannot contain alpha channels/transparency. The committed PNGs are 8-bit RGB, non-interlaced (`file` evidence below).
- **Required iPhone sizes for this launch:**
  - **iPhone 6.3" (Dynamic Island, medium):** 1179 × 2556 px portrait. Committed files retain the historical `iPhone 6.5 - N.0.png` naming from the design export but their dimensions match the 6.3" class.
  - **iPhone 6.9" (Dynamic Island, large):** 1320 × 2868 px portrait.
- The app is portrait-only and **iPhone-only** (`supportsTablet: false` in `mobile/app.json`; verified at HEAD `b34ac32`).
- iPad support is deliberately disabled; do not capture or upload iPad screenshots.
- App previews are optional and are outside this screenshot inventory.

## Existing assets and their disposition

| Existing asset group | Current use | Submission disposition |
|---|---|---|
| `web/landing/new design/app/public/assets/mockups/app-store-*.png` | Seven device-framed 787 × 1635 composites | Copy/layout references only. Wrong submission dimensions and not current-release evidence. |
| `docs/screenshots/mobile/` and `docs/screenshots/web/` | Historical visual record captured 1 September 2026 | Do not submit. They predate the current UI and include removed certificate/deposit/offline scope. |
| `docs/journey-proof/` | Feature-specific historical QA evidence | Retain as QA history. Do not treat it as the current App Store set. |
| `docs/app-store/screenshots/iphone-6.3/` (6 files, 1179 × 2556, 8-bit RGB) | Final edited iPhone 6.3" set, committed 2026-12-29 (550e45f) | **Upload to App Store Connect 6.3" slot.** Verify each scene is legible at scaled-store size and placed in the correct display-size slot. |
| `docs/app-store/screenshots/iphone-6.9/` (6 files, 1320 × 2868, 8-bit RGB) | Final edited iPhone 6.9" set, committed 2026-12-29 (cfb1806) | **Upload to App Store Connect 6.9" slot.** Verify each scene is legible at scaled-store size and placed in the correct display-size slot. |
| iPad 13" archived set (2048 × 2732) | Former capture from before the iPhone-only decision | **Do not submit.** `supportsTablet:false` and UK-only iPhone-only launch (#528) make this set inert. |

## Capture prerequisites

- Record the release source SHA, TestFlight build number, device model, iOS version, storefront, backend release and capture timestamp.
- Use the exact submission candidate and the isolated synthetic review estate from #460. Do not use real customer data.
- Use a complete but plausible business: App Review Electrical, logo, brand colour, bank details, active Pro entitlement, one staff owner, customers, quotes, jobs and invoices.
- Use realistic UK dates (`dd/mm/yyyy`), GBP values to two decimals and plausible working-hour appointments. No raw enum values, loading indicators, empty-error states, debug controls or placeholder text.
- No passwords, bearer tokens, magic-link tokens, card details, provider credentials, personal email addresses or real customer details may appear.
- Do not show deposits/partial payments. Certificate imagery must be limited to the actual Amendment 4 EICR draft/review flow under #49, with no automated-compliance claim. Offline claims are limited to recent-job viewing and queued job edits under #48; do not imply offline AI, payments or uploads.
- Do not add unsourced ratings, savings, setup-time or performance claims. Any comparison claim remains gated by #479.
- Keep all six scenes in the same order for iPhone only. Capture cleanly at the listed native size, without cropping the UI to fit a device frame.

## Required App Store product-page set

| Order | Scene and route | Required visible state | Suggested caption | Committed filename (per size class) | Status |
|---:|---|---|---|---|---|
| 1 | Trade dashboard — `/(trade)/dashboard` | Business name, accurate today/scheduled work, quotes and invoice summaries; no stale completed job shown as upcoming | Your business, today | `iPhone 6.5 - 1.0.png` / `iPhone 6.9 - 1.0.png` | **IN REPO** — verify slot placement |
| 2 | AI quote — `/(trade)/quote-intake` → generated quote review | Filled synthetic job description, customer, optional site details, AI-processing/photo notices, generated line items, GBP totals, AI confidence/assumptions and the mandatory electrical-draft verification warning | AI-assisted quote drafting | `iPhone 6.5 - 2.0.png` / `iPhone 6.9 - 2.0.png` | **IN REPO** — verify slot placement |
| 3 | Invoice — `/(trade)/invoice/[id]` | Invoice number, UK dates, wrapped line items, total and tenant payment details | Branded invoices, ready to send | `iPhone 6.5 - 3.0.png` / `iPhone 6.9 - 3.0.png` | **IN REPO** — verify slot placement |
| 4 | Payments — invoice pay or payment summary | Correct amount, payment method and status; if card payments are not configured for the review tenant, show bank-transfer details and omit card-payment claims | Simple customer payments | `iPhone 6.5 - 4.0.png` / `iPhone 6.9 - 4.0.png` | **IN REPO** — verify slot placement |
| 5 | Chat — customer/trade messages or AI triage | Message history or AI follow-up context with tenant branding | Stay in touch with customers | `iPhone 6.5 - 5.0.png` / `iPhone 6.9 - 5.0.png` | **IN REPO** — verify slot placement |
| 6 | Quote requests — lead/enquiry list | Incoming customer enquiries, status chips and quick actions | Manage incoming work | `iPhone 6.5 - 6.0.png` / `iPhone 6.9 - 6.0.png` | **IN REPO** — verify slot placement |

Captions above are capture guidance, not approved marketing overlay copy. If captions are added to images, keep them legible and substantiated. Raw screenshots without captions are acceptable.

### Conditional screenshot rules

- If card payments are not configured and verified for the review tenant, show bank-transfer details and omit card-payment claims from the invoice/payment captions.
- Do not use the removed certificate screens found in the historical September set.
- Accounting sync may appear only if the final release includes working provider OAuth and the listing claims it. Otherwise it is not required in this set.
- The StoreKit paywall is no longer in the product-page screenshot set; it remains required as clean-device evidence for #452/#464 but must not be uploaded as a product-page shot.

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
| iPad decision | `supportsTablet: false` in `mobile/app.json`; rebuild and verify device family is iPhone-only | #462/#464 |

## Output layout and acceptance record

Committed repository layout (2026-12-29):

```text
docs/app-store/screenshots/
  iphone-6.3/
    iPhone 6.5 - 1.0.png   # 1179 × 2556, order 1 dashboard
    iPhone 6.5 - 2.0.png   # 1179 × 2556, order 2 AI quote
    iPhone 6.5 - 3.0.png   # 1179 × 2556, order 3 invoice
    iPhone 6.5 - 4.0.png   # 1179 × 2556, order 4 payments
    iPhone 6.5 - 5.0.png   # 1179 × 2556, order 5 chat
    iPhone 6.5 - 6.0.png   # 1179 × 2556, order 6 quote requests
  iphone-6.9/
    iPhone 6.9 - 1.0.png   # 1320 × 2868, order 1 dashboard
    iPhone 6.9 - 2.0.png   # 1320 × 2868, order 2 AI quote
    iPhone 6.9 - 3.0.png   # 1320 × 2868, order 3 invoice
    iPhone 6.9 - 4.0.png   # 1320 × 2868, order 4 payments
    iPhone 6.9 - 5.0.png   # 1320 × 2868, order 5 chat
    iPhone 6.9 - 6.0.png   # 1320 × 2868, order 6 quote requests
```

### Evidence citations

- **UK-only iPhone-only launch decision:** recorded in #528 (owner decision 2026-12-29). `mobile/app.json` declares `supportsTablet: false` at HEAD `b34ac32`.
- **Committed screenshot files:** `docs/app-store/screenshots/iphone-6.3/` added in commit `550e45f`; `docs/app-store/screenshots/iphone-6.9/` added in commit `cfb1806` (both tagged `#539`).
- **Dimension / alpha verification:** `file` reports every PNG as `1179 x 2556` or `1320 x 2868`, `8-bit/color RGB, non-interlaced` — no alpha channel.
- **Remaining upload gate:** place each file in the matching App Store Connect display-size slot (6.3" files in the 6.3" slot, 6.9" files in the 6.9" slot). Wrong slot = rejection.
- **iPad set:** archived outside the repo; do not upload.

A capture manifest for the final review build should still be created under `docs/evidence/app-store/<release-build>/` and record source SHA, build, device, OS, dimensions, backend release, reviewer tenant identifier (non-secret), capture time and SHA-256 for each file. Review every image visually at full size and at scaled-store size before upload. Attach the manifest and any issue links to #462/#464; only then mark screenshot upload complete.
