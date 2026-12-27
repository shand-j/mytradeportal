import { expect, test } from '@playwright/test'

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

test('blog states scheduling and job tracking are available', async ({ page }) => {
  await page.goto('/blog/tradify-jobber-alternatives')
  await expect(page.getByText(/Scheduling and job tracking are available/i)).toBeVisible()
  await expect(page.getByText(/we (?:don’t|don't) yet do scheduling or job tracking/i)).toHaveCount(0)
})
