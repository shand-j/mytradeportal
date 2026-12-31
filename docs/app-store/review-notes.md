# App Store review notes

Paste this block into App Store Connect **App Review Information → Notes**.
Update all `[OWNER: ...]` placeholders before submission.

---

My Trade Portal is a field-service management app for UK tradespeople using the real FastAPI backend. Recently loaded jobs and queued job edits are available offline with visible sync state; AI generation, payments, uploads and account/security changes require a connection. There is no mock-data demo mode.

## Sign-in and accounts

Reviewer credentials are provided in the Demo Account section. The supplied
accounts are pre-verified and active; no email verification step is required.
Reviewers may also create a new business account through the in-app onboarding
flow; no payment method is required during the 14-day trial.

## In-app purchases

The app offers six auto-renewing subscriptions through StoreKit, grouped by tier:

- Sole Monthly / Sole Annual
- Pro Monthly / Pro Annual
- Team Monthly / Team Annual

All subscriptions include a 14-day free trial for eligible new subscribers. Prices are configured in App Store Connect and should be parity-checked against the public website pricing after applying Apple's Small Business Program commission. Subscriptions can be managed in iOS Settings → Apple ID → Subscriptions, and the app also provides **Manage Subscriptions** and **Restore Purchases** affordances on the paywall.

## Data use and permissions

- **Photo library**: used to attach site photos to quotes and jobs. The permission string explains this. The app does not request camera access.
- **Microphone / Speech Recognition**: used to dictate job descriptions. The permission string explains on-device and Apple-server processing.
- **Push Notifications**: used for appointment reminders and quote status updates.
- **Location**: the app does not request location access in the current build.
- **App Tracking Transparency**: not requested; the app does not track users across third-party apps or websites.

## AI disclosure

Quotes and customer chat replies may be drafted by an AI assistant. Every AI output is shown as a draft and requires a human tradesperson to review and approve before it is sent to a customer. The app includes AI-processing disclosures during quote intake, photo upload, and in the onboarding consent screens.

## Amendment 4 EICR drafting

Pro and Team users can dictate inspection/test results, attach a job photo and draft a BS 7671:2018+A4:2026 EICR. C1/C2 observations create a linked draft remedial quote. AI never establishes compliance or invents missing measurements. A competent electrician must review every field and explicitly attest before A4 issue; issued records are immutable and quotes remain unsent drafts. AI drafting requires connectivity.

## Account deletion

Users can delete their account from **More** → **Delete account**. The flow requires password confirmation, business-slug (or email) confirmation, and acknowledgement of any active Paddle or App Store subscription. Deletion is available to all account holders and initiates the process described in our privacy notice.

## DSA / trader information

My Trade Portal Limited, company no. 17146051, registered office 3 Newhaven Close, Cheadle, United Kingdom, SK8 7GF. Not VAT-registered. Contact: compliance@mytradeportal.co.uk.

This initial release is **UK-only**; EU storefronts remain disabled until DSA trader verification is completed.

## Device support

The app is **iPhone-only** at launch (`supportsTablet: false` in `mobile/app.json`, portrait only). iPad support is deliberately disabled; please review on a supported iPhone device class.

## Contact

For questions during review, contact compliance@mytradeportal.co.uk. Support is monitored Monday to Saturday, 08:00–17:00 UK time. Mailbox completion evidence is tracked in #529.
