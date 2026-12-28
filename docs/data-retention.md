# Data retention & tenant offboarding

This document is the retention statement referenced by the tenant-offboarding
flow (`POST /tenants/me/offboard`, implemented in
`services/api/app/routers/tenants.py`). It covers what is kept, for how long,
and what happens when a tenant leaves.

## Offboarding flow

Offboarding is self-service for the tenant's admin (`role=admin`) and requires
an explicit `confirm_slug` body matching the tenant's slug. The back-office
uses `POST /tenants/me/offboard`; in-app deletion uses `POST /users/me/delete`
and additionally requires the admin's current password as recent
re-authentication plus the acknowledgements returned by
`GET /users/me/deletion-disclosure`. That disclosure distinguishes immediate local
access revocation, financial-record retention, Paddle cancellation and separate App
Store cancellation. Tenants can export their data first via
`GET /export/my-data` for JSON or `GET /export/my-data/csv` for a ZIP of CSV
files covering contacts, quotes, jobs, invoices and line items. The deletion
response does not include an export. In-app deletion sends a fail-open
completion email.

One transaction performs, in order:

1. **Provider detachment (best-effort).** When Paddle billing is enabled, the
   Paddle SaaS subscription is cancelled with `effective_from=immediately`
   (`app/paddle_client.py::cancel_subscription`) and the local subscription
   row is marked `canceled`. While the beta `paddle_billing` flag is disabled,
   no Paddle call is made; local access revocation still completes, and any
   legacy live provider subscription requires separately recorded provider
   cleanup. In-app account deletion attempts immediate Paddle cancellation for
   every active Paddle subscription regardless of that beta flag. For an App
   Store entitlement it keeps the provider status unchanged, records local access
   revocation separately, and returns a clear instruction that cancellation/revocation
   must be completed by the client through StoreKit or iOS Settings; the server never
   calls Apple's production API. A failed Paddle cancellation likewise leaves provider
   status unchanged and stores a durable pending timestamp and provider-error code on
   the subscription and channel entitlement. The Stripe Connect Express
   account is deleted via the Stripe API (`app/stripe_client.py::delete_connected_account`) and
   the local `stripe_accounts` row is removed regardless, so an offboarded
   tenant can never take another card payment through the platform. Provider
   outages are logged and never block offboarding — a failed Paddle cancel is
   reconciled by ops from the provider dashboard.
2. **Access revocation.** All staff users and customer accounts are
   deactivated (`is_active=false`). Both JWT validators
   (`app/dependencies.py::get_current_user` / `get_current_customer`) check
   `is_active` on every request, so every previously issued token stops
   working immediately — this is how stateless-JWT "session revocation" is
   implemented. In addition the persisted token families are revoked:
   customer portal magic links (`customer_portal_tokens`), staff invite links
   (`user_invite_tokens`), public quote/invoice document links
   (`document_access_tokens`) and unused password-reset tokens.
3. **Tenant deactivation.** `tenants.is_active=false`, `status="offboarded"`.
   Tenant resolution (`get_current_tenant` / `resolve_tenant`) rejects
   inactive tenants, so the portal subdomain, the public business pages and
   every `X-Tenant-ID`-scoped endpoint stop resolving for the tenant.
4. **PII anonymisation in place.** Personal data is replaced or cleared
   immediately — see below.

## What is anonymised on offboarding

| Data | Treatment |
|---|---|
| Staff users (`users`) | email → `deleted-<id>@offboarded.invalid`, name → "Offboarded user", phone/password hash/Supabase uid cleared, deactivated |
| Customer accounts (`customers`) | email → `deleted-<id>@offboarded.invalid`, name → "Former customer", phone/address/postcode/property profile cleared, password hash + magic-link token cleared, marketing consent off, deactivated |
| CRM contacts (`contacts`) | name → "Former customer", email/phone/address/postcode/notes/site notes cleared |
| Properties (`properties`) | address/postcode replaced, geo + notes cleared, deactivated |
| Communications (`communications`) | subject/body cleared (metadata kept) |
| Quote requests (`quote_requests`) | free-text `raw_text`, `structured_data` and AI summary cleared |
| Jobs (`jobs`) | site address/postcode/geo cleared; title/status/schedule kept |
| Tenant settings | `email`/`phone`/`address`/`postcode` keys removed (branding/pricing kept) |
| Document access tokens | revoked and snapshot `contact_email` cleared |

## What is retained, and for how long

| Record class | Retention | Basis |
|---|---|---|
| Invoices, invoice line items, payments | **6 years** from the end of the financial year they relate to | HMRC record-keeping requirement for UK businesses (VAT/PAYE/corporation tax) |
| Quotes and quote line items (accepted) | 6 years, as supporting evidence for the retained invoices | HMRC |
| Quotes (draft/declined/expired) | 24 months, then deletable | Legitimate interest (pipeline analysis) |
| Audit logs | 6 years | SOC2 / dispute evidence |
| Product analytics events (`analytics.*` in `events`) | Kept with the tenant event history until hard deletion; there is no separate time-based purge | Legitimate interest: beta product improvement, reliability and security. Client payloads are allow-listed and exclude free-text customer content, credentials, access tokens and raw error messages; pseudonymous actor/entity IDs and normalised routes remain |
| Anonymised operational rows (jobs, appointments, contacts stub rows) | Until hard deletion with the tenant's financial rows | Referential integrity of retained records |
| Staff/customer accounts, credentials, tokens | Anonymised/revoked **immediately** at offboarding | GDPR data minimisation |
| Paddle/Stripe references on retained invoices | Kept (transaction ids are financial records) | HMRC / chargeback evidence |

Hard deletion of the tenant row and its remaining (anonymised) records is an
ops task run after the 6-year financial retention window; `ondelete="CASCADE"`
on the tenant foreign keys removes every tenant-scoped row in one pass.

## Backups

Production database backups (Railway/Postgres snapshots) rotate on a rolling
window and age out within **35 days** of the offboarding date. Because
offboarding anonymises PII in the live database, any backup that still
contains pre-offboarding PII is at most 35 days old; restored copies must be
re-anonymised by re-running the offboard transaction before the database is
used for anything other than disaster recovery. Deleted/anonymised personal
data is therefore unrecoverable from platform backups after the rotation
window.

Backup existence is not recovery evidence. Before beta, perform the isolated
restore drill required by [beta-readiness.md](beta-readiness.md), targeting
RPO ≤24 hours and RTO ≤60 minutes. Cover PostgreSQL, RustFS object storage,
and Qdrant recovery/rebuild; verify `/ready`, RLS/tenant isolation,
representative financial journeys, and media. Restore only into an isolated,
access-controlled environment, never over production. Record actual timings,
restore-point age, failures, and sanitized evidence, then tear down the restored
estate after sign-off.

## Data subject requests (homeowners)

A homeowner can delete their own login through `POST /customer/me/delete` after reading
`GET /customer/me/deletion-disclosure`, confirming their account email and password
(when one is set), and acknowledging financial-record retention. This deactivates the
customer JWT, revokes outstanding portal tokens, anonymises the customer account,
linked CRM contact and properties, and sends a fail-open completion email. The tenant
and its invoices, accepted quotes and payment records remain active/retained as
described above. The platform-level equivalent for a whole business is the tenant
offboarding above. The export endpoint doubles as the access-request (DSAR) mechanism
for tenants.
