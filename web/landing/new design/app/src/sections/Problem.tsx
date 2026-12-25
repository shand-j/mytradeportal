const PAINS = [
  {
    title: 'Losing quotes',
    body: 'A customer messages you mid-job. You mean to reply tonight. By then they may already have booked someone who answered sooner.',
    label: 'Keep enquiries and follow-ups together',
  },
  {
    title: 'Evenings eaten by admin',
    body: 'Quotes, invoices and appointment juggling — all done at the kitchen table after a full day on the tools. Unpaid, every week.',
    label: 'Draft from the job record instead of retyping',
  },
  {
    title: 'Reviews you never got',
    body: 'Finished jobs can be worth reviewing, but a manual request is easy to forget when the next job is already calling.',
    label: 'Build review requests into the workflow',
  },
]

export default function Problem() {
  return (
    <section className="border-b-2 border-[var(--ink)] bg-[var(--ink)] text-[var(--paper-on-dark)]">
      <div className="mx-auto max-w-[1400px] px-5 py-[var(--space-3xl)] md:px-10 md:py-[var(--space-4xl)]">
        <div className="mb-[var(--space-2xl)] max-w-[52ch]">
          <h2 className="reveal font-display text-[clamp(2rem,4.4vw,4rem)] leading-[0.98] font-extrabold tracking-[-0.02em]">
            Still running your business from WhatsApp?
          </h2>
          <p className="reveal mt-[var(--space-md)] text-[15.5px] leading-[1.75] text-[var(--paper-on-dark-muted)]" style={{ ['--i' as string]: 1 }}>
            Quotes buried in chat threads. Board photos mixed in with family pictures. Customers who
            meant to leave a review but forgot. It&apos;s a workload problem — and a tooling problem.
          </p>
        </div>

        <div className="border-t border-[var(--rule-on-dark)]">
          {PAINS.map((pain, index) => (
            <div
              key={pain.title}
              className="reveal grid gap-[var(--space-sm)] border-b border-[var(--rule-on-dark)] py-[var(--space-xl)] md:grid-cols-12 md:items-baseline md:gap-[var(--space-lg)]"
              style={{ ['--i' as string]: index }}
            >
              <h3 className="font-display text-[clamp(1.3rem,1.9vw,1.75rem)] font-bold leading-[1.1] tracking-[-0.01em] md:col-span-3">
                {pain.title}
              </h3>
              <p className="max-w-[52ch] text-[14.5px] leading-[1.75] text-[var(--paper-on-dark-muted)] md:col-span-5">
                {pain.body}
              </p>
              <p className="font-mono text-[11px] uppercase leading-[1.7] tracking-[0.1em] text-[var(--accent)] md:col-span-4 md:text-right">
                {pain.label}
              </p>
            </div>
          ))}
        </div>
      </div>
    </section>
  )
}
