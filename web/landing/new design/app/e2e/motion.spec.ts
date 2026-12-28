import { expect, test, type Page } from '@playwright/test'

async function centreTourStop(page: Page, index: number) {
  await page.locator(`[data-tour-stop="${index}"]`).evaluate((element) => {
    const rect = element.getBoundingClientRect()
    window.scrollTo(0, rect.top + window.scrollY + rect.height / 2 - window.innerHeight / 2)
  })
}

test('desktop tour keeps one phone frame in view and transitions screens with the descriptions', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 })
  await page.emulateMedia({ reducedMotion: 'no-preference' })
  await page.goto('/#features')

  const phone = page.locator('[data-tour-phone]')
  await expect(phone).toBeVisible()
  await expect(page.locator('[data-tour-frame]')).toHaveCSS('border-width', '0px')
  await expect(page.locator('[data-tour-frame]')).toHaveCSS('background-color', 'rgba(0, 0, 0, 0)')
  await centreTourStop(page, 1)
  await expect(page.locator('[data-tour-stop="1"]')).toHaveAttribute('data-active', 'true')
  await expect(page.locator('[data-tour-image="1"]')).toHaveCSS('opacity', '1')
  await expect.poll(async () => Math.round((await phone.boundingBox())?.y ?? 0)).toBe(96)
  const initialPhoneBox = await phone.boundingBox()

  await centreTourStop(page, 3)
  await expect(page.locator('[data-tour-stop="3"]')).toHaveAttribute('data-active', 'true')
  await expect(page.locator('[data-tour-image="3"]')).toHaveCSS('opacity', '1')
  await expect(page.locator('[data-tour-image="1"]')).toHaveCSS('opacity', '0')
  await expect(phone.getByText('Tour 04 / 06', { exact: true })).toBeVisible()

  const scrolledPhoneBox = await phone.boundingBox()
  expect(initialPhoneBox).not.toBeNull()
  expect(scrolledPhoneBox).not.toBeNull()
  expect(Math.abs((initialPhoneBox?.y ?? 0) - (scrolledPhoneBox?.y ?? 0))).toBeLessThanOrEqual(1)

  await page.getByRole('button', { name: 'Show tour 5: Every lead in one place' }).click()
  await expect(page.locator('[data-tour-stop="4"]')).toHaveAttribute('data-active', 'true')
  await expect(page.locator('[data-tour-image="4"]')).toHaveCSS('opacity', '1')
})

test('reduced motion uses immediate screen changes', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await page.goto('/#features')

  await centreTourStop(page, 1)
  const image = page.locator('[data-tour-image="1"]')
  await expect(image).toHaveCSS('opacity', '1')
  expect(await image.evaluate((element) => getComputedStyle(element).transitionProperty)).toBe('none')
})

test('mobile tour uses a stacked layout without horizontal overflow', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto('/#features')

  await expect(page.locator('[data-tour-scroller]')).toBeHidden()
  await expect(page.locator('[data-tour-mobile]')).toBeVisible()
  await expect(page.locator('[data-tour-mobile] img')).toHaveCount(6)
  await expect(page.locator('[data-tour-mobile-frame]').first()).toHaveCSS('border-width', '0px')
  await expect(page.locator('[data-tour-mobile-frame]').first()).toHaveCSS('background-color', 'rgba(0, 0, 0, 0)')

  const dimensions = await page.evaluate(() => ({
    contentWidth: document.documentElement.scrollWidth,
    viewportWidth: window.innerWidth,
  }))
  expect(dimensions.contentWidth).toBeLessThanOrEqual(dimensions.viewportWidth)
})
