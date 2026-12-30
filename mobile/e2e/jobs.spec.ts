import { test } from "@playwright/test";
import {
  api,
  createTestTenant,
  expect,
  fill,
  loginAsTradeOwner,
  seedLead,
  seedScheduledJob,
  tap,
  tapText,
  Tenant,
  waitForJob,
  waitText,
} from "./helpers";

// Job creation, quote→job conversion and job-detail editing. All quotes/jobs
// are seeded over the API in beforeAll — no live LLM generation involved.

test.describe.serial("J — Job create, convert & detail editing", () => {
  let tenant: Tenant;
  let ownerId: string;
  let detailJob: { id: string; title: string };
  // Approved quote with 6 labour hours — drives the N15/N18 prefill checks.
  let hourQuote: { id: string; title: string };
  // Second approved quote — converted in place by the web button (N23).
  let convertQuote: { id: string; title: string };

  test.beforeAll(async () => {
    tenant = await createTestTenant("jobs");

    const users = (await api(tenant, "/users")) as Array<{
      id: string;
      full_name: string;
      tenant_id: string;
    }>;
    // GET /users scopes by RLS only; the local e2e stack connects as a
    // superuser (RLS no-op), so filter to this tenant explicitly.
    ownerId = users.find((u) => u.tenant_id === tenant.tenantId)!.id;

    const d = new Date();
    const pad = (n: number) => String(n).padStart(2, "0");
    const scheduledStart = `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T09:00:00`;
    detailJob = await seedScheduledJob(tenant, {
      title: "E2E Assignee job",
      scheduledStart,
    });

    const seedApprovedQuote = async (
      title: string,
      email: string,
      phone: string
    ): Promise<{ id: string; title: string }> => {
      const contact = await api(tenant, "/contacts", {
        method: "POST",
        body: {
          name: "E2E Jobs Customer",
          email,
          phone,
          postcode: "SK8 3NJ",
          address: "3 E2E Road, Stockport",
        },
      });
      const quote = await api(tenant, "/quotes", {
        method: "POST",
        body: {
          contact_id: contact.id,
          title,
          line_items: [
            { description: "Labour — installation", quantity: 6, unit_price: 65, unit: "hours" },
          ],
          vat_rate: 0.2,
        },
      });
      await api(tenant, `/quotes/${quote.id}/approve`, {
        method: "POST",
        body: { approved: true },
      });
      return quote;
    };

    hourQuote = await seedApprovedQuote("E2E Hourly quote", "jobs-hourly@e2e.example.com", "07700 900331");
    convertQuote = await seedApprovedQuote("E2E Convert quote", "jobs-convert@e2e.example.com", "07700 900332");
  });

  test("Jobs view controls stay fixed and week labels use ISO week numbers", async ({ page }) => {
    await loginAsTradeOwner(page, tenant);
    await page.goto("/(trade)/calendar", { waitUntil: "networkidle" });
    await page.locator('[data-testid="jobs-list"]').waitFor({ state: "visible" });
    await expect(page.getByText("All scheduled and unscheduled work")).toHaveCount(0);

    const ids = ["jobs-list", "calendar-day", "calendar-week", "calendar-month"];
    const initial = await Promise.all(
      ids.map((id) => page.locator(`[data-testid="${id}"]`).boundingBox())
    );
    const listCentre = await page.locator('[data-testid="jobs-list"]').boundingBox();
    const monthCentre = await page.locator('[data-testid="calendar-month"]').boundingBox();
    expect(listCentre).not.toBeNull();
    expect(monthCentre).not.toBeNull();
    expect(listCentre!.x).toBeGreaterThan(0);
    expect(monthCentre!.x + monthCentre!.width).toBeLessThanOrEqual(402);

    await tap(page, "calendar-week");
    await expect(page.getByText(/Week \d+ \d{4}/)).toBeVisible();
    await tap(page, "calendar-month");
    await tap(page, "calendar-day");
    const final = await Promise.all(
      ids.map((id) => page.locator(`[data-testid="${id}"]`).boundingBox())
    );
    for (let index = 0; index < ids.length; index++) {
      expect(final[index]?.x).toBeCloseTo(initial[index]!.x, 0);
      expect(final[index]?.y).toBeCloseTo(initial[index]!.y, 0);
    }
  });

  test("forwarded messages produce an editable description used for AI generation", async ({
    page,
  }) => {
    await loginAsTradeOwner(page, tenant);
    let receivedMessages: string[] = [];
    let generatedDescription: string | undefined;
    const summary = "Replace the hallway consumer unit and investigate shower-circuit tripping.";
    const edited = `${summary} Add a new circuit for the garden office.`;

    await page.route("**/quotes/summarise-messages", async (route) => {
      const payload = route.request().postDataJSON() as { messages: string[] };
      receivedMessages = payload.messages;
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({ description: summary }),
      });
    });
    await page.route("**/quotes/generate-async", async (route) => {
      const payload = route.request().postDataJSON() as { description?: string };
      generatedDescription = payload.description;
      await route.fulfill({
        status: 202,
        contentType: "application/json",
        body: JSON.stringify({ status: "generating", quote_request_id: null }),
      });
    });

    const sharedItems = encodeURIComponent(
      JSON.stringify([
        { type: "text", value: "The consumer unit is in the hallway" },
        { type: "text", value: "It trips whenever the shower is running" },
      ])
    );
    await page.goto(`/(trade)/quote-intake?sharedItems=${sharedItems}`, { waitUntil: "networkidle" });
    await tap(page, "intake-summarise-shared");

    expect(receivedMessages).toEqual([
      "The consumer unit is in the hallway",
      "It trips whenever the shower is running",
    ]);
    await expect(page.locator('[data-testid="intake-description"]')).toHaveValue(summary);
    await fill(page, "intake-description", edited);
    await tap(page, "intake-generate-quote");
    await expect.poll(() => generatedDescription).toBe(edited);
  });

  test("an existing auto-draft opens for review without another generation", async ({ page }) => {
    const lead = await seedLead(tenant, {
      title: "Existing auto-draft lead",
      contact: { name: "Existing Draft Customer" },
    });
    const leadRecord = (await api(tenant, `/quote-requests/${lead.id}`)) as {
      customer: { id: string };
    };
    const quote = (await api(tenant, "/quotes", {
      method: "POST",
      body: {
        contact_id: leadRecord.customer.id,
        title: "Existing AI draft",
        line_items: [{ description: "Existing draft line", quantity: 1, unit_price: 100 }],
      },
    })) as { id: string };
    await api(tenant, `/quote-requests/${lead.id}`, {
      method: "PATCH",
      body: { quote_id: quote.id, status: "converted_to_quote" },
    });

    await loginAsTradeOwner(page, tenant);
    await page.goto(`/(trade)/lead/${lead.id}`, { waitUntil: "networkidle" });
    await waitText(page, "Review draft quote");
    await tap(page, "lead-generate-quote");
    await waitText(page, "Review quote");
    expect(page.url()).toContain(`/quote/${quote.id}`);
  });

  test("mark as dead persists the closed lead", async ({ page }) => {
    const lead = await seedLead(tenant, {
      title: "Close this lead",
      contact: { name: "Close Lead Customer" },
    });
    await loginAsTradeOwner(page, tenant);
    await page.goto(`/(trade)/lead/${lead.id}`, { waitUntil: "networkidle" });
    await tapText(page, "Mark as dead");

    await expect.poll(async () => {
      const record = (await api(tenant, `/quote-requests/${lead.id}`)) as { status: string };
      return record.status;
    }).toBe("closed");
  });

  test("N9: owner creates a job with an inline new customer", async ({ page }) => {
    await loginAsTradeOwner(page, tenant);
    await page.goto("/(trade)/job/new", { waitUntil: "networkidle" });
    await waitText(page, "New job");

    await tap(page, "job-create-customer-new");
    await fill(page, "job-create-title", "E2E Inline-customer job");
    await fill(page, "job-create-new-customer-name", "E2E Inline Customer");
    await fill(page, "job-create-new-customer-phone", "07700 900222");
    await fill(page, "job-create-new-customer-email", "inline-customer@e2e.example.com");
    await fill(page, "job-create-new-customer-postcode", "SK8 3NJ");
    await tap(page, "job-create-submit");

    await waitText(page, "Job detail", 30000);
    const job = (await waitForJob(tenant, "E2E Inline-customer job", undefined, 30000)) as {
      customer: { name: string };
    };
    expect(job.customer.name).toBe("E2E Inline Customer");
  });

  test("N11: single-user plan auto-assigns the owner; notes stay editable", async ({ page }) => {
    await loginAsTradeOwner(page, tenant);
    await page.goto(`/(trade)/job/${detailJob.id}`, { waitUntil: "networkidle" });
    await waitText(page, "Job detail");

    // Team gating: a one-seat tenant has no assignee picker — the backend
    // auto-assigned the seeded job to the sole user at creation.
    await expect(page.locator('[data-testid="job-assignee-edit"]')).toHaveCount(0);
    await expect(page.locator('[data-testid="job-assignee-name"]')).toHaveText(tenant.adminName, {
      timeout: 20000,
    });

    await fill(page, "job-notes-input", "E2E notes — key safe 9988");
    await tap(page, "job-notes-save");

    // The auto-assignment and the notes edit both persist server-side.
    const deadline = Date.now() + 30000;
    let saved: { assigned_user_id: string | null; notes: string | null } | undefined;
    while (Date.now() < deadline) {
      const jobs = (await api(tenant, "/jobs")) as Array<{
        id: string;
        assigned_user_id: string | null;
        notes: string | null;
      }>;
      const found = jobs.find((j) => j.id === detailJob.id);
      if (found && found.assigned_user_id === ownerId && found.notes?.includes("key safe 9988")) {
        saved = found;
        break;
      }
      await new Promise((resolve) => setTimeout(resolve, 500));
    }
    expect(saved, "auto-assigned owner + notes did not persist").toBeTruthy();
  });

  test("N15: job create from an approved quote prefills duration from labour hours", async ({
    page,
  }) => {
    await loginAsTradeOwner(page, tenant);
    await page.goto(`/(trade)/job/new?quoteId=${hourQuote.id}`, { waitUntil: "networkidle" });
    await waitText(page, "New job");

    // The prefill runs once the quotes query resolves; wait for the values.
    await expect(page.locator('[data-testid="job-create-duration"]')).toHaveValue("6", {
      timeout: 30000,
    });
    await expect(page.locator('[data-testid="job-create-title"]')).toHaveValue(hourQuote.title);
    await waitText(page, "from the selected quote");
  });

  test("N18: selecting a quote prefills customer/duration and converts to a job", async ({
    page,
  }) => {
    await loginAsTradeOwner(page, tenant);
    await page.goto("/(trade)/job/new", { waitUntil: "networkidle" });
    await waitText(page, "New job");

    await fill(page, "job-create-quote-search", "E2E Hourly");
    await tap(page, `job-create-quote-option-${hourQuote.id}`);
    await waitText(page, "from the selected quote");
    await expect(page.locator('[data-testid="job-create-duration"]')).toHaveValue("6", {
      timeout: 30000,
    });

    await tap(page, "job-create-submit");
    await waitText(page, "Job detail", 30000);
    const job = await waitForJob(tenant, hourQuote.title, undefined, 30000);
    expect(job).toBeTruthy();
  });

  test("N23: web convert-to-job button converts and navigates to the job", async ({ page }) => {
    await loginAsTradeOwner(page, tenant);
    await page.goto(`/(trade)/quote/${convertQuote.id}`, { waitUntil: "networkidle" });
    await waitText(page, "Review quote");

    await tap(page, "quote-more-actions");
    await tap(page, "quote-convert-job");
    await waitText(page, "Job detail", 30000);
    const job = await waitForJob(tenant, convertQuote.title, undefined, 30000);
    expect(job).toBeTruthy();
    const jobs = (await api(tenant, "/jobs")) as Array<{ id: string; title: string }>;
    expect(jobs.filter((j) => j.title === convertQuote.title)).toHaveLength(1);
  });
});
