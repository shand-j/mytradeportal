import { expect, test } from "@playwright/test";

const DEMO_URL = "**/demo/quotes/generate";
const VALID_DESCRIPTION =
  "I need two extra double sockets installed in the kitchen walls";

test("submits without allowing the rotating hero to replace the demo", async ({ page }) => {
  let releaseRequest: (() => void) | undefined;
  await page.clock.install();
  await page.route(DEMO_URL, async (route) => {
    await new Promise<void>((resolve) => {
      releaseRequest = resolve;
    });
    await route.abort();
  });

  await page.goto("/#try-ai");
  await page.locator("#demo-description").fill(VALID_DESCRIPTION);
  await page.getByRole("button", { name: "Generate quote" }).click();
  await expect(page.getByText("Quote is generating")).toBeVisible();

  await page.mouse.move(0, 0);
  await page.clock.runFor(16_000);

  await expect(page.getByTestId("hero-demo-panel")).toBeVisible();
  await expect(page.getByText("Quote is generating")).toBeVisible();
  await expect(page.getByTestId("compact-calculator-hero")).toHaveCount(0);
  releaseRequest?.();
});

test.describe("TryDemo cooldown UI", () => {
  test("shows a live countdown and disables generate when the demo gate returns 429 with Retry-After", async ({
    page,
  }) => {
    await page.route(DEMO_URL, async (route) => {
      await route.fulfill({
        status: 429,
        contentType: "application/json",
        headers: {
          "Retry-After": "300",
          "Access-Control-Expose-Headers": "Retry-After",
        },
        body: JSON.stringify({
          detail:
            "You've already tried the AI demo — download the app for unlimited quotes.",
        }),
      });
    });

    await page.goto("/#try-ai");
    await page.locator("#demo-description").fill(VALID_DESCRIPTION);

    const generateButton = page.getByRole("button", { name: "Generate quote" });
    await expect(generateButton).toBeEnabled();
    await generateButton.click();

    const alert = page.getByRole("alert");
    await expect(alert).toContainText("Try again in");
    await expect(alert).toContainText("5m");
    await expect(generateButton).toBeDisabled();
  });

  test("offers a soft reset when the demo gate returns 429 without Retry-After", async ({
    page,
  }) => {
    let blocked = true;
    await page.route(DEMO_URL, async (route) => {
      if (blocked) {
        blocked = false;
        await route.fulfill({
          status: 429,
          contentType: "application/json",
          body: JSON.stringify({
            detail:
              "You've already tried the AI demo — download the app for unlimited quotes.",
          }),
        });
        return;
      }
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          line_items: [
            {
              description: "Install double socket",
              quantity: 2,
              unit: "ea",
              unit_price: 65,
              total: 130,
              ai_generated: true,
            },
          ],
          subtotal: 130,
          vat_rate: 0.2,
          vat_amount: 26,
          total: 156,
          ai: {
            confidence: 0.85,
            warnings: [],
            assumptions: [],
            notes: null,
          },
          retrieval_status: "no_index",
          generation_seconds: 1.2,
        }),
      });
    });

    await page.goto("/#try-ai");
    const textarea = page.locator("#demo-description");
    await textarea.fill(VALID_DESCRIPTION);

    await page.getByRole("button", { name: "Generate quote" }).click();
    const alert = page.getByRole("alert");
    await expect(alert).toContainText("You've already tried the AI demo");

    await page.getByRole("button", { name: "Try another example" }).click();
    await expect(alert).not.toBeVisible();
    await expect(textarea).toHaveValue("");

    // The soft reset clears the UI so the visitor can attempt a fresh generate.
    await textarea.fill(VALID_DESCRIPTION);
    await page.getByRole("button", { name: "Generate quote" }).click();
    await expect(page.getByText("Review quote")).toBeVisible();
  });
});
