import { type Environments, initializePaddle, type Paddle } from '@paddle/paddle-js'
import { useEffect, useState } from 'react'
import { Link } from 'react-router'
import { usePaddlePrices } from '@/hooks/usePaddlePrices'
import { PricingTiers } from '@/constants/pricing-tiers'
import { SUBSCRIBE_URL } from '@/lib/site'
import { useFeatureFlags } from '@/lib/feature-flags'
import CompactCostCalculator from '@/components/calculator/CompactCostCalculator'

/** Flat per-business pricing with seat-capped tiers and AI on every plan. */
export default function Pricing() {
  const { paddleBilling } = useFeatureFlags()
  const [frequency, setFrequency] = useState<'month' | 'year'>('year')
  const [paddle, setPaddle] = useState<Paddle | undefined>()
  const livePricing = import.meta.env.VITE_PADDLE_LIVE_PRICING === 'true'
  // Provider previews wait for the reviewed catalogue; static GBP prices and
  // the subscribe journey remain available while the operational flag is off.
  const paddleConfigured =
    paddleBilling && livePricing && Boolean(import.meta.env.VITE_PADDLE_CLIENT_TOKEN)

  const { prices, loading } = usePaddlePrices(
    paddleConfigured ? paddle : undefined,
    'OTHERS',
  )

  useEffect(() => {
    if (!paddleConfigured) return
    initializePaddle({
      token: import.meta.env.VITE_PADDLE_CLIENT_TOKEN as string,
      environment: import.meta.env.VITE_PADDLE_ENV as Environments,
    }).then((p) => p && setPaddle(p))
  }, [paddleConfigured])

  return (
    <section id="pricing" className="border-b-2 border-[var(--ink)]">
      <div className="mx-auto max-w-[1400px] px-5 py-[var(--space-3xl)] md:px-10 md:py-[var(--space-4xl)]">
        <div className="mb-[var(--space-3xl)] grid items-start gap-[var(--space-xl)] md:grid-cols-12">
          <div className="md:col-span-5">
            <h2 className="reveal font-display text-[clamp(2rem,4.4vw,4rem)] leading-[0.98] font-extrabold tracking-[-0.02em] text-[var(--ink)]">
              Every price on the page.
            </h2>
            <p className="reveal mt-[var(--space-md)] max-w-[44ch] text-[15.5px] leading-[1.75] text-[var(--muted)]" style={{ ['--i' as string]: 1 }}>
              Start with a 14-day free trial. No card is required, and no paid
              subscription starts automatically. Pro and Team give 2–15 person firms
              A4 certificates, photo/drawing checks, shared scheduling and team reporting.
            </p>
            <div
              role="group"
              aria-label="Billing frequency"
              className="mt-[var(--space-lg)] flex w-fit border-[1.5px] border-[var(--ink)]"
            >
              <button
                type="button"
                aria-pressed={frequency === 'month'}
                onClick={() => setFrequency('month')}
                className={`min-h-11 px-5 py-2.5 font-display text-[12px] font-bold uppercase tracking-[0.12em] transition-colors duration-[length:var(--dur-micro)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--accent)] ${
                  frequency === 'month'
                    ? 'bg-[var(--ink)] text-[var(--paper)]'
                    : 'text-[var(--muted)] hover:text-[var(--ink)]'
                }`}
              >
                Monthly
              </button>
              <button
                type="button"
                aria-pressed={frequency === 'year'}
                onClick={() => setFrequency('year')}
                className={`min-h-11 px-5 py-2.5 font-display text-[12px] font-bold uppercase tracking-[0.12em] transition-colors duration-[length:var(--dur-micro)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--accent)] ${
                  frequency === 'year'
                    ? 'bg-[var(--ink)] text-[var(--paper)]'
                    : 'text-[var(--muted)] hover:text-[var(--ink)]'
                }`}
              >
                Yearly
              </button>
            </div>
            <p data-testid="annual-plan-saving" className="mt-[var(--space-sm)] max-w-[42ch] text-[13.5px] leading-[1.6] text-[var(--muted)]">
              Two months free on yearly plans: pay for 10 months and use My Trade Portal for 12.
            </p>
          </div>

          <div className="md:col-span-7">
            <CompactCostCalculator placement="pricing" />
          </div>
        </div>

        <div className="grid gap-[var(--space-md)] lg:grid-cols-3">
          {PricingTiers.map((tier, i) => {
            const priceId = tier.priceId[frequency] || tier.priceId.month
            const formatted = priceId ? prices[priceId] : undefined
            const priceLoading = loading && formatted === undefined && paddleConfigured
            const shown = formatted ?? tier.fallbackPrice[frequency]
            return (
              <div
                key={tier.id}
                data-testid={`pricing-tier-${tier.id}`}
                className={`reveal relative flex flex-col p-[var(--space-lg)] md:p-[var(--space-xl)] ${
                  tier.featured
                    ? 'bg-[var(--ink)] text-[var(--paper-on-dark)]'
                    : 'border-[1.5px] border-[var(--ink)] bg-[var(--paper)]'
                }`}
                style={{ ['--i' as string]: i }}
              >
                {tier.featured && (
                  <span className="absolute right-0 top-0 bg-[var(--accent)] px-3 py-1.5 font-display text-[11px] font-bold uppercase tracking-[0.14em] text-[var(--ink-deep)]">
                    Most popular
                  </span>
                )}
                <h3 className="font-display text-[clamp(1.3rem,1.9vw,1.75rem)] font-bold tracking-[0.01em]">
                  {tier.name}
                </h3>
                <p className={`mt-1 text-[13.5px] ${tier.featured ? 'text-[var(--paper-on-dark-muted)]' : 'text-[var(--muted)]'}`}>
                  {tier.tagline}
                </p>
                <p className="tnum mt-[var(--space-lg)] flex items-end gap-2" aria-live="polite">
                  {priceLoading ? (
                    <span className="font-display text-[clamp(2.8rem,4vw,3.75rem)] font-extrabold leading-none tracking-[-0.02em]">
                      ···
                    </span>
                  ) : (
                    <>
                      <span className="font-display text-[clamp(2.8rem,4vw,3.75rem)] font-extrabold leading-none tracking-[-0.02em]">
                        {shown}
                      </span>
                      <span className={`pb-1.5 text-[13px] font-medium ${tier.featured ? 'text-[var(--paper-on-dark-muted)]' : 'text-[var(--muted)]'}`}>
                        /{frequency === 'year' ? 'yr' : 'mo'} · no VAT charged
                      </span>
                    </>
                  )}
                </p>
                <p className={`spec-label mt-[var(--space-xs)] ${tier.featured ? 'text-[var(--accent)]' : 'text-[var(--accent-dark)]'}`}>
                  {tier.audience}
                </p>
                <p className={`mt-[var(--space-md)] border-[1.5px] px-3 py-2.5 text-[13px] leading-[1.6] ${
                  tier.featured
                    ? 'border-[var(--rule-on-dark)] text-[var(--paper-on-dark)]'
                    : 'border-[var(--rule)] text-[var(--ink)]'
                }`}>
                  {tier.highlight}
                </p>
                <ul className={`mt-[var(--space-lg)] flex-1 space-y-[var(--space-sm)] border-t pt-[var(--space-lg)] text-[14px] ${
                  tier.featured ? 'border-[var(--rule-on-dark)]' : 'border-[var(--rule)]'
                }`}>
                  {tier.features.map((f) => (
                    <li key={f} className="flex gap-[var(--space-sm)]">
                      <svg
                        viewBox="0 0 16 16"
                        className={`mt-1 h-3.5 w-3.5 shrink-0 ${tier.featured ? 'text-[var(--accent)]' : 'text-[var(--accent-dark)]'}`}
                        fill="none"
                        aria-hidden
                      >
                        <path d="m2.5 8.5 3.5 3.5 7.5-8" stroke="currentColor" strokeWidth="2" strokeLinecap="square" />
                      </svg>
                      <span className={tier.featured ? 'text-[var(--paper-on-dark)]' : 'text-[var(--ink)]'}>
                        {f}
                      </span>
                    </li>
                  ))}
                </ul>
                <div className="mt-[var(--space-xl)] flex flex-col items-stretch gap-[var(--space-sm)]">
                  <Link
                    to={`/subscribe?plan=${tier.id}&interval=${frequency}`}
                    className={`chip justify-center ${tier.featured ? 'chip--accent' : 'chip--fill'}`}
                  >
                    Choose {tier.name}{frequency === 'year' ? ' yearly' : ''}
                  </Link>
                  <a
                    href={SUBSCRIBE_URL}
                                        className={`text-center text-[12px] font-semibold uppercase tracking-[0.1em] underline decoration-2 underline-offset-4 transition-colors duration-[length:var(--dur-micro)] ${
                      tier.featured
                        ? 'text-[var(--paper-on-dark-muted)] decoration-transparent hover:text-[var(--paper-on-dark)] hover:decoration-[var(--accent)]'
                        : 'text-[var(--muted)] decoration-transparent hover:text-[var(--ink)] hover:decoration-[var(--accent)]'
                    }`}
                  >
                    Get started with My Trade Portal
                  </a>
                </div>
              </div>
            )
          })}
        </div>

        <div
          data-testid="switching-offer"
          className="reveal mt-[var(--space-lg)] grid gap-[var(--space-lg)] border-[1.5px] border-[var(--ink)] bg-[var(--ink)] p-[var(--space-lg)] text-[var(--paper-on-dark)] md:grid-cols-2 md:items-center md:p-[var(--space-xl)]"
        >
          <div>
            <p className="spec-label text-[var(--accent)]">Switching from another system?</p>
            <h3 className="mt-[var(--space-sm)] font-display text-[clamp(1.6rem,2.6vw,2.4rem)] font-extrabold leading-[1.05]">
              Free weekend data import with an annual plan.
            </h3>
            <p className="mt-[var(--space-sm)] max-w-[54ch] text-[14px] leading-[1.7] text-[var(--paper-on-dark-muted)]">
              Bring your clients, job history and price lists. We map and check the import with you before your business goes live.
            </p>
          </div>
          <div className="flex flex-col items-stretch gap-[var(--space-sm)] md:items-end">
            <Link to="/subscribe?interval=year&source=switching" className="chip chip--accent justify-center">
              Choose an annual plan
            </Link>
            <a
              href="mailto:compliance@mytradeportal.co.uk?subject=Free%20weekend%20switching%20import"
              className="text-center text-[12px] font-semibold uppercase tracking-[0.1em] text-[var(--paper-on-dark)] underline decoration-[var(--accent)] decoration-2 underline-offset-4"
            >
              Book your free weekend import
            </a>
          </div>
        </div>

        <div
          className="reveal mt-[var(--space-md)] border-[1.5px] border-[var(--ink)] bg-[var(--paper)] px-5 py-4 md:flex md:items-center md:justify-between md:gap-[var(--space-lg)]"
          style={{ ['--i' as string]: 3 }}
        >
          <p className="font-display text-[13px] font-bold uppercase tracking-[0.12em] text-[var(--ink)]">
            14-day free trial. No card required.
          </p>
          <p className="mt-1 max-w-[58ch] text-[13.5px] leading-[1.6] text-[var(--muted)] md:mt-0 md:text-right">
            Send 3 AI-drafted quotes during the trial to extend it to 30 days in total.
            Choose a plan and subscribe only when you are ready.
          </p>
        </div>

        <p className="reveal mt-[var(--space-md)] text-[12.5px] leading-[1.7] text-[var(--muted)]" style={{ ['--i' as string]: 4 }}>
          AI is unmetered on every plan, subject to a generous{' '}
          <Link to="/fair-use" className="link-arrow">
            fair-use policy
          </Link>{' '}
          with plan-sized monthly review points and no hard stop.
        </p>
      </div>
    </section>
  )
}
