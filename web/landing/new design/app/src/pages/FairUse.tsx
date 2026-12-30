import { Link } from 'react-router'
import Nav from '../sections/Nav'
import Footer from '../sections/Footer'
import { usePageMeta } from '../hooks/usePageMeta'
import { isPortalMode } from '../portal/host'

export default function FairUse() {
  usePageMeta(
    'Fair-use policy | My Trade Portal',
    'AI quotes, photo checks and customer chat are included on every My Trade Portal plan, with a plan-sized monthly review point.',
  )

  const portal = isPortalMode()

  return (
    <main className="relative flex min-h-screen flex-col">
      {!portal && <Nav />}
      <div className="flex flex-1 items-start justify-center px-5 py-[var(--space-2xl)] md:py-[var(--space-3xl)]">
        <section className="w-full max-w-[720px] border-2 border-[var(--ink)] bg-[var(--paper)] p-6 md:p-10">
          <p className="spec-label text-[var(--muted)]">Policy</p>
          <h1 className="mt-[var(--space-xs)] font-display text-[clamp(1.6rem,3.5vw,2.5rem)] font-extrabold uppercase leading-tight tracking-[0.02em]">
            Fair-use policy
          </h1>
          <p className="mt-[var(--space-md)] text-[15px] leading-[1.75] text-[var(--muted)]">
            The short version: use the quote tools as much as your work needs.
            Busy firms and genuine high-volume months are expected.
          </p>

          <div className="mt-[var(--space-lg)] space-y-[var(--space-lg)] text-[14.5px] leading-[1.75]">
            <div>
              <h2 className="font-display text-[15px] font-bold uppercase tracking-[0.08em] text-[var(--ink)]">
                Included on every plan
              </h2>
              <p className="mt-[var(--space-xs)]">
                Sole Trader, Pro and Team all include the quote generator. There
                are no credits to buy, nothing to top up and no charge per quote.
                Quote, chat and check photos as much as the job needs. One quote draft,
                photo/drawing check, or customer chat exchange counts as one action.
              </p>
            </div>

            <div>
              <h2 className="font-display text-[15px] font-bold uppercase tracking-[0.08em] text-[var(--ink)]">
                Why is there a limit?
              </h2>
              <p className="mt-[var(--space-xs)]">
                The monthly soft review point is 500 actions for Sole Trader, 750
                for Pro and 1,500 for Team. These are not credits and there is no hard
                stop.
                Routine busy firms are welcome; the review helps us keep capacity and
                service quality reliable. Automated copying or reselling access is a
                separate acceptable-use issue, not the normal reason for a review.
              </p>
            </div>

            <div>
              <h2 className="font-display text-[15px] font-bold uppercase tracking-[0.08em] text-[var(--ink)]">
                We&apos;ll always talk to you first
              </h2>
              <p className="mt-[var(--space-xs)]">
                If your account goes past the review point, we review the workload
                and may use lower-cost model routing to keep the service sustainable.
                We won&apos;t cut you off mid-job. If you just had a monster month,
                contact us so we can plan capacity with you.
              </p>
            </div>

            <div>
              <h2 className="font-display text-[15px] font-bold uppercase tracking-[0.08em] text-[var(--ink)]">
                Questions?
              </h2>
              <p className="mt-[var(--space-xs)]">
                If you think your workload might be unusual, just ask us.
                We&apos;d rather hear about it than have you worry about it.
              </p>
            </div>
          </div>

          <p className="mt-[var(--space-lg)] border-t-2 border-[var(--rule)] pt-[var(--space-md)] text-[13.5px] text-[var(--muted)]">
            <Link to="/#pricing" className="link-arrow">
              Back to pricing
            </Link>
          </p>
        </section>
      </div>
      {!portal && <Footer />}
    </main>
  )
}
