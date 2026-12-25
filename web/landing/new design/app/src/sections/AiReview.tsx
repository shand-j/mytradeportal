const CHECKS = [
  {
    title: 'Guide-priced starting point',
    body: 'The AI drafts labour and material lines from your job description and a UK parts catalogue. The output is a draft, not a verified quote or technical advice.',
  },
  {
    title: 'Check the actual job',
    body: 'AI can make mistakes. Check the scope, measurements, parts, prices, VAT and assumptions against the job and your merchant before approving it.',
  },
  {
    title: 'A person approves every quote',
    body: 'Every line is editable. You must review and approve the quote before it is sent; design, testing, certification and the final price remain your responsibility.',
  },
]

export default function AiReview() {
  return (
    <section id="ai-review" className="border-b-2 border-[var(--ink)] bg-[var(--paper-2)]">
      <div className="mx-auto max-w-[1400px] px-5 py-[var(--space-3xl)] md:px-10 md:py-[var(--space-4xl)]">
        <div className="mb-[var(--space-3xl)] max-w-[54ch]">
          <p className="spec-label text-[var(--accent-dark)]">AI, with human review</p>
          <h2 className="reveal mt-[var(--space-sm)] font-display text-[clamp(2rem,4.4vw,4rem)] leading-[0.98] font-extrabold tracking-[-0.02em] text-[var(--ink)]">
            AI drafts. You decide.
          </h2>
          <p className="reveal mt-[var(--space-md)] text-[15.5px] leading-[1.75] text-[var(--muted)]">
            A confidence score helps you inspect a draft; it is not an accuracy guarantee.
            Nothing is sent to a customer without your review and approval.
          </p>
        </div>

        <div className="grid gap-[var(--space-lg)] md:grid-cols-3">
          {CHECKS.map((check, index) => (
            <article key={check.title} className="reveal border-t-2 border-[var(--ink)] pt-[var(--space-md)]" style={{ ['--i' as string]: index }}>
              <h3 className="font-display text-[clamp(1.2rem,1.9vw,1.55rem)] font-bold leading-[1.15] text-[var(--ink)]">
                {check.title}
              </h3>
              <p className="mt-[var(--space-sm)] text-[14.5px] leading-[1.75] text-[var(--muted)]">
                {check.body}
              </p>
            </article>
          ))}
        </div>
      </div>
    </section>
  )
}
