import { expect, test } from '@playwright/test'

test('general signup requires an explicit plan and allows plan and frequency changes', async ({ page }) => {
  await page.goto('/subscribe')
  await page.getByRole('button', { name: 'Create an account', exact: true }).click()

  await expect(page.getByTestId('signup-plan-pro')).toHaveAttribute('aria-pressed', 'false')
  await page.getByLabel('Full name').fill('Plan Choice Owner')
  await page.getByLabel('Business name').fill('Plan Choice Electrical')
  await page.getByLabel('Work email').fill('plan-choice@example.com')
  await page.getByLabel('Password', { exact: true }).fill('Secure-Passphrase-123')
  await page.getByRole('checkbox').check()
  await expect(page.getByRole('button', { name: 'Create account and review plans' })).toBeDisabled()

  await page.getByTestId('signup-plan-sole_trader').click()
  await expect(page.getByText(/Selected plan:.*Sole Trader/)).toBeVisible()
  await page.getByTestId('signup-plan-team').click()
  await page.getByRole('button', { name: 'Yearly', exact: true }).click()
  await expect(page.getByTestId('signup-plan-team')).toHaveAttribute('aria-pressed', 'true')
  await expect(page.getByText(/Selected plan:.*Team/)).toContainText('£1,190')
  await expect(page.getByRole('button', { name: 'Create account and review plans' })).toBeEnabled()

  await page.getByTestId('signup-plan-pro').click()
  await page.getByRole('button', { name: 'Monthly', exact: true }).click()
  await expect(page.getByText(/Selected plan:.*Pro/)).toContainText('£59')
})

test('pricing plan links preselect the requested plan and remain editable', async ({ page }) => {
  await page.goto('/subscribe?plan=team&interval=year')
  await page.getByRole('button', { name: 'Create an account', exact: true }).click()
  await expect(page.getByTestId('signup-plan-team')).toHaveAttribute('aria-pressed', 'true')
  await expect(page.getByRole('button', { name: 'Yearly', exact: true })).toHaveAttribute('aria-pressed', 'true')

  await page.getByTestId('signup-plan-sole_trader').click()
  await page.getByRole('button', { name: 'Monthly', exact: true }).click()
  await expect(page.getByTestId('signup-plan-sole_trader')).toHaveAttribute('aria-pressed', 'true')
  await expect(page.getByText(/Selected plan:.*Sole Trader/)).toContainText('£39')
})

test('web signup creates an account and continues to the selected plan', async ({ page }) => {
  test.skip(!process.env.TEST_API_BASE_URL, 'TEST_API_BASE_URL is required for live signup')

  await page.goto('/subscribe?plan=pro&interval=month&source=cost_calculator')
  await expect(page.getByRole('heading', { name: 'Sign in to subscribe' })).toBeVisible()
  await page.getByRole('button', { name: 'Create an account', exact: true }).click()
  await expect(page.getByTestId('signup-plan-pro')).toHaveAttribute('aria-pressed', 'true')
  await expect(page.getByRole('button', { name: 'Monthly', exact: true })).toHaveAttribute('aria-pressed', 'true')

  const suffix = `${Date.now()}-${Math.floor(Math.random() * 10000)}`
  await page.getByLabel('Full name').fill('Web Signup Owner')
  await page.getByLabel('Business name').fill(`Web Signup ${suffix}`)
  await page.getByLabel('Work email').fill(`web-signup-${suffix}@example.com`)
  await page.getByLabel('Phone (optional)').fill('07700900123')
  await page.getByLabel('Password', { exact: true }).fill('Secure-Passphrase-123')
  await page.getByRole('checkbox').check()
  await page.getByRole('button', { name: 'Create account and review plans' }).click()

  await expect(page.getByRole('heading', { name: /You’re on the Pro plan/ })).toBeVisible({ timeout: 30000 })
  await expect(page.getByText(/Your trial runs until/i)).toBeVisible()
  await expect(page.getByRole('button', { name: /Subscribe.*£59/ })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Manage subscription', exact: true })).toHaveCount(0)
})

test('duplicate web signup offers existing-account sign in', async ({ page, request }) => {
  test.skip(!process.env.TEST_API_BASE_URL, 'TEST_API_BASE_URL is required for live signup')
  const email = `existing-${Date.now()}@example.com`
  const created = await request.post(`${process.env.TEST_API_BASE_URL}/auth/signup`, {
    data: {
      business_name: `Existing ${Date.now()}`,
      full_name: 'Existing Owner',
      email,
      password: 'Secure-Passphrase-123',
      plan_key: 'pro',
      interval: 'month',
      terms_accepted: true,
    },
  })
  expect(created.status()).toBe(201)
  await page.goto('/subscribe')
  await page.getByRole('button', { name: 'Create an account', exact: true }).click()
  await page.getByLabel('Full name').fill('Existing Owner')
  await page.getByLabel('Business name').fill('Existing Business')
  await page.getByLabel('Work email').fill(email)
  await page.getByLabel('Password', { exact: true }).fill('Secure-Passphrase-123')
  await page.getByRole('checkbox').check()
  await page.getByTestId('signup-plan-pro').click()
  await page.getByRole('button', { name: 'Create account and review plans' }).click()

  await expect(page.getByRole('alert')).toContainText('An account with this email already exists', { timeout: 30000 })
  await expect(page.getByRole('button', { name: 'Sign in to the existing account' })).toBeVisible()
})

test('existing web account can sign in, retain its plan and sign out', async ({ page, request }) => {
  test.skip(!process.env.TEST_API_BASE_URL, 'TEST_API_BASE_URL is required for live signup')
  const suffix = `${Date.now()}-${Math.floor(Math.random() * 10000)}`
  const email = `existing-login-${suffix}@example.com`
  const created = await request.post(`${process.env.TEST_API_BASE_URL}/auth/signup`, {
    data: {
      business_name: `Existing Login ${suffix}`,
      full_name: 'Existing Login Owner',
      email,
      password: 'Secure-Passphrase-123',
      plan_key: 'team',
      interval: 'year',
      terms_accepted: true,
    },
  })
  expect(created.status()).toBe(201)

  await page.goto('/subscribe?interval=year')
  await page.getByLabel('Email', { exact: true }).fill(email)
  await page.getByLabel('Password', { exact: true }).fill('Secure-Passphrase-123')
  await page.getByRole('button', { name: 'Sign in', exact: true }).click()
  await expect(page.getByRole('heading', { name: /You’re on the Team plan/ })).toBeVisible()
  await expect(page.getByRole('button', { name: /Subscribe.*£1,190/ })).toBeVisible()

  await page.getByRole('button', { name: 'Not you? Sign out' }).click()
  await expect(page.getByRole('heading', { name: 'Sign in to subscribe' })).toBeVisible()
})


test('checkout defaults to annual and keeps monthly selectable', async ({ page }) => {
  await page.goto('/subscribe')
  await page.getByRole('button', { name: 'Create an account', exact: true }).click()
  await expect(page.getByRole('button', { name: 'Yearly', exact: true })).toHaveAttribute('aria-pressed', 'true')
  await page.getByRole('button', { name: 'Monthly', exact: true }).click()
  await expect(page.getByRole('button', { name: 'Monthly', exact: true })).toHaveAttribute('aria-pressed', 'true')
})
