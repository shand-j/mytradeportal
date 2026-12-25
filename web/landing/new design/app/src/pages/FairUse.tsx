import { Link } from 'react-router'
import Nav from '../sections/Nav'
import Footer from '../sections/Footer'
import { usePageMeta } from '../hooks/usePageMeta'
import { isPortalMode } from '../portal/host'

export default function FairUse() {
  usePageMeta(
    'Fair-use policy | My Trade Portal',
    'The quote generator is included on every My Trade Portal plan. Our fair-use policy exists only to stop abuse.',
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
            Almost nobody will ever brush against this policy.
          </p>

          <div className="mt-[var(--space-lg)] space-y-[var(--space-lg)] text-[14.5px] leading-[1.75]">
            <div>
              <h2 className="font-display text-[15px] font-bold uppercase tracking-[0.08em] text-[var(--ink)]">
                Included on every plan
              </h2>
              <p className="mt-[var(--space-xs)]">
                Sole Trader, Pro and Team all include the quote generator. There
                are no credits to buy, nothing to top up and no charge per quote.
                Quote, chat and check photos as much as the job needs.
              </p>
            </div>

            <div>
              <h2 className="font-display text-[15px] font-bold uppercase tracking-[0.08em] text-[var(--ink)]">
                Why is there a limit?
              </h2>
              <p className="mt-[var(--space-xs)]">
                Each business gets a generous monthly allowance, around 500 uses
                of the quote and customer tools. This only exists to stop abuse,
                such as automatically copying our service or reselling access.
                It is far above what even the busiest firm normally uses.
              </p>
            </div>

            <div>
              <h2 className="font-display text-[15px] font-bold uppercase tracking-[0.08em] text-[var(--ink)]">
                We&apos;ll always talk to you first
              </h2>
              <p className="mt-[var(--space-xs)]">
                If your account ever goes past that allowance, we&apos;ll always
                talk to you before limiting anything. A real person will review
                your account first. If you just had a monster month, we&apos;ll
                sort something out rather than switch you off.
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
