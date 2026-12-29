import { expect, test } from '@playwright/test'

test('homepage makes supported A4, offline and accounting workflows concrete', async ({ page }) => {
  await page.goto('/')

  await expect(page).toHaveTitle(/AI quotes, A4 EICRs & invoicing/i)
  await expect(page.locator('meta[name="description"]')).toHaveAttribute(
    'content',
    /BS 7671:2018\+A4:2026 EICRs.*Xero or QuickBooks/i,
  )
  await expect(page.locator('#try-ai')).toContainText(/BS 7671:2018\+A4:2026 EICRs/)
  await expect(page.getByTestId('hero-compliance-copy')).toContainText(/every C1\/C2 finding/i)
  await expect(page.getByTestId('hero-compliance-copy')).toContainText(/You review and issue/i)
  await expect(page.getByTestId('hero-offline-copy')).toContainText(/basements and lofts/i)
  await expect(page.getByTestId('hero-offline-copy')).toContainText(/queue edits.*replay in order.*reconnect/i)
  await expect(page.getByTestId('hero-accounting-copy')).toContainText(/Xero \+ QuickBooks/)
  await expect(page.getByTestId('hero-accounting-copy')).toContainText(/contacts, invoices and payments/i)

  const pricing = page.locator('#pricing')
  await expect(pricing.getByTestId('pricing-tier-sole_trader')).toContainText(/Recent jobs offline \+ queued edits/)
  await expect(pricing.getByTestId('pricing-tier-sole_trader')).toContainText(/Xero & QuickBooks export/)
  await expect(pricing.getByTestId('pricing-tier-pro')).toContainText(/A4:2026 EICR drafts \+ remedial quotes/)
  await expect(page.locator('main')).not.toContainText(/\bEIC\b|Minor Works|fully offline/i)
})

test('help content describes current plans and the no-card trial', async ({ page }) => {
  await page.goto('/help/getting-started')
  await expect(page.getByRole('heading', { name: 'Plans and your free trial' })).toBeVisible()
  await expect(page.getByText(/14-day free trial/i).first()).toBeVisible()
  await expect(page.getByText(/£39\/month or £390\/year/i)).toBeVisible()
  await expect(page.getByText(/extend it to 30 days in total/i).first()).toBeVisible()
  await expect(page.getByText(/No paid subscription starts automatically/i).first()).toBeVisible()

  await page.goto('/help/faq')
  await expect(page.getByRole('heading', { name: 'What do plans cost?' })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'How does the free trial work?' })).toBeVisible()
  await expect(page.getByText(/No paid subscription starts automatically/i).first()).toBeVisible()
})

test('getting started uses current web signup and App Store delivery without beta wording', async ({ page }) => {
  await page.goto('/help/getting-started')
  await expect(page.getByRole('heading', { name: 'Getting started: create your account and set up your business' })).toBeVisible()
  await expect(page.getByText(/web signup and a native iPhone app/i)).toBeVisible()
  await expect(page.getByText(/confirmation email includes the App Store link/i)).toBeVisible()
  await expect(page.getByText(/Web signup creates your account before you open the app/i)).toBeVisible()
  await expect(page.locator('main')).not.toContainText(/beta|TestFlight|is an iPhone app/i)

  await page.goto('/help/faq')
  await expect(page.getByText(/Businesses can create an account and subscribe on the web/i)).toBeVisible()
  await expect(page.locator('main')).not.toContainText(/beta|TestFlight/i)
})

test('blog states scheduling and job tracking are available', async ({ page }) => {
  await page.goto('/blog/tradify-jobber-alternatives')
  await expect(page.getByText(/Scheduling and job tracking are available/i)).toBeVisible()
  await expect(page.getByText(/we (?:don’t|don't) yet do scheduling or job tracking/i)).toHaveCount(0)
})


test('fair use defines actions and gives Team a higher soft review point', async ({ page }) => {
  await page.goto('/fair-use')
  await expect(page.getByText(/One quote draft, photo\/drawing check, or customer chat exchange counts as one action/i)).toBeVisible()
  await expect(page.getByText(/500 actions for Sole Trader and Pro/i)).toBeVisible()
  await expect(page.getByText(/1,500 for Team/i)).toBeVisible()
  await expect(page.getByText(/not credits.*no hard stop/i)).toBeVisible()
  await expect(page.locator('main')).not.toContainText(/only exists to stop abuse|switch you off/i)
})

test('footer uses the exact Companies House entity and registered office', async ({ page }) => {
  await page.goto('/')
  const footer = page.locator('footer').filter({ hasText: 'My Trade Portal Limited' })
  await expect(footer).toContainText(/My Trade Portal Limited/)
  await expect(footer).toContainText(/Company no\. 17146051/)
  await expect(footer).toContainText(/3 Newhaven Close, Cheadle, United Kingdom, SK8 7GF/)
  await expect(footer).not.toContainText(/MyTradePortal Ltd/)
})
