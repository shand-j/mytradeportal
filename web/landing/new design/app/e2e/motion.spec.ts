import { expect, test } from '@playwright/test'

const tourImages = '[data-tour-parallax][data-speed="0.025"]'
const tourCopy = '[data-tour-parallax][data-speed="-0.012"]'

test('tour images move with desktop scrolling without moving beyond their clamp', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 })
  await page.emulateMedia({ reducedMotion: 'no-preference' })
  await page.goto('/')

  const firstImage = page.locator(tourImages).first()
  await firstImage.scrollIntoViewIfNeeded()
  await expect(firstImage).toBeVisible()
  const before = await firstImage.evaluate((element) => (element as HTMLElement).style.transform)

  await page.locator(tourImages).nth(2).scrollIntoViewIfNeeded()
  await expect.poll(() => firstImage.evaluate((element) => (element as HTMLElement).style.transform)).not.toBe(before)

  const offset = await firstImage.evaluate((element) => (
    new DOMMatrixReadOnly(getComputedStyle(element).transform).m42
  ))
  expect(Number.isFinite(offset)).toBe(true)
  expect(Math.abs(offset)).toBeLessThanOrEqual(28)
})

test('reduced motion keeps the tour static', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await page.goto('/#features')
  const elements = page.locator('[data-tour-parallax]')
  await expect(elements.first()).toBeVisible()

  await page.locator(tourImages).nth(2).scrollIntoViewIfNeeded()
  const transforms = await elements.evaluateAll((nodes) => nodes.map((node) => (node as HTMLElement).style.transform))
  expect(transforms.every((transform) => transform === '')).toBe(true)
})

test('mobile tour uses restrained image movement and static copy without overflow', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await page.emulateMedia({ reducedMotion: 'no-preference' })
  await page.goto('/#features')

  const firstImage = page.locator(tourImages).first()
  await expect(firstImage).toBeVisible()
  await expect.poll(() => firstImage.evaluate((element) => (element as HTMLElement).style.transform)).not.toBe('')
  const copyTransforms = await page.locator(tourCopy).evaluateAll((nodes) => nodes.map((node) => (node as HTMLElement).style.transform))
  expect(copyTransforms.every((transform) => transform === '')).toBe(true)

  const dimensions = await page.evaluate(() => ({
    contentWidth: document.documentElement.scrollWidth,
    viewportWidth: window.innerWidth,
  }))
  expect(dimensions.contentWidth).toBeLessThanOrEqual(dimensions.viewportWidth)
})
