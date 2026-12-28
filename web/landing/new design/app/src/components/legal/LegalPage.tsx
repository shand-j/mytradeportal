import { useEffect } from 'react'
import { Link } from 'react-router'
import Nav from '@/sections/Nav'
import Footer from '@/sections/Footer'
import { usePageMeta } from '@/hooks/usePageMeta'
import { isPortalMode } from '@/portal/host'
import { PortalShell } from '@/portal/components/PortalShell'
import LegalMarkdown from './LegalMarkdown'

type Props = {
  title: string
  description: string
  content: string
  updated?: string
}

export default function LegalPage({ title, description, content, updated = '28 December 2026' }: Props) {
  usePageMeta(`${title} — My Trade Portal`, description)

  useEffect(() => {
    window.scrollTo(0, 0)
  }, [title])

  const body = (
    <section className="w-full border-2 border-[var(--ink)] bg-[var(--paper)] p-5 sm:p-6 md:p-10">
      <p className="spec-label text-[var(--muted)]">Legal</p>
      <h1 className="mt-[var(--space-xs)] font-display text-[clamp(1.9rem,4vw,3.25rem)] font-extrabold uppercase leading-tight tracking-[0.01em] text-[var(--ink)]">
        {title}
      </h1>
      <p className="mt-3 text-[13px] text-[var(--muted)]">Last updated: {updated}</p>
      <div className="mt-6 border-t border-[var(--rule)] pt-2">
        <LegalMarkdown content={content} />
      </div>
      <nav aria-label="Legal documents" className="mt-9 flex flex-wrap gap-x-4 gap-y-2 border-t border-[var(--rule)] pt-5 text-[13px]">
        <Link to="/terms" className="link-arrow">Terms</Link>
        <Link to="/dpa" className="link-arrow">DPA</Link>
        <Link to="/privacy" className="link-arrow">Privacy</Link>
        <Link to="/subprocessors" className="link-arrow">Sub-processors</Link>
      </nav>
      <p className="mt-5 text-[13px] text-[var(--muted)]">
        Questions or legal notices: <a href="mailto:compliance@mytradeportal.co.uk" className="text-[var(--ink)] underline underline-offset-2">compliance@mytradeportal.co.uk</a>
      </p>
    </section>
  )

  if (isPortalMode()) return <PortalShell>{body}</PortalShell>

  return (
    <main className="relative flex min-h-screen flex-col">
      <Nav />
      <div className="flex flex-1 items-start justify-center px-4 py-[var(--space-xl)] sm:px-5 md:py-[var(--space-3xl)]">
        <div className="w-full max-w-[920px]">{body}</div>
      </div>
      <Footer />
    </main>
  )
}
