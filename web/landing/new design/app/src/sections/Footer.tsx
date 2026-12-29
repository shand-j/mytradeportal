import Logo from '../components/Logo'
import { SUBSCRIBE_URL } from '@/lib/site'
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
            <a href={SUBSCRIBE_URL} className={linkClass}>Get the app</a>
          </nav>
        </div>

        <nav aria-label="Legal" className="mt-[var(--space-xl)] flex flex-wrap gap-x-5 gap-y-2 border-t border-[var(--rule-on-dark)] pt-[var(--space-lg)] text-[12.5px] text-[var(--paper-on-dark-muted)]">
          <a href="/terms" className={linkClass}>Terms</a>
          <a href="/privacy" className={linkClass}>Privacy</a>
          <a href="/dpa" className={linkClass}>DPA</a>
          <a href="/subprocessors" className={linkClass}>Sub-processors</a>
          <a href="/fair-use" className={linkClass}>Fair use</a>
          <a href="/account-deletion" className={linkClass}>Account deletion</a>
          <a href="mailto:compliance@mytradeportal.co.uk" className={linkClass}>Contact</a>
        </nav>

        <div className="mt-[var(--space-lg)] flex flex-wrap items-baseline justify-between gap-[var(--space-sm)] border-t border-[var(--rule-on-dark)] pt-[var(--space-lg)] text-[12px] text-[var(--paper-on-dark-muted)]">
          <span>© {new Date().getFullYear()} My Trade Portal Limited · Company no. 17146051</span>
          <span className="max-w-[52ch] leading-relaxed">Registered office: 3 Newhaven Close, Cheadle, United Kingdom, SK8 7GF</span>
        </div>
      </div>
    </footer>
  )
}
