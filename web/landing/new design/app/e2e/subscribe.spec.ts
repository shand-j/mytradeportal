import { expect, test } from "@playwright/test";

test("subscribe page shows sign-in without initializing Paddle before checkout", async ({ page }) => {
  const paddleRequests: string[] = [];
  page.on("request", (request) => {
    const hostname = new URL(request.url()).hostname;
    if (hostname === "paddle.com" || hostname.endsWith(".paddle.com")) {
      paddleRequests.push(request.url());
    }
  });

  await page.goto("/subscribe", { waitUntil: "networkidle" });
  await expect(page.getByRole("heading", { name: "Sign in to subscribe" })).toBeVisible();
  await expect(page.getByLabel("Email")).toBeVisible();
  await expect(page.getByLabel("Password")).toBeVisible();
  expect(paddleRequests).toEqual([]);
});
