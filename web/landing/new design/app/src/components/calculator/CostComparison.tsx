import { useEffect, useMemo, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router'
import { trackAction } from '@/lib/analytics'
import {
  DEFAULT_INPUT,
  PLATFORMS,
  calculateCosts,
  calculatorQuery,
  featureComparison,
  inputFromQuery,
  mtpCardTierFor,
  platformById,
  subscribeQuery,
  trialTerms,
  type CalculatorInput,
  type FeatureSupport,
  type PlatformId,
} from '@/lib/cost-calculator'

const GBP = new Intl.NumberFormat('en-GB', {
  style: 'currency',
  currency: 'GBP',
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
})

function money(value: number): string {
  return GBP.format(value)
}

function checkedMonth(value: string): string {
  return new Date(`${value}T00:00:00Z`).toLocaleDateString('en-GB', {
    month: 'long',
    year: 'numeric',
    timeZone: 'UTC',
  })
}

function Support({ value }: { value: FeatureSupport }) {
  const presentation = {
    yes: { symbol: '✓', label: 'Included' },
    no: { symbol: '×', label: 'Not included' },
    partial: { symbol: '◐', label: 'Partial or plan-dependent' },
    unknown: { symbol: '?', label: 'Not assessed' },
  }[value]
  return (
    <span className="inline-flex items-center gap-1.5 whitespace-nowrap" aria-label={presentation.label}>
      <span aria-hidden="true" className="font-display text-[17px] font-bold">{presentation.symbol}</span>
      <span className="text-[11px]">{value === 'partial' ? 'Partial' : value === 'unknown' ? 'Not assessed' : presentation.label}</span>
    </span>
  )
}

export default function CostComparison() {
  const [searchParams, setSearchParams] = useSearchParams()
  const [input, setInput] = useState<CalculatorInput>(() => (
    searchParams.has('platform') ? inputFromQuery(searchParams) : DEFAULT_INPUT
  ))
  const result = useMemo(() => calculateCosts(input), [input])
  const platform = platformById(input.platformId)
  const comparison = useMemo(() => featureComparison(input.platformId), [input.platformId])
  const completedKeys = useRef(new Set<string>())

  useEffect(() => {
    const key = calculatorQuery(input).toString()
    if (completedKeys.current.has(key)) return
    completedKeys.current.add(key)
    trackAction('calculator_completed', {
      platform: input.platformId,
      users: input.users,
      monthly_card_volume: input.monthlyCardVolume,
      saving_gbp: result.monthlySaving,
      saving_pct: result.savingPct,
      recommended_plan: result.recommendedPlan.key,
    })
  }, [input, result.monthlySaving, result.savingPct, result.recommendedPlan.key])

  const update = (changes: Partial<CalculatorInput>) => {
    const next = { ...input, ...changes }
    if (changes.platformId && changes.platformId !== input.platformId) {
      const nextPlatform = platformById(changes.platformId)
      next.planId = nextPlatform.defaultPlanId
      trackAction('calculator_platform_selected', { platform: changes.platformId })
    }
    setInput(next)
    setSearchParams(calculatorQuery(next), { replace: true })
  }

  const ctaQuery = subscribeQuery(input, result)
  const savingPositive = result.monthlySaving >= 0

  return (
    <section id="calculator" className="border-b-2 border-[var(--ink)] bg-[var(--paper-2)]">
      <div className="mx-auto max-w-[1400px] px-5 py-[var(--space-3xl)] md:px-10 md:py-[var(--space-4xl)]">
        <div className="max-w-[760px]">
          <p className="spec-label text-[var(--accent-dark)]">Cost comparison</p>
          <h2 className="mt-[var(--space-sm)] font-display text-[clamp(2rem,4.4vw,4rem)] font-extrabold leading-[0.98] tracking-[-0.02em] text-[var(--ink)]">
            Compare the whole monthly cost.
          </h2>
          <p className="mt-[var(--space-md)] text-[15.5px] leading-[1.75] text-[var(--muted)]">
            Include your team, card volume, and average invoice. You get a side-by-side estimate with every assumption and source shown.
          </p>
        </div>

        <div className="mt-[var(--space-2xl)] grid gap-[var(--space-lg)] lg:grid-cols-12 lg:items-start">
          <div className="border-2 border-[var(--ink)] bg-[var(--paper)] p-5 md:p-6 lg:col-span-4">
            <h3 className="font-display text-[20px] font-bold">Your current setup</h3>
            <div className="mt-5 space-y-4">
              <div>
                <label htmlFor="cost-platform" className="spec-label text-[var(--muted)]">Current platform</label>
                <select
                  id="cost-platform"
                  value={input.platformId}
                  onChange={(event) => update({ platformId: event.target.value as PlatformId })}
                  className="mt-1.5 w-full border-2 border-[var(--ink)] bg-[var(--paper)] px-3 py-2.5 text-[15px]"
                >
                  {PLATFORMS.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
                </select>
              </div>

              {platform.plans.length > 1 && (
                <div>
                  <label htmlFor="cost-competitor-plan" className="spec-label text-[var(--muted)]">Their plan</label>
                  <select
                    id="cost-competitor-plan"
                    value={result.competitorPlan.id}
                    onChange={(event) => update({ planId: event.target.value })}
                    className="mt-1.5 w-full border-2 border-[var(--ink)] bg-[var(--paper)] px-3 py-2.5 text-[15px]"
                  >
                    {platform.plans.map((plan) => <option key={plan.id} value={plan.id}>{plan.name}</option>)}
                  </select>
                  {platform.id === 'servicem8' && (
                    <p className="mt-1.5 text-[12px] leading-relaxed text-[var(--muted)]">The selected plan rises automatically when your user or job count needs a higher tier.</p>
                  )}
                </div>
              )}

              <div>
                <label htmlFor="cost-users" className="spec-label text-[var(--muted)]">Number of users</label>
                <input
                  id="cost-users"
                  type="number"
                  min={1}
                  max={15}
                  step={1}
                  inputMode="numeric"
                  value={input.users}
                  onChange={(event) => update({ users: Number(event.target.value) })}
                  className="mt-1.5 w-full border-2 border-[var(--ink)] bg-[var(--paper)] px-3 py-2.5 text-[15px]"
                />
                <p className="mt-1.5 text-[12px] text-[var(--muted)]">Current My Trade Portal plans cover 1 to 15 users.</p>
              </div>

              <div>
                <label htmlFor="cost-volume" className="spec-label text-[var(--muted)]">Monthly card payments (£)</label>
                <input
                  id="cost-volume"
                  type="number"
                  min={0}
                  step={100}
                  inputMode="decimal"
                  value={input.monthlyCardVolume}
                  onChange={(event) => update({ monthlyCardVolume: Number(event.target.value) })}
                  className="mt-1.5 w-full border-2 border-[var(--ink)] bg-[var(--paper)] px-3 py-2.5 text-[15px]"
                />
              </div>

              <div>
                <label htmlFor="cost-invoice" className="spec-label text-[var(--muted)]">Average invoice value (£)</label>
                <input
                  id="cost-invoice"
                  type="number"
                  min={0}
                  step={10}
                  inputMode="decimal"
                  value={input.averageInvoiceValue}
                  onChange={(event) => update({ averageInvoiceValue: Number(event.target.value) })}
                  className="mt-1.5 w-full border-2 border-[var(--ink)] bg-[var(--paper)] px-3 py-2.5 text-[15px]"
                />
                <p className="mt-1.5 text-[12px] leading-relaxed text-[var(--muted)]">Used to estimate per-transaction fixed fees. Set to 0 to exclude those fixed fees.</p>
              </div>

              <div>
                <label htmlFor="cost-bnpl" className="spec-label text-[var(--muted)]">Klarna BNPL share of card volume (%)</label>
                <input
                  id="cost-bnpl"
                  type="number"
                  min={0}
                  max={100}
                  step={5}
                  inputMode="numeric"
                  value={input.bnplSharePct}
                  onChange={(event) => update({ bnplSharePct: Number(event.target.value) })}
                  className="mt-1.5 w-full border-2 border-[var(--ink)] bg-[var(--paper)] px-3 py-2.5 text-[15px]"
                />
                <p className="mt-1.5 text-[12px] leading-relaxed text-[var(--muted)]">
                  Optional, defaults to 0%. Klarna is merchant opt-in at 5.49% + 35p; only available on invoices of £1,000 or more. BNPL volume does not count toward your card-rate tier.
                </p>
              </div>

              <div>
                <label htmlFor="cost-clearpay" className="spec-label text-[var(--muted)]">Clearpay BNPL share of card volume (%)</label>
                <input
                  id="cost-clearpay"
                  type="number"
                  min={0}
                  max={100}
                  step={5}
                  inputMode="numeric"
                  value={input.clearpaySharePct}
                  onChange={(event) => update({ clearpaySharePct: Number(event.target.value) })}
                  className="mt-1.5 w-full border-2 border-[var(--ink)] bg-[var(--paper)] px-3 py-2.5 text-[15px]"
                />
                <p className="mt-1.5 text-[12px] leading-relaxed text-[var(--muted)]">
                  Optional, defaults to 0%. Clearpay is merchant opt-in at 6.50% + 30p; only available on invoices of £1,000 or more. BNPL volume does not count toward your card-rate tier.
                </p>
              </div>

              {platform.id === 'servicem8' && (
                <div>
                  <label htmlFor="cost-jobs" className="spec-label text-[var(--muted)]">New jobs each month</label>
                  <input
                    id="cost-jobs"
                    type="number"
                    min={1}
                    step={10}
                    inputMode="numeric"
                    value={input.monthlyJobs}
                    onChange={(event) => update({ monthlyJobs: Number(event.target.value) })}
                    className="mt-1.5 w-full border-2 border-[var(--ink)] bg-[var(--paper)] px-3 py-2.5 text-[15px]"
                  />
                </div>
              )}
            </div>
          </div>

          <div className="lg:col-span-8">
            <div className="border-2 border-[var(--ink)] bg-[var(--ink)] p-5 text-[var(--paper-on-dark)] md:p-6">
              <div className="flex flex-wrap items-start justify-between gap-4">
                <div>
                  <p className="spec-label text-[var(--accent)]">Your estimate</p>
                  <h3 className="mt-2 font-display text-[22px] font-bold">
                    {result.recommendedPlan.name} for {input.users} {input.users === 1 ? 'user' : 'users'}
                  </h3>
                  <p className="mt-1 text-[13px] text-[var(--paper-on-dark-muted)]">
                    Our card rate at this volume: {result.ourCardTier.tier.label}
                    {result.ourCardTier.nextTierAt !== null
                      ? ` · drops to ${mtpCardTierFor(result.ourCardTier.nextTierAt).tier.label} at £${result.ourCardTier.nextTierAt.toLocaleString('en-GB')}/mo`
                      : ' · top tier reached'}
                  </p>
                </div>
                <div className="text-left md:text-right" aria-live="polite" data-testid="calculator-saving">
                  <p className="spec-label text-[var(--accent)]">{savingPositive ? 'Estimated saving' : 'Estimated difference'}</p>
                  <p className="tnum mt-1 font-display text-[clamp(2.2rem,5vw,4rem)] font-extrabold leading-none text-[var(--accent)]">
                    {money(Math.abs(result.monthlySaving))}<span className="text-[16px]">/mo</span>
                  </p>
                  <p className="mt-1 text-[13px] text-[var(--paper-on-dark-muted)]">
                    {money(Math.abs(result.annualSaving))}/year
                    {result.savingPct !== null && ` · ${Math.abs(result.savingPct).toFixed(1)}%`}
                    {!savingPositive && ' more with My Trade Portal'}
                  </p>
                </div>
              </div>

              <div className="mt-6 overflow-x-auto">
                <table className="w-full min-w-[560px] border-collapse text-left text-[13px]">
                  <caption className="sr-only">Monthly and annual cost breakdown</caption>
                  <thead>
                    <tr className="border-b border-[var(--rule-on-dark)] text-[var(--paper-on-dark-muted)]">
                      <th scope="col" className="py-2 pr-3 font-medium">Cost</th>
                      <th scope="col" className="px-3 py-2 font-medium">{platform.name} monthly</th>
                      <th scope="col" className="px-3 py-2 font-medium">My Trade Portal monthly</th>
                      <th scope="col" className="px-3 py-2 font-medium">{platform.name} annual</th>
                      <th scope="col" className="pl-3 py-2 font-medium">My Trade Portal annual</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr className="border-b border-[var(--rule-on-dark)]">
                      <th scope="row" className="py-3 pr-3 font-medium">Subscription</th>
                      <td className="px-3 py-3" data-testid="competitor-monthly-subscription">{money(result.competitor.monthlySubscription)}</td>
                      <td className="px-3 py-3">{money(result.ours.monthlySubscription)}</td>
                      <td className="px-3 py-3">{money(result.competitor.annualSubscription)}</td>
                      <td className="pl-3 py-3">{money(result.ours.annualSubscription)}</td>
                    </tr>
                    <tr className="border-b border-[var(--rule-on-dark)]">
                      <th scope="row" className="py-3 pr-3 font-medium">Estimated card fees</th>
                      <td className="px-3 py-3">{money(result.competitor.monthlyCardFees)}</td>
                      <td className="px-3 py-3">{money(result.ours.monthlyCardFees - result.bnpl.monthlyFees)}</td>
                      <td className="px-3 py-3">{money(result.competitor.annualCardFees)}</td>
                      <td className="pl-3 py-3">{money(result.ours.annualCardFees - result.bnpl.monthlyFees * 12)}</td>
                    </tr>
                    {result.bnpl.providers.map((provider) => provider.monthlyFees > 0 && (
                      <tr key={provider.provider} className="border-b border-[var(--rule-on-dark)]">
                        <th scope="row" className="py-3 pr-3 font-medium">of which BNPL ({provider.provider === 'klarna' ? 'Klarna' : 'Clearpay'})</th>
                        <td className="px-3 py-3 text-[var(--paper-on-dark-muted)]">—</td>
                        <td className="px-3 py-3">{money(provider.monthlyFees)}</td>
                        <td className="px-3 py-3 text-[var(--paper-on-dark-muted)]">—</td>
                        <td className="pl-3 py-3">{money(provider.monthlyFees * 12)}</td>
                      </tr>
                    ))}
                    <tr className="font-display font-bold text-[var(--accent)]">
                      <th scope="row" className="py-3 pr-3">Total</th>
                      <td className="px-3 py-3" data-testid="competitor-monthly-total">{money(result.competitor.monthlyTotal)}</td>
                      <td className="px-3 py-3" data-testid="ours-monthly-total">{money(result.ours.monthlyTotal)}</td>
                      <td className="px-3 py-3">{money(result.competitor.annualTotal)}</td>
                      <td className="pl-3 py-3">{money(result.ours.annualTotal)}</td>
                    </tr>
                  </tbody>
                </table>
              </div>

              <p className="mt-4 text-[12px] leading-relaxed text-[var(--paper-on-dark-muted)]">
                Compared with {result.competitorPlan.name}. No VAT is charged for My Trade Portal subscriptions. Card fees are estimates for standard UK cards; premium, international, Amex, disputes, and provider-specific charges can differ.
              </p>
              <p className="mt-2 text-[12px] leading-relaxed text-[var(--paper-on-dark-muted)]">{result.cardFeeNote}</p>

              <div className="mt-5 flex flex-wrap items-center gap-4">
                <Link
                  to={`/subscribe?${ctaQuery.toString()}`}
                  className="chip chip--accent"
                  onClick={() => trackAction('calculator_cta_clicked', {
                    platform: input.platformId,
                    users: input.users,
                    monthly_card_volume: input.monthlyCardVolume,
                    saving_gbp: result.monthlySaving,
                    saving_pct: result.savingPct,
                    recommended_plan: result.recommendedPlan.key,
                  })}
                >
                  Start free trial
                </Link>
                <span className="text-[12px] text-[var(--paper-on-dark-muted)]">14 days, no card required. Your inputs and recommended plan stay in the link.</span>
              </div>
            </div>

            <div className="mt-[var(--space-lg)] border-2 border-[var(--ink)] bg-[var(--paper)] p-5 md:p-6">
              <h3 className="font-display text-[20px] font-bold">Feature comparison</h3>
              <p className="mt-1 text-[12.5px] leading-relaxed text-[var(--muted)]">Partial means limited, plan-dependent, or an add-on. Not assessed means the cited source did not establish the feature clearly enough to claim it.</p>
              <div className="mt-4 overflow-x-auto">
                <table className="w-full min-w-[480px] border-collapse text-left text-[13px]">
                  <thead>
                    <tr className="border-b-2 border-[var(--ink)]">
                      <th scope="col" className="py-2 pr-3">Feature</th>
                      <th scope="col" className="px-3 py-2">My Trade Portal</th>
                      <th scope="col" className="pl-3 py-2">{platform.name}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {comparison.map((row) => (
                      <tr key={row.label} className="border-b border-[var(--rule)]">
                        <th scope="row" className="py-3 pr-3 font-medium">
                          {row.label}
                          {row.note && <span className="mt-1 block max-w-[34ch] text-[11px] font-normal leading-relaxed text-[var(--muted)]">{row.note}</span>}
                        </th>
                        <td className="px-3 py-3"><Support value={row.ours} /></td>
                        <td className="pl-3 py-3"><Support value={row.theirs} /></td>
                      </tr>
                    ))}
                    <tr className="border-b border-[var(--rule)]">
                      <th scope="row" className="py-3 pr-3 font-medium">Trial terms</th>
                      <td className="px-3 py-3 text-[12px]">14 days, extending to 30 days after 3 sent AI-drafted quotes</td>
                      <td className="pl-3 py-3 text-[12px]">{trialTerms(input.platformId)}</td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>

            <div className="mt-4 text-[12px] leading-relaxed text-[var(--muted)]">
              <p>Based on last known published prices checked {checkedMonth(result.platform.checkedAt)}. Calculations are estimates, not a quotation from either provider. Verify current pricing with the provider before relying on this comparison.</p>
              <ul className="mt-2 flex flex-wrap gap-x-4 gap-y-2">
                {result.platform.sourceUrl && <li><a href={result.platform.sourceUrl} target="_blank" rel="noopener noreferrer" className="underline underline-offset-2">{platform.name} pricing source</a></li>}
                {result.platform.cardFee?.sourceUrl && <li><a href={result.platform.cardFee.sourceUrl} target="_blank" rel="noopener noreferrer" className="underline underline-offset-2">Card-fee source</a></li>}
                {result.platform.fxSourceUrl && <li><a href={result.platform.fxSourceUrl} target="_blank" rel="noopener noreferrer" className="underline underline-offset-2">FX estimate source</a></li>}
              </ul>
            </div>
          </div>
        </div>
      </div>
    </section>
  )
}
