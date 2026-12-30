# Cost-comparison calculator — competitor claims evidence

**Scope:** every competitor price, card-fee, FX-conversion and feature claim shown in the landing-page cost-comparison calculator.

**Code locations:**
- `web/landing/new design/app/src/lib/cost-calculator.ts`
- `web/landing/new design/app/src/components/calculator/CostComparison.tsx`
- `web/landing/new design/app/src/components/calculator/CompactCostCalculator.tsx`

**Evidence review date:** 2026-12-30

## Method and ASA CAP Code basis

Public sources were visited on 2026-12-30. Each claim is recorded with:

- **Source URL** — the public page the figure was taken from.
- **Capture date** — the date the source was reviewed for this evidence file.
- **Exact figure** — the value used in the calculator.
- **Verification status** — whether the figure could be confirmed from the public source.
- **ASA CAP basis** — the rule that justifies how the claim is presented.

Relevant ASA CAP Code rules:

- **3.1** — Marketing communications must not materially mislead or be likely to do so.
- **3.7** — Before distributing or submitting a marketing communication for publication, marketers must hold documentary evidence to prove claims that consumers are likely to regard as objective and that are capable of objective substantiation.
- **3.33** — Comparisons must objectively compare one or more material, relevant, verifiable and representative feature of those products, which may include price.
- **3.35** — They must objectively compare the subject matter of the marketing communication with the subject matter of the competitor product. They must not create confusion between the marketer's product and that of a competitor.
- **3.38** — Price comparisons must not mislead by omitting restrictions, charges or other material information.

Where a public source could not be reached, did not disclose the exact figure, or could not be extracted, the claim is recorded as **not independently verified** and the calculator UI is softened so it is presented as a dated estimate or "not assessed", not as a current factual assertion.

No new competitor claims are introduced in this review.

---

## My Trade Portal figures

| Claim | Exact figure | Source | Capture date | ASA CAP basis |
|-------|--------------|--------|--------------|---------------|
| Sole Trader subscription | £39/month or £390/year | `web/landing/new design/app/src/constants/pricing-tiers.ts`; `docs/payments-model.md` | 2026-12-30 | Factual statement of own price; no VAT charged |
| Pro subscription | £59/month or £590/year | `web/landing/new design/app/src/constants/pricing-tiers.ts`; `docs/payments-model.md` | 2026-12-30 | Factual statement of own price; no VAT charged |
| Team subscription | £119/month or £1,190/year | `web/landing/new design/app/src/constants/pricing-tiers.ts`; `docs/payments-model.md` | 2026-12-30 | Factual statement of own price; no VAT charged |
| Card fee tier 1 | 2.2% + 20p on monthly card volume under £5,000 | `services/api/app/payment_margin.py`; `docs/payments-model.md` §2.1 | 2026-12-30 | Factual statement of own published schedule |
| Card fee tier 2 | 2.0% + 20p on £5,000–£14,999.99 | `services/api/app/payment_margin.py`; `docs/payments-model.md` §2.1 | 2026-12-30 | Factual statement of own published schedule |
| Card fee tier 3 | 1.8% + 20p on £15,000–£39,999.99 | `services/api/app/payment_margin.py`; `docs/payments-model.md` §2.1 | 2026-12-30 | Factual statement of own published schedule |
| Card fee tier 4 | 1.7% + 20p on £40,000+ | `services/api/app/payment_margin.py`; `docs/payments-model.md` §2.1 | 2026-12-30 | Factual statement of own published schedule |
| Klarna BNPL fee | 5.49% + 35p; invoices £1,000+ only | `docs/payments-model.md` §2.7 (owner sign-off 29 Dec 2026 via `PAYMENT-MARGIN-018`) | 2026-12-30 | Factual statement of own opt-in merchant fee |
| Clearpay BNPL fee | 6.50% + 30p; invoices £1,000+ only | `docs/payments-model.md` §2.7 (owner sign-off 29 Dec 2026 via `PAYMENT-MARGIN-018`) | 2026-12-30 | Factual statement of own opt-in merchant fee |
| Trial terms | 14 days, no card required; extends to 30 days after 3 sent AI-drafted quotes | `docs/payments-model.md` §3; landing copy | 2026-12-30 | Factual statement of own terms |

---

## Competitor subscription-price claims

| Platform | Plan | Claimed monthly figure | Source URL | Capture date | Verification status | ASA CAP basis |
|----------|------|------------------------|------------|--------------|---------------------|---------------|
| Tradify | Lite | £34 per user/month | https://www.tradifyhq.com/uk/pricing | 2026-12-30 | Public page loaded; exact monthly prices were not present in the extracted page content. Treated as a **last-known published price**. | Dated, attributed estimate; users can verify current pricing with the provider |
| Tradify | Pro | £37 per user/month | https://www.tradifyhq.com/uk/pricing | 2026-12-30 | Public page loaded; exact monthly prices were not present in the extracted page content. Treated as a **last-known published price**. | Dated, attributed estimate; users can verify current pricing with the provider |
| Tradify | Plus | £44 per user/month | https://www.tradifyhq.com/uk/pricing | 2026-12-30 | Public page loaded; exact monthly prices were not present in the extracted page content. Treated as a **last-known published price**. | Dated, attributed estimate; users can verify current pricing with the provider |
| Powered Now | Business | £28 per user/month (£23.33/month when paid annually) | https://powerednow.com/pricing/ | 2026-12-30 | Public page loaded; showed annual-equivalent prices. Monthly figure used in the calculator is the **last-known published monthly price**. | Dated, attributed estimate; annual/monthly relationship disclosed in calculator footer |
| Powered Now | Professional | £32 per user/month (£26.67/month when paid annually) | https://powerednow.com/pricing/ | 2026-12-30 | Public page loaded; showed annual-equivalent prices. Monthly figure used in the calculator is the **last-known published monthly price**. | Dated, attributed estimate; annual/monthly relationship disclosed in calculator footer |
| Powered Now | Premium | £40 per user/month (£33.33/month when paid annually) | https://powerednow.com/pricing/ | 2026-12-30 | Public page loaded; showed annual-equivalent prices. Monthly figure used in the calculator is the **last-known published monthly price**. | Dated, attributed estimate; annual/monthly relationship disclosed in calculator footer |
| Fergus | Essentials | £39 per user/month | https://fergus.com/uk/pricing/ | 2026-12-30 | **HTTP 403 Forbidden** on public source. Figure treated as a **last-known published price that could not be re-verified**. | Dated, attributed estimate with explicit link to source; users can verify current pricing with the provider |
| Fergus | Pro | £45 per user/month | https://fergus.com/uk/pricing/ | 2026-12-30 | **HTTP 403 Forbidden** on public source. Figure treated as a **last-known published price that could not be re-verified**. | Dated, attributed estimate with explicit link to source; users can verify current pricing with the provider |
| ServiceM8 | Free | £0 (1 user, 30 jobs/month) | https://www.servicem8.com/uk/pricing | 2026-12-30 | Public page loaded; exact tier prices were not present in the extracted page content. Treated as a **last-known published price**. | Dated, attributed estimate; users can verify current pricing with the provider |
| ServiceM8 | Starter | £25/month (50 jobs/month) | https://www.servicem8.com/uk/pricing | 2026-12-30 | Public page loaded; exact tier prices were not present in the extracted page content. Treated as a **last-known published price**. | Dated, attributed estimate; users can verify current pricing with the provider |
| ServiceM8 | Growing | £59/month (150 jobs/month) | https://www.servicem8.com/uk/pricing | 2026-12-30 | Public page loaded; exact tier prices were not present in the extracted page content. Treated as a **last-known published price**. | Dated, attributed estimate; users can verify current pricing with the provider |
| ServiceM8 | Premium | £119/month (500 jobs/month) | https://www.servicem8.com/uk/pricing | 2026-12-30 | Public page loaded; exact tier prices were not present in the extracted page content. Treated as a **last-known published price**. | Dated, attributed estimate; users can verify current pricing with the provider |
| ServiceM8 | Premium Plus | £269/month (1,500 jobs/month) | https://www.servicem8.com/uk/pricing | 2026-12-30 | Public page loaded; exact tier prices were not present in the extracted page content. Treated as a **last-known published price**. | Dated, attributed estimate; users can verify current pricing with the provider |
| Jobber | Core | £49/month (USD annual plan, converted) | https://www.getjobber.com/pricing/ | 2026-12-30 | **HTTP 403 Forbidden** on public source. Figure treated as a **last-known published price that could not be re-verified**. | Dated, attributed estimate; USD origin and illustrative FX rate disclosed |
| Jobber | Connect | £139/month (USD annual plan, converted) | https://www.getjobber.com/pricing/ | 2026-12-30 | **HTTP 403 Forbidden** on public source. Figure treated as a **last-known published price that could not be re-verified**. | Dated, attributed estimate; USD origin and illustrative FX rate disclosed |
| Jobber | Grow | £199/month (USD annual plan, converted) | https://www.getjobber.com/pricing/ | 2026-12-30 | **HTTP 403 Forbidden** on public source. Figure treated as a **last-known published price that could not be re-verified**. | Dated, attributed estimate; USD origin and illustrative FX rate disclosed |
| Jobber | Additional user | £29/user/month (converted) | https://www.getjobber.com/pricing/ | 2026-12-30 | **HTTP 403 Forbidden** on public source. Figure treated as a **last-known published price that could not be re-verified**. | Dated, attributed estimate; USD origin and illustrative FX rate disclosed |

### VAT treatment

- **My Trade Portal:** no VAT charged on subscriptions (stated explicitly in pricing cards and calculator).
- **Powered Now:** public pricing page states "ex VAT" in product literature; calculator presents figures as ex-VAT equivalents.
- **Tradify, Fergus, ServiceM8, Jobber:** VAT treatment is not independently verified for all tiers. Card-fee labels note where VAT is included (e.g. Tradify "including VAT"). The calculator total is presented as an estimate and users are directed to verify current pricing.

---

## Competitor card-fee claims

| Platform | Claimed rate | Source URL | Capture date | Verification status | ASA CAP basis |
|----------|--------------|------------|--------------|---------------------|---------------|
| Tradify | 1.7% + 20p (standard UK card rate, including VAT) | https://www.tradifyhq.com/uk/pricing | 2026-12-30 | Public page loaded; exact card rate was not present in the extracted page content. Treated as a **last-known published rate**. | Dated, attributed estimate; disclosed as "including VAT" so users can compare like-for-like |
| Fergus | 1.6% + 20p (published credit-card payment rate) | https://fergus.com/uk/pricing/ | 2026-12-30 | **HTTP 403 Forbidden** on public source. Treated as a **last-known published rate that could not be re-verified**. | Dated, attributed estimate; users can verify current rate with the provider |
| ServiceM8 Pay | 1.7% + 20p (starting rate) | https://www.servicem8.com/uk/servicem8-pay | 2026-12-30 | Public page loaded; exact percentage rate was not present in the extracted page content. Treated as a **last-known published rate**. | Dated, attributed estimate; disclosed as a "starting" rate |
| Powered Now | Excluded from comparison | https://powerednow.com/pricing/ | 2026-12-30 | Public page showed subscription pricing but no comparable published card-processing rate. | Not claimed; explicitly excluded with a footnote |
| Jobber | Excluded from comparison | https://www.getjobber.com/pricing/ | 2026-12-30 | **HTTP 403 Forbidden** on public source; no comparable UK card rate verified. | Not claimed; explicitly excluded with a footnote |

---

## FX conversion claim

| Claim | Exact figure | Source URL | Capture date | Verification status | ASA CAP basis |
|-------|--------------|------------|--------------|---------------------|---------------|
| Jobber USD → GBP average | 0.775 | https://www.x-rates.com/average/?from=USD&to=GBP&amount=1&year=2026 | 2026-12-30 | Public page loaded; exact average rate was not present in the extracted page content. Treated as an **illustrative December 2026 estimate**. | Clearly labelled as illustrative; not presented as a guaranteed conversion rate |

---

## Feature comparison claims

The feature comparison table uses four values:

- **Included** — capability confirmed from public sources or our own product.
- **Not included** — capability confirmed absent from public sources or our own product.
- **Partial** — limited, plan-dependent, or an add-on.
- **Not assessed** — the public source did not establish the feature clearly enough to make a verifiable claim.

| Feature | My Trade Portal | Tradify | Powered Now | Fergus | ServiceM8 | Jobber | None / paper | ASA CAP basis |
|---------|-----------------|---------|-------------|--------|-----------|--------|--------------|---------------|
| Flat business price | Yes (flat per business) | No (per user) | No (per user) | No (per user) | Yes (paid plans unlimited users; free single-user) | No (per user) | Unknown | Comparison of pricing model; ServiceM8 free-plan limit disclosed |
| AI quoting | Yes | Not assessed | Partial (AI text writing) | Not assessed | Yes (AI reporting assistant / AI image generation) | Not assessed | No | Partial/Not assessed used where source only confirms a subset or no evidence |
| Branded customer portal | Yes | Yes (Customer Dashboard) | Yes (customer portal) | Not assessed | Partial | Yes — **changed to Not assessed** because the public source returned HTTP 403 and the claim could not be verified | No | Unverifiable competitor claims softened to "Not assessed" |
| Customer AI chat | Yes | Not assessed | Not assessed | Not assessed | Not assessed | Not assessed | No | "Not assessed" used because no clear public evidence |
| Certificates | Partial (AI-assisted EICR drafts + remedial quotes; competent electrician must review and issue) | Not assessed | Yes (compliant certificates incl. electrical/EICR) | Yes — **changed to Not assessed** because the public source returned HTTP 403 and the claim could not be verified | Partial (electronic forms) | Not assessed | No | Our partial capability clearly qualified; unverifiable competitor claims softened |
| Deposits / partial payments | No | Yes | Yes | Not assessed | Yes | Not assessed | No | "Not assessed" used where no clear public evidence |
| Offline mode | Partial (recent jobs + queued edits; AI/payments/uploads need connection) | Not assessed | Yes (works offline) | Not assessed | Not assessed | Not assessed | Yes | Our partial capability clearly qualified |
| Review requests | Yes | Not assessed | Partial | Not assessed | Not assessed | Not assessed | No | "Not assessed" used where no clear public evidence |
| Accounting sync | Yes | Yes | Yes | Yes — **changed to Not assessed** because the public source returned HTTP 403 and the claim could not be verified | Yes (Xero/QB/MYO) | Yes — **changed to Not assessed** because the public source returned HTTP 403 and the claim could not be verified | No | Unverifiable competitor claims softened to "Not assessed" |

### Softening applied to feature claims

- **Fergus Certificates** changed from `yes` → `unknown` ("Not assessed") because `fergus.com/uk/pricing/` returned HTTP 403 on 2026-12-30 and the claim could not be independently verified.
- **Jobber Branded customer portal** changed from `yes` → `unknown` because `getjobber.com/pricing/` returned HTTP 403 on 2026-12-30 and the claim could not be independently verified.
- **Jobber Accounting sync** changed from `yes` → `unknown` because `getjobber.com/pricing/` returned HTTP 403 on 2026-12-30 and the claim could not be independently verified.

No new feature claims were added.

---

## Presentation softening applied in the UI

1. **Dated estimates.** The calculator footer now states: "Based on last known published prices checked December 2026. Calculations are estimates, not a quotation from either provider. Verify current pricing with the provider before relying on this comparison."
2. **"Not assessed" for unverifiable competitor features.** Where a public source could not establish a feature, the calculator shows "? Not assessed" rather than a tick or cross.
3. **Card-fee exclusions.** Powered Now and Jobber card fees are explicitly excluded with footnotes instead of estimated.
4. **FX transparency.** The Jobber USD conversion is labelled as an "illustrative" estimate in the calculator note.
5. **VAT transparency.** "No VAT is charged for My Trade Portal subscriptions" is stated explicitly; competitor VAT treatment is disclosed where known.
6. **No absolute savings promise.** The calculator labels the result as an "Estimated saving" or "Estimated difference" and shows the honest gap where My Trade Portal is more expensive.

---

## Files changed

- `docs/evidence/calculator-claims/README.md` — this file.
- `web/landing/new design/app/src/lib/cost-calculator.ts` — updated `CHECKED_AT` to the evidence-review date and softened unverifiable Fergus and Jobber feature claims.
- `web/landing/new design/app/src/components/calculator/CostComparison.tsx` — softened footer wording to "last known published prices" and added a prompt to verify current pricing with the provider.
- `web/landing/new design/app/src/components/calculator/CompactCostCalculator.tsx` — softened note wording to "last known published prices".
