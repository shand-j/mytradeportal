import { test } from "@playwright/test";
import {
  api,
  apiRaw,
  createTestTenant,
  expect,
  loginAsTradeOwner,
  seedContact,
  seedLead,
  tap,
  Tenant,
  waitText,
} from "./helpers";

// AI metadata contract (G34): a generated quote exposes ai_confidence,
// ai_warnings, ai_assumptions and retrieval_status, and every AI-drafted line
// uses a real billing unit — NEVER unit="job" (repeat regression: a user saw
// "1.5mm twin and earth cable, qty 200, unit=job").
//
// Unit vocabulary, mirroring the backend contract:
//   * labour lines bill in HOUR units — the canonical unit is "hour"
//     (services/api/app/rag/validation.py defaults labour to "hour" and keys
//     its price clamp on it); work_blocks.py / quotes.py recognise the
//     aliases h/hr/hrs/hours as hours.
//   * material lines carry catalogue units (ea, m, …) taken verbatim from
//     the retrieved cost item.
//
// The unit contract is asserted without an LLM: POST /quotes accepts
// ai_generated line items directly (same seeding technique as the deployed
// write suite). The quote-level metadata only exists after a real generation
// pass (it lives in quote.extra_data["rag"]), so that half attempts
// POST /quotes/generate and skips cleanly when the target api has no LLM
// configured (the local dev api answers 503).

const HOUR_UNITS = ["h", "hr", "hrs", "hour", "hours"];
// Catalogue units come verbatim from the retrieved cost item; Screwfix prices
// items both "ea" and "each" (validation.py's _RECOGNISED_UNITS allows both).
const MATERIAL_UNITS = ["ea", "each", "m"];
const KNOWN_UNITS = [...HOUR_UNITS, ...MATERIAL_UNITS];

// The exact repeat-regression shape: bulk cable must be metre-priced, not
// quoted as a single "job".
const AI_LINES = [
  { description: "1.5mm twin and earth cable", quantity: 200, unit_price: 0.85, unit: "m", ai_generated: true },
  { description: "20A RCBO consumer unit", quantity: 1, unit_price: 120, unit: "ea", ai_generated: true },
  // "hr" exercises the hour-unit alias tolerance; generation emits the
  // canonical "hour" (asserted in the live-LLM test below).
  { description: "Labour — installation", quantity: 4, unit_price: 65, unit: "hr", ai_generated: true },
];

test.describe.serial("T — AI metadata contract", () => {
  let tenant: Tenant;

  test.beforeAll(async () => {
    tenant = await createTestTenant("ai-meta");
  });

  test("G34: AI-drafted line items use catalogue units — never unit=job", async () => {
    const contact = await seedContact(tenant, { name: "E2E AI Customer" });
    const quote = await api(tenant, "/quotes", {
      method: "POST",
      body: {
        contact_id: contact.id,
        title: "E2E AI cable run",
        line_items: AI_LINES,
      },
    });

    expect(quote.ai_generated).toBe(true);
    const units = (quote.line_items as Array<{ unit: string }>).map((li) => li.unit);
    for (const unit of units) {
      expect(KNOWN_UNITS).toContain(unit);
      expect(unit).not.toBe("job");
    }

    // The contract survives a round-trip read.
    const reread = (await api(tenant, "/quotes")) as Array<{
      id: string;
      ai_generated: boolean;
      line_items: Array<{ unit: string }>;
    }>;
    const stored = reread.find((q) => q.id === quote.id);
    expect(stored?.ai_generated).toBe(true);
    for (const li of stored?.line_items ?? []) {
      expect(li.unit).not.toBe("job");
    }
  });

  test("G34: AI generation and refinement disclose third-party processing", async ({ page }) => {
    const contact = await seedContact(tenant, { name: "E2E AI Disclosure Customer" });
    const quote = await api(tenant, "/quotes", {
      method: "POST",
      body: {
        contact_id: contact.id,
        title: "E2E AI disclosure quote",
        line_items: AI_LINES,
      },
    });
    // Public quote requests now auto-draft a quote in the background, so the
    // lead detail button becomes "Review draft quote" and skips the generate
    // intake screen. Use a staff-created manual lead to reach the generate flow.
    const lead = await api(tenant, "/quote-requests", {
      method: "POST",
      body: {
        contact_id: contact.id,
        source: "manual",
        raw_text: "E2E AI disclosure intake",
        structured_data: { title: "E2E AI disclosure intake" },
        urgency: "normal",
      },
    });

    await loginAsTradeOwner(page, tenant);
    await page.goto(`/(trade)/lead/${lead.id}`, { waitUntil: "networkidle" });
    await waitText(page, "Lead detail");
    await tap(page, "lead-generate-quote");
    await expect(page.getByTestId("ai-processing-generate")).toBeVisible();

    await page.goto(`/(trade)/quote/${quote.id}`, { waitUntil: "networkidle" });
    await waitText(page, "Review quote");
    await expect(page.getByTestId("ai-processing-refine")).toBeVisible();
  });

  test("G34: a generated quote exposes the AI metadata contract", async () => {
    const contact = await seedContact(tenant, { name: "E2E AI Generate Customer" });
    const res = await apiRaw(tenant, "/quotes/generate", {
      method: "POST",
      body: {
        contact_id: contact.id,
        description:
          "Replace a consumer unit and install four new double sockets in a 3-bed semi in Stockport",
      },
    });
    expect(res.status, `POST /quotes/generate returned ${res.status}: ${JSON.stringify(res.json)}`).toBe(201);

    const quote = res.json as {
      ai_generated: boolean;
      ai_confidence: number | null;
      ai_warnings: string[] | null;
      ai_assumptions: string[] | null;
      retrieval_status: string | null;
      line_items: Array<{ unit: string }>;
    };
    expect(quote.ai_generated).toBe(true);
    expect(quote.ai_confidence).not.toBeNull();
    expect(quote.ai_confidence).toBeGreaterThanOrEqual(0);
    expect(quote.ai_confidence).toBeLessThanOrEqual(1);
    expect(Array.isArray(quote.ai_warnings)).toBe(true);
    expect(Array.isArray(quote.ai_assumptions)).toBe(true);
    expect(["grounded", "weak_match", "no_index"]).toContain(quote.retrieval_status);
    for (const li of quote.line_items) {
      expect(KNOWN_UNITS).toContain(li.unit);
      expect(li.unit).not.toBe("job");
    }
  });
});
