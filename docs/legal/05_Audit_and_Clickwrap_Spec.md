# Cross-Document Audit & Clickwrap/Acceptance Specification

**MyTradePortal legal suite — adversarial consistency audit (Agent 5)**

> DRAFT v1 — 2026-11-20 — audit of the MyTradePortal legal suite. Not legal advice.

Documents audited:

1. `01_B2B_SaaS_Terms.md` ("**Doc 1**" — B2B Subscription Terms)
2. `02_UK_GDPR_DPA.md` ("**Doc 2**" — UK GDPR Art. 28 DPA)
3. `03_Consumer_Portal_Terms.md` ("**Doc 3**" — Consumer Portal Terms)
4. `04_Privacy_Notice.md` ("**Doc 4**" — Privacy & Cookie Notice)

---

## Part A — Cross-consistency audit

### A.1 Findings table

Severity key: **Critical** = direct contradiction or defect likely to mislead a counterparty or undermine enforceability/compliance; **Moderate** = inconsistency or gap that a solicitor should reconcile before publication; **Minor** = cosmetic, stylistic, or by-design divergence worth recording.

| # | Severity | Location | Issue | Suggested fix |
|---|---|---|---|---|
| A1 | Moderate | Doc 3 cl 1.5 vs Doc 1 cl 3.1, Doc 2 Sch 1, Doc 4 §3.3 | Subscription billing has two channels: Paddle is Merchant of Record for web checkout and Apple bills subscriptions purchased through the App Store. The consumer, DPA and privacy wording must preserve that distinction and the shared iOS/web entitlement. | Keep Doc 3 cl 1.5 aligned with Doc 1 cl 3.1–3.5, including Apple Account management/cancellation, Restore Purchases and access through the end of the paid period. |
| A2 | Moderate | Doc 3 cl 4.2 vs Doc 1 cl 7.1 | Doc 3 tells homeowners "MyTradePortal never holds your money, **never takes a cut of your payment**". Doc 1 cl 7.1 reserves "any applicable **Platform application fee** disclosed to the Tradesperson" on Stripe settlements. If an application fee is ever enabled, the consumer-facing statement becomes inaccurate. | Either (a) confirm in Doc 1 cl 7.1 that no application fee is charged at launch and delete the reservation, or (b) qualify Doc 3 cl 4.2, e.g. "we never hold your money and you never pay us anything" (fee, if any, is borne by the tradesperson's settlement). |
| A3 | Moderate | Doc 2 Sch 1 vs Doc 4 §3.3/§4.2 | Doc 2's Schedule 1 table lists **Apple, Paddle and Stripe under "Approved Sub-processors"**; Doc 4 characterises them as **independent controllers** for billing/payment processing. A DPA that lists a controller as a sub-processor (with processor flow-down obligations per cl 4.4(c)) is conceptually wrong for the payment-processing activity. | Split Schedule 1 into two tables ("Entities acting as independent controllers" — Apple, Paddle, Stripe; "Sub-processors" — Telnyx, Resend, Railway, LLM provider), or expressly explain each entity's capacity and the applicable controller-to-controller terms. |
| A4 | Moderate | Doc 1 cl 14.4(d) | Doc 1 refers to "retention within encrypted backups for **the backup cycle period described in the DPA**", but Doc 2 (cl 9.3, Sch 2 §4) states no period — only "ordinary course of backup rotation" — and Doc 4 §8 carries an unresolved `[SOLICITOR TO CONFIRM: backup retention period]` placeholder. Dangling cross-reference. | Once the backup retention period is fixed, state it in Doc 2 Sch 2 §4 and Doc 4 §8. Interim: reword Doc 1 cl 14.4(d) to "for the ordinary encrypted-backup rotation cycle described in the DPA". |
| A5 | Moderate | Doc 3 cl 8.3 | The consumer-facing liability clause says liability is "limited **in a way we believe is reasonable and transparent**" without stating any actual limit. Under CRA 2015 ss. 62/64 a term limiting liability in a consumer contract/notice must be transparent (plain and intelligible) and fair; an unstated limit is neither. Already flagged in-line for the solicitor. | State a concrete position: either no financial cap with only indirect/consequential loss excluded, or a specific nominal cap, in plain words. |
| A6 | Moderate | Doc 2 cl 1.2 vs Doc 1 preamble/title | Doc 2 defines and relies on a "**Subscription Agreement**" (described as the "B2B SaaS Subscription Agreement"), but Doc 1 never adopts that defined term — its title is "Business Subscription Terms (B2B)" and it self-refers only as "this Agreement". | In Doc 1's preamble add: `(this "**Agreement**", also referred to as the "**Subscription Agreement**")`, and/or have Doc 2 cl 1.2 name `01_B2B_SaaS_Terms` explicitly. |
| A7 | Moderate | Omission — Doc 1 cl 9 / Doc 4 §3 | The codebase captures electricians' quote edits as `quote_lines_edited` / `quote_refined` events **for AI fine-tuning** (exportable via `GET /quotes/training-events`). Neither Doc 1 (whose cl 9.3 licence is limited to "provide, maintain, secure and **improve** the Services") nor Doc 4 discloses that Tradesperson edits are recorded and used to train/improve AI models. Undisclosed model-training use is a transparency gap (UK GDPR Art. 13) and a consent/notice gap in the B2B terms. | Add an express disclosure + licence basis in Doc 1 (cl 9 or cl 5) covering use of Quote edits and outcomes to improve AI features (with opt-out or anonymisation commitment if intended), and a corresponding purpose row in Doc 4 §3.2. |
| A8 | Moderate | Doc 3 cl 9.1 vs Doc 4 §2/§4 | Doc 3 promises homeowners that "portal analytics and our own contact with you … are handled by **us**". But Doc 4's two-hat table (§2) and §4 only address Tradesperson data (as controller) and Customer data (as processor); nowhere does Doc 4 state the Provider acts as **controller for Customer-facing portal analytics and support contacts**. | Add a short paragraph in Doc 4 §4 (or a third row in the §2 table) stating that portal usage analytics and direct support communications with Customers are processed by the Provider as controller, with lawful basis and retention. |
| A9 | Moderate | Doc 1 cl 1.1, 1.3, 3.6, 5.4, 10.1(f) | The **Fair Use Policy** is defined, incorporated into the Agreement, ranked in the order of precedence (cl 1.3) and enforced via throttling/suspension — but no Fair Use Policy document exists in `docs/legal/`. An incorporated document that does not exist cannot be enforced and weakens cl 3.6/10.1(f). | Draft and publish the Fair Use Policy before launch; host it at a stable URL; reference the URL and version in Doc 1 cl 1.1. |
| A10 | Minor | Docs 3 & 4 passim | By design, the consumer-facing documents use plain-English terms ("MyTradePortal"/"we" = Provider; lowercase "tradesperson"; "portal" = Customer Portal; lowercase "quote"/"booking"/"invoice") instead of the defined terms of Docs 1–2. Concepts map 1:1; Doc 3 cl 1.1–1.2 performs the linking. | No change required; record the mapping here so future edits keep it stable: Provider ↔ "MyTradePortal/we/us"; Tradesperson ↔ "your tradesperson"; Customer Portal ↔ "the portal"; Quote/Booking/Invoice ↔ lowercase equivalents. |
| A11 | Minor | Doc 1 cl 1.1 vs Doc 2 cl 2.1 | "**Services**" is defined in both documents with different wording (Doc 1: "provision of access to and use of the Platform … together with any related support services"; Doc 2: "the Platform and the related services supplied … including quoting, scheduling, invoicing …"). Doc 2 cl 1.4's fallback for undefined capitalised terms does not apply because the DPA redefines the term. No substantive conflict, but dual definitions invite argument. | Align the definitions, or have Doc 2 cl 2.1 state "Services has the meaning given in the Subscription Agreement, as further described in clause 3.3 of this DPA". |
| A12 | Minor | Doc 2 cl 2.1 vs Doc 4 §6 | IDTA shorthand differs: Doc 2 defines "IDTA" as the **UK Addendum** to the EU SCCs, inclusive of the standalone **International Data Transfer Agreement**; Doc 4 §6 lists "the UK International Data Transfer Agreement (UK IDTA) **or** the UK Addendum" as two instruments. Both formulations are defensible but could confuse a careful reader. | Adopt one convention: "IDTA" = the standalone International Data Transfer Agreement; "UK Addendum" = the addendum to the EU SCCs; use both terms consistently in Doc 2 cl 2.1, cl 7.2 and Doc 4 §6. |
| A13 | Minor | Doc 1 cl 1.1/8.2, Doc 2 cl 1.2, Doc 3 cl 9.1 | Cross-reference style is inconsistent: Doc 1 cites "the document `02_UK_GDPR_DPA`" (no extension); Doc 3 cites `` `04_Privacy_Notice.md` `` (with extension); Doc 2 refers to Doc 1 only by description, never by file name. | Harmonise: either always cite the file name with extension, or — better for published versions — cite the public URL of each document and keep file-name references out of the legal text. |
| A14 | Minor | Doc 1 cl 1 / Doc 2 cl 1.1 vs Doc 3 cl 1.1/footer, Doc 4 §1/footer | Registered office is given as "[REGISTERED_ADDRESS]" in Docs 1–2 but without "United Kingdom" in Docs 3–4; company number styled "№ [COMPANY_NUMBER]" vs "company number [COMPANY_NUMBER]". Cosmetic only. | Standardise the full address string and number styling across all four documents. |
| A15 | Minor | Doc 1 cl 9.3 | The sub-licence examples ("such as Railway, Resend and Telnyx") omit the **LLM provider**, which receives job-description text (potentially Customer Data) under cl 5 / Doc 2 cl 3.3(g). "Such as" is non-exhaustive so the licence technically reaches it, but the AI feature is a headline use and should be named. | Add "and the Provider's large-language-model provider" to the examples in cl 9.3. |
| A16 | Minor | Doc 2 cl 4.8 | Drafting nit: "demonstrate compliance with **this Article 28 obligation**" is awkward (Art. 28(3)(h) requires demonstrating compliance with the processor's Art. 28 obligations generally). | Reword to "demonstrate compliance with this DPA and Article 28 UK GDPR". |
| A17 | Minor | Doc 4 §7 vs Doc 1 cl 8.4 / Doc 2 cl 6.1 | The 48-hour processor-to-controller breach notification commitment appears in Docs 1 and 2 but Doc 4 §7 mentions breach procedures only generically. Not required in a privacy notice, but stating it reinforces the public commitment consistently. | Optional: add to Doc 4 §7 "we notify affected Tradespersons of personal data breaches without undue delay and in any event within 48 hours". |
| A18 | Minor | Doc 2 Sch 1 (Paddle row) | Paddle.com Market Limited is described as "US-headquartered"; the named contracting entity is UK-incorporated (London). The row already carries a solicitor flag to confirm the exact entity, which will resolve this. | Confirm the contracting entity (solicitor query B6) and correct the location column accordingly. |

### A.2 Verified consistent (no action)

The following checks passed cleanly:

- **Commercial variables:** 12-month aggregate cap with £1,000 floor appears only in Doc 1 cl 12.1 (correctly — Doc 2 cl 8.2 imports it by reference); 30-day export window identical in Doc 1 cl 14.4(c), Doc 2 cl 9.2 and Doc 4 §8; 48-hour breach notice identical in Doc 1 cl 8.4 and Doc 2 cl 6.1; 14-day free trial and free beta appear only in Doc 1 cl 3.3; company name/number identical everywhere (subject to A14 styling); `hello@mytradeportal.co.uk` identical in all four documents; England & Wales governing law in Doc 1 cl 15.10, Doc 2 cl 11.1, Doc 3 cl 11.1 (Doc 4 has no governing-law clause, which is normal for a privacy notice; its Art. 13 transparency content is complete without one).
- **Payment rails:** Paddle = Merchant of Record for web subscriptions and Apple = App Store in-app subscription billing (Doc 1 cl 3.1–3.5, Doc 4 §3.3, Doc 2 Sch 1), with Apple Account management/cancellation, Restore Purchases, paid-period access and shared iOS/web entitlement; Stripe Connect = homeowner invoice pass-through settling directly to the Tradesperson's connected account (Doc 1 cl 7.1, Doc 3 cl 4.2, Doc 4 §4.2); express "Provider never holds/receives/controls funds" statements in Doc 1 cl 7.1 and Doc 3 cl 4.2; disputes/refunds/chargebacks routed to the Tradesperson (Doc 1 cl 7.3, Doc 3 cl 4.3); card data never stored by the Provider (Doc 2 cl 3.6, Doc 4 §3.3/§4.2). Subject to A2 and A3 above.
- **Invitation to treat / human confirmation:** mechanically identical in Doc 1 cl 4.5 and Doc 3 cl 2.1–2.4 — quotes and booking requests are invitations to treat; no contract forms automatically; a binding contract forms solely between Customer and Tradesperson and only on the Tradesperson's manual confirmation. Doc 3 cl 2.3's "accept quote records your acceptance and tells your tradesperson" is consistent with Doc 1 cl 4.5 (the Customer's acceptance is itself an offer awaiting Tradesperson confirmation).
- **Art. 28(3)(a)–(h):** all eight limbs present in Doc 2 cl 4.1–4.8 (a: documented instructions incl. third-country transfers; b: confidentiality; c: security/Art. 32; d: sub-processors via 28(2)/(4); e: data-subject-rights assistance; f: Art. 32–36 compliance assistance; g: deletion/return; h: audits and information).
- **PECR:** Doc 1 cl 6.3 warranty (transactional vs marketing split, consent/soft opt-in, opt-out mechanism, record-keeping) is consistent with Doc 2 cl 5.4 and Doc 4 §4.3/§9 (Tradesperson as controller responsible for marketing sent via platform tools; Provider sends no marketing to Customers on its own behalf).
- **IDTA / UK–US Data Bridge:** both instruments referenced in Doc 2 cl 7.2 and Doc 4 §6 with the EEA-adequacy point for Amsterdam hosting consistent across Doc 2 cl 7.3, Doc 4 §6 and Doc 1 cl 8.2 (subject to the A12 terminology tidy).
- **Cross-references:** Doc 1 → Doc 2 (cl 1.1 definition, cl 1.3 precedence, cl 8.2) and Doc 3 → Doc 4 (cl 9.1) exist and point at the right files (style nits in A13 only). Doc 2's precedence rule (DPA prevails on data-protection matters) matches Doc 1 cl 1.3(a) — no circularity.
- **Omissions check against the brief:** all brief-mandated content is present in each document (MoR billing, Stripe Connect pass-through, liability cap/floor, export window, breach notice, venue-only consumer terms, CRA/CCRs positioning, dual-role privacy notice, ICO details, IDTA/Data Bridge). The only substantive gaps are A7 (AI fine-tuning disclosure), A8 (consumer analytics controller role) and A9 (missing Fair Use Policy document).

### A.3 In-place fixes

No **Critical** findings were identified, so **no edits were made to the four source documents**. All Moderate findings are recorded above with suggested fixes for the drafting agents or the solicitor to apply deliberately, rather than surgically patched, because each involves a substantive legal choice (e.g. A2 requires a business decision on application fees; A5 requires the solicitor's cap decision; A7 requires a product/privacy decision on fine-tuning disclosure).

---

## Part B — Consolidated solicitor query list

20 raw `[SOLICITOR TO CONFIRM: …]` flags were found across the four documents (5 + 6 + 2 + 7). After deduplication (the Telnyx and LLM-provider questions appear verbatim in both Doc 2 Schedule 1 and Doc 4 §5), there are **18 consolidated queries**:

| # | Document | Clause / Section | Question |
|---|---|---|---|
| B1 | 01_B2B_SaaS_Terms | cl 3.3 | Length and form of notice for beta-to-paid conversion; whether consumer-contract rules bite for sole-trader Tradespersons on trial expiry or beta-to-paid conversion, including under the Consumer Contracts (Information, Cancellation and Additional Charges) Regulations 2013 and the DMCC Act 2024 subscription-contract regime once in force. |
| B2 | 01_B2B_SaaS_Terms | cl 11.2 | Whether a formal SLA/credit regime is to be offered at launch (draft uses target-uptime language only). |
| B3 | 01_B2B_SaaS_Terms | cl 12.4 | Enforceability of the cap structure against sole traders under UCTA 1977 ss. 3/11 and, if any sole-trader Tradespersons could be treated as "consumers", under CRA 2015 Part 2; whether a bespoke negligence carve-in is wanted for data-security breaches. |
| B4 | 01_B2B_SaaS_Terms | cl 15.5 | Whether Paddle, Apple and Stripe in fact need third-party enforcement rights under the Contracts (Rights of Third Parties) Act 1999, or whether the acknowledgements operate purely as defences; consider simply excluding the 1999 Act entirely. |
| B5 | 01_B2B_SaaS_Terms | cl 15.10 | Whether the launch scope (England & Wales only) makes any accommodation needed for Scottish or Northern Irish sole traders who nonetheless register. |
| B6 | 02_UK_GDPR_DPA | Sch 1 (Paddle row + note 3) | Exact Paddle contracting entity and transfer mechanism; whether Paddle as Merchant of Record is correctly characterised as an independent controller for its own billing purposes (with a controller-to-controller clause) rather than a sub-processor. |
| B7 | 02_UK_GDPR_DPA + 04_Privacy_Notice | Sch 1 (Telnyx row) / §5 (Telnyx row) | Telnyx contracting entity and transfer mechanism (UK–US Data Bridge certification and/or IDTA). *(Consolidated — appears in both documents.)* |
| B8 | 02_UK_GDPR_DPA | Sch 1 (Resend row) | Resend transfer mechanism (UK–US Data Bridge and/or IDTA). |
| B9 | 02_UK_GDPR_DPA + 04_Privacy_Notice | Sch 1 (LLM row + notes 1–2) / §5 (LLM row) | Exact LLM sub-processor entity and transfer mechanism; whether the LLM provider receives personal data or only pseudonymised/redacted job descriptions (which determines whether it is a sub-processor at all); whether inputs are used for model training and the provider's retention; disclosure wording for the privacy notice. *(Consolidated — appears in both documents.)* |
| B10 | 02_UK_GDPR_DPA | Sch 2 | Whether certifications (e.g. Cyber Essentials, ISO 27001) should be committed to by name, and whether SOC2-type reporting commitments should be added to Schedule 2 once obtained. |
| B11 | 02_UK_GDPR_DPA | Sch 1 (note 2) | Confirm each entity's current UK–US Data Bridge certification status and, where not certified, that an IDTA is in place. |
| B12 | 03_Consumer_Portal_Terms | cl 5.2 | Cooling-off wording for urgent repairs and express requests for work to start within the 14-day cancellation period. |
| B13 | 03_Consumer_Portal_Terms | cl 8.3 | Appropriate consumer-facing liability cap, or none. |
| B14 | 04_Privacy_Notice | §8 (support row) | Support ticket retention period. |
| B15 | 04_Privacy_Notice | §8 (analytics row) | Analytics retention period. |
| B16 | 04_Privacy_Notice | §8 (backups row) | Backup retention period (typically 30–90 days) — also resolves audit finding A4. |
| B17 | 04_Privacy_Notice | §11 + §12 | Analytics tooling detail (provider, cookie names, durations) for the cookie table; whether any profiling (e.g. usage-based feature gating or churn scoring) occurs that should be described in §12. |
| B18 | 02_UK_GDPR_DPA + 04_Privacy_Notice | Sch 1 (Apple row) / §5 (Apple row) | Exact Apple contracting entity, independent-controller wording and international-transfer safeguards for App Store billing and shared-entitlement records. |

---

## Part C — Clickwrap & acceptance specification

Practical implementation spec for the FastAPI + React/Vite + Expo codebase. The codebase already has the primitives this builds on: a tenant-scoped `events` table (`actor_type` of `user | customer | system`, JSONB payload), an onboarding state machine (`tenant.onboarding_progress` with required steps in `services/api/app/routers/onboarding.py`), token-based public quote/invoice pages (`services/api/app/routers/public_docs.py`, `CustomerQuoteAccept`), and the tenant-subdomain portal on the landing site.

### C.1 Document registry and versioning

- Create a `legal_documents` registry (code constant or table — code constant is fine at this scale) keyed by `doc_key`:

| doc_key | Audience | File | Acceptance model |
|---|---|---|---|
| `b2b_terms` | Tradesperson | `01_B2B_SaaS_Terms.md` | Clickwrap (checkbox) at signup; re-accept on material change |
| `dpa` | Tradesperson | `02_UK_GDPR_DPA.md` | Clickwrap (same checkbox, named and linked) at signup; re-accept on material change |
| `consumer_portal_terms` | Customer | `03_Consumer_Portal_Terms.md` | Notice-and-link on every portal page + clickwrap at quote acceptance and first card payment |
| `privacy_notice` | Both | `04_Privacy_Notice.md` | Notice-and-link (privacy notices are transparency documents, not contracts — do **not** require a checkbox to "agree"; provide an acknowledgement link only) |
| `fair_use_policy` | Tradesperson | to be drafted (finding A9) | Incorporated by reference into `b2b_terms`; link at signup and in settings |

- Each entry carries `version` (e.g. `"1.0.0"`), `effective_date`, a `sha256` hash of the canonical text, and a public URL. Bump `version` on every change; mark whether the change is **material** (requires re-acceptance) or **editorial** (notice only).
- Serve the current published text from the landing site (`/terms`, `/dpa`, `/privacy`, `/fair-use`, `/consumer-terms`) so the portal, web app and mobile app all deep-link to one canonical URL per document. Keep dated immutable snapshots (for example `/terms/v1.0.0`) so any acceptance record can be resolved to the exact text accepted.

### C.2 Acceptance records — storage

Add a dedicated, append-only `legal_acceptances` table (do not rely solely on the `events` timeline — acceptance evidence must be directly queryable for compliance and support):

```sql
CREATE TABLE legal_acceptances (
    id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id     UUID REFERENCES tenants(id),          -- NULL for pure Customer rows
    actor_type    TEXT NOT NULL,                        -- 'user' | 'customer'
    actor_id      UUID,                                 -- users.id or customers.id
    actor_email   TEXT NOT NULL,                        -- snapshot, survives account edits
    doc_key       TEXT NOT NULL,                        -- 'b2b_terms' | 'dpa' | 'consumer_portal_terms'
    doc_version   TEXT NOT NULL,
    doc_hash      TEXT NOT NULL,                        -- sha256 of accepted text
    accepted_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    ip_address    INET,
    user_agent    TEXT,
    context       TEXT NOT NULL,                        -- 'signup' | 'reacceptance' | 'beta_conversion' | 'quote_acceptance' | 'first_payment'
    ui_snapshot   JSONB                                  -- the exact checkbox label + link text shown
);
```

Notes:

- Capture `ip_address` and `user_agent` from the request at the moment of acceptance; store the **exact checkbox label and hyperlink text** in `ui_snapshot` — in any later dispute about whether acceptance was valid, the precise wording shown matters as much as the timestamp.
- Mirror each acceptance into the existing `events` stream (`event_type = "legal_acceptance"`) so it appears in the tenant timeline alongside `quote_lines_edited` etc., but treat `legal_acceptances` as the system of record.
- Apply RLS consistent with other tenant tables; Customer rows (tenant_id set, actor_type `customer`) follow the same tenant isolation.

### C.3 B2B flow — Tradesperson signup and re-acceptance

1. **Signup / onboarding (web/app + mobile).** Add a mandatory, **unticked-by-default** checkbox to the account-creation step (and to the onboarding gate in `routers/onboarding.py` as a required step alongside `business_identity`, `compliance`, `services`):

   > ☐ I agree to the [Terms of Service] and the [Data Processing Agreement] (version 1.0, 20 Nov 2026).

   One checkbox covering both documents is acceptable (both are B2B contracts presented simultaneously), provided both are individually named and linked. The API rejects account activation (`launch_enabled` stays false) until `POST /legal/acceptances` has rows for `b2b_terms` and `dpa` at current versions.
2. **Re-acceptance on material version change.** A lightweight FastAPI dependency (or middleware check on authenticated routes) compares the user's latest accepted version per `doc_key` against the registry. On a material bump, API returns the current version metadata; web/app and mobile show a blocking-but-dismissable-once modal/banner requiring a fresh checkbox before further write actions (reads stay available so the business is not locked out of its data mid-job). Log the new acceptance with `context = 'reacceptance'`. Editorial (non-material) changes trigger only a notification via the existing notifications/email plumbing.
3. **Beta → paid conversion (Doc 1 cl 3.3(b)).** T-30 days (aligned with the cl 3.6 fee-change notice period): email + in-app banner announcing conversion date and pricing; the notice links the current Terms. At conversion, the Paddle checkout or explicit App Store purchase is the paid-subscription acceptance (the relevant provider retains its transaction evidence); additionally record `context = 'beta_conversion'` acceptance of the then-current `b2b_terms` version when the Tradesperson first confirms a paid plan. The entitlement service must reconcile either purchase channel to one business Subscription across iOS and web, retain paid access through the current paid period after cancellation, and support App Store Restore Purchases without creating a duplicate Subscription. If the Tradesperson cancels before conversion, the agreement terminates per cl 3.3(b) — no acceptance row needed.
4. **14-day trial (cl 3.3(a)).** Trial start = the signup clickwrap above. The no-card trial, its extension to 30 days in total after 3 sent AI-drafted Quotes, and the absence of automatic paid conversion must be disclosed immediately adjacent to the checkbox (plain text, not only in the linked terms). Paid access starts only after the Tradesperson chooses a plan and completes checkout.

### C.4 Consumer flow — Customer portal

Browsewrap vs clickwrap trade-off: pure browsewrap ("by using this site you agree") is weakly enforceable under English law, and Doc 3 cl 1.6 currently leans on it ("By using the portal you agree to these terms"). Because the genuinely consequential moments are (a) accepting a quote and (b) paying by card, **clickwrap at those two moments** is recommended, with notice-and-link everywhere else:

1. **Notice-and-link baseline.** Every portal page (tenant subdomain + `/quote/:token`, `/invoice/:token`, `/pay/:token` secure pages) carries a footer link: "Portal Terms · Privacy Notice". First portal access shows a one-time dismissible banner: "This portal is run by MyTradePortal on behalf of your tradesperson — [how it works and the terms that apply]". Dismissal is a UI convenience only, not legal acceptance.
2. **Clickwrap at quote acceptance.** In the `CustomerQuoteAccept` flow (`routers/public_docs.py` / portal quote page), add an unticked checkbox immediately above the Accept button:

   > ☐ I have read and agree to the [MyTradePortal Customer Portal Terms] and understand my contract is with my tradesperson.

   The accept endpoint rejects submission without it, then writes a `legal_acceptances` row with `actor_type = 'customer'`, `context = 'quote_acceptance'`, capturing IP/user-agent from the request (the endpoint already rate-limits per source IP, so the plumbing exists).
3. **Clickwrap at first card payment.** Same pattern on the invoice-pay page before redirecting to Stripe (`context = 'first_payment'`). Subsequent payments: if a current-version acceptance exists for that Customer, show notice-and-link only; on material version change, re-present the checkbox at the next acceptance/payment.
4. **Privacy notice.** Never gated behind a checkbox — linked in the footer, at first access, and at both clickwrap points (transparency, not consent).

### C.5 API surface

- `GET /legal/documents` (public) — returns the registry: doc_key, title, version, effective_date, current URL, per-document `requires_acceptance` flag. Drives footers and settings screens.
- `POST /legal/acceptances` (auth: user) / the public-docs accept endpoints (customer, token-scoped) — writes `legal_acceptances` rows; idempotent on `(actor, doc_key, doc_version)`.
- `GET /legal/pending` (auth: user) — returns documents at versions newer than the user's latest acceptance; consumed by web/app and mobile on app launch to drive the re-acceptance modal.
- Admin/support read access via the Django admin (`services/admin`) for evidence lookup.

### C.6 Surfacing current versions

- **Landing site / portal footer:** "Terms · Privacy · Customer Portal Terms · Fair Use Policy" linking the `/legal/*` routes (each showing version + date at the top, matching the existing draft header convention).
- **web/app settings:** a "Legal" section showing each document, its current version, the version the account accepted and when (from `GET /legal/pending` + acceptance history), with links.
- **mobile:** Settings → Legal, same content; the signup screen checkbox links open the canonical URLs in an in-app browser.

### C.7 Operational rules

- **Material vs editorial** is a release decision recorded in the registry: pricing, liability, data-processing or payment-rail changes are material; typos/clarifications are editorial.
- Acceptance evidence is retained for the life of the account plus the limitation period (6 years) — align with the Doc 4 §8 retention schedule once B14–B16 are resolved.
- The beta→paid conversion date, fee-change notices and version bumps all send through the existing email/notification stack so there is a dated outbound record to pair with each acceptance row.

---

## Summary

- **Findings:** 0 Critical · 9 Moderate · 9 Minor (18 total), all in the Part A table.
- **In-place fixes applied:** none (no Critical findings; Moderate items require solicitor/business decisions rather than surgical edits).
- **Solicitor queries:** 20 raw flags consolidated to 18 (Part B).
- **Blocking gaps before publication:** owner-confirmed company details and solicitor approval, the missing Fair Use Policy (A9), the Apple/Paddle/Stripe controller-vs-sub-processor characterisation (A3, B6, B18), verified StoreKit/shared-entitlement behaviour, and the consumer liability cap wording (A5, B13).

*End of document.*
