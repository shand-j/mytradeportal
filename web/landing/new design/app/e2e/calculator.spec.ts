import { expect, test } from '@playwright/test'

test('calculator verifies the five-user Tradify worked example and carries the plan to subscribe', async ({ page }) => {
  await page.goto('/')
  const full = page.locator('#calculator')

  await expect(full.getByRole('heading', { name: 'Compare the whole monthly cost.' })).toBeVisible()
  await full.getByLabel('Number of users').fill('5')
  await full.getByLabel('Monthly card payments (£)').fill('15000')
  await full.getByLabel('Average invoice value (£)').fill('250')

  await expect(full.getByTestId('competitor-monthly-subscription')).toHaveText('£185.00')
  await expect(full.getByTestId('competitor-monthly-total')).toHaveText('£452.00')
  await expect(full.getByTestId('ours-monthly-total')).toHaveText('£296.00')
  await expect(full.getByTestId('calculator-saving')).toContainText('£156.00/mo')

  const cta = full.getByRole('link', { name: 'Start free trial', exact: true })
  await expect(cta).toHaveAttribute('href', /plan=pro/)
  await expect(cta).toHaveAttribute('href', /users=5/)
  await expect(cta).toHaveAttribute('href', /volume=15000/)
  await expect(cta).toHaveAttribute('href', /source=cost_calculator/)

  await page.reload()
  await expect(full.getByLabel('Number of users')).toHaveValue('5')
  await expect(full.getByLabel('Monthly card payments (£)')).toHaveValue('15000')
  await expect(full.getByLabel('Average invoice value (£)')).toHaveValue('250')
})

test('calculator applies seat limits, ServiceM8 job tiers, and honest fee exclusions', async ({ page }) => {
  await page.goto('/?platform=tradify&users=6&volume=10000&invoice=250&jobs=100')
  const full = page.locator('#calculator')
  await expect(full.getByRole('heading', { name: 'Team for 6 users' })).toBeVisible()
  await expect(full.getByRole('link', { name: 'Start free trial', exact: true })).toHaveAttribute('href', /plan=team/)

  await full.getByLabel('Current platform').selectOption('powered_now')
  await expect(full.getByLabel('Their plan')).toHaveValue('professional')
  await expect(full.getByTestId('competitor-monthly-subscription')).toHaveText('£192.00')
  await expect(full.getByText(/no comparable published Powered Now rate was verified/i)).toBeVisible()

  await full.getByLabel('Current platform').selectOption('servicem8')
  await full.getByLabel('New jobs each month').fill('200')
  await expect(full.getByLabel('Their plan')).toHaveValue('premium')
  await expect(full.getByTestId('competitor-monthly-subscription')).toHaveText('£119.00')
})

test('calculator has a usable no-JavaScript fallback', async ({ browser }) => {
  const context = await browser.newContext({ javaScriptEnabled: false })
  const page = await context.newPage()
  await page.goto('/')
  await expect(page.locator('noscript p')).toContainText('JavaScript is needed for the interactive comparison.')
  await expect(page.getByRole('link', { name: 'view plans and start a free trial' })).toHaveAttribute('href', '/subscribe')
  await context.close()
})

test('hero rotates to the price comparison and supports manual selection', async ({ page }) => {
  await page.goto('/')

  await expect(page.getByTestId('hero-demo-panel')).toBeVisible()
  await expect(page.getByTestId('compact-calculator-hero')).toBeVisible({ timeout: 12000 })

  const calculator = page.getByTestId('compact-calculator-hero')
  await calculator.getByLabel('Users').fill('5')
  await calculator.getByLabel('Monthly card payments').fill('15000')
  await expect(calculator.getByTestId('compact-hero-competitor-total')).toHaveText('£452.00')
  await expect(calculator.getByTestId('compact-hero-ours-total')).toHaveText('£296.00')
  await expect(calculator.getByTestId('compact-hero-saving')).toContainText('£156.00/mo')
  await expect(calculator.getByRole('link', { name: 'Start free trial' })).toHaveAttribute('href', /plan=pro/)

  await page.getByTestId('hero-show-demo').click()
  await expect(page.getByTestId('hero-demo-panel')).toBeVisible()
  await expect(page.getByTestId('compact-calculator-hero')).toHaveCount(0)
})

test('pricing comparison works at mobile width without horizontal page overflow', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await page.goto('/#pricing')

  const calculator = page.getByTestId('compact-calculator-pricing')
  await expect(calculator).toBeVisible()
  await calculator.getByLabel('Users').fill('5')
  await calculator.getByLabel('Monthly card payments').fill('15000')
  await expect(calculator.getByTestId('compact-pricing-saving')).toContainText('£156.00/mo')
  await expect(calculator.getByRole('link', { name: 'Full breakdown' })).toHaveAttribute('href', /#calculator$/)

  const dimensions = await page.evaluate(() => ({
    contentWidth: document.documentElement.scrollWidth,
    viewportWidth: window.innerWidth,
  }))
  expect(dimensions.contentWidth).toBeLessThanOrEqual(dimensions.viewportWidth)

  await expect(page.getByTestId('hero-demo-panel')).toBeVisible()
})


test('offline comparison claims only recent jobs and queued edits', async ({ page }) => {
  await page.goto('/#calculator')

  const row = page.getByRole('row', { name: /Offline mode/ })
  await expect(row).toContainText('Partial')
  await expect(row).toContainText('recent-job viewing and queued job edits')
  await expect(row).toContainText('AI, payments and uploads require a connection')
})


test('certificate comparison is limited to reviewed AI-assisted EICR drafts', async ({ page }) => {
  await page.goto('/#calculator')

  const row = page.getByRole('row', { name: /Certificates/ })
  await expect(row).toContainText('Partial')
  await expect(row).toContainText('AI-assisted EICR drafts and C1/C2 remedial quotes')
  await expect(row).toContainText('competent electrician must review and issue')
  await expect(row).toContainText('Other certificate types are not included')
})
