import { initializePaddle, type Environments, type Paddle } from '@paddle/paddle-js'
import { useEffect, useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router'
import { PricingTiers } from '@/constants/pricing-tiers'
import { usePageMeta } from '@/hooks/usePageMeta'
import { APP_STORE_URL } from '@/lib/site'
import {
  ACTIVE_SUBSCRIPTION_STATUSES,
  SubscribeApiError,
  changePlan,
  createCheckout,
  createPortalSession,
  fetchBillingPlans,
  fetchEntitlement,
  fetchSubscription,
  fetchTenantProfile,
  loginTrade,
  signupTrade,
  type BillingPlan,
  type EntitlementState,
  type SubscriptionState,
  type TradeSession,
} from '@/lib/subscribe-api'

/**
 * Subscribe — the web purchase surface the app points at ("Subscribe at
 * mytradeportal.co.uk", App Store 3.1.1 web-first billing).
 *
 * Views:
 * - login: email + password → POST /auth/token (bare-domain tenant resolution).
 * - plans: tiers from GET /billing/plans, monthly/yearly toggle (same pattern
 *   as the Pricing section). When the tenant profile (GET /tenants/me) has no
 *   postcode, a billing-postcode field appears — Paddle requires postal_code
 *   for GB addresses, and checkout 400s with `postcode_required` without one
 *   (DEFECT-015). Subscribe → POST /billing/checkout → the
 *   returned checkout_url is this page with ?_ptxn=<txn> appended by Paddle
 *   (the transaction's checkout.url is our success_url), so the browser
 *   redirects back here into the checkout view.
 * - checkout: ?_ptxn present → Paddle.js opens the one-page overlay for the
 *   transaction. checkout.completed → done view; closed without paying →
 *   reopen affordance.
 * - done: /subscribe?done=1 (Paddle's success redirect target) or the
 *   completed event — "open the app and sign in".
 *
 * The session (bearer token + tenant id) lives in localStorage under
 * `mtp_subscribe_session`; the completed-transaction guard lives in
 * sessionStorage so a post-payment redirect carrying _ptxn again can't
 * re-open an already-completed checkout.
 */

type View = 'checkout' | 'done' | 'login' | 'plans' | 'signup'

type Interval = 'month' | 'year'

const SESSION_KEY = 'mtp_subscribe_session'
const completedKey = (txn: string) => `mtp_subscribe_completed_${txn}`

function loadSession(): TradeSession | null {
  try {
    const raw = window.localStorage.getItem(SESSION_KEY)
    if (!raw) return null
    const session = JSON.parse(raw) as TradeSession
    return session.accessToken && session.tenantId ? session : null
  } catch {
    return null
  }
}

function saveSession(session: TradeSession | null): void {
  try {
    if (session) window.localStorage.setItem(SESSION_KEY, JSON.stringify(session))
    else window.localStorage.removeItem(SESSION_KEY)
  } catch {
    // storage disabled — the session just won't survive a reload
  }
}

const PLAN_KEY_ALIASES: Record<string, string> = {
  starter: 'sole_trader',
  pro: 'pro',
  business: 'team',
}

const resolvePlanKey = (key: string) => PLAN_KEY_ALIASES[key] ?? key

const STATUS_LABELS: Record<string, string> = {
  trialing: 'Free trial',
  active: 'Active',
  past_due: 'Payment issue',
}

export function SubscribePanel() {
  usePageMeta(
    'Subscribe — My Trade Portal',
    'Pick a plan and subscribe to My Trade Portal. Your plan unlocks in the app automatically.',
  )

  const [searchParams] = useSearchParams()
  const checkoutTxn = searchParams.get('_ptxn')
  const doneParam = searchParams.get('done') === '1'
  const planParam = searchParams.get('plan')
  const requestedPlan = planParam ? resolvePlanKey(planParam) : null
  const initialPlanKey = requestedPlan && ['sole_trader', 'pro', 'team'].includes(requestedPlan)
    ? requestedPlan
    : null

  const [view, setView] = useState<View>(() => {
    if (checkoutTxn) {
      try {
        if (window.sessionStorage.getItem(completedKey(checkoutTxn))) return 'done'
      } catch {
        // sessionStorage unavailable — fall through and try to open checkout
      }
      return 'checkout'
    }
    if (doneParam) return 'done'
    return loadSession() ? 'plans' : 'login'
  })
  const [session, setSession] = useState<TradeSession | null>(() => loadSession())
  const [interval, setInterval] = useState<Interval>(() =>
    searchParams.get('interval') === 'month' ? 'month' : 'year',
  )
  const [selectedPlan, setSelectedPlan] = useState<string | null>(initialPlanKey)

  const signIn = (next: TradeSession, planKey?: string) => {
    if (planKey) setSelectedPlan(planKey)
    saveSession(next)
    setSession(next)
    setView('plans')
  }

  const signOut = () => {
    saveSession(null)
    setSession(null)
    setView('login')
  }

  return (
    <section className="w-full max-w-[1100px]">
      {view === 'checkout' && checkoutTxn && (
        <CheckoutView
          txn={checkoutTxn}
          onCompleted={() => {
            try {
              window.sessionStorage.setItem(completedKey(checkoutTxn), '1')
            } catch {
              // best-effort guard only
            }
            window.history.replaceState(null, '', '/subscribe?done=1')
            setView('done')
          }}
        />
      )}
      {view === 'done' && <DoneView email={session?.email} />}
      {view === 'login' && (
        <LoginView onSignedIn={signIn} onShowSignup={() => setView('signup')} />
      )}
      {view === 'signup' && (
        <SignupView
          planKey={selectedPlan}
          interval={interval}
          onIntervalChange={setInterval}
          onSignedIn={signIn}
          onShowLogin={() => setView('login')}
        />
      )}
      {view === 'plans' && session && (
        <PlansView
          session={session}
          interval={interval}
          onIntervalChange={setInterval}
          selectedPlan={selectedPlan}
          onSessionExpired={signOut}
          onSignOut={signOut}
        />
      )}
    </section>
  )
}

/* ------------------------------------------------------------------ */
/* Login                                                               */
/* ------------------------------------------------------------------ */

function LoginView({
  onSignedIn,
  onShowSignup,
}: {
  onSignedIn: (session: TradeSession) => void
  onShowSignup: () => void
}) {
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [submitting, setSubmitting] = useState(false)

  const canSubmit = email.trim().length > 0 && password.length > 0 && !submitting

  const onSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!canSubmit) return
    setSubmitting(true)
    setError('')
    try {
      onSignedIn(await loginTrade(email.trim(), password))
    } catch (err) {
      setError(
        err instanceof SubscribeApiError
          ? err.message
          : 'Something went wrong — please try again.',
      )
      setSubmitting(false)
    }
  }

  return (
    <div className="mx-auto w-full max-w-[520px] border-2 border-[var(--ink)] bg-[var(--paper)] p-6 md:p-10">
      <p className="spec-label text-[var(--muted)]">Subscribe</p>
      <h1 className="mt-[var(--space-xs)] font-display text-[clamp(1.6rem,3.5vw,2.25rem)] font-extrabold uppercase leading-tight tracking-[0.02em]">
        Sign in to subscribe
      </h1>
      <p className="mt-[var(--space-sm)] text-[14px] leading-relaxed text-[var(--muted)]">
        Use the email and password you registered with in the My Trade Portal app.
      </p>

      <form onSubmit={onSubmit} className="mt-[var(--space-lg)] space-y-[var(--space-md)]">
        <div>
          <label htmlFor="subscribe-email" className="spec-label text-[var(--muted)]">
            Email
          </label>
          <input
            id="subscribe-email"
            type="email"
            autoComplete="email"
            required
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            className="mt-[var(--space-2xs)] w-full border-2 border-[var(--ink)] bg-[var(--paper)] px-3.5 py-2.5 text-[15px] focus:outline-none focus-visible:outline-2 focus-visible:outline-[var(--accent-dark)]"
          />
        </div>

        <div>
          <label htmlFor="subscribe-password" className="spec-label text-[var(--muted)]">
            Password
          </label>
          <input
            id="subscribe-password"
            type="password"
            autoComplete="current-password"
            required
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            className="mt-[var(--space-2xs)] w-full border-2 border-[var(--ink)] bg-[var(--paper)] px-3.5 py-2.5 text-[15px] focus:outline-none focus-visible:outline-2 focus-visible:outline-[var(--accent-dark)]"
          />
        </div>

        {error && (
          <p
            role="alert"
            className="border-2 border-[var(--accent-dark)] bg-[var(--accent)]/15 p-3.5 text-[13.5px] leading-relaxed"
          >
            {error}
          </p>
        )}

        <button
          type="submit"
          disabled={!canSubmit}
          className="chip chip--fill w-full justify-center disabled:cursor-not-allowed disabled:opacity-40"
        >
          {submitting ? 'Signing in…' : 'Sign in'}
        </button>

        <div className="space-y-2 text-[13px] leading-relaxed text-[var(--muted)]">
          <p>
            New to My Trade Portal?{' '}
            <button type="button" onClick={onShowSignup} className="link-arrow">
              Create an account
            </button>
          </p>
          <p>
            Forgotten your password? Reset it from the app&apos;s sign-in screen first, then come
            back here.{' '}
            <Link to="/" className="link-arrow">
              Back home
            </Link>
          </p>
        </div>
      </form>
    </div>
  )
}

function SignupView({
  planKey,
  interval,
  onIntervalChange,
  onSignedIn,
  onShowLogin,
}: {
  planKey: string | null
  interval: Interval
  onIntervalChange: (interval: Interval) => void
  onSignedIn: (session: TradeSession, planKey: string) => void
  onShowLogin: () => void
}) {
  const [selectedPlanKey, setSelectedPlanKey] = useState<string | null>(planKey)
  const plan = PricingTiers.find((tier) => tier.id === selectedPlanKey)
  const [businessName, setBusinessName] = useState('')
  const [fullName, setFullName] = useState('')
  const [email, setEmail] = useState('')
  const [phone, setPhone] = useState('')
  const [password, setPassword] = useState('')
  const [termsAccepted, setTermsAccepted] = useState(false)
  const [error, setError] = useState('')
  const [duplicateAccount, setDuplicateAccount] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  const canSubmit =
    selectedPlanKey !== null &&
    businessName.trim().length >= 2 &&
    fullName.trim().length >= 2 &&
    email.includes('@') &&
    password.length >= 8 &&
    termsAccepted &&
    !submitting

  const onSubmit = async (event: React.FormEvent) => {
    event.preventDefault()
    if (!canSubmit || !selectedPlanKey) return
    setSubmitting(true)
    setError('')
    setDuplicateAccount(false)
    try {
      onSignedIn(await signupTrade({
        businessName: businessName.trim(),
        fullName: fullName.trim(),
        email: email.trim(),
        password,
        ...(phone.trim() ? { phone: phone.trim() } : {}),
        planKey: selectedPlanKey,
        interval,
        termsAccepted: true,
      }), selectedPlanKey)
    } catch (err) {
      if (err instanceof SubscribeApiError) {
        setError(err.message)
        setDuplicateAccount(err.status === 409)
      } else {
        setError('Could not create your account. Please try again.')
      }
      setSubmitting(false)
    }
  }

  return (
    <div className="mx-auto w-full max-w-[620px] border-2 border-[var(--ink)] bg-[var(--paper)] p-6 md:p-10">
      <p className="spec-label text-[var(--muted)]">Create account</p>
      <h1 className="mt-[var(--space-xs)] font-display text-[clamp(1.6rem,3.5vw,2.25rem)] font-extrabold uppercase leading-tight tracking-[0.02em]">
        Start your free trial
      </h1>
      <p className="mt-[var(--space-sm)] text-[14px] leading-relaxed text-[var(--muted)]">
        Create your business account on the web. Your 14-day trial starts immediately, with no card required. Review subscription plans next, then download the app.
      </p>
      <div className="mt-[var(--space-lg)]">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <p className="spec-label text-[var(--muted)]">Choose your plan</p>
          <div role="group" aria-label="Signup billing frequency" className="flex border-[1.5px] border-[var(--ink)]">
            {(['month', 'year'] as const).map((value) => (
              <button
                key={value}
                type="button"
                aria-pressed={interval === value}
                onClick={() => onIntervalChange(value)}
                className={`min-h-11 px-4 py-2 font-display text-[11px] font-bold uppercase tracking-[0.1em] ${
                  interval === value ? 'bg-[var(--ink)] text-[var(--paper)]' : 'text-[var(--muted)]'
                }`}
              >
                {value === 'month' ? 'Monthly' : 'Yearly'}
              </button>
            ))}
          </div>
        </div>
        <div role="group" aria-label="Signup plan" className="mt-3 grid gap-2 sm:grid-cols-3">
          {PricingTiers.map((tier) => (
            <button
              key={tier.id}
              type="button"
              data-testid={`signup-plan-${tier.id}`}
              aria-pressed={selectedPlanKey === tier.id}
              onClick={() => setSelectedPlanKey(tier.id)}
              className={`min-h-20 border-2 p-3 text-left ${
                selectedPlanKey === tier.id
                  ? 'border-[var(--ink)] bg-[var(--ink)] text-[var(--paper-on-dark)]'
                  : 'border-[var(--rule)] bg-[var(--paper)] text-[var(--ink)]'
              }`}
            >
              <span className="block font-display text-[14px] font-bold">{tier.name}</span>
              <span className={`mt-1 block text-[13px] ${selectedPlanKey === tier.id ? 'text-[var(--accent)]' : 'text-[var(--muted)]'}`}>
                {interval === 'year' ? tier.fallbackPrice.year : tier.fallbackPrice.month}/{interval === 'year' ? 'year' : 'month'}
              </span>
              <span className={`mt-1 block text-[11px] ${selectedPlanKey === tier.id ? 'text-[var(--paper-on-dark-muted)]' : 'text-[var(--muted)]'}`}>
                {tier.seats} {tier.seats === 1 ? 'user' : 'users'}
              </span>
            </button>
          ))}
        </div>
        <p aria-live="polite" className="mt-3 border-2 border-[var(--rule)] bg-[var(--paper-2)] p-3 text-[13px] text-[var(--muted)]">
          {plan ? (
            <>Selected plan: <strong>{plan.name}</strong>, {interval === 'year' ? plan.fallbackPrice.year : plan.fallbackPrice.month} per {interval === 'year' ? 'year' : 'month'}, no VAT charged. You can change this after signup.</>
          ) : (
            'Select a plan to create your account. You can change it after signup.'
          )}
        </p>
      </div>

      <form onSubmit={onSubmit} className="mt-[var(--space-lg)] space-y-[var(--space-md)]">
        <div className="grid gap-[var(--space-md)] md:grid-cols-2">
          <div>
            <label htmlFor="signup-full-name" className="spec-label text-[var(--muted)]">Full name</label>
            <input
              id="signup-full-name"
              autoComplete="name"
              required
              value={fullName}
              onChange={(event) => setFullName(event.target.value)}
              className="mt-[var(--space-2xs)] w-full border-2 border-[var(--ink)] bg-[var(--paper)] px-3.5 py-2.5 text-[15px]"
            />
          </div>
          <div>
            <label htmlFor="signup-business-name" className="spec-label text-[var(--muted)]">Business name</label>
            <input
              id="signup-business-name"
              autoComplete="organization"
              required
              value={businessName}
              onChange={(event) => setBusinessName(event.target.value)}
              className="mt-[var(--space-2xs)] w-full border-2 border-[var(--ink)] bg-[var(--paper)] px-3.5 py-2.5 text-[15px]"
            />
          </div>
        </div>
        <div>
          <label htmlFor="signup-email" className="spec-label text-[var(--muted)]">Work email</label>
          <input
            id="signup-email"
            type="email"
            autoComplete="email"
            required
            value={email}
            onChange={(event) => setEmail(event.target.value)}
            className="mt-[var(--space-2xs)] w-full border-2 border-[var(--ink)] bg-[var(--paper)] px-3.5 py-2.5 text-[15px]"
          />
        </div>
        <div>
          <label htmlFor="signup-phone" className="spec-label text-[var(--muted)]">Phone (optional)</label>
          <input
            id="signup-phone"
            type="tel"
            autoComplete="tel"
            value={phone}
            onChange={(event) => setPhone(event.target.value)}
            className="mt-[var(--space-2xs)] w-full border-2 border-[var(--ink)] bg-[var(--paper)] px-3.5 py-2.5 text-[15px]"
          />
        </div>
        <div>
          <label htmlFor="signup-password" className="spec-label text-[var(--muted)]">Password</label>
          <input
            id="signup-password"
            type="password"
            autoComplete="new-password"
            minLength={8}
            required
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            className="mt-[var(--space-2xs)] w-full border-2 border-[var(--ink)] bg-[var(--paper)] px-3.5 py-2.5 text-[15px]"
          />
          <p className="mt-1 text-[12px] text-[var(--muted)]">At least 8 characters.</p>
        </div>

        <label className="flex items-start gap-3 text-[13px] leading-relaxed text-[var(--muted)]">
          <input
            type="checkbox"
            checked={termsAccepted}
            onChange={(event) => setTermsAccepted(event.target.checked)}
            className="mt-1 h-4 w-4 shrink-0"
          />
          <span>
            I confirm I am subscribing on behalf of a business (sole trader, partnership, or company) and agree to the{' '}
            <Link to="/terms" className="link-arrow">Terms & Conditions</Link>,{' '}
            <Link to="/dpa" className="link-arrow">Data Processing Agreement</Link>, and{' '}
            <Link to="/privacy" className="link-arrow">Privacy Notice</Link>.
          </span>
        </label>
        <p className="text-[12px] leading-relaxed text-[var(--muted)]">
          See the <Link to="/subprocessors" className="link-arrow">sub-processor register</Link> for the providers that process service data and the change-notice terms.
        </p>

        {error && (
          <div role="alert" className="border-2 border-[var(--accent-dark)] bg-[var(--accent)]/15 p-3.5 text-[13.5px] leading-relaxed">
            <p>{error}</p>
            {duplicateAccount && (
              <button type="button" onClick={onShowLogin} className="link-arrow mt-2">
                Sign in to the existing account
              </button>
            )}
          </div>
        )}

        <button
          type="submit"
          disabled={!canSubmit}
          className="chip chip--fill w-full justify-center disabled:cursor-not-allowed disabled:opacity-40"
        >
          {submitting ? 'Creating your account…' : 'Create account and review plans'}
        </button>
        <p className="text-center text-[13px] text-[var(--muted)]">
          Already have an account?{' '}
          <button type="button" onClick={onShowLogin} className="link-arrow">Sign in</button>
        </p>
      </form>
    </div>
  )
}

/* ------------------------------------------------------------------ */
/* Plan selection                                                      */
/* ------------------------------------------------------------------ */

function PlansView({
  session,
  interval,
  onIntervalChange,
  selectedPlan,
  onSessionExpired,
  onSignOut,
}: {
  session: TradeSession
  interval: Interval
  onIntervalChange: (interval: Interval) => void
  selectedPlan: string | null
  onSessionExpired: () => void
  onSignOut: () => void
}) {
  const [plans, setPlans] = useState<BillingPlan[] | null>(null)
  const [subscription, setSubscription] = useState<SubscriptionState | null>(null)
  const [entitlement, setEntitlement] = useState<EntitlementState | null>(null)
  // undefined = profile fetch failed/unknown (don't ask upfront, rely on the
  // 400 fallback); null = loaded and the tenant has no postcode on file.
  const [tenantPostcode, setTenantPostcode] = useState<string | null | undefined>(undefined)
  const [postcode, setPostcode] = useState('')
  const [postcodeForced, setPostcodeForced] = useState(false)
  const [loadError, setLoadError] = useState('')
  const [checkoutError, setCheckoutError] = useState('')
  const [planChangeMessage, setPlanChangeMessage] = useState('')
  const [busyPlan, setBusyPlan] = useState<string | null>(null)
  const [managing, setManaging] = useState(false)

  useEffect(() => {
    let cancelled = false
    Promise.all([
      fetchBillingPlans(),
      fetchSubscription(session),
      fetchEntitlement(session),
      // Best-effort: if the profile fetch fails the plans flow still works —
      // a missing postcode then surfaces via the checkout 400 fallback.
      fetchTenantProfile(session).catch(() => undefined),
    ])
      .then(([planList, sub, currentEntitlement, tenant]) => {
        if (cancelled) return
        setPlans(planList)
        setSubscription(sub)
        setEntitlement(currentEntitlement)
        if (tenant !== undefined) {
          const stored = tenant.postcode?.trim() ?? ''
          setTenantPostcode(stored || null)
        }
      })
      .catch((err) => {
        if (cancelled) return
        if (err instanceof SubscribeApiError && err.status === 401) {
          onSessionExpired()
          return
        }
        setLoadError('Couldn’t load the plans — check your connection and try again.')
      })
    return () => {
      cancelled = true
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [session.accessToken])

  const copyByKey = useMemo(() => new Map<string, (typeof PricingTiers)[number]>(PricingTiers.map((t) => [t.id, t])), [])

  const activeSubscription =
    subscription && ACTIVE_SUBSCRIPTION_STATUSES.has(subscription.status) ? subscription : null
  const appStoreActive = entitlement?.channel === 'app_store' && entitlement.is_active
  const hasPaidSubscription = activeSubscription?.status !== 'trialing'
    ? activeSubscription
    : null
  const showPlanChoices = plans && !appStoreActive
  const effectivePlanKey = appStoreActive ? entitlement.plan : activeSubscription?.plan_key
  const displayedStatus = appStoreActive ? 'active' : activeSubscription?.status
  const postcodeNeeded = !hasPaidSubscription && (postcodeForced || tenantPostcode === null)

  const subscribe = async (planKey: string) => {
    setBusyPlan(planKey)
    setCheckoutError('')
    setPlanChangeMessage('')
    if (hasPaidSubscription) {
      try {
        const updated = await changePlan(session, planKey, interval)
        setSubscription(updated)
        const name = plans?.find((plan) => plan.key === resolvePlanKey(updated.plan_key))?.name ?? 'selected'
        setPlanChangeMessage(`Your ${name} plan is now active. Paddle applied the prorated change immediately.`)
      } catch (err) {
        setCheckoutError(
          err instanceof SubscribeApiError
            ? err.message
            : 'Plan change couldn’t be completed — please try again.',
        )
      } finally {
        setBusyPlan(null)
      }
      return
    }
    const trimmedPostcode = postcode.trim()
    if (postcodeNeeded && !trimmedPostcode) {
      setCheckoutError(
        'Enter your billing postcode first — Paddle needs it to set up your subscription.',
      )
      setBusyPlan(null)
      return
    }
    try {
      // This page doubles as the Paddle checkout host: Paddle appends
      // ?_ptxn=<txn> to the transaction's checkout.url, so the browser comes
      // straight back here and the checkout view opens the overlay. The
      // ?done=1 marks the success redirect target.
      const successUrl = `${window.location.origin}/subscribe?done=1`
      const checkout = await createCheckout(
        session,
        planKey,
        interval,
        successUrl,
        postcodeNeeded ? trimmedPostcode : undefined,
      )
      window.location.assign(checkout.checkout_url)
    } catch (err) {
      if (
        err instanceof SubscribeApiError &&
        err.status === 400 &&
        err.message.startsWith('postcode')
      ) {
        // DEFECT-015: the tenant profile has no billing postcode (or Paddle
        // rejected the one sent) — reveal the field and let the user retry.
        setPostcodeForced(true)
        setCheckoutError(
          err.message === 'postcode_invalid'
            ? 'Paddle didn’t accept that postcode — check it and try again.'
            : 'We need your billing postcode to set up the subscription — enter it below and try again.',
        )
      } else {
        setCheckoutError(
          err instanceof SubscribeApiError
            ? err.message
            : 'Checkout couldn’t be started — please try again.',
        )
      }
      setBusyPlan(null)
    }
  }

  const manage = async () => {
    setManaging(true)
    setCheckoutError('')
    try {
      const { portal_url } = await createPortalSession(session)
      window.open(portal_url, '_blank', 'noopener,noreferrer')
    } catch (err) {
      setCheckoutError(
        err instanceof SubscribeApiError
          ? err.message
          : 'Couldn’t open subscription management — please try again.',
      )
    } finally {
      setManaging(false)
    }
  }

  return (
    <div>
      <div className="flex flex-wrap items-end justify-between gap-[var(--space-md)]">
        <div>
          <p className="spec-label text-[var(--muted)]">Subscribe</p>
          <h1 className="mt-[var(--space-xs)] font-display text-[clamp(1.6rem,3.5vw,2.5rem)] font-extrabold uppercase leading-tight tracking-[0.02em]">
            Pick your plan
          </h1>
          <p className="mt-[var(--space-sm)] text-[14px] text-[var(--muted)]">
            Signed in as <span className="font-semibold text-[var(--ink)]">{session.email}</span>
            {' · '}
            <button
              type="button"
              onClick={onSignOut}
              className="underline decoration-[var(--accent)] decoration-2 underline-offset-4 hover:text-[var(--ink)]"
            >
              Not you? Sign out
            </button>
          </p>
        </div>

        {!appStoreActive && (
          <div
            role="group"
            aria-label="Billing frequency"
            className="flex w-fit border-[1.5px] border-[var(--ink)]"
          >
            {(['month', 'year'] as const).map((value) => (
              <button
                key={value}
                type="button"
                aria-pressed={interval === value}
                onClick={() => onIntervalChange(value)}
                className={`px-5 py-2.5 font-display text-[12px] font-bold uppercase tracking-[0.12em] transition-colors duration-[length:var(--dur-micro)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--accent)] ${
                  interval === value
                    ? 'bg-[var(--ink)] text-[var(--paper)]'
                    : 'text-[var(--muted)] hover:text-[var(--ink)]'
                }`}
              >
                {value === 'month' ? 'Monthly' : 'Yearly'}
              </button>
            ))}
          </div>
        )}
      </div>

      {loadError && (
        <p
          role="alert"
          className="mt-[var(--space-lg)] border-2 border-[var(--accent-dark)] bg-[var(--accent)]/15 p-4 text-[14px] leading-relaxed"
        >
          {loadError}
        </p>
      )}

      {!plans && !loadError && (
        <div className="mt-[var(--space-xl)] flex items-center gap-3" role="status">
          <div className="h-6 w-6 animate-spin rounded-full border-2 border-[var(--rule)] border-t-[var(--ink)]" />
          <p className="text-[14px] text-[var(--muted)]">Loading plans…</p>
        </div>
      )}

      {plans && (activeSubscription || appStoreActive) && (
        <div className="mt-[var(--space-lg)] border-2 border-[var(--ink)] bg-[var(--paper)] p-6 md:p-8">
          <div className="flex flex-wrap items-center gap-3">
            <h2 className="font-display text-[clamp(1.2rem,2vw,1.6rem)] font-bold tracking-[0.01em]">
              You’re on the{' '}
              {plans.find((p) => p.key === resolvePlanKey(effectivePlanKey ?? ''))?.name ??
                resolvePlanKey(effectivePlanKey ?? 'current')}{' '}
              plan
            </h2>
            <span className="border-[1.5px] border-[var(--ink)] bg-[var(--accent)] px-2.5 py-1 font-display text-[11px] font-bold uppercase tracking-[0.14em] text-[var(--ink-deep)]">
              {STATUS_LABELS[displayedStatus ?? ''] ?? displayedStatus}
            </span>
          </div>
          <p className="mt-[var(--space-sm)] max-w-[60ch] text-[14px] leading-relaxed text-[var(--muted)]">
            {activeSubscription?.status === 'trialing' && activeSubscription.trial_ends_at
              ? `Your trial runs until ${new Date(activeSubscription.trial_ends_at).toLocaleDateString('en-GB', { day: 'numeric', month: 'long', year: 'numeric' })}. `
              : ''}
            {activeSubscription?.status === 'past_due'
              ? 'Your last payment failed — update your payment method to keep access. '
              : ''}
            {subscription?.seats ?? 1} {subscription?.seats === 1 ? 'user' : 'users'} included
            ({subscription?.seats_in_use ?? 0} in use). Your plan is active in the app.
            {appStoreActive
              ? ' Renewal and cancellation are managed by Apple.'
              : activeSubscription?.status !== 'trialing'
                ? ' Manage payment method, invoices or cancellation via Paddle. Plan changes apply immediately with proration; existing staff are kept when you downgrade.'
                : ' Choose a plan below when you are ready to continue after the trial.'}
          </p>
          <div className="mt-[var(--space-md)] flex flex-wrap items-center gap-[var(--space-md)]">
            {appStoreActive ? (
              <a
                href="https://apps.apple.com/account/subscriptions"
                target="_blank"
                rel="noreferrer"
                className="chip chip--fill"
              >
                Manage Apple subscription
              </a>
            ) : activeSubscription?.status !== 'trialing' && activeSubscription ? (
              <button
                type="button"
                onClick={manage}
                disabled={managing}
                className="chip chip--fill disabled:cursor-not-allowed disabled:opacity-40"
              >
                {managing ? 'Opening…' : 'Manage subscription'}
              </button>
            ) : null}
            {planChangeMessage && (
              <p role="status" className="text-[13.5px] text-[var(--ink)]">
                {planChangeMessage}
              </p>
            )}
            {checkoutError && (
              <p role="alert" className="text-[13.5px] text-[var(--accent-dark)]">
                {checkoutError}
              </p>
            )}
          </div>
        </div>
      )}

      {showPlanChoices && (
        <>
          {subscription?.status === 'incomplete' && (
            <p className="mt-[var(--space-md)] border-[1.5px] border-[var(--rule)] bg-[var(--paper-2)] px-4 py-3 text-[13.5px] leading-relaxed text-[var(--muted)]">
              Your previous checkout wasn’t completed — pick a plan below to start a fresh one.
            </p>
          )}

          {postcodeNeeded && (
            <div className="mt-[var(--space-md)] w-fit border-2 border-[var(--ink)] bg-[var(--paper)] p-4 md:p-5">
              <label htmlFor="subscribe-postcode" className="spec-label text-[var(--muted)]">
                Billing postcode
              </label>
              <input
                id="subscribe-postcode"
                type="text"
                autoComplete="postal-code"
                placeholder="e.g. E1 6AN"
                value={postcode}
                onChange={(e) => setPostcode(e.target.value)}
                className="mt-[var(--space-2xs)] block w-full max-w-[220px] border-2 border-[var(--ink)] bg-[var(--paper)] px-3.5 py-2.5 text-[15px] uppercase focus:outline-none focus-visible:outline-2 focus-visible:outline-[var(--accent-dark)]"
              />
              <p className="mt-[var(--space-xs)] max-w-[52ch] text-[13px] leading-relaxed text-[var(--muted)]">
                Paddle (our payment provider) needs your business postcode to set up the
                subscription. It’s saved to your business profile for next time.
              </p>
            </div>
          )}

          {checkoutError && (
            <p
              role="alert"
              className="mt-[var(--space-md)] border-2 border-[var(--accent-dark)] bg-[var(--accent)]/15 p-4 text-[14px] leading-relaxed"
            >
              {checkoutError}
            </p>
          )}

          <div className="mt-[var(--space-lg)] grid gap-[var(--space-md)] lg:grid-cols-3">
            {plans.map((plan) => {
              const copy = copyByKey.get(plan.key)
              const featured = plan.featured
              const isSelected = (effectivePlanKey ?? selectedPlan) === plan.key
              const price = interval === 'year' ? plan.annual_price_gbp : plan.monthly_price_gbp
              const displayPrice = price.toLocaleString('en-GB')
              return (
                <div
                  key={plan.key}
                  className={`relative flex flex-col p-[var(--space-lg)] md:p-[var(--space-xl)] ${
                    featured
                      ? 'bg-[var(--ink)] text-[var(--paper-on-dark)]'
                      : 'border-[1.5px] border-[var(--ink)] bg-[var(--paper)]'
                  } ${isSelected && !featured ? 'outline outline-2 outline-offset-2 outline-[var(--accent-dark)]' : ''}`}
                >
                  {featured && (
                    <span className="absolute right-0 top-0 bg-[var(--accent)] px-3 py-1.5 font-display text-[11px] font-bold uppercase tracking-[0.14em] text-[var(--ink-deep)]">
                      Most popular
                    </span>
                  )}
                  <h3 className="font-display text-[clamp(1.3rem,1.9vw,1.75rem)] font-bold tracking-[0.01em]">
                    {plan.name}
                  </h3>
                  <p
                    className={`mt-1 text-[13.5px] ${featured ? 'text-[var(--paper-on-dark-muted)]' : 'text-[var(--muted)]'}`}
                  >
                    {copy?.tagline ?? ''}
                  </p>
                  <p className="tnum mt-[var(--space-lg)] flex items-end gap-2">
                    <span className="font-display text-[clamp(2.8rem,4vw,3.75rem)] font-extrabold leading-none tracking-[-0.02em]">
                      £{displayPrice}
                    </span>
                    <span
                      className={`pb-1.5 text-[13px] font-medium ${featured ? 'text-[var(--paper-on-dark-muted)]' : 'text-[var(--muted)]'}`}
                    >
                      per business /{interval === 'year' ? 'yr' : 'mo'} · no VAT charged
                    </span>
                  </p>
                  <p
                    className={`spec-label mt-[var(--space-xs)] ${featured ? 'text-[var(--accent)]' : 'text-[var(--accent-dark)]'}`}
                  >
                    {copy?.audience ?? `${plan.seats} ${plan.seats === 1 ? 'user' : 'users'}`}
                  </p>
                  {copy && (
                    <ul
                      className={`mt-[var(--space-lg)] flex-1 space-y-[var(--space-sm)] border-t pt-[var(--space-lg)] text-[14px] ${
                        featured ? 'border-[var(--rule-on-dark)]' : 'border-[var(--rule)]'
                      }`}
                    >
                      {copy.features.map((f) => (
                        <li key={f} className="flex gap-[var(--space-sm)]">
                          <svg
                            viewBox="0 0 16 16"
                            className={`mt-1 h-3.5 w-3.5 shrink-0 ${featured ? 'text-[var(--accent)]' : 'text-[var(--accent-dark)]'}`}
                            fill="none"
                            aria-hidden
                          >
                            <path
                              d="m2.5 8.5 3.5 3.5 7.5-8"
                              stroke="currentColor"
                              strokeWidth="2"
                              strokeLinecap="square"
                            />
                          </svg>
                          <span className={featured ? 'text-[var(--paper-on-dark)]' : 'text-[var(--ink)]'}>
                            {f}
                          </span>
                        </li>
                      ))}
                    </ul>
                  )}
                  <button
                    type="button"
                    onClick={() => subscribe(plan.key)}
                    disabled={busyPlan !== null}
                    className={`chip mt-[var(--space-xl)] justify-center disabled:cursor-not-allowed disabled:opacity-40 ${
                      featured ? 'chip--accent' : 'chip--fill'
                    }`}
                  >
                    {busyPlan === plan.key
                      ? hasPaidSubscription
                        ? 'Changing plan…'
                        : 'Starting checkout…'
                      : hasPaidSubscription
                        ? `Change to ${plan.name} — £${displayPrice}`
                        : `Subscribe — £${displayPrice}`}
                  </button>
                </div>
              )
            })}
          </div>

          <p className="mt-[var(--space-md)] text-[12.5px] leading-[1.7] text-[var(--muted)]">
            Every plan starts with a {plans[0]?.trial_days ?? 14}-day free trial of the selected
            tier, no card required. Send 3 AI-drafted quotes during the trial to extend it to 30 days
            in total. No paid subscription starts automatically. Prices are per business, no VAT charged.
            Payment is handled securely by Paddle. AI is unmetered on every plan, subject to a
            generous{' '}
            <Link to="/fair-use" className="link-arrow">
              fair-use policy
            </Link>
            .
            {' '}
            <Link to="/terms" className="link-arrow">Terms</Link>
            {' · '}
            <Link to="/privacy" className="link-arrow">Privacy</Link>
          </p>
        </>
      )}
    </div>
  )
}

/* ------------------------------------------------------------------ */
/* Paddle checkout host (?_ptxn=…)                                     */
/* ------------------------------------------------------------------ */

function CheckoutView({ txn, onCompleted }: { txn: string; onCompleted: () => void }) {
  const token = import.meta.env.VITE_PADDLE_CLIENT_TOKEN as string | undefined
  const [error, setError] = useState(() =>
    token ? '' : 'Checkout isn’t configured on this site yet — please try again later.'
  )
  const [paddle, setPaddle] = useState<Paddle | undefined>()
  const [closed, setClosed] = useState(false)

  useEffect(() => {
    if (!token) return
    let cancelled = false
    // Paddle.js auto-opens a checkout for the _ptxn query parameter at
    // Initialize time — with DEFAULT settings (variant "multi-page"), which
    // cardless-trial payment-method transactions reject ("only supported by
    // one-page checkout variant") — and the explicit open below is then
    // dropped because a checkout is already opening (DEFECT-016). Strip _ptxn
    // from the URL before initializing so the explicit Checkout.open is the
    // only open, and set the one-page variant as the Initialize-level default
    // too, so any checkout opened on this page uses it. This matches the
    // proven pattern on the API-hosted checkout page
    // (services/api/app/routers/billing.py _CHECKOUT_PAGE).
    const params = new URLSearchParams(window.location.search)
    params.delete('_ptxn')
    const cleanedQuery = params.toString()
    window.history.replaceState(
      null,
      '',
      window.location.pathname + (cleanedQuery ? `?${cleanedQuery}` : '') + window.location.hash,
    )
    initializePaddle({
      token,
      ...(import.meta.env.VITE_PADDLE_ENV
        ? { environment: import.meta.env.VITE_PADDLE_ENV as Environments }
        : {}),
      checkout: { settings: { variant: 'one-page' } },
      eventCallback: (event: { name?: string }) => {
        if (event.name === 'checkout.completed') {
          onCompleted()
        } else if (event.name === 'checkout.closed') {
          setClosed(true)
        } else if (event.name === 'checkout.error') {
          setError('Checkout couldn’t load — please try again.')
        }
      },
    }).then((p) => {
      if (!cancelled && p) setPaddle(p)
    })
    return () => {
      cancelled = true
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [txn])

  useEffect(() => {
    if (!paddle || error) return
    paddle.Checkout.open({ transactionId: txn, settings: { variant: 'one-page' } })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [paddle, txn])

  return (
    <div className="mx-auto w-full max-w-[520px] border-2 border-[var(--ink)] bg-[var(--paper)] p-6 md:p-10">
      <p className="spec-label text-[var(--muted)]">Subscribe</p>
      <h1 className="mt-[var(--space-xs)] font-display text-[clamp(1.6rem,3.5vw,2.25rem)] font-extrabold uppercase leading-tight tracking-[0.02em]">
        Secure checkout
      </h1>

      {error ? (
        <div className="mt-[var(--space-lg)]" role="alert">
          <p className="border-2 border-[var(--accent-dark)] bg-[var(--accent)]/15 p-4 text-[14px] leading-relaxed">
            {error}
          </p>
          <p className="mt-[var(--space-md)] text-[13.5px] text-[var(--muted)]">
            <Link to="/subscribe" className="link-arrow">
              Back to plans
            </Link>
          </p>
        </div>
      ) : (
        <div className="mt-[var(--space-lg)]">
          <div className="flex items-center gap-3" role="status">
            <div className="h-6 w-6 animate-spin rounded-full border-2 border-[var(--rule)] border-t-[var(--ink)]" />
            <p className="text-[14px] text-[var(--muted)]">
              {closed
                ? 'Checkout closed — reopen it below whenever you’re ready.'
                : 'Opening secure checkout…'}
            </p>
          </div>
          <p className="mt-[var(--space-sm)] text-[13px] text-[var(--muted)]">
            Payment is processed by Paddle. Don’t close this tab while checkout is open.
          </p>
          {closed && (
            <button
              type="button"
              onClick={() => {
                setClosed(false)
                paddle?.Checkout.open({ transactionId: txn, settings: { variant: 'one-page' } })
              }}
              className="chip chip--fill mt-[var(--space-md)] w-full justify-center"
            >
              Reopen checkout
            </button>
          )}
        </div>
      )}
    </div>
  )
}

/* ------------------------------------------------------------------ */
/* Done                                                                */
/* ------------------------------------------------------------------ */

function DoneView({ email }: { email?: string }) {
  return (
    <div className="mx-auto w-full max-w-[520px] border-2 border-[var(--ink)] bg-[var(--paper)] p-6 md:p-10">
      <p className="spec-label text-[var(--muted)]">Subscribe</p>
      <h1 className="mt-[var(--space-xs)] font-display text-[clamp(1.6rem,3.5vw,2.25rem)] font-extrabold uppercase leading-tight tracking-[0.02em]">
        You’re subscribed
      </h1>
      <div className="mt-[var(--space-lg)]" role="status">
        <p className="border-2 border-[var(--ink)] bg-[var(--accent)] p-4 text-[14px] font-semibold leading-relaxed text-[var(--ink-deep)]">
          Your plan is active — it can take a few seconds to reach the app.
        </p>
        <p className="mt-[var(--space-md)] text-[14.5px] leading-relaxed">
          Open the My Trade Portal app and sign in{email ? ` with ${email}` : ''} — your
          subscription unlocks automatically.
        </p>
        <p className="mt-[var(--space-md)] text-[13.5px] text-[var(--muted)]">
          Don’t have the app yet?{' '}
          <a href={APP_STORE_URL} target="_blank" rel="noopener noreferrer" className="link-arrow">
            Get it on the App Store
          </a>
        </p>
        <p className="mt-[var(--space-md)] text-[13.5px] text-[var(--muted)]">
          <Link to="/subscribe" className="link-arrow">
            Manage your subscription
          </Link>
        </p>
      </div>
    </div>
  )
}
