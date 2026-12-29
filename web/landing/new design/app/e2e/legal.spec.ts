import { expect, test } from "@playwright/test";

test("approved legal routes publish Terms, DPA, Privacy and the sub-processor register", async ({ page }) => {
  await page.goto("/terms");
  await expect(page.getByRole("heading", { name: "Terms & Conditions", exact: true })).toBeVisible();
  await expect(page.getByText(/Business use only/)).toBeVisible();
  await expect(page.getByText(/3 Newhaven Close, Cheadle, United Kingdom, SK8 7GF/).first()).toBeVisible();
  await expect(page.getByText(/at least 30 days before renewal/)).toBeVisible();
  await expect(page.getByText(/14-day trial with all features of its selected plan/)).toBeVisible();
  await expect(page.getByText(/30 days in total from the original trial start/)).toBeVisible();
  await expect(page.getByText(/no VAT is charged/i).first()).toBeVisible();

  await page.goto("/dpa");
  await expect(page.getByRole("heading", { name: "Data Processing Agreement", exact: true })).toBeVisible();
  await expect(page.getByText(/Article 28 UK GDPR/)).toBeVisible();
  await expect(page.getByText(/Moonshot AI PTE. LTD./).first()).toBeVisible();
  await expect(page.getByText(/at least 30 days' advance notice/)).toBeVisible();

  await page.goto("/privacy");
  await expect(page.getByRole("heading", { name: "Privacy Notice", exact: true })).toBeVisible();
  await expect(page.getByText(/kieran@mytradeportal.co.uk/)).toBeVisible();
  await expect(page.getByText(/not used to train, fine-tune or improve/)).toBeVisible();
  await expect(page.getByText(/6 years from the end of the relevant financial year/)).toBeVisible();

  await page.goto("/subprocessors");
  await expect(page.getByRole("heading", { name: "Sub-processor Register", exact: true })).toBeVisible();
  await expect(page.getByText(/The SMS Works Ltd/).first()).toBeVisible();
  await expect(page.getByText(/Railway Corporation/).first()).toBeVisible();
  await expect(page.getByText(/at least 30 days' advance notice/)).toBeVisible();

  await page.goto("/account-deletion");
  await expect(page.getByRole("heading", { name: "Account deletion", exact: true })).toBeVisible();
  await expect(page.getByText(/Settings → Account → Delete account/)).toBeVisible();
  await expect(page.getByRole("link", { name: "compliance@mytradeportal.co.uk" }).first()).toBeVisible();
  await expect(page.getByText(/6 years/).first()).toBeVisible();

  await page.goto("/");
  await expect(page.locator("footer").getByRole("link", { name: "DPA", exact: true })).toHaveAttribute("href", "/dpa");
  await expect(page.locator("footer").getByRole("link", { name: "Sub-processors", exact: true })).toHaveAttribute("href", "/subprocessors");
  await expect(page.locator("footer").getByRole("link", { name: "Account deletion", exact: true })).toHaveAttribute("href", "/account-deletion");
});

test("signup links to every legal document and the sub-processor register", async ({ page }) => {
  await page.goto("/subscribe");
  await page.getByRole("button", { name: "Create an account" }).click();
  await expect(page.getByRole("link", { name: "Terms & Conditions" })).toHaveAttribute("href", "/terms");
  await expect(page.getByRole("link", { name: "Data Processing Agreement" })).toHaveAttribute("href", "/dpa");
  await expect(page.getByRole("link", { name: "Privacy Notice" })).toHaveAttribute("href", "/privacy");
  await expect(page.getByRole("link", { name: "sub-processor register" })).toHaveAttribute("href", "/subprocessors");
});

test("tenant portal legal routes stay in portal mode", async ({ page }) => {
  const portalSlug = process.env.TEST_PORTAL_SLUG ?? "demo";
  for (const [path, heading] of [
    ["/terms", "Terms & Conditions"],
    ["/privacy", "Privacy Notice"],
    ["/dpa", "Data Processing Agreement"],
    ["/subprocessors", "Sub-processor Register"],
    ["/account-deletion", "Account deletion"],
  ]) {
    await page.goto(`${path}?slug=${portalSlug}`);
    await expect(page.getByRole("heading", { name: heading, exact: true })).toBeVisible();
  }
});

test("legal tables stay within the mobile page viewport", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  for (const path of ["/dpa", "/privacy", "/subprocessors"]) {
    await page.goto(path);
    const dimensions = await page.evaluate(() => ({
      contentWidth: document.documentElement.scrollWidth,
      viewportWidth: window.innerWidth,
    }));
    expect(dimensions.contentWidth).toBeLessThanOrEqual(dimensions.viewportWidth);
  }
});

test("unapproved consumer terms are not publicly routable", async ({ page }) => {
  await page.goto("/consumer-terms");
  await expect(page.getByRole("heading", { name: "That page isn't here" })).toBeVisible();
});
