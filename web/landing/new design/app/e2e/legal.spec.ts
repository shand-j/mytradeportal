import { expect, test } from "@playwright/test";

test("legal routes render and expose policy links", async ({ page }) => {
  await page.goto("/terms");
  await expect(page.getByRole("heading", { name: "Business Subscription Terms (B2B)" })).toBeVisible();
  await expect(page.getByRole("navigation", { name: "Legal documents" }).getByRole("link", { name: "Fair use" })).toHaveAttribute(
    "href",
    "/fair-use",
  );
  await expect(page.getByRole("navigation", { name: "Legal documents" }).getByRole("link", { name: "Privacy & cookies" })).toBeVisible();
  await expect(page.getByText(/14-day free trial/).first()).toBeVisible();
  await expect(page.getByText(/no card required/).first()).toBeVisible();

  await page.goto("/privacy");
  await expect(page.getByRole("heading", { name: "Privacy & Cookie Notice" })).toBeVisible();
  await expect(page.getByRole("navigation", { name: "Legal documents" }).getByRole("link", { name: "Business terms" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "12. Automated decision-making and AI" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "4.5 Under-18s" })).toBeVisible();
  await expect(page.getByText(/company number/).first()).toContainText("[COMPANY_NUMBER]");

  await page.goto("/dpa");
  await expect(page.getByRole("heading", { name: "Data Processing Agreement (UK GDPR Article 28)" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Schedule 2 — Technical and Organisational Measures (Summary)" })).toBeVisible();

  await page.goto("/consumer-terms");
  await expect(page.getByRole("heading", { name: "Terms of Use — MyTradePortal Customer Portal" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "3. AI-assisted quotes — what you should know" })).toBeVisible();

  await page.goto("/fair-use");
  await expect(page.getByRole("heading", { name: "Fair-use policy" })).toBeVisible();
  await expect(page.getByText(/around 500 AI actions a month/i)).toBeVisible();
  await expect(page.getByText(/always talk to you before limiting anything/i)).toBeVisible();
  await expect(page.getByText(/never a hard block without a human reviewing/i)).toBeVisible();

  await page.goto("/");
  await expect(page.locator("#pricing").getByRole("link", { name: "fair-use policy" })).toHaveAttribute(
    "href",
    "/fair-use",
  );
  await expect(page.locator("footer").getByRole("link", { name: "Fair use" })).toHaveAttribute(
    "href",
    "/fair-use",
  );
  await expect(page.locator("footer").getByRole("link", { name: "Data processing" })).toHaveAttribute("href", "/dpa");
  await expect(page.locator("footer").getByRole("link", { name: "Customer terms" })).toHaveAttribute("href", "/consumer-terms");
});

test("tenant portal legal routes stay in portal mode", async ({ page }) => {
  for (const [path, heading] of [
    ["/terms", "Business Subscription Terms (B2B)"],
    ["/privacy", "Privacy & Cookie Notice"],
    ["/dpa", "Data Processing Agreement (UK GDPR Article 28)"],
    ["/consumer-terms", "Terms of Use — MyTradePortal Customer Portal"],
  ]) {
    await page.goto(`${path}?slug=demo`);
    await expect(page.getByRole("heading", { name: heading })).toBeVisible();
  }
});

test("unapproved legal drafts are not publicly routable", async ({ page }) => {
  for (const path of ["/dpa", "/consumer-terms"]) {
    await page.goto(path);
    await expect(page.getByRole("heading", { name: "That page isn't here" })).toBeVisible();
  }
});
