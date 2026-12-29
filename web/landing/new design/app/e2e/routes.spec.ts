import { expect, test, type Locator, type Page } from '@playwright/test'

test('GA pricing surface offers current plans without unavailable feature claims', async ({ page }) => {
  await page.goto('/')

  const pricing = page.locator('#pricing')
  await expect(pricing).toBeVisible()
  await expect(pricing).toContainText(/14-day free trial/i)
  await expect(pricing).toContainText(/no card required/i)
  await expect(pricing).toContainText(/£390/i)
  await expect(pricing).toContainText(/£590/i)
  await expect(pricing).toContainText(/£1,190/i)
  await expect(pricing).toContainText(/no VAT charged/i)
  await expect(pricing).toContainText(/extend it to 30 days in total/i)
  await expect(pricing.getByTestId('annual-plan-saving')).toContainText(/two months free/i)
  await expect(pricing.getByTestId('annual-plan-saving')).toContainText(/pay for 10 months.*for 12/i)
  const switching = pricing.getByTestId('switching-offer')
  await expect(switching).toContainText(/free weekend data import/i)
  await expect(switching).toContainText(/clients, job history and price lists/i)
  await expect(switching).toContainText(/map and check the import with you/i)
  await expect(switching.getByRole('link', { name: 'Choose an annual plan' })).toHaveAttribute(
    'href',
    '/subscribe?interval=year&source=switching',
  )
  await expect(switching.getByRole('link', { name: 'Book your free weekend import' })).toHaveAttribute(
    'href',
    /^mailto:compliance@mytradeportal\.co\.uk/,
  )
  await expect(pricing.getByRole('link', { name: 'Choose Sole Trader yearly', exact: true })).toHaveAttribute(
    'href',
    '/subscribe?plan=sole_trader&interval=year',
  )
  await expect(pricing.getByRole('link', { name: 'Choose Pro yearly', exact: true })).toHaveAttribute(
    'href',
    '/subscribe?plan=pro&interval=year',
  )
  await pricing.getByRole('button', { name: 'Monthly', exact: true }).click()
  await expect(pricing).toContainText(/£39/i)
  await expect(pricing).toContainText(/£59/i)
  await expect(pricing).toContainText(/£119/i)
  for (const link of await page.getByRole('link', { name: /^Get the app/ }).all()) {
    await expect(link).toHaveAttribute('href', '/subscribe')
    await expect(link).not.toHaveAttribute('target', '_blank')
  }

  await expect(pricing).toContainText(/A4:2026 EICR drafts \+ remedial quotes/i)
  await expect(pricing).not.toContainText(/automatic compliance|auto-issue|all certificate types/i)
  await expect(pricing).not.toContainText(/Deposits|partial payments/i)
  await expect(pricing).not.toContainText(/Offline mode|offline operation/i)
  for (const plan of ['sole_trader', 'pro', 'team']) {
    await expect(pricing.getByTestId(`pricing-tier-${plan}`)).not.toContainText(/£25|£69|£250|£690|per user/i)
  }
  await expect(pricing).not.toContainText(/beta|TestFlight|future launch/i)
})

test('unknown marketing routes show an accessible branded not-found page', async ({ page }) => {
  await page.goto('/this-page-does-not-exist')

  await expect(page).toHaveTitle(/page not found/i)
  await expect(page.getByRole('heading', { level: 1, name: "That page isn't here" })).toBeVisible()
  await expect(page.getByText('404 · Page not found')).toBeVisible()
  await expect(page.getByRole('link', { name: 'Back to home' })).toHaveAttribute('href', '/')
  await expect(page.getByRole('link', { name: 'Read the blog' })).toHaveAttribute('href', '/blog')
  await expect(page.getByRole('link', { name: 'Help & guides' })).toHaveAttribute('href', '/help')
})

const validMarketingPaths = [
  '/',
  '/terms',
  '/privacy',
  '/reset-password',
  '/accept-invite',
  '/subscribe',
  '/quote/route-test-token',
  '/invoice/route-test-token',
  '/pay/route-test-token',
  '/fair-use',
  '/payments/stripe-bounce',
  '/payments/dashboard',
  '/blog',
  '/blog/route-test-post',
  '/help',
  '/help/route-test-guide',
  '/account-deletion',
]

for (const path of validMarketingPaths) {
  test(`valid marketing route is not caught by the not-found route: ${path}`, async ({ page }) => {
    await page.route(/\/public\/(quote|invoice)\/[^/?]+(?:\?.*)?$/, (route) =>
      route.fulfill({
        status: 404,
        contentType: 'application/json',
        body: JSON.stringify({ detail: 'Not found' }),
      }),
    )

    await page.goto(path, { waitUntil: 'domcontentloaded' })

    await expect(page.locator('main')).toBeVisible()
    await expect(
      page.getByRole('heading', { level: 1, name: "That page isn't here" }),
    ).toHaveCount(0)
    await expect(page).toHaveURL(new RegExp(`${path.replaceAll('/', '\\/')}$`))
  })
}

async function expectFullyInViewport(
  page: Page,
  locator: Locator,
) {
  await expect(locator).toBeVisible()
  const box = await locator.boundingBox()
  const viewport = page.viewportSize()
  expect(box).not.toBeNull()
  expect(viewport).not.toBeNull()
  if (!box || !viewport) return
  expect(box.x).toBeGreaterThanOrEqual(-1)
  expect(box.y).toBeGreaterThanOrEqual(-1)
  expect(box.x + box.width).toBeLessThanOrEqual(viewport.width + 1)
  expect(box.y + box.height).toBeLessThanOrEqual(viewport.height + 1)
}

async function expectSingleLine(locator: Locator) {
  const wrapped = await locator.evaluate((el) => {
    // Measure the text itself, not the padded box. A single line of text
    // produces one client rect; wrapping produces two or more.
    const range = document.createRange()
    range.selectNodeContents(el)
    return range.getClientRects().length > 1
  })
  expect(wrapped).toBe(false)
}

const responsiveNavCases = [
  { label: 'desktop', viewport: { width: 1440, height: 900 }, expectsPrimaryNav: true },
  { label: 'tablet', viewport: { width: 768, height: 1024 }, expectsPrimaryNav: false },
  { label: 'mobile', viewport: { width: 390, height: 844 }, expectsPrimaryNav: false },
]

for (const { label, viewport, expectsPrimaryNav } of responsiveNavCases) {
  test(`marketing nav is fully usable at ${label} viewport`, async ({ page }) => {
    await page.setViewportSize(viewport)
    await page.goto('/')

    const header = page.locator('header')
    const primaryNav = header.getByRole('navigation', { name: 'Primary' })
    const menuButton = header.getByRole('button', { name: /open menu/i })
    const ctaDesktop = header.getByRole('link', { name: 'Get the app', exact: true })

    if (expectsPrimaryNav) {
      await expect(primaryNav).toBeVisible()
      await expect(menuButton).toBeHidden()
      await expectFullyInViewport(page, ctaDesktop)

      for (const name of ['Try it', 'The tour', 'How it works', 'Pricing', 'AI checks', 'Blog']) {
        const link = primaryNav.getByRole('link', { name, exact: true })
        await expectFullyInViewport(page, link)
        await expectSingleLine(link)
      }
      await expectSingleLine(ctaDesktop)
      return
    }

    await expect(primaryNav).toBeHidden()
    await expect(menuButton).toBeVisible()
    await expectFullyInViewport(page, menuButton)
    await menuButton.click()

    const mobileNav = header.getByRole('navigation', { name: 'Mobile' })
    await expect(mobileNav).toBeVisible()
    await expectFullyInViewport(page, mobileNav)

    for (const name of ['Try it', 'The tour', 'How it works', 'Pricing', 'AI checks', 'Blog']) {
      await expectFullyInViewport(page, mobileNav.getByRole('link', { name, exact: true }))
    }
    await expectFullyInViewport(page, mobileNav.getByRole('link', { name: 'Get the app', exact: true }))
  })
}

const footerSectionLinks = [
  { name: 'The tour', hash: 'features' },
  { name: 'Pricing', hash: 'pricing' },
  { name: 'AI checks', hash: 'ai-review' },
] as const

for (const path of ['/', '/blog', '/blog/ai-in-the-trades', '/help/getting-started']) {
  test(`footer home-section links work from ${path}`, async ({ page }) => {
    for (const link of footerSectionLinks) {
      await page.goto(path, { waitUntil: 'domcontentloaded' })
      const footerLink = page.locator('footer').getByRole('link', { name: link.name, exact: true })
      await expect(footerLink).toHaveAttribute(
        'href',
        path === '/' ? `#${link.hash}` : `/#${link.hash}`,
      )
      await footerLink.click()

      await expect(page).toHaveURL(new RegExp(`/#${link.hash}$`))
      await expect(page.locator(`#${link.hash}`)).toBeInViewport()
      await expect(page.context().pages()).toHaveLength(1)
    }
  })
}

test('home ignores an unknown CSS-invalid hash without a page error', async ({ page }) => {
  const errors: string[] = []
  page.on('pageerror', (error) => errors.push(error.message))

  await page.goto('/#123.not-a-valid-css-id')

  await expect(page.locator('main')).toBeVisible()
  expect(errors).toEqual([])
})
