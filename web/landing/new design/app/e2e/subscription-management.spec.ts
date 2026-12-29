import { expect, test, type Page } from '@playwright/test'

const SESSION = {
  accessToken: 'test-token',
  tenantId: '11111111-1111-1111-1111-111111111111',
  tenantSlug: 'billing-test',
  email: 'owner@example.com',
  fullName: 'Billing Owner',
}

const PLANS = [
  { key: 'sole_trader', name: 'Sole Trader', monthly_price_gbp: 39, annual_price_gbp: 390, seats: 1, features: [], featured: false, trial_days: 14 },
  { key: 'pro', name: 'Pro', monthly_price_gbp: 59, annual_price_gbp: 590, seats: 5, features: [], featured: true, trial_days: 14 },
  { key: 'team', name: 'Team', monthly_price_gbp: 119, annual_price_gbp: 1190, seats: 15, features: [], featured: false, trial_days: 14 },
]

function subscription(planKey: string, status = 'active') {
  return {
    id: 'subscription-1',
    plan_key: planKey,
    status,
    trial_ends_at: null,
    current_period_end: '2027-01-01T00:00:00Z',
    seats: planKey === 'team' ? 15 : planKey === 'pro' ? 5 : 1,
    seats_in_use: 1,
  }
}

async function mockAccount(page: Page, options: {
  currentPlan?: string
  currentStatus?: string
  entitlement?: { plan: string; channel: 'paddle' | 'app_store'; is_active: boolean; expires_at: string | null } | null
  onPlanChange?: (payload: unknown) => void
}) {
  await page.addInitScript((session) => {
    window.localStorage.setItem('mtp_subscribe_session', JSON.stringify(session))
  }, SESSION)
  await page.route('**/billing/plans', (route) => route.fulfill({ json: PLANS }))
  await page.route('**/billing/subscription', (route) => route.fulfill({
    json: subscription(options.currentPlan ?? 'pro', options.currentStatus ?? 'active'),
  }))
  await page.route('**/billing/entitlement', (route) => route.fulfill({ json: options.entitlement ?? null }))
  await page.route('**/tenants/me', (route) => route.fulfill({ json: { postcode: 'SK8 7GF' } }))
  await page.route('**/billing/plan-change', async (route) => {
    const payload = route.request().postDataJSON()
    options.onPlanChange?.(payload)
    await route.fulfill({ json: subscription(payload.plan_key) })
  })
}

test('Paddle subscribers can change tier with immediate proration', async ({ page }) => {
  let changePayload: unknown
  await mockAccount(page, { onPlanChange: (payload) => { changePayload = payload } })

  await page.goto('/subscribe')
  await page.getByRole('button', { name: 'Monthly', exact: true }).click()
  await page.getByRole('button', { name: 'Change to Team — £119' }).click()

  await expect(page.getByRole('status')).toContainText('Your Team plan is now active')
  expect(changePayload).toEqual({ plan_key: 'team', interval: 'month' })
})

test('Apple-billed subscribers get Apple management instead of Paddle checkout', async ({ page }) => {
  await mockAccount(page, {
    currentPlan: 'team',
    currentStatus: 'trial_expired',
    entitlement: {
      plan: 'team',
      channel: 'app_store',
      is_active: true,
      expires_at: '2027-01-01T00:00:00Z',
    },
  })

  await page.goto('/subscribe')

  await expect(page.getByRole('heading', { name: 'You’re on the Team plan' })).toBeVisible()
  await expect(page.getByRole('link', { name: 'Manage Apple subscription' })).toHaveAttribute(
    'href',
    'https://apps.apple.com/account/subscriptions',
  )
  await expect(page.getByRole('button', { name: /Subscribe —/ })).toHaveCount(0)
  await expect(page.getByRole('button', { name: 'Manage subscription', exact: true })).toHaveCount(0)
})
