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
  await expect(full.getByTestId('ours-monthly-total')).toHaveText('£341.00')
  await expect(full.getByTestId('calculator-saving')).toContainText('£111.00/mo')
  await expect(full.getByText(/Our card rate at this volume: 1\.8% \+ 20p/)).toBeVisible()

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

test('calculator shows the honest sole-trader gap at the default Tradify comparison', async ({ page }) => {
  await page.goto('/')
  const full = page.locator('#calculator')

  // Defaults: Tradify Pro, 1 user, £5,000/mo, £250 average invoice.
  await expect(full.getByLabel('Number of users')).toHaveValue('1')
  await expect(full.getByLabel('Monthly card payments (£)')).toHaveValue('5000')
  await expect(full.getByTestId('competitor-monthly-total')).toHaveText('£126.00')
  await expect(full.getByTestId('ours-monthly-total')).toHaveText('£143.00')
  await expect(full.getByTestId('calculator-saving')).toContainText('£17.00/mo')
  await expect(full.getByTestId('calculator-saving')).toContainText('more with My Trade Portal')
  await expect(full.getByText(/Our card rate at this volume: 2\.0% \+ 20p/)).toBeVisible()
  await expect(full.getByText(/drops to 1\.8% \+ 20p at £15,000\/mo/)).toBeVisible()
})

test('calculator reconciles the remaining #478 worked examples', async ({ page }) => {
  await page.goto('/')
  const full = page.locator('#calculator')
  const users = full.getByLabel('Number of users')
  const volume = full.getByLabel('Monthly card payments (£)')

  // 3 users / £10k: us £267.00 (incl. 20p x 40 txns) vs Tradify £289.00.
  await users.fill('3')
  await volume.fill('10000')
  await expect(full.getByTestId('ours-monthly-total')).toHaveText('£267.00')
  await expect(full.getByTestId('competitor-monthly-total')).toHaveText('£289.00')

  // 10 users / £50k: us £1,009.00 vs Tradify £1,260.00.
  await users.fill('10')
  await volume.fill('50000')
  await expect(full.getByTestId('ours-monthly-total')).toHaveText('£1,009.00')
  await expect(full.getByTestId('competitor-monthly-total')).toHaveText('£1,260.00')

  // 15 users / £80k: us £1,543.00 vs Tradify £1,979.00.
  await users.fill('15')
  await volume.fill('80000')
  await expect(full.getByTestId('ours-monthly-total')).toHaveText('£1,543.00')
  await expect(full.getByTestId('competitor-monthly-total')).toHaveText('£1,979.00')
  await expect(full.getByText(/top tier reached/)).toBeVisible()

  // Sole trader / £3k: honest gap, us £107.40 vs Tradify £90.40.
  await users.fill('1')
  await volume.fill('3000')
  await expect(full.getByTestId('ours-monthly-total')).toHaveText('£107.40')
  await expect(full.getByTestId('competitor-monthly-total')).toHaveText('£90.40')
  await expect(full.getByTestId('calculator-saving')).toContainText('more with My Trade Portal')
})

test('calculator Klarna BNPL share defaults to 0%, applies only at £1,000+ invoices, and excludes BNPL volume from the card tier', async ({ page }) => {
  await page.goto('/')
  const full = page.locator('#calculator')
  const bnpl = full.getByLabel('Klarna BNPL share of card volume (%)')
  const invoice = full.getByLabel('Average invoice value (£)')

  await expect(bnpl).toHaveValue('0')

  // Below the £1,000 BNPL floor the share is ignored.
  await full.getByLabel('Number of users').fill('5')
  await full.getByLabel('Monthly card payments (£)').fill('15000')
  await invoice.fill('800')
  await bnpl.fill('20')
  await expect(full.getByTestId('ours-monthly-total')).toHaveText('£332.75')
  await expect(full.getByText(/BNPL is only available on invoices of £1,000 or more/)).toBeVisible()

  // At a £1,250 average invoice, 20% BNPL volume (£3,000) is charged at
  // 5.49% + 35p and the remaining £12,000 sets the 2.0% card tier.
  await invoice.fill('1250')
  await expect(full.getByTestId('ours-monthly-total')).toHaveText('£466.46')
  await expect(full.getByRole('row', { name: /of which BNPL \(Klarna\)/ })).toContainText('£165.54')
  await expect(full.getByText(/Our card rate at this volume: 2\.0% \+ 20p/)).toBeVisible()
})

test('calculator Clearpay BNPL uses its own fee and excludes BNPL volume from the card tier', async ({ page }) => {
  await page.goto('/')
  const full = page.locator('#calculator')
  const clearpay = full.getByLabel('Clearpay BNPL share of card volume (%)')
  const invoice = full.getByLabel('Average invoice value (£)')

  await full.getByLabel('Number of users').fill('5')
  await full.getByLabel('Monthly card payments (£)').fill('15000')
  await invoice.fill('1250')
  await clearpay.fill('10')

  // 10% Clearpay volume (£1,500) at 6.50% + 30p; remaining £13,500 at 2.0% + 20p.
  await expect(full.getByTestId('ours-monthly-total')).toHaveText('£429.02')
  await expect(full.getByRole('row', { name: /of which BNPL \(Clearpay\)/ })).toContainText('£97.86')
  await expect(full.getByText(/Our card rate at this volume: 2\.0% \+ 20p/)).toBeVisible()
})

test('calculator combines Klarna and Clearpay BNPL volumes and excludes the total from the card tier', async ({ page }) => {
  await page.goto('/')
  const full = page.locator('#calculator')

  await full.getByLabel('Number of users').fill('5')
  await full.getByLabel('Monthly card payments (£)').fill('15000')
  await full.getByLabel('Average invoice value (£)').fill('1250')
  await full.getByLabel('Klarna BNPL share of card volume (%)').fill('20')
  await full.getByLabel('Clearpay BNPL share of card volume (%)').fill('10')

  // £4,500 total BNPL volume; remaining £10,500 at 2.0% + 20p.
  await expect(full.getByTestId('ours-monthly-total')).toHaveText('£534.08')
  await expect(full.getByRole('row', { name: /of which BNPL \(Klarna\)/ })).toContainText('£165.54')
  await expect(full.getByRole('row', { name: /of which BNPL \(Clearpay\)/ })).toContainText('£97.86')
})

test('calculator applies seat limits, ServiceM8 job tiers, and honest fee exclusions', async ({ page }) => {
  await page.goto('/?platform=tradify&users=6&volume=10000&invoice=250&jobs=100')
  const full = page.locator('#calculator')
  await expect(full.getByRole('heading', { name: 'Team for 6 users' })).toBeVisible()
  await expect(full.getByRole('link', { name: 'Start free trial', exact: true })).toHaveAttribute('href', /plan=team/)
  await expect(full.getByTestId('ours-monthly-total')).toHaveText('£327.00')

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
  await expect(calculator.getByTestId('compact-hero-ours-total')).toHaveText('£341.00')
  await expect(calculator.getByTestId('compact-hero-saving')).toContainText('£111.00/mo')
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
  await expect(calculator.getByTestId('compact-pricing-saving')).toContainText('£111.00/mo')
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
