import { useRef } from 'react'
import { useTourScroller } from '@/hooks/useTourScroller'

const STOPS = [
  {
    title: 'Your brand, from portal sign-in',
    body: 'Customers open your branded web portal — no app required — and see your name, logo and colours.',
    img: '/assets/mockups/app-store-entry-role-select.png',
    alt: 'App entry screen re-skinned to the business brand',
  },
  {
    title: 'Quote intake, built for the job',
    body: "Property type, consumer unit location, parking, photos — the app asks the questions you'd ask on the phone, before you ever call back.",
    img: '/assets/mockups/app-store-quotes-generating.png',
    alt: 'Structured quote intake form for an electrical job',
  },
  {
    title: 'AI-drafted quotes',
    body: 'Line items, VAT and a confidence score drafted in seconds. You check every number before it goes out — the AI does the typing, you do the pricing.',
    img: '/assets/mockups/app-store-review-quote.png',
    alt: 'AI-drafted quote with line items and VAT',
  },
  {
    title: 'In-app chat',
    body: 'Ask for photos or book a site visit with one-tap quick requests. No more quote threads buried in WhatsApp.',
    img: '/assets/mockups/app-store-customer-ai-chat.png',
    alt: 'In-app chat with a quick info request',
  },
  {
    title: 'Every lead in one place',
    body: 'New, flagged, sent, accepted — sorted by urgency with the money on the card. £545–£620 beats "somewhere in my messages".',
    img: '/assets/mockups/app-store-quotes-pipeline.png',
    alt: 'Quotes list sorted by status and value',
  },
  {
    title: 'Customer history',
    body: 'Lifetime value, quotes, jobs and notes on one screen. "Has a dog, board is in the garage" — the details that make you look good.',
    img: '/assets/mockups/app-store-dashboard.png',
    alt: 'Customer record with history and notes',
  },
]

export default function Showcase() {
  const root = useRef<HTMLElement>(null)
  const activeStop = useTourScroller(root)

  const selectStop = (index: number) => {
    const stop = root.current?.querySelector(`[data-tour-stop="${index}"]`)
    const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches
    stop?.scrollIntoView({ behavior: reducedMotion ? 'auto' : 'smooth', block: 'center' })
  }

  return (
    <section ref={root} id="features" className="border-b-2 border-[var(--ink)]">
      <div className="mx-auto max-w-[1400px] px-5 py-[var(--space-3xl)] md:px-10 md:py-[var(--space-4xl)]">
        <div className="mb-[var(--space-3xl)] max-w-[46ch]">
          <h2 className="reveal font-display text-[clamp(2rem,4.4vw,4rem)] leading-[0.98] font-extrabold tracking-[-0.02em] text-[var(--ink)]">
            Take the tour.
          </h2>
          <p className="reveal mt-[var(--space-md)] text-[15.5px] leading-[1.75] text-[var(--muted)]" style={{ ['--i' as string]: 1 }}>
            Product screens from the My Trade Portal iOS app.
          </p>
        </div>

        <div data-tour-scroller className="hidden md:grid md:grid-cols-12 md:gap-[var(--space-2xl)]">
          <div className="self-stretch md:col-span-5">
            <div data-tour-phone className="sticky top-24 flex flex-col items-center justify-center gap-4">
              <div className="relative aspect-[787/1635] h-[min(72vh,740px)] w-auto max-w-full overflow-hidden border border-[var(--rule)] bg-[var(--paper-2)]">
                {STOPS.map((stop, index) => (
                  <img
                    key={stop.img}
                    data-tour-image={index}
                    src={stop.img}
                    alt={stop.alt}
                    width={787}
                    height={1635}
                    loading={index === 0 ? 'eager' : 'lazy'}
                    decoding="async"
                    aria-hidden={activeStop !== index}
                    className={`absolute inset-0 block h-full w-full object-contain motion-safe:transition-opacity motion-safe:duration-500 motion-reduce:transition-none ${
                      activeStop === index ? 'opacity-100' : 'opacity-0'
                    }`}
                    draggable={false}
                  />
                ))}
              </div>
              <p className="font-mono text-[11px] uppercase tracking-[0.08em] text-[var(--muted)]" aria-live="polite">
                Tour {String(activeStop + 1).padStart(2, '0')} / {String(STOPS.length).padStart(2, '0')}
              </p>
              <div className="flex justify-center" role="group" aria-label="Choose tour screen">
                {STOPS.map((stop, index) => (
                  <button
                    key={stop.img}
                    type="button"
                    aria-label={`Show tour ${index + 1}: ${stop.title}`}
                    aria-pressed={activeStop === index}
                    onClick={() => selectStop(index)}
                    className="flex h-11 w-9 items-center justify-center"
                  >
                    <span className={`h-1.5 w-5 ${activeStop === index ? 'bg-[var(--accent)]' : 'bg-[var(--rule)]'}`} aria-hidden />
                  </button>
                ))}
              </div>
            </div>
          </div>

          <ol className="md:col-span-6 md:col-start-7">
            {STOPS.map((stop, index) => (
              <li
                key={stop.img}
                data-tour-stop={index}
                data-active={activeStop === index}
                aria-current={activeStop === index ? 'step' : undefined}
                className="flex min-h-[72vh] items-center"
              >
                <div className={`border-l-2 pl-6 motion-safe:transition-colors ${
                  activeStop === index ? 'border-[var(--accent)]' : 'border-transparent'
                }`}>
                  <p className="spec-label mb-4 text-[var(--muted)]">
                    {String(index + 1).padStart(2, '0')} / {String(STOPS.length).padStart(2, '0')}
                  </p>
                  <h3 className="font-display text-[clamp(1.8rem,3vw,3rem)] leading-[1.02] font-bold tracking-[-0.015em] text-[var(--ink)]">
                    {stop.title}
                  </h3>
                  <p className="mt-[var(--space-md)] max-w-[42ch] text-[16px] leading-[1.75] text-[var(--muted)]">
                    {stop.body}
                  </p>
                </div>
              </li>
            ))}
          </ol>
        </div>

        <ol data-tour-mobile className="flex flex-col gap-[var(--space-3xl)] md:hidden">
          {STOPS.map((stop, index) => (
            <li key={stop.img}>
              <figure>
                <div className="border border-[var(--rule)] bg-[var(--paper-2)] p-3">
                  <img
                    src={stop.img}
                    alt={stop.alt}
                    width={787}
                    height={1635}
                    loading={index === 0 ? 'eager' : 'lazy'}
                    decoding="async"
                    className="mx-auto block h-auto w-full max-w-[340px]"
                    draggable={false}
                  />
                </div>
                <figcaption className="mt-[var(--space-sm)] flex items-center gap-[var(--space-xs)] font-mono text-[11px] uppercase tracking-[0.08em] text-[var(--muted)]">
                  <span className="inline-block h-2 w-2 bg-[var(--accent)]" aria-hidden />
                  Tour {String(index + 1).padStart(2, '0')} / {String(STOPS.length).padStart(2, '0')}
                </figcaption>
              </figure>
              <h3 className="mt-5 font-display text-[1.6rem] leading-[1.05] font-bold tracking-[-0.015em] text-[var(--ink)]">
                {stop.title}
              </h3>
              <p className="mt-[var(--space-sm)] text-[15px] leading-[1.75] text-[var(--muted)]">
                {stop.body}
              </p>
            </li>
          ))}
        </ol>
      </div>
    </section>
  )
}
