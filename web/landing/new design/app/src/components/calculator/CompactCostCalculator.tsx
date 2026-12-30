import { useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router'
import { trackAction } from '@/lib/analytics'
import {
  DEFAULT_INPUT,
  PLATFORMS,
  calculateCosts,
  calculatorQuery,
  inputFromQuery,
  subscribeQuery,
  type CalculatorInput,
  type PlatformId,
} from '@/lib/cost-calculator'

const GBP = new Intl.NumberFormat('en-GB', {
  style: 'currency',
  currency: 'GBP',
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
})

type Props = {
  placement: 'hero' | 'pricing'
}

export default function CompactCostCalculator({ placement }: Props) {
  const [searchParams] = useSearchParams()
  const [input, setInput] = useState<CalculatorInput>(() => (
    searchParams.has('platform') ? inputFromQuery(searchParams) : DEFAULT_INPUT
  ))
  const result = useMemo(() => calculateCosts(input), [input])
  const prefix = `compact-${placement}`
  const comparisonQuery = calculatorQuery(input).toString()
  const ctaQuery = subscribeQuery(input, result).toString()
  const savingPositive = result.monthlySaving >= 0

  const update = (changes: Partial<CalculatorInput>) => {
    setInput((current) => ({ ...current, ...changes }))
  }

  return (
    <div
      data-testid={`compact-calculator-${placement}`}
      className="w-full border-2 border-[var(--ink)] bg-[var(--paper)] p-4 text-left shadow-[6px_6px_0_var(--ink)] sm:p-5"
    >
      <div className="flex items-start justify-between gap-3">
        <div>
          <p className="spec-label text-[var(--accent-dark)]">Quick cost check</p>
          <h2 className="mt-1 font-display text-[21px] font-extrabold leading-tight text-[var(--ink)]">
            Compare your monthly total
          </h2>
        </div>
        <span className="shrink-0 bg-[var(--accent)] px-2 py-1 font-display text-[10px] font-bold uppercase tracking-[0.1em] text-[var(--ink-deep)]">
          Live estimate
        </span>
      </div>

      <div className={`mt-4 grid gap-3 ${placement === 'pricing' ? 'sm:grid-cols-3' : 'grid-cols-2'}`}>
        <div className={placement === 'hero' ? 'col-span-2' : ''}>
          <label htmlFor={`${prefix}-platform`} className="spec-label text-[var(--muted)]">Current platform</label>
          <select
            id={`${prefix}-platform`}
            value={input.platformId}
            onChange={(event) => {
              const platformId = event.target.value as PlatformId
              const platform = PLATFORMS.find((item) => item.id === platformId)
              update({ platformId, planId: platform?.defaultPlanId })
            }}
            className="mt-1.5 min-h-11 w-full border-2 border-[var(--ink)] bg-[var(--paper)] px-2.5 py-2 text-[14px]"
          >
            {PLATFORMS.map((platform) => (
              <option key={platform.id} value={platform.id}>{platform.name}</option>
            ))}
          </select>
        </div>
        <div>
          <label htmlFor={`${prefix}-users`} className="spec-label text-[var(--muted)]">Users</label>
          <input
            id={`${prefix}-users`}
            type="number"
            min={1}
            max={15}
            step={1}
            inputMode="numeric"
            value={input.users}
            onChange={(event) => update({ users: Number(event.target.value) })}
            className="mt-1.5 min-h-11 w-full border-2 border-[var(--ink)] bg-[var(--paper)] px-2.5 py-2 text-[14px]"
          />
        </div>
        <div>
          <label htmlFor={`${prefix}-volume`} className="spec-label text-[var(--muted)]">Monthly card payments</label>
          <div className="mt-1.5 flex min-h-11 items-center border-2 border-[var(--ink)] bg-[var(--paper)]">
            <span className="pl-2.5 text-[14px] text-[var(--muted)]" aria-hidden>£</span>
            <input
              id={`${prefix}-volume`}
              type="number"
              min={0}
              step={100}
              inputMode="decimal"
              value={input.monthlyCardVolume}
              onChange={(event) => update({ monthlyCardVolume: Number(event.target.value) })}
              className="min-w-0 flex-1 px-1.5 py-2 text-[14px]"
            />
          </div>
        </div>
      </div>

      <div className="mt-4 bg-[var(--ink)] p-4 text-[var(--paper-on-dark)]">
        <div className="grid grid-cols-2 gap-3">
          <div>
            <p className="spec-label text-[var(--paper-on-dark-muted)]">{result.platform.name}</p>
            <p className="tnum mt-1 font-display text-[22px] font-bold" data-testid={`${prefix}-competitor-total`}>
              {GBP.format(result.competitor.monthlyTotal)}
            </p>
            <p className="text-[11px] text-[var(--paper-on-dark-muted)]">per month</p>
          </div>
          <div>
            <p className="spec-label text-[var(--accent)]">My Trade Portal · {result.recommendedPlan.name}</p>
            <p className="tnum mt-1 font-display text-[22px] font-bold text-[var(--accent)]" data-testid={`${prefix}-ours-total`}>
              {GBP.format(result.ours.monthlyTotal)}
            </p>
            <p className="text-[11px] text-[var(--paper-on-dark-muted)]">per month</p>
          </div>
        </div>
        <p className="mt-3 border-t border-[var(--rule-on-dark)] pt-3 font-display text-[16px] font-bold text-[var(--accent)]" aria-live="polite" data-testid={`${prefix}-saving`}>
          {savingPositive ? 'Estimated saving' : 'Estimated difference'}: {GBP.format(Math.abs(result.monthlySaving))}/mo
        </p>
      </div>

      <p className="mt-3 text-[11px] leading-relaxed text-[var(--muted)]">
        Subscription plus estimated standard UK card fees at your volume tier ({result.ourCardTier.tier.label}). Uses a £250 average invoice and last known published prices. No VAT is charged for My Trade Portal.
      </p>
      <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-2">
        <a href={`/?${comparisonQuery}#calculator`} className="link-arrow text-[12px]">
          Full breakdown
        </a>
        <Link
          to={`/subscribe?${ctaQuery}`}
          className="link-arrow text-[12px]"
          onClick={() => trackAction('calculator_cta_clicked', {
            platform: input.platformId,
            users: input.users,
            monthly_card_volume: input.monthlyCardVolume,
            saving_gbp: result.monthlySaving,
            saving_pct: result.savingPct,
            recommended_plan: result.recommendedPlan.key,
            placement,
          })}
        >
          Start free trial
        </Link>
      </div>
    </div>
  )
}
