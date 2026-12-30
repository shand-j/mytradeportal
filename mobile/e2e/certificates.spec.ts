import { test } from "@playwright/test";
import {
  api,
  createTestTenant,
  expect,
  fill,
  loginAsTradeOwner,
  seedScheduledJob,
  tap,
  waitText,
} from "./helpers";

test("completed job drafts and issues a reviewed Amendment 4 EICR with remedial quote", async ({
  page,
}) => {
  test.setTimeout(300_000);
  const tenant = await createTestTenant("certificates", { planKey: "pro" });
  const scheduled = await seedScheduledJob(tenant, {
    title: "Completed EICR inspection",
    scheduledStart: new Date().toISOString(),
  });
  await api(tenant, `/jobs/${scheduled.id}/complete`, { method: "POST" });

  await loginAsTradeOwner(page, tenant);
  await page.goto(`/(trade)/job/${scheduled.id}`, { waitUntil: "networkidle" });
  await tap(page, "job-tool-kit-button");
  await tap(page, "tool-kit-eicr");

  await fill(
    page,
    "certificate-transcript",
    "Circuit 1 has no RCD protection, code C2. Circuit 2 has exposed live parts, code C1."
  );
  const draftResponse = page.waitForResponse(
    (response) => response.url().endsWith("/certificates/draft") && response.request().method() === "POST"
  );
  await tap(page, "certificate-generate");
  const draft = await (await draftResponse).json();
  expect(draft.status).toBe("draft");
  expect(draft.payload.observations).toHaveLength(2);
  expect(draft.remedial_quote_id).toBeTruthy();

  await fill(page, "certificate-inspection-date", "29-12-2026");
  await fill(page, "certificate-qualification", "CPS-E2E-001");
  await fill(page, "certificate-extent", "Whole flat, all final circuits");
  await fill(page, "certificate-limitations", "No access above fixed loft insulation");
  await fill(page, "certificate-supply", "TN-C-S, 100A supply");
  await tap(page, "certificate-add-circuit");
  await fill(page, "certificate-circuit-0-reference", "Circuit 1");
  await fill(page, "certificate-circuit-0-description", "Kitchen sockets");
  await fill(page, "certificate-circuit-0-device", "RCBO");
  await fill(page, "certificate-circuit-0-rating", "32");
  await fill(page, "certificate-circuit-0-zs", "0.45");
  await fill(page, "certificate-circuit-0-ir", "500");
  await fill(page, "certificate-circuit-0-rcd", "22");
  await tap(page, "certificate-assessment-unsatisfactory");

  const saveResponse = page.waitForResponse(
    (response) => response.url().endsWith(`/certificates/${draft.id}`) && response.request().method() === "PATCH"
  );
  await tap(page, "certificate-save-review");
  expect((await saveResponse).status()).toBe(200);
  await tap(page, "certificate-attestation");
  const issueResponse = page.waitForResponse(
    (response) => response.url().endsWith(`/certificates/${draft.id}/issue`) && response.request().method() === "POST"
  );
  await tap(page, "certificate-issue");
  expect((await issueResponse).status()).toBe(200);

  await waitText(page, `Issued ${draft.certificate_number ?? ""}`.trim());
  await tap(page, "certificate-view-pdf");
  await waitText(page, "EICR A4 PDF");

  const quote = await api(tenant, `/quotes/${draft.remedial_quote_id}`);
  expect(quote.status).toBe("draft");
  expect(quote.line_items.length).toBeGreaterThanOrEqual(2);
});
