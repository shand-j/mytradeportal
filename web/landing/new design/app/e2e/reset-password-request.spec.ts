import { expect, test } from "@playwright/test";

const REQUEST_URL = "**/auth/password-reset/request";

test.describe("Landing /reset-password request form", () => {
  test("submits an email and shows the generic confirmation", async ({ page }) => {
    let requestBody: unknown;
    await page.route(REQUEST_URL, async (route, request) => {
      requestBody = request.postDataJSON();
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({ detail: "If an account exists for that email, a reset link has been sent." }),
      });
    });

    await page.goto("/reset-password");
    await page.locator("#reset-email").fill("user@example.com");
    await page.getByRole("button", { name: "Send reset link" }).click();

    await expect(page.getByRole("status")).toContainText("Check your email");
    await expect(page.getByText("If an account exists for that email")).toBeVisible();
    expect(requestBody).toEqual({ email: "user@example.com" });
  });

  test("surfaces rate-limit errors without leaking account existence", async ({ page }) => {
    await page.route(REQUEST_URL, async (route) => {
      await route.fulfill({
        status: 429,
        contentType: "application/json",
        body: JSON.stringify({ detail: "Too many attempts - try again later." }),
      });
    });

    await page.goto("/reset-password");
    await page.locator("#reset-email").fill("user@example.com");
    await page.getByRole("button", { name: "Send reset link" }).click();

    await expect(page.getByRole("alert")).toContainText("Too many attempts");
  });
});
