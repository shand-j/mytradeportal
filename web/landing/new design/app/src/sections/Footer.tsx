import Logo from '../components/Logo'
import { TESTFLIGHT_URL } from '@/lib/site'
import { useLocation } from 'react-router'

const linkClass = 'underline-offset-4 transition-colors duration-[length:var(--dur-micro)] hover:text-[var(--paper-on-dark)] hover:underline'

export default function Footer() {
  const { pathname } = useLocation()
  const onHome = pathname === '/'
  const resolveHref = (href: string) => (onHome ? href : `/${href}`)

  return (
    <footer className="bg-[var(--ink-deep)] text-[var(--paper-on-dark)]">
      <div className="mx-auto max-w-[1400px] px-5 py-[var(--space-2xl)] md:px-10">
        <div className="flex flex-wrap items-center justify-between gap-[var(--space-lg)]">
          <div className="flex items-center gap-[var(--space-sm)]">
            <Logo size={36} radius={0} className="shrink-0" />
            <div>
              <p className="font-display text-[clamp(1.3rem,2vw,1.75rem)] font-extrabold uppercase leading-none tracking-[0.04em]">
                MyTradePortal
              </p>
              <p className="mt-[var(--space-2xs)] text-[13px] text-[var(--paper-on-dark-muted)]">
                Built for the van. Not the desk.
              </p>
            </div>
          </div>
          <nav aria-label="Footer" className="flex flex-wrap gap-x-5 gap-y-2 text-[13.5px] text-[var(--paper-on-dark-muted)]">
            <a href={resolveHref('#features')} className={linkClass}>The tour</a>
            <a href={resolveHref('#pricing')} className={linkClass}>Pricing</a>
            <a href={resolveHref('#ai-review')} className={linkClass}>AI checks</a>
            <a href="/blog" className={linkClass}>Blog</a>
            <a href="/help" className={linkClass}>Help</a>
            <a href={TESTFLIGHT_URL} target="_blank" rel="noopener noreferrer" className={linkClass}>Join the beta</a>
          </nav>
        </div>

        <nav aria-label="Legal" className="mt-[var(--space-xl)] flex flex-wrap gap-x-5 gap-y-2 border-t border-[var(--rule-on-dark)] pt-[var(--space-lg)] text-[12.5px] text-[var(--paper-on-dark-muted)]">
          <a href="/terms" className={linkClass}>Business terms</a>
          <a href="/privacy" className={linkClass}>Privacy & cookies</a>
          <a href="/dpa" className={linkClass}>Data processing</a>
          <a href="/consumer-terms" className={linkClass}>Customer terms</a>
          <a href="/fair-use" className={linkClass}>Fair use</a>
        </nav>

        <div className="mt-[var(--space-lg)] grid gap-[var(--space-sm)] border-t border-[var(--rule-on-dark)] pt-[var(--space-lg)] text-[12px] leading-[1.7] text-[var(--paper-on-dark-muted)] md:grid-cols-2">
          <div>
            <p>© {new Date().getFullYear()} MyTradePortal Ltd</p>
            <p>Company number: [COMPANY_NUMBER]</p>
            <p>VAT number: [VAT_NUMBER]</p>
          </div>
          <div className="md:text-right">
            <p>Registered office: [REGISTERED_ADDRESS]</p>
            <p className="mt-[var(--space-xs)] font-mono uppercase tracking-[0.18em]">iOS · Beta for electricians · Other trades to follow</p>
          </div>
        </div>
      </div>
    </footer>
  )
}
