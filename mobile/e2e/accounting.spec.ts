import { test } from "@playwright/test";
import {
  api,
  createTestTenant,
  expect,
  fill,
  loginAsTradeOwner,
  tap,
  waitText,
} from "./helpers";

test("quoted job records itemised wholesaler costs, updates margin and exports report", async ({
  page,
}) => {
  test.setTimeout(300_000);
  const tenant = await createTestTenant("accounting");
  const contact = await api(tenant, "/contacts", {
    method: "POST",
    body: {
      name: "E2E Margin Customer",
      email: "margin@e2e.example.com",
      address: "1 Margin Road, Stockport",
      postcode: "SK1 1AA",
    },
  });
  const quote = await api(tenant, "/quotes", {
    method: "POST",
    body: {
      contact_id: contact.id,
      title: "E2E costed consumer unit",
      line_items: [{ description: "Install consumer unit", quantity: 1, unit_price: 500 }],
      vat_rate: 0.2,
    },
  });
  await api(tenant, `/quotes/${quote.id}/approve`, {
    method: "POST",
    body: { approved: true },
  });
  const job = await api(tenant, `/quotes/${quote.id}/convert-to-job`, {
    method: "POST",
    body: {},
  });

  await loginAsTradeOwner(page, tenant);
  await page.goto(`/(trade)/job/${job.id}`, { waitUntil: "networkidle" });
  await tap(page, "job-tool-kit-button");
  await tap(page, "tool-kit-costs");
  await waitText(page, "Job costs & margin");
  await expect(page.locator('[data-testid="job-margin-value"]')).toHaveText("£500.00");

  await tap(page, "supplier-invoice-add-toggle");
  await fill(page, "supplier-name", "CEF");
  await fill(page, "supplier-invoice-number", "CEF-E2E-1001");
  await fill(page, "supplier-line-description-0", "Consumer unit");
  await fill(page, "supplier-line-cost-0", "100");
  await tap(page, "supplier-line-add");
  await fill(page, "supplier-line-description-1", "Bought-in labour");
  await tap(page, "supplier-line-category-labour-1");
  await fill(page, "supplier-line-cost-1", "50");

  const createResponse = page.waitForResponse(
    (response) =>
      response.url().endsWith(`/jobs/${job.id}/supplier-invoices`) &&
      response.request().method() === "POST"
  );
  await tap(page, "supplier-invoice-save");
  expect((await createResponse).status()).toBe(201);
  await expect(page.locator('[data-testid="job-margin-value"]')).toHaveText("£350.00");
  await expect(page.locator('[data-testid="job-margin-percent"]')).toHaveText("70.00% margin");
  await waitText(page, "materials: £100.00");
  await waitText(page, "labour: £50.00");

  const payload = {
    supplier_name: "CEF",
    invoice_number: "CEF-E2E-1001",
    issue_date: new Date().toISOString().slice(0, 10),
    vat_rate: "0.20",
    lines: [{ description: "Duplicate retry", quantity: "1", unit_cost: "999", category: "other" }],
  };
  const replay = await api(tenant, `/jobs/${job.id}/supplier-invoices`, {
    method: "POST",
    body: payload,
  });
  expect(replay.invoice_number).toBe("CEF-E2E-1001");
  const bills = await api(tenant, `/jobs/${job.id}/supplier-invoices`);
  expect(bills).toHaveLength(1);

  await page.goto("/(trade)/accounting", { waitUntil: "networkidle" });
  await tap(page, "accounting-open-margins");
  await waitText(page, "Job margin report");
  await expect(page.locator('[data-testid="margin-report-total"]')).toHaveText("£350.00");
  await tap(page, "margin-status-completed");
  await tap(page, "margin-apply-filters");
  await waitText(page, "No jobs match these filters.");
  await tap(page, "margin-status-all");
  await tap(page, "margin-apply-filters");
  await expect(page.locator('[data-testid="margin-report-total"]')).toHaveText("£350.00");

  const csvResponsePromise = page.waitForResponse(
    (response) => response.url().includes("/accounting/margins.csv")
  );
  const downloadPromise = page.waitForEvent("download", { timeout: 30000 });
  await tap(page, "margin-export-csv");
  expect((await csvResponsePromise).status()).toBe(200);
  const download = await downloadPromise;
  expect(download.suggestedFilename()).toBe("job-margins.csv");
});
