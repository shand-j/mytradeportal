import { expect, test } from '@playwright/test'

test('calculator verifies the five-user Tradify worked example and carries the plan to subscribe', async ({ page }) => {
  await page.goto('/')

  await expect(page.getByRole('heading', { name: 'Compare the whole monthly cost.' })).toBeVisible()
  await page.getByLabel('Number of users').fill('5')
  await page.getByLabel('Monthly card payments (£)').fill('15000')
  await page.getByLabel('Average invoice value (£)').fill('250')

  await expect(page.getByTestId('competitor-monthly-subscription')).toHaveText('£185.00')
  await expect(page.getByTestId('competitor-monthly-total')).toHaveText('£452.00')
  await expect(page.getByTestId('ours-monthly-total')).toHaveText('£296.00')
  await expect(page.getByTestId('calculator-saving')).toContainText('£156.00/mo')

  const cta = page.getByRole('link', { name: 'Start free trial', exact: true })
  await expect(cta).toHaveAttribute('href', /plan=pro/)
  await expect(cta).toHaveAttribute('href', /users=5/)
  await expect(cta).toHaveAttribute('href', /volume=15000/)
  await expect(cta).toHaveAttribute('href', /source=cost_calculator/)

  await page.reload()
  await expect(page.getByLabel('Number of users')).toHaveValue('5')
  await expect(page.getByLabel('Monthly card payments (£)')).toHaveValue('15000')
  await expect(page.getByLabel('Average invoice value (£)')).toHaveValue('250')
})

test('calculator applies seat limits, ServiceM8 job tiers, and honest fee exclusions', async ({ page }) => {
  await page.goto('/?platform=tradify&users=6&volume=10000&invoice=250&jobs=100')
  await expect(page.getByRole('heading', { name: 'Team for 6 users' })).toBeVisible()
  await expect(page.getByRole('link', { name: 'Start free trial', exact: true })).toHaveAttribute('href', /plan=team/)

  await page.getByLabel('Current platform').selectOption('powered_now')
  await expect(page.getByLabel('Their plan')).toHaveValue('professional')
  await expect(page.getByTestId('competitor-monthly-subscription')).toHaveText('£192.00')
  await expect(page.getByText(/no comparable published Powered Now rate was verified/i)).toBeVisible()

  await page.getByLabel('Current platform').selectOption('servicem8')
  await page.getByLabel('New jobs each month').fill('200')
  await expect(page.getByLabel('Their plan')).toHaveValue('premium')
  await expect(page.getByTestId('competitor-monthly-subscription')).toHaveText('£119.00')
})

test('calculator has a usable no-JavaScript fallback', async ({ browser }) => {
  const context = await browser.newContext({ javaScriptEnabled: false })
  const page = await context.newPage()
  await page.goto('/')
  await expect(page.locator('noscript p')).toContainText('JavaScript is needed for the interactive comparison.')
  await expect(page.getByRole('link', { name: 'view plans and start a free trial' })).toHaveAttribute('href', '/subscribe')
  await context.close()
})
