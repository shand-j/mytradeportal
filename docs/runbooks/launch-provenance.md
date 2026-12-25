# Launch consolidation provenance

This map accounts for every path in the original 174-file consolidation imported by commit `53d8e9e` (rebased as `e328b10`). The source issue is #455, covering TestFlight builds 34–38 and the related production hotfixes. The branch is rebased onto `979d293`, which contains the merged #469 dependency remediation.

The consolidation is split into focused commits by subsystem and source issue. The original import contained 174 paths: 155 remain as production changes, four waitlist implementation files were deleted, five legal drafts were returned to #471, and ten waitlist-only or lockfile paths were reverted. This document adds one review-only path, and two stale regression assertions were corrected during verification, so the resulting PR contains 158 changed files.

| Disposition | Paths | Source / destination |
|---|---:|---|
| API and accounting production changes | 37 | #455, focused API commit |
| Mobile TestFlight changes | 39 | #455, focused mobile commit |
| Web back-office changes | 21 | #455, focused web commit |
| Landing portal, secure documents and demo | 35 | #455, focused landing commit |
| Pricing and subscription content | 6 | #459, focused pricing commit |
| Marketing claims and content | 17 | #463, focused marketing commit |
| Legal drafts excluded | 5 | #451; authoring remains in #471 |
| Waitlist implementation deleted | 4 | Removed following the #455 review |
| Waitlist-only integrations reverted | 9 | Restored to the post-#469 base |
| Unrelated lockfile churn reverted | 1 | Restored to the post-#469 base |
| **Original import total** | **174** | |
| Review-only provenance map | 1 | This document |
| Verification-time stale assertion corrections | 2 | Inline invoice PDF and reserved-slug create tests |

## 1. API and accounting — #455 (37 files)

Focused commit: `feat(api): consolidate launch accounting and backend fixes`.

These files carry the Xero/QuickBooks adapters, tenant subdomain checks, AI quote and invoice changes, PDF improvements, trial handling, telemetry, RLS and their regression tests. Shared wiring files also contain launch changes from more than one of those workstreams.

```text
.env.example
scripts/init_db.py
services/api/app/accounting/__init__.py
services/api/app/accounting/base.py
services/api/app/accounting/crypto.py
services/api/app/accounting/errors.py
services/api/app/accounting/oauth.py
services/api/app/accounting/quickbooks.py
services/api/app/accounting/sync.py
services/api/app/accounting/xero.py
services/api/app/ai_telemetry.py
services/api/app/config.py
services/api/app/main.py
services/api/app/middleware.py
services/api/app/models.py
services/api/app/pdf.py
services/api/app/quote_automation.py
services/api/app/rag/__init__.py
services/api/app/rag/generation.py
services/api/app/rls.py
services/api/app/routers/accounting.py
services/api/app/routers/demo.py
services/api/app/routers/invoices.py
services/api/app/routers/quotes.py
services/api/app/routers/tenants.py
services/api/app/schemas.py
services/api/app/trial.py
services/api/tests/test_accounting.py
services/api/tests/test_billing.py
services/api/tests/test_demo_quotes.py
services/api/tests/test_invoices.py
services/api/tests/test_push.py
services/api/tests/test_quote_automation.py
services/api/tests/test_quotes_generate.py
services/api/tests/test_tenant_logo.py
services/api/tests/test_tenant_subdomains.py
services/api/tests/test_trial.py
```

## 2. Mobile TestFlight builds 34–38 — #455 (39 files)

Focused commit: `feat(mobile): consolidate TestFlight builds 34–38`.

Accounting settings, dashboard/calendar/job/invoice behaviour, quote intake, native document handling, branding and the associated mobile API clients and end-to-end coverage are included here.

```text
mobile/app/(trade)/_layout.tsx
mobile/app/(trade)/accounting.tsx
mobile/app/(trade)/invoice/[id].tsx
mobile/app/(trade)/invoices.tsx
mobile/app/(trade)/lead/[id].tsx
mobile/e2e/branding.spec.ts
mobile/e2e/dashboard.spec.ts
mobile/e2e/jobs.spec.ts
mobile/e2e/messages.spec.ts
mobile/src/api/accounting.ts
mobile/src/api/billing.ts
mobile/src/api/businesses.ts
mobile/src/api/invoices.ts
mobile/src/api/notifications.ts
mobile/src/api/quotes.ts
mobile/src/components/navigation/BottomTabBar.tsx
mobile/src/components/notifications/NotificationWatcher.tsx
mobile/src/components/trade/GeneratingQuoteBanner.tsx
mobile/src/components/trade/StripeConnectCard.tsx
mobile/src/components/ui/Button.tsx
mobile/src/lib/datetime.ts
mobile/src/lib/format.ts
mobile/src/lib/navigation.ts
mobile/src/screens/notifications/NotificationsScreen.tsx
mobile/src/screens/trade/AccountingSettingsScreen.tsx
mobile/src/screens/trade/AnalyticsScreen.tsx
mobile/src/screens/trade/BrandingSettingsScreen.tsx
mobile/src/screens/trade/CalendarScreen.tsx
mobile/src/screens/trade/DashboardScreen.tsx
mobile/src/screens/trade/InvoiceDetailScreen.tsx
mobile/src/screens/trade/InvoicesScreen.tsx
mobile/src/screens/trade/JobDetailScreen.tsx
mobile/src/screens/trade/LeadDetailScreen.tsx
mobile/src/screens/trade/PaymentsSettingsScreen.tsx
mobile/src/screens/trade/PaywallScreen.tsx
mobile/src/screens/trade/QuoteIntakeScreen.tsx
mobile/src/screens/trade/QuotesScreen.tsx
mobile/src/screens/trade/SettingsScreen.tsx
mobile/src/stores/quoteGenerationStore.ts
```

## 3. Web back-office production parity — #455 (21 files)

Focused commit: `fix(web): align back-office launch UI`.

```text
web/app/src/components/layout/AppShell.tsx
web/app/src/components/layout/Sidebar.test.tsx
web/app/src/components/layout/Sidebar.tsx
web/app/src/components/layout/TopBar.tsx
web/app/src/components/shared/VoiceAgentWidget.test.tsx
web/app/src/components/shared/VoiceAgentWidget.tsx
web/app/src/lib/api/client.test.ts
web/app/src/lib/mock/data/activities.ts
web/app/src/lib/mock/data/appointments.ts
web/app/src/lib/mock/data/customers.ts
web/app/src/lib/mock/data/jobs.ts
web/app/src/lib/mock/data/notifications.ts
web/app/src/lib/mock/data/reviews.ts
web/app/src/pages/AiInsights.test.tsx
web/app/src/pages/AiInsights.tsx
web/app/src/pages/Calendar.test.tsx
web/app/src/pages/Reviews.tsx
web/app/src/pages/quotes/QuoteDetail.test.tsx
web/app/src/pages/quotes/QuoteDetail.tsx
web/app/src/pages/quotes/QuotesList.tsx
web/app/src/test/fixtures.ts
```

## 4. Landing portal, secure documents and demo — #455 (35 files)

Focused commit: `feat(landing): consolidate portal and document flows`.

```text
web/landing/new design/app/src/components/QuotePreferencesCalendar.tsx
web/landing/new design/app/src/hooks/usePublicDocument.ts
web/landing/new design/app/src/lib/demo-api.ts
web/landing/new design/app/src/lib/invite-api.ts
web/landing/new design/app/src/lib/public-docs-api.ts
web/landing/new design/app/src/lib/reset-api.ts
web/landing/new design/app/src/pages/PayInvoice.tsx
web/landing/new design/app/src/pages/StripeBounce.tsx
web/landing/new design/app/src/pages/ViewInvoice.tsx
web/landing/new design/app/src/pages/ViewQuote.tsx
web/landing/new design/app/src/payments/PaymentsDashboardPanel.tsx
web/landing/new design/app/src/portal/PortalProvider.tsx
web/landing/new design/app/src/portal/api.ts
web/landing/new design/app/src/portal/components/ChatThread.tsx
web/landing/new design/app/src/portal/components/CodeEntry.tsx
web/landing/new design/app/src/portal/components/PortalShell.tsx
web/landing/new design/app/src/portal/components/auth.tsx
web/landing/new design/app/src/portal/config.ts
web/landing/new design/app/src/portal/host.ts
web/landing/new design/app/src/portal/labels.ts
web/landing/new design/app/src/portal/pages/CodeEntryPage.tsx
web/landing/new design/app/src/portal/pages/PortalClaim.tsx
web/landing/new design/app/src/portal/pages/PortalHome.tsx
web/landing/new design/app/src/portal/pages/PortalInvoiceDetail.tsx
web/landing/new design/app/src/portal/pages/PortalInvoices.tsx
web/landing/new design/app/src/portal/pages/PortalMagicAuth.tsx
web/landing/new design/app/src/portal/pages/PortalNotFound.tsx
web/landing/new design/app/src/portal/pages/PortalQuoteDetail.tsx
web/landing/new design/app/src/portal/pages/PortalQuotes.tsx
web/landing/new design/app/src/portal/pages/PortalResetPassword.tsx
web/landing/new design/app/src/portal/pay/PaymentForm.tsx
web/landing/new design/app/src/portal/reset/AcceptInvitePanel.tsx
web/landing/new design/app/src/portal/reset/ResetPasswordPanel.tsx
web/landing/new design/app/src/portal/session.ts
web/landing/new design/app/src/sections/TryDemo.tsx
```

## 5. Pricing and subscription content — #459 (6 files)

Focused commit: `feat(landing): align launch pricing and subscription copy`.

```text
web/landing/new design/app/src/constants/pricing-tiers.ts
web/landing/new design/app/src/content/help/articles.ts
web/landing/new design/app/src/hooks/usePaddlePrices.ts
web/landing/new design/app/src/lib/subscribe-api.ts
web/landing/new design/app/src/pages/FairUse.tsx
web/landing/new design/app/src/subscribe/SubscribePanel.tsx
```

## 6. Marketing claims and content — #463 (17 files)

Focused commit: `fix(landing): substantiate launch marketing content`.

```text
web/landing/new design/app/src/components/Logo.tsx
web/landing/new design/app/src/components/QrCode.tsx
web/landing/new design/app/src/content/blog/posts.ts
web/landing/new design/app/src/hooks/usePageMeta.ts
web/landing/new design/app/src/index.css
web/landing/new design/app/src/pages/blog/BlogIndex.tsx
web/landing/new design/app/src/pages/blog/BlogPost.tsx
web/landing/new design/app/src/pages/help/HelpArticle.tsx
web/landing/new design/app/src/pages/help/HelpIndex.tsx
web/landing/new design/app/src/sections/HowItWorks.tsx
web/landing/new design/app/src/sections/Marquee.tsx
web/landing/new design/app/src/sections/Problem.tsx
web/landing/new design/app/src/sections/Showcase.tsx
web/landing/new design/app/src/sections/Statement.tsx
web/landing/new design/app/src/sections/Testimonials.tsx
web/landing/new design/app/src/sections/TradesStrip.tsx
web/landing/new design/app/src/sections/VideoDemo.tsx
```

## 7. Verification follow-up (2 files)

Focused commit: `test(api): align launch regression assertions`.

The consolidation intentionally serves tenant-branded invoice PDFs inline for the native viewer and returns a validation error for reserved tenant-create slugs. These pre-existing assertions were aligned with that behaviour; the reserved-create expectation now matches the reserved-update coverage in `test_tenant_subdomains.py`.

```text
services/api/tests/test_invoice_pdf.py
services/api/tests/test_portal_auth.py
```

## Excluded from the consolidation

### Legal drafting returned to #471 — #451 (5 files)

These drafts are deliberately absent from #472 so company-detail, solicitor, App Store billing and sub-processor corrections have one authoring surface in #471.

```text
docs/legal/01_B2B_SaaS_Terms.md
docs/legal/02_UK_GDPR_DPA.md
docs/legal/03_Consumer_Portal_Terms.md
docs/legal/04_Privacy_Notice.md
docs/legal/05_Audit_and_Clickwrap_Spec.md
```

### Waitlist implementation deleted (4 files)

```text
services/api/app/routers/waitlist.py
services/api/tests/test_waitlist.py
web/landing/new design/app/src/components/WaitlistForm.tsx
web/landing/new design/app/src/lib/waitlist-api.ts
```

Waitlist-only hunks were also removed from retained files, including the API router/model wiring, demo messages, blog CTAs and demo CTA.

### Waitlist-only paths restored to the base (9 files)

```text
web/landing/new design/app/index.html
web/landing/new design/app/src/lib/site.ts
web/landing/new design/app/src/pages/Home.tsx
web/landing/new design/app/src/sections/FinalCta.tsx
web/landing/new design/app/src/sections/Footer.tsx
web/landing/new design/app/src/sections/Hero.tsx
web/landing/new design/app/src/sections/Nav.tsx
web/landing/new design/app/src/sections/Pricing.tsx
web/landing/new design/app/vite.config.ts
```

### Unrelated lockfile churn restored to the #469 base (1 file)

```text
web/app/pnpm-lock.yaml
```

## Release attestation boundary

This document records source provenance for review. It does not attest that a TestFlight build or Railway deployment came from the final PR head. Issue #455 remains open until the final source SHA is recorded, CI passes on that SHA, and the App Store candidate and production services are deployed from the reviewed source state.
