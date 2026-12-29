import { useEffect, useState } from 'react'
import HandUnderline from '../components/HandUnderline'
import CompactCostCalculator from '../components/calculator/CompactCostCalculator'
import TryDemo from './TryDemo'
import { SUBSCRIBE_URL } from '@/lib/site'

type HeroPanel = 'demo' | 'comparison'

export default function Hero() {
  const [activePanel, setActivePanel] = useState<HeroPanel>('demo')
  const [paused, setPaused] = useState(false)
  const [demoSubmitted, setDemoSubmitted] = useState(false)

  useEffect(() => {
    if (demoSubmitted || paused || window.matchMedia('(prefers-reduced-motion: reduce)').matches) return
    const timer = window.setInterval(() => {
      setActivePanel((current) => current === 'demo' ? 'comparison' : 'demo')
    }, 8000)
    return () => window.clearInterval(timer)
  }, [demoSubmitted, paused])

  return (
    <section id="try-ai" className="border-b-2 border-[var(--ink)]">
      <div
        id="top"
        className="mx-auto grid max-w-[1600px] items-center gap-10 px-5 pb-12 pt-12 sm:px-6 md:grid-cols-[1fr_1.35fr] md:gap-14 md:px-10 md:pb-20 md:pt-20"
      >
        <div>
          <h1 className="reveal font-display text-[clamp(2.9rem,5.8vw,5.6rem)] font-extrabold leading-[0.95] tracking-[-0.02em]" style={{ ['--i' as string]: 0 }}>
            Your trade.
            <br />
            <span className="relative inline-block">
              Your own
              <HandUnderline className="absolute -bottom-2 left-0 h-[0.14em] w-full" />
            </span>
            <br />
            app.
          </h1>
          <p className="reveal mt-7 max-w-md text-[16.5px] leading-relaxed text-[var(--muted)]" style={{ ['--i' as string]: 1 }}>
            Quote, certify and get paid under your own brand. Draft BS 7671:2018+A4:2026 EICRs,
            keep jobs moving in low-signal basements and lofts, and export your accounts to Xero
            or QuickBooks. Customers use your branded portal, with no app required.
          </p>
          <div className="reveal mt-8 flex flex-wrap items-center gap-x-6 gap-y-4" style={{ ['--i' as string]: 2 }}>
            <a href={SUBSCRIBE_URL} className="chip chip--fill">
              Get the app →
            </a>
            <a href="#features" className="link-arrow">
              Take the tour
            </a>
          </div>
          <ul className="reveal mt-7 border-t border-[var(--rule)] text-[13.5px]" aria-label="Electrical workflow capabilities">
            <li data-testid="hero-compliance-copy" className="border-b border-[var(--rule)] py-3">
              <strong className="font-display text-[var(--ink)]">A4 EICR drafting + remedial quotes.</strong>
              <span className="mt-1 block leading-[1.6] text-[var(--muted)]">Dictate results, add site photos and turn every C1/C2 finding into a draft quote. You review and issue.</span>
            </li>
            <li data-testid="hero-offline-copy" className="border-b border-[var(--rule)] py-3">
              <strong className="font-display text-[var(--ink)]">Recent jobs offline in basements and lofts.</strong>
              <span className="mt-1 block leading-[1.6] text-[var(--muted)]">Read synced job details and queue edits. They replay in order when you reconnect.</span>
            </li>
            <li data-testid="hero-accounting-copy" className="border-b border-[var(--rule)] py-3">
              <strong className="font-display text-[var(--ink)]">Xero + QuickBooks accounting export.</strong>
              <span className="mt-1 block leading-[1.6] text-[var(--muted)]">Move contacts, invoices and payments into your accounts without evening retyping.</span>
            </li>
          </ul>
          <p className="reveal spec-label mt-6 text-[var(--muted)]" style={{ ['--i' as string]: 3 }}>
            Built for electricians · 14-day free trial · No card required
          </p>
        </div>

        <div
          className="reveal mx-auto w-full max-w-[370px]"
          style={{ ['--i' as string]: 2 }}
          role="region"
          aria-roledescription="carousel"
          aria-label="Interactive product and price demonstrations"
          onMouseEnter={() => setPaused(true)}
          onMouseLeave={() => setPaused(false)}
          onFocusCapture={() => setPaused(true)}
          onBlurCapture={(event) => {
            if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setPaused(false)
          }}
        >
          <div id="hero-interactive-panel" aria-live="off">
            {activePanel === 'demo' ? (
              <div data-testid="hero-demo-panel" className="mx-auto max-w-[320px]">
                <TryDemo onSubmit={() => {
                  setDemoSubmitted(true)
                  setActivePanel('demo')
                }} />
                <p className="spec-label mt-4 flex items-center justify-center gap-2 text-center text-[var(--muted)]">
                  <span className="inline-block h-2 w-2 shrink-0 bg-[var(--accent)]" aria-hidden />
                  The real AI — try it, no signup
                </p>
              </div>
            ) : (
              <CompactCostCalculator placement="hero" />
            )}
          </div>

          <div className="mt-5 flex justify-center gap-2" role="group" aria-label="Choose hero demonstration">
            <button
              type="button"
              data-testid="hero-show-demo"
              aria-pressed={activePanel === 'demo'}
              aria-controls="hero-interactive-panel"
              onClick={() => setActivePanel('demo')}
              className={`min-h-11 border-[1.5px] px-3 font-display text-[11px] font-bold uppercase tracking-[0.08em] ${
                activePanel === 'demo'
                  ? 'border-[var(--ink)] bg-[var(--ink)] text-[var(--paper)]'
                  : 'border-[var(--rule)] text-[var(--muted)]'
              }`}
            >
              AI quote demo
            </button>
            <button
              type="button"
              data-testid="hero-show-comparison"
              aria-pressed={activePanel === 'comparison'}
              aria-controls="hero-interactive-panel"
              onClick={() => setActivePanel('comparison')}
              className={`min-h-11 border-[1.5px] px-3 font-display text-[11px] font-bold uppercase tracking-[0.08em] ${
                activePanel === 'comparison'
                  ? 'border-[var(--ink)] bg-[var(--ink)] text-[var(--paper)]'
                  : 'border-[var(--rule)] text-[var(--muted)]'
              }`}
            >
              Price comparison
            </button>
          </div>
        </div>
      </div>
    </section>
  )
}
