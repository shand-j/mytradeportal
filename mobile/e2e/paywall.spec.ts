import { test, type Route } from "@playwright/test";
import {
  bodyText,
  createTestTenant,
  expect,
  fill,
  gotoEntryRole,
  loginAsTradeOwner,
  tap,
  Tenant,
  waitText,
} from "./helpers";

/**
 * Free-beta regression — legacy canceled subscriptions and stale 402 responses
 * must not route users into a Paddle paywall. The canceled state is simulated
 * at the network layer; the feature-flag response remains the real fail-closed
 * default used by the beta environment.
 */

const CANCELED_SUBSCRIPTION = {
  id: "sub-e2e-paywall",
  plan_key: "sole_trader",
  status: "canceled",
  paddle_subscription_id: null,
  paddle_customer_id: null,
  trial_ends_at: null,
  current_period_start: null,
  current_period_end: null,
  scheduled_change_action: null,
  scheduled_change_at: null,
  canceled_at: "2026-10-01T00:00:00Z",
  created_at: "2026-09-01T00:00:00Z",
  updated_at: "2026-10-01T00:00:00Z",
  seats: 1,
  seats_in_use: 1,
};

const json = (status: number, payload: unknown) => (route: Route) =>
  route.fulfill({
    status,
    contentType: "application/json",
    body: JSON.stringify(payload),
  });

test.describe("Paywall — billing enforcement (DEFECT-013/014)", () => {
  let tenant: Tenant;

  test.beforeAll(async () => {
    test.setTimeout(300_000);
    tenant = await createTestTenant("paywall");
  });

  test("a canceled subscription and stale 402 cannot lock out a free-beta user", async ({
    page,
  }) => {
    test.setTimeout(300_000);

    // Simulate a legacy canceled subscription and a stale 402 response. The
    // server-side free-beta gate and the client must both refuse to lock out.
    await page.route("**/billing/subscription", json(200, CANCELED_SUBSCRIPTION));
    await page.route("**/analytics/dashboard", json(402, { detail: "subscription_required" }));
    await page.route("**/jobs", json(402, { detail: "subscription_required" }));

    await gotoEntryRole(page, "trade");
    await tap(page, "entry-trade-login");
    await waitText(page, "Electrician login");
    await fill(page, "login-email", tenant.adminEmail);
    await fill(page, "login-password", tenant.adminPassword);
    await tap(page, "login-submit");

    await page.waitForURL(/dashboard/, { timeout: 60000 });
    await waitText(page, "Dashboard", 30000);
    expect(page.url()).not.toContain("paywall");
    const body = await bodyText(page);
    expect(body).not.toContain("Subscription required");
    expect(body).not.toContain("Subscribe at mytradeportal.co.uk");
    expect(body).not.toContain("undefined");
  });
});


const STOREKIT_SUBSCRIPTION = {
  ...CANCELED_SUBSCRIPTION,
  status: "active",
  provider: "storekit",
  storekit_product_id: "com.mytradeportal.launch.pro_monthly",
  storekit_auto_renew_status: true,
  current_period_start: "2026-12-01T00:00:00Z",
  current_period_end: "2027-01-01T00:00:00Z",
  canceled_at: null,
};

test.describe("Paywall — mocked StoreKit and region steering", () => {
  let tenant: Tenant;

  test.beforeAll(async () => {
    test.setTimeout(300_000);
    tenant = await createTestTenant("storekit-paywall");
  });

  async function openPaywall(
    page: import("@playwright/test").Page,
    country: string,
    ukExternalPurchaseSteering = false
  ) {
    await page.addInitScript((storefront) => {
      localStorage.setItem("mtp.storefrontCountry", storefront);
    }, country);
    await page.route(
      "**/feature-flags",
      json(200, {
        paddle_billing: true,
        uk_external_purchase_steering: ukExternalPurchaseSteering,
      })
    );
    await page.route("**/billing/subscription", json(200, CANCELED_SUBSCRIPTION));
    await loginAsTradeOwner(page, tenant);
    await page.goto("/paywall");
    await page.getByTestId("paywall-products").waitFor({ state: "visible" });
    await page.getByTestId("paywall-product-pro-month").waitFor({ state: "visible" });
  }

  test("renders six products, disclosures, and restore without UK web steering", async ({
    page,
  }, testInfo) => {
    await openPaywall(page, "GB");

    for (const plan of ["sole_trader", "pro", "team"]) {
      for (const interval of ["month", "year"]) {
        await expect(page.getByTestId(`paywall-product-${plan}-${interval}`)).toBeVisible();
        await expect(page.getByTestId(`paywall-trial-${plan}-${interval}`)).toContainText(
          "14-day free trial"
        );
      }
    }
    await expect(page.getByTestId("paywall-auto-renewal-disclosure")).toContainText(
      "automatically renew"
    );
    await expect(page.getByTestId("paywall-trial-extension-disclosure")).toContainText(
      "Send 3 AI quotes"
    );
    await expect(page.getByTestId("paywall-terms")).toBeVisible();
    await expect(page.getByTestId("paywall-privacy")).toBeVisible();
    await expect(page.getByTestId("paywall-restore")).toBeVisible();
    await expect(page.getByTestId("paywall-external-purchase")).toHaveCount(0);
    expect(await bodyText(page)).not.toContain("Purchase on mytradeportal.co.uk");

    const screenshot = await page.screenshot({ fullPage: true });
    await testInfo.attach("paywall-uk", { body: screenshot, contentType: "image/png" });
  });

  test("shows external purchase only for a US storefront", async ({ page }) => {
    await openPaywall(page, "USA");
    await expect(page.getByTestId("paywall-external-purchase")).toBeVisible();
  });

  test("allows the remote CMA flag to override UK steering", async ({ page }) => {
    await openPaywall(page, "GBR", true);
    await expect(page.getByTestId("paywall-external-purchase")).toBeVisible();
  });

  test("restores through the mocked store and acknowledges the signed transaction", async ({
    page,
  }) => {
    let subscription: Record<string, unknown> = CANCELED_SUBSCRIPTION;
    const acknowledgedPayloads: Array<{ signed_transaction?: string }> = [];
    await openPaywall(page, "GB");
    await page.route("**/billing/subscription", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(subscription),
      })
    );
    await page.route("**/billing/entitlement/acknowledge", async (route) => {
      acknowledgedPayloads.push(route.request().postDataJSON());
      subscription = STOREKIT_SUBSCRIPTION;
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(STOREKIT_SUBSCRIPTION),
      });
    });

    await tap(page, "paywall-restore");
    await page.waitForURL(/dashboard/, { timeout: 60000 });
    expect(acknowledgedPayloads[0]?.signed_transaction).toBe(
      "e2e-signed-transaction-not-a-real-purchase"
    );
  });
});
