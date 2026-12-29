import { test } from "@playwright/test";
import {
  api,
  createTestTenant,
  expect,
  loginAsTradeOwner,
  seedScheduledJob,
  tap,
  waitText,
} from "./helpers";

test("cached jobs accept offline edits and replay them after reconnection", async ({ page }) => {
  const tenant = await createTestTenant("offline");
  const start = new Date(Date.now() + 24 * 60 * 60 * 1000).toISOString();
  const title = "Offline consumer unit job";
  const notes = "Customer gate code is 4421";
  const seeded = await seedScheduledJob(tenant, { title, scheduledStart: start });

  await loginAsTradeOwner(page, tenant);
  await page.goto("/(trade)/calendar", { waitUntil: "networkidle" });
  await waitText(page, title);
  await page.goto(`/(trade)/job/${seeded.id}`, { waitUntil: "networkidle" });
  await page.getByTestId("job-notes-input").waitFor({ state: "visible" });

  await page.context().setOffline(true);
  await page.route("**/jobs/*", (route) => route.abort("failed"));
  await page.getByTestId("job-notes-input").fill(notes);
  await tap(page, "job-notes-save");

  const banner = page.getByTestId("offline-banner");
  await expect(banner).toBeVisible();
  await expect(banner).toContainText("1 edit");
  await tap(page, "back-button");
  await waitText(page, title);

  await page.unroute("**/jobs/*");
  await page.context().setOffline(false);
  await page.evaluate(() => window.dispatchEvent(new Event("online")));

  await expect.poll(async () => {
    const record = await api(tenant, `/jobs/${seeded.id}`);
    return record.notes;
  }).toBe(notes);
  await expect(banner).toHaveCount(0);
});
