import { Link, useLocation } from 'react-router'
import { MarkdownDocument } from '../components/legal/MarkdownDocument'
import { usePageMeta } from '../hooks/usePageMeta'
import { isPortalMode } from '../portal/host'
import { PortalShell } from '../portal/components/PortalShell'
import Footer from '../sections/Footer'
import Nav from '../sections/Nav'

const legalLinks = [
  { to: '/terms', label: 'Business terms' },
  { to: '/privacy', label: 'Privacy & cookies' },
  { to: '/dpa', label: 'Data processing' },
  { to: '/consumer-terms', label: 'Customer terms' },
  { to: '/fair-use', label: 'Fair use' },
]

export default function LegalPage({
  title,
  description,
  source,
}: {
  title: string
  description: string
  source: string
}) {
  usePageMeta(title, description)
  const { pathname } = useLocation()

  const content = (
    <div>
      <nav aria-label="Legal documents" className="mb-[var(--space-md)] border-2 border-[var(--ink)] bg-[var(--paper)] p-4">
        <ul className="flex flex-wrap gap-x-5 gap-y-2">
          {legalLinks.map((link) => (
            <li key={link.to}>
              <Link
                to={link.to}
                aria-current={pathname === link.to ? 'page' : undefined}
                className={`text-[12px] font-semibold uppercase tracking-[0.08em] underline decoration-2 underline-offset-4 ${
                  pathname === link.to ? 'text-[var(--accent-dark)]' : 'text-[var(--ink)] decoration-transparent hover:decoration-[var(--accent)]'
                }`}
              >
                {link.label}
              </Link>
            </li>
          ))}
        </ul>
      </nav>
      <section className="border-2 border-[var(--ink)] bg-[var(--paper)] p-6 md:p-10">
        <MarkdownDocument source={source} />
      </section>
    </div>
  )

  if (isPortalMode()) {
    return <PortalShell maxWidth="960px">{content}</PortalShell>
  }

  return (
    <main className="relative flex min-h-screen flex-col">
      <Nav />
      <div className="flex flex-1 items-start justify-center px-5 py-[var(--space-2xl)] md:py-[var(--space-3xl)]">
        <div className="w-full max-w-[960px]">{content}</div>
      </div>
      <Footer />
    </main>
  )
}
