import { test } from "@playwright/test";
import {
  api,
  apiContext,
  bodyText,
  createTestTenant,
  expect,
  fill,
  loginAsCustomer,
  loginAsTradeOwner,
  seedBusinessServices,
  seedCommunication,
  seedContact,
  seedCustomer,
  seedLead,
  seedScheduledJob,
  seedSentQuote,
  sleep,
  tap,
  tapText,
  Tenant,
  waitForInvoice,
  waitForJob,
  waitForLead,
  waitForQuote,
  waitText,
} from "./helpers";

const CUSTOMER_PASSWORD = "E2E-Customer-1";

// Node's global Buffer exists at runtime under Playwright, but the app
// tsconfig doesn't include node types — declare the single use here.
declare const Buffer: { from(data: string, encoding: "base64"): any };

// 1x1 transparent PNG — the smallest valid upload for the photo flows.
const TINY_PNG = Buffer.from(
  "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==",
  "base64"
);

// Config sets ``fullyParallel: true`` and ``workers > 1`` so different
// describes can run on different workers. Individual describes below use
// ``test.describe.serial`` for the ones that share ``beforeAll`` tenant
// state, so their tests stay in order within one worker.

test.describe.serial("A — Trade owner login & settings", () => {
  let tenant: Tenant;

  test.beforeAll(async () => {
    tenant = await createTestTenant("trade-login");
  });

  test("trade owner logs in and sees dashboard", async ({ page }) => {
    await loginAsTradeOwner(page, tenant);
    await waitText(page, "Dashboard");
  });

  test("settings shows 6-digit customer code", async ({ page }) => {
    await loginAsTradeOwner(page, tenant);
    await tap(page, "dashboard-more");
    await waitText(page, "Customer code");
    const visibleCode = (await bodyText(page)).replace(/\s+/g, " ");
    expect(visibleCode).toContain(tenant.code);
  });
});

test.describe.serial("A2 — Trade route guard after logout", () => {
  let tenant: Tenant;

  test.beforeAll(async () => {
    tenant = await createTestTenant("trade-guard");
  });

  test("logout blocks browser Back and direct trade URLs", async ({ page }) => {
    await loginAsTradeOwner(page, tenant);
    await tap(page, "dashboard-more");
    await waitText(page, "Customer code");
    await tap(page, "settings-logout");
    await page.locator('[data-testid="role-select"]').waitFor({ state: "visible", timeout: 30_000 });

    await page.goBack();
    await page.locator('[data-testid="role-select"]').waitFor({ state: "visible", timeout: 30_000 });
    await expect(page.locator('[data-testid="tab-dashboard"]')).toHaveCount(0);

    await page.goto("/(trade)/inbox", { waitUntil: "networkidle" });
    await page.locator('[data-testid="role-select"]').waitFor({ state: "visible", timeout: 30_000 });
    await expect(page.locator('[data-testid="tab-dashboard"]')).toHaveCount(0);

    await page.goto("/(trade)/dashboard", { waitUntil: "networkidle" });
    await page.locator('[data-testid="role-select"]').waitFor({ state: "visible", timeout: 30_000 });
    await expect(page.locator('[data-testid="tab-dashboard"]')).toHaveCount(0);
  });
});

test.describe.serial("B — Customer quote request + account creation", () => {
  const JANE_EMAIL = "jane-homeowner@e2e.example.com";
  let tenant: Tenant;
  let leadId: string;

  test.beforeAll(async () => {
    tenant = await createTestTenant("customer-quote");
    await seedBusinessServices(tenant);
  });

  test("customer submits a quote request and creates an account", async ({ page }) => {
    const pageErrors: string[] = [];
    page.on("pageerror", (error) => pageErrors.push(error.message));
    await page.goto("/", { waitUntil: "networkidle" });
    // The app opens on a splash → role-select sequence; pick the customer role.
    await page
      .locator('[data-testid="role-select"]')
      .waitFor({ state: "visible", timeout: 120000 });
    await tap(page, "role-customer");

    // Look up the business by its 6-digit customer code.
    for (let i = 0; i < 6; i++) {
      await page.locator(`[data-testid="business-code-${i}"]`).fill(tenant.code[i]);
    }
    await tap(page, "entry-find-business");
    await waitText(page, "Your electrician", 30000);

    await tap(page, "entry-request-quote");

    // Postcode
    await fill(page, "quote-postcode-input", "SK8 3NJ");
    await tap(page, "quote-check-area");

    // Contact
    await fill(page, "quote-name-input", "E2E Jane Homeowner");
    await fill(page, "quote-phone-input", "07700 900123");
    await fill(page, "quote-email-input", JANE_EMAIL);
    await tapText(page, "Online chat");
    await tap(page, "quote-contact-continue");

    // Property profile
    await tapText(page, "Detached");
    await tapText(page, "Post-2000");
    await tapText(page, "Owner");
    await tapText(page, "Yes"); // parking
    await tapText(page, "Modern RCBO");
    await tap(page, "quote-property-continue");

    // Category
    await tap(page, "quote-category-consumer_unit");
    await tap(page, "quote-category-continue");

    // Consumer-unit questionnaire
    await fill(page, "quote-cu-circuits", "8");
    await tapText(page, "Old fuse wire");
    await tapText(page, "None"); // known faults
    await tapText(page, "Yes"); // occupied
    await tap(page, "quote-consumer-unit-continue");

    // Media: consumer-unit requests require at least one photo (#483).
    await expect(page.locator('[data-testid="quote-media-continue"]')).toHaveAttribute("aria-disabled", "true");
    const [photoChooser] = await Promise.all([
      page.waitForEvent("filechooser", { timeout: 30000 }),
      tap(page, "quote-media-add-photo"),
    ]);
    await photoChooser.setFiles({
      name: "consumer-unit.png",
      mimeType: "image/png",
      buffer: TINY_PNG,
    });
    await expect(page.locator('[data-testid="quote-media-continue"]')).toBeEnabled();
    expect(pageErrors).toEqual([]);
    // AI photo-processing disclosure (#476).
    await expect(page.getByTestId("ai-processing-photos")).toBeVisible();
    await tap(page, "quote-media-continue");

    // Urgency
    await tapText(page, "This week");
    await tap(page, "quote-urgency-continue");

    // Budget
    await tap(page, "quote-budget-continue");

    // Consents
    await expect(page.getByTestId("ai-processing-intake")).toBeVisible();
    await tap(page, "quote-consent-terms");
    await tap(page, "quote-consent-contact");
    await tap(page, "quote-submit");

    // Confirmation + account creation
    await waitText(page, "has your request");
    await tap(page, "quote-create-account");
    await fill(page, "account-password", CUSTOMER_PASSWORD);
    await fill(page, "account-confirm-password", CUSTOMER_PASSWORD);
    await tapText(page, "Create account");

    // Account creation logs the customer in and lands them on requests.
    await waitText(page, "Request a new quote", 60000);

    const lead = (await waitForLead(tenant, "Consumer unit", 30000)) as { id: string };
    expect(lead).toBeTruthy();
    leadId = lead.id;
  });

  test("customer logs back in without the electrician code (C12)", async ({ page }) => {
    // Log in via the business code first so there is a session to log out of.
    await loginAsCustomer(page, tenant, { email: JANE_EMAIL, password: CUSTOMER_PASSWORD });
    await tap(page, "tab-profile");
    // The profile screen loads customer data from the deployed API; under CI
    // runner load (video recording + parallel workers) the render can exceed
    // tapText's default 20s, so wait generously for the logout row.
    const logout = page.getByText("Log out", { exact: false }).first();
    await logout.waitFor({ state: "visible", timeout: 60_000 });
    await logout.click({ force: true });
    await sleep(400);

    // Back on the role select: go straight to customer login — no business
    // code. Login is tenant-agnostic (the account is located by email).
    await page
      .locator('[data-testid="role-select"]')
      .waitFor({ state: "visible", timeout: 30000 });
    await tap(page, "role-customer");
    await tap(page, "entry-customer-login");
    await waitText(page, "Customer login");
    await fill(page, "login-email", JANE_EMAIL);
    await fill(page, "login-password", CUSTOMER_PASSWORD);
    await tap(page, "login-submit");

    // Lands in the portal with the earlier request listed.
    await page
      .locator('[data-testid="request-new-quote"]')
      .waitFor({ state: "visible", timeout: 30000 });
    await page
      .locator(`[data-testid="request-card-${leadId}"]`)
      .waitFor({ state: "visible", timeout: 30000 });
  });

  test("customer with no requests sees the welcoming empty state (C20)", async ({ page }) => {
    const email = `empty-${Date.now()}@e2e.example.com`;
    await seedCustomer(tenant, {
      email,
      password: CUSTOMER_PASSWORD,
      fullName: "E2E Empty State",
      phone: "07700 900555",
    });
    await loginAsCustomer(page, tenant, { email, password: CUSTOMER_PASSWORD });
    await waitText(page, "No requests yet");
    await waitText(page, "Tap “Request a new quote” to send your first request");
  });

  test("customer adds a photo to an in-progress request (C21)", async ({ page }) => {
    await loginAsCustomer(page, tenant, { email: JANE_EMAIL, password: CUSTOMER_PASSWORD });
    await page
      .locator(`[data-testid="request-add-photos-${leadId}"]`)
      .waitFor({ state: "visible", timeout: 30000 });

    // The web build's image picker opens a native file chooser.
    const [chooser] = await Promise.all([
      page.waitForEvent("filechooser", { timeout: 30000 }),
      tap(page, `request-add-photos-${leadId}`),
    ]);
    await chooser.setFiles({ name: "e2e-photo.png", mimeType: "image/png", buffer: TINY_PNG });

    await waitText(page, "1 photo sent to your electrician.", 60000);
  });
});

test.describe("B2 — Customer failed-generation status", () => {
  test("failed generation replaces the generating banner with an actionable state (#483)", async ({
    page,
  }) => {
    const tenant = await createTestTenant("customer-generation-failed");
    const customer = {
      email: `generation-failed-${Date.now()}@e2e.example.com`,
      fullName: "E2E Generation Failure",
    };
    const lead = await seedLead(tenant, {
      title: "E2E failed quote generation",
      category: "consumer_unit",
      contact: {
        name: customer.fullName,
        email: customer.email,
        phone: "07700 900124",
        postcode: "SK8 3NJ",
      },
    });
    await seedCustomer(tenant, {
      email: customer.email,
      password: CUSTOMER_PASSWORD,
      fullName: customer.fullName,
      phone: "07700 900124",
      quoteRequestId: lead.id,
    });
    await page.route("**/customer/quote-requests", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify([
          {
            id: lead.id,
            source: "web_form",
            raw_text: "Consumer unit upgrade",
            structured_data: { title: "E2E failed quote generation" },
            ai_extracted_summary: null,
            urgency: "normal",
            status: "pending",
            safety_review_required: false,
            created_at: new Date().toISOString(),
            preferred_dates: [],
            customer: { postcode: "SK8 3NJ" },
            quote: null,
            quote_generation_status: "failed",
          },
        ]),
      })
    );

    await loginAsCustomer(page, tenant, { email: customer.email, password: CUSTOMER_PASSWORD });
    await page
      .locator(`[data-testid="request-generation-failed-${lead.id}"]`)
      .waitFor({ state: "visible", timeout: 30000 });
    await waitText(page, "Quote generation needs attention");
    await waitText(page, "prepare your quote manually or retry");
    await expect(page.locator('[data-testid="quotes-generating-banner"]')).toHaveCount(0);
  });
});

test.describe.serial("C — AI quote generation and send", () => {
  let tenant: Tenant;
  let leadId: string;

  test.beforeAll(async () => {
    tenant = await createTestTenant("ai-quote");
    await seedBusinessServices(tenant);
    const contact = await seedContact(tenant, {
      name: "E2E AI Lead",
      email: "ai-lead@e2e.example.com",
      phone: "07700 900321",
      postcode: "SK8 3NJ",
    });
    // Public requests auto-draft in the background. Use a staff-created lead so
    // this journey still exercises the manual intake/generation action.
    const lead = await api(tenant, "/quote-requests", {
      method: "POST",
      body: {
        contact_id: contact.id,
        source: "manual",
        raw_text: "E2E AI consumer unit",
        structured_data: {
          title: "E2E AI consumer unit",
          category: "consumer_unit",
          property: { type: "detached", age: "post_2000", bedrooms: 3, parking: true },
          questionnaire: {
            consumer_unit: { circuits: "8", reason: "old_fuse_wire" },
            notes: "",
          },
        },
        urgency: "this_week",
      },
    });
    leadId = lead.id;
  });

  test.slow();
  test("trade owner generates an AI quote and sends it", async ({ page }) => {
    await loginAsTradeOwner(page, tenant);
    await waitText(page, "Dashboard");

    await page.goto(`/(trade)/lead/${leadId}`, { waitUntil: "networkidle" });
    await waitText(page, "Lead detail");
    await tap(page, "lead-generate-quote");

    await waitText(page, "Quote intake");
    await tap(page, "intake-property-type-house");
    await tap(page, "intake-bedrooms-3");
    await tap(page, "intake-cu-location-hallway");
    await fill(page, "intake-parking", "Driveway parking");
    await fill(page, "intake-access", "Key safe code 1234");
    await expect(page.getByTestId("ai-processing-generate")).toBeVisible();
    await tap(page, "intake-generate-quote");

    // Poll backend until a draft quote linked to the lead exists.
    // AI generation can take well over 2 minutes with the real LLM, so poll for up to 4 minutes.
    let draft: { id: string; title: string } | undefined;
    for (let i = 0; i < 240; i++) {
      const quotes = (await api(tenant, "/quotes")) as Array<{
        id: string;
        title: string;
        status: string;
        quote_request_id: string | null;
      }>;
      draft = quotes.find((q) => q.status === "draft" && q.quote_request_id === leadId);
      if (draft) break;
      await sleep(1000);
    }
    if (!draft) {
      throw new Error("AI-generated draft quote not found for the lead");
    }

    await page.goto(`/(trade)/quote/${draft.id}`, { waitUntil: "networkidle" });
    await waitText(page, "Review quote");
    await fill(page, "quote-line-description-0", "Consumer unit replacement - upgraded scope");
    await tap(page, "quote-approve-send");

    // Poll until the quote linked to the lead is marked as sent.
    let sentQuote: { id: string; status: string } | undefined;
    for (let i = 0; i < 30; i++) {
      const quotes = (await api(tenant, "/quotes")) as Array<{
        id: string;
        status: string;
        quote_request_id: string | null;
      }>;
      sentQuote = quotes.find((q) => q.status === "sent" && q.quote_request_id === leadId);
      if (sentQuote) break;
      await sleep(1000);
    }
    if (!sentQuote) {
      throw new Error("Quote was not marked as sent");
    }
  });
});

test.describe.serial("D — Customer accept + book", () => {
  let tenant: Tenant;
  let customer: { email: string; fullName: string };
  let quote: { id: string; title: string };

  test.beforeAll(async () => {
    tenant = await createTestTenant("customer-book");
    customer = { email: "d-customer@e2e.example.com", fullName: "E2E Book Customer" };
    const lead = await seedLead(tenant, {
      title: "E2E Bookable quote",
      category: "consumer_unit",
      contact: {
        name: customer.fullName,
        email: customer.email,
        phone: "07700 900456",
        postcode: "SK8 3NJ",
      },
      urgency: "this_week",
    });
    const customerResult = await seedCustomer(tenant, {
      email: customer.email,
      password: CUSTOMER_PASSWORD,
      fullName: customer.fullName,
      phone: "07700 900456",
      quoteRequestId: lead.id,
    });
    const quoteResult = await seedSentQuote(tenant, {
      title: "E2E Bookable quote",
      contactId: customerResult.customer.contact_id,
      quoteRequestId: lead.id,
    });
    quote = quoteResult;
  });

  test("customer accepts a sent quote and books a slot", async ({ page }) => {
    await loginAsCustomer(page, tenant, { email: customer.email, password: CUSTOMER_PASSWORD });

    await tap(page, `quote-card-${quote.id}`);
    await waitText(page, quote.title);
    await tapText(page, "Accept quote");
    await waitText(page, "Book a date");

    await tap(page, "book-day-0");
    await tap(page, "book-time-0");
    await tapText(page, "Confirm booking");

    // Should land on the customer calendar.
    await waitText(page, "Appointments");
    await waitText(page, quote.title, 60000);
  });
});

test.describe.serial("E — Trade job lifecycle + invoice", () => {
  let tenant: Tenant;
  let job: { id: string; title: string };

  test.beforeAll(async () => {
    tenant = await createTestTenant("job-lifecycle");
    const d = new Date();
    const pad = (n: number) => String(n).padStart(2, "0");
    const scheduledStart = `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T09:00:00`;
    const created = await seedScheduledJob(tenant, {
      title: "E2E Lifecycle job",
      scheduledStart,
    });
    job = created;
  });

  test("trade owner completes a job and raises an invoice", async ({ page }) => {
    await loginAsTradeOwner(page, tenant);
    await waitText(page, "Dashboard");

    await page.goto(`/(trade)/job/${job.id}`, { waitUntil: "networkidle" });
    await waitText(page, "Job detail");

    await tap(page, "job-start");
    await waitForJob(tenant, "E2E Lifecycle job", "in_progress", 30000);

    await tap(page, "job-complete");
    await waitForJob(tenant, "E2E Lifecycle job", "completed", 30000);

    // Quote-less job: job-create-invoice no longer invoices inline — it opens
    // the AI invoice-create page (review/adjust lines → submit). Jobs that DO
    // have a quote still convert their quote lines in place; this seeded job
    // has none, which is the path that regressed.
    await tap(page, "job-create-invoice");
    await waitText(page, "New invoice");
    // Add one line by hand so the group stays deterministic (no live LLM).
    await fill(page, "invoice-line-description-0", "E2E Lifecycle job");
    await fill(page, "invoice-line-price-0", "480.00");
    await tap(page, "invoice-create-submit");

    // Submit lands on the invoice detail page (draft); send it from there.
    await page
      .locator('[data-testid="invoice-send"]')
      .waitFor({ state: "visible", timeout: 30000 });
    await tap(page, "invoice-send");
    const sent = (await waitForInvoice(tenant, "E2E Lifecycle job", "sent", 30000)) as {
      id: string;
    };

    // Sending navigates back to the job; reopen the invoice and mark it paid.
    await page.goto(`/(trade)/invoice/${sent.id}`, { waitUntil: "networkidle" });
    await page
      .locator('[data-testid="invoice-mark-paid"]')
      .waitFor({ state: "visible", timeout: 30000 });
    await tap(page, "invoice-mark-paid");
    await waitText(page, "Payment received");

    await waitForInvoice(tenant, "E2E Lifecycle job", "paid", 30000);
  });
});

test.describe.serial("E2 — Invoice deep links and staff detail", () => {
  let tenant: Tenant;
  let job: { id: string; title: string };
  let invoiceId: string;

  test.beforeAll(async () => {
    tenant = await createTestTenant("invoice-deep-links");
    job = await seedScheduledJob(tenant, { title: "E2E Deep-linked invoice" });
  });

  test("jobId-only create link resolves the contact and submits through the staff API", async ({
    page,
  }) => {
    await loginAsTradeOwner(page, tenant);
    const navigationWarnings: string[] = [];
    page.on("console", (message) => {
      if (["warning", "error"].includes(message.type())) navigationWarnings.push(message.text());
    });

    const jobResponsePromise = page.waitForResponse(
      (response) =>
        response.request().method() === "GET" &&
        new URL(response.url()).pathname === `/jobs/${job.id}`
    );
    await page.goto(`/(trade)/invoice/new?jobId=${encodeURIComponent(job.id)}`, {
      waitUntil: "networkidle",
    });
    expect((await jobResponsePromise).status()).toBe(200);
    await waitText(page, "New invoice");
    await waitText(page, job.title);

    await fill(page, "invoice-line-description-0", job.title);
    await fill(page, "invoice-line-price-0", "120.00");
    const createRequestPromise = page.waitForRequest(
      (request) => request.method() === "POST" && new URL(request.url()).pathname === "/invoices"
    );
    await tap(page, "invoice-create-submit");
    const createRequest = await createRequestPromise;
    expect(createRequest.postDataJSON()).toMatchObject({
      contact_id: expect.any(String),
      job_id: job.id,
    });
    const createResponse = await createRequest.response();
    expect(createResponse?.ok()).toBe(true);
    invoiceId = ((await createResponse?.json()) as { id: string }).id;

    await page.locator('[data-testid="invoice-send"]').waitFor({
      state: "visible",
      timeout: 30000,
    });
    expect(
      navigationWarnings.filter(
        (warning) =>
          /call navigate\(\).*useEffect/i.test(warning) || /Cannot update a component/i.test(warning)
      )
    ).toEqual([]);
  });

  test("staff invoice detail uses the tenant-scoped endpoint and renders", async ({ page }) => {
    await loginAsTradeOwner(page, tenant);
    const customerInvoiceRequests: string[] = [];
    page.on("request", (request) => {
      if (new URL(request.url()).pathname.startsWith("/customer/invoices/")) {
        customerInvoiceRequests.push(request.url());
      }
    });
    const invoiceResponsePromise = page.waitForResponse(
      (response) =>
        response.request().method() === "GET" &&
        new URL(response.url()).pathname === `/invoices/${invoiceId}`
    );

    await page.goto(`/(trade)/invoice/${invoiceId}`, { waitUntil: "networkidle" });
    expect((await invoiceResponsePromise).status()).toBe(200);
    await page.locator('[data-testid="invoice-send"]').waitFor({
      state: "visible",
      timeout: 30000,
    });
    await waitText(page, job.title);
    expect(customerInvoiceRequests).toEqual([]);
  });
});

test.describe.serial("F — In-app chat", () => {
  let tenant: Tenant;
  let customer: { email: string; fullName: string };
  let leadId: string;

  test.beforeAll(async () => {
    // Chat is a Pro capability; the deterministic staging provider still uses
    // the complete generation, persistence and review path.
    test.setTimeout(600_000);
    tenant = await createTestTenant("chat", { planKey: "pro" });
    customer = { email: "f-customer@e2e.example.com", fullName: "E2E Chat Customer" };
    const lead = await seedLead(tenant, {
      title: "E2E Chat lead",
      category: "consumer_unit",
      contact: {
        name: customer.fullName,
        email: customer.email,
        phone: "07700 900789",
        postcode: "SK8 3NJ",
      },
      urgency: "this_week",
      // Deliberately omit the number of circuits so the AI has an obvious,
      // contextual gap to ask about. The property profile is included so the
      // question can reference real details from the request.
      structuredData: {
        property: { type: "detached", age: "post_2000", bedrooms: 3, parking: true, tenure: "owner" },
        questionnaire: { consumer_unit: { reason: "old_fuse_wire", known_faults: "none", occupied: "yes" } },
        notes: "Want to upgrade to a modern RCBO board.",
      },
    });
    leadId = lead.id;
    await seedCustomer(tenant, {
      email: customer.email,
      password: CUSTOMER_PASSWORD,
      fullName: customer.fullName,
      phone: "07700 900789",
      quoteRequestId: leadId,
    });
    // Seed four question turns (with interleaved customer replies). The post-reply
    // follow-up in the test is then deterministically the FINAL turn, which the
    // backend always closes — confident closure ("…notified…") or turn-cap
    // callback closure ("…give you a call…"), matching the product's dual-closure
    // design. Early high-confidence closures make extra turns no-ops.
    await seedCommunication(tenant, { quoteRequestId: leadId, turns: 4 });
  });

  // Keep the slower end-to-end path available for deterministic and live-provider runs.
  test.slow();
  test("customer replies to an AI assistant follow-up", async ({ page }) => {
    await loginAsCustomer(page, tenant, { email: customer.email, password: CUSTOMER_PASSWORD });

    // The AI assistant banner opens messages for the first request.
    await tap(page, "customer-ai-banner");
    // Wait for the chat screen to load with the seeded AI follow-up message.
    await page.locator('[data-testid="chat-composer"]').waitFor({ state: "visible", timeout: 30000 });
    await expect(page.getByText(/circuits|fuse box|fusebox/i).last()).toBeVisible();

    // Verify the AI question is contextual (references circuits/fuse box) and
    // not a generic "tell us more" message.
    const pageText = (await bodyText(page)).toLowerCase();
    expect(
      pageText.includes("circuits") || pageText.includes("fuse box") || pageText.includes("fusebox"),
      `Expected a contextual AI follow-up about circuits, got: ${pageText}`
    ).toBeTruthy();

    const reply = "It has 8 circuits including the main switch.";
    await fill(page, "chat-composer", reply);
    await tap(page, "chat-send");
    await waitText(page, reply);

    // The thread always closes — on LLM confidence or, failing that, at the
    // turn cap (the backend then forces a callback closure; both paths set
    // ai_metadata.complete=true). How many questions the LLM spends before
    // the in-test reply varies (early confident closures make seeded turns
    // no-ops), so this reply may not be the final turn: poll through any
    // extra AI turns until the last message is a closure, with a bounded deadline.
    type ChatMessage = {
      body: string;
      sender_role: string;
      ai_metadata: { complete?: boolean; confidence?: number } | null;
    };
    const closurePattern = /notified|give you a call/;
    const deadline = Date.now() + 8 * 60_000;
    let messages: ChatMessage[] = [];
    let finalAi: ChatMessage | undefined;
    for (;;) {
      messages = (await api(tenant, `/communications?quote_request_id=${leadId}`)) as ChatMessage[];
      const aiMessages = messages.filter((m) => m.sender_role === "ai");
      finalAi = aiMessages[aiMessages.length - 1];
      if (finalAi?.ai_metadata?.complete === true) break;
      if (Date.now() > deadline) break;
      await sleep(20_000);
    }

    // Assert the backend thread contains the reply and the final AI closure.
    const replyMessage = messages.find(
      (m) => m.sender_role === "customer" && m.body === reply
    );
    expect(replyMessage).toBeTruthy();
    expect(finalAi, "thread did not close within 8 minutes").toBeTruthy();
    // Dual-closure design: confident closure ("…notified…") or turn-cap
    // callback closure ("…give you a call…").
    expect(finalAi!.body?.toLowerCase()).toMatch(closurePattern);
    expect(finalAi!.ai_metadata?.complete).toBe(true);
  });
});

test.describe.serial("G — Fresh business signup", () => {
  test("owner starts the business signup wizard from the entry screen", async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    // Full-onboarding coverage lives in a dedicated wizard suite;
    // this smoke asserts the register-business path opens the onboarding
    // wizard rather than a broken dead-end. The wizard header shows
    // "Onboarding" until the business name is set, so we anchor on that.
    await page.goto("/", { waitUntil: "networkidle" });
    await page
      .locator('[data-testid="role-select"]')
      .waitFor({ state: "visible", timeout: 120000 });
    await tap(page, "role-electrician");
    await tap(page, "entry-register-trade");
    await waitText(page, "Onboarding", 30000);
    await waitText(page, "A short, guided setup");
    for (const label of ["Account", "Business", "Address", "Tax", "Compliance", "Services", "Launch"]) {
      await expect(page.getByText(label, { exact: true })).toBeVisible();
    }
  });

  test("owner resumes the saved wizard step and credentials after reload (#482)", async ({ page }) => {
    const email = `resume-${Date.now()}@e2e.example.com`;
    const persistedStep = () =>
      page.evaluate(() => {
        const raw = localStorage.getItem("mtp_onboarding_draft_v1");
        const draft = raw ? (JSON.parse(raw) as { stepIndex?: number }) : null;
        return draft?.stepIndex ?? -1;
      });
    await page.goto("/", { waitUntil: "networkidle" });
    await page
      .locator('[data-testid="role-select"]')
      .waitFor({ state: "visible", timeout: 120000 });
    await tap(page, "role-electrician");
    await tap(page, "entry-register-trade");
    await tapText(page, "Create my account");
    await waitText(page, "Create your account");
    await page.getByPlaceholder("Full name").fill("E2E Resume Owner");
    await page.getByPlaceholder("you@business.com").fill(email);
    await page.getByPlaceholder("07700 123 456").fill("07700 900778");
    await page.getByPlaceholder("At least 8 characters").fill("E2E-Resume-1");
    await tap(page, "account-terms-checkbox");
    await tapText(page, "Continue");
    await waitText(page, "Business identity");
    await expect.poll(persistedStep).toBe(2);

    await page.reload({ waitUntil: "networkidle" });
    await waitText(page, "Business identity");
    await expect(page.getByText("Create my account", { exact: true })).toHaveCount(0);

    await tap(page, "back-button");
    await waitText(page, "Create your account");
    await expect(page.getByPlaceholder("Full name")).toHaveValue("E2E Resume Owner");
    await expect(page.getByPlaceholder("you@business.com")).toHaveValue(email);
    await expect(page.getByPlaceholder("07700 123 456")).toHaveValue("07700 900778");
    await expect(page.getByPlaceholder("At least 8 characters")).toHaveValue("E2E-Resume-1");
    await tapText(page, "Continue");
    await waitText(page, "Business identity");

    await page.getByPlaceholder("e.g. Smith Electrical Ltd").fill("E2E Resume Electrical");
    await tapText(page, "Continue");
    await waitText(page, "Address & service area");
    await expect.poll(persistedStep).toBe(3);
    await page.reload({ waitUntil: "networkidle" });
    await waitText(page, "Address & service area");
    await tap(page, "back-button");
    await expect(page.getByPlaceholder("e.g. Smith Electrical Ltd")).toHaveValue(
      "E2E Resume Electrical"
    );
  });

  test("owner drives the signup wizard to plan selection without a 500 (C23)", async ({ page }) => {
    const email = `signup-${Date.now()}@e2e.example.com`;
    await page.goto("/", { waitUntil: "networkidle" });
    await page
      .locator('[data-testid="role-select"]')
      .waitFor({ state: "visible", timeout: 120000 });
    await tap(page, "role-electrician");
    await tap(page, "entry-register-trade");
    await waitText(page, "Onboarding", 30000);

    // Welcome → account. The wizard's FormFields have no testIDs, so the
    // steps are driven by their placeholders/button copy.
    await tapText(page, "Create my account");
    await waitText(page, "Create your account");
    await page.getByPlaceholder("Full name").fill("E2E Signup Owner");
    await page.getByPlaceholder("you@business.com").fill(email);
    await page.getByPlaceholder("07700 123 456").fill("07700 900777");
    await page.getByPlaceholder("At least 8 characters").fill("E2E-Signup-1");
    await tap(page, "account-terms-checkbox");
    await tapText(page, "Continue");

    // Business identity — only the trading name is required.
    await waitText(page, "Business identity");
    await page.getByPlaceholder("e.g. Smith Electrical Ltd").fill("E2E Signup Electrical");
    await page.getByPlaceholder("YYYY").fill("9999");
    await page.getByPlaceholder("https://...").fill("not-a-url");
    await page.getByPlaceholder("e.g. 6").fill("-5");
    await page.getByPlaceholder("e.g. 45").fill("-1");
    await tapText(page, "Continue");
    await waitText(page, "Enter a year between");
    await waitText(page, "Enter a full http:// or https:// website address.");
    await waitText(page, "Enter zero or a positive whole number.");

    // Preserve the entered values after errors, then prove valid boundaries
    // and optional blanks can advance.
    await expect(page.getByPlaceholder("YYYY")).toHaveValue("9999");
    await page.getByPlaceholder("YYYY").fill("1800");
    await page.getByPlaceholder("https://...").fill("");
    await page.getByPlaceholder("e.g. 6").fill("0");
    await page.getByPlaceholder("e.g. 45").fill("0");
    await tapText(page, "Continue");

    // Address & service area — postcode + address are required.
    await waitText(page, "Address & service area");
    await page.getByPlaceholder("e.g. SK8 3NJ").fill("SK8 3NJ");
    await page.getByPlaceholder("Full trading address").fill("1 E2E Way, Cheadle");
    await tapText(page, "Continue");

    // Tax & VAT (defaults to not VAT-registered) and Compliance (all optional).
    await waitText(page, "Tax & VAT");
    await tapText(page, "Continue");
    await waitText(page, "Compliance & credentials");
    await tapText(page, "Continue");

    // Services — at least one selection is required.
    await waitText(page, "Services offered");
    await tapText(page, "Consumer unit");
    await tapText(page, "Continue");

    // Branding — keep the default colour.
    await waitText(page, "Branding");
    await page.getByTestId("branding-review-url").fill("not-a-url");
    await waitText(page, "This doesn't look like a full https:// link");
    await tap(page, "branding-continue");
    await expect(page.getByText("Branding", { exact: true })).toBeVisible();
    await page.getByTestId("branding-review-url").fill("");
    await tap(page, "branding-continue");

    // Select the trial tier before registration so the tenant and legal
    // acceptance record are created with the same plan.
    await waitText(page, "Choose your plan", 60000);
    await page.locator('[data-testid="plan-sole_trader"]').waitFor({ state: "visible", timeout: 30000 });
    await page.locator('[data-testid="plan-pro"]').waitFor({ state: "visible", timeout: 30000 });
    await page.locator('[data-testid="plan-team"]').waitFor({ state: "visible", timeout: 30000 });
    await waitText(page, "Subscription options are available after account setup.", 30000);
    await expect(page.getByTestId("plan-store-options")).toBeVisible();
    // Featured Pro is preselected (#690), so Continue is live on arrival —
    // it must not be aria-disabled before any tap.
    await expect(page.getByTestId("plan-continue")).not.toHaveAttribute("aria-disabled", "true");
    await tap(page, "plan-pro");
    await tap(page, "plan-continue");

    // Review & launch — this provisions the tenant (finishRegistration).
    await waitText(page, "Review & launch");
    await waitText(page, "Continue");
    await tap(page, "onboarding-choose-plan");

    // Bank details — required for every invoice (#189).
    await waitText(page, "Where should customers pay you?", 60000);
    await page.getByPlaceholder("e.g. J Smith Electrical Ltd").fill("E2E Signup Electrical");
    await page.getByPlaceholder("12-34-56").fill("12-34-56");
    await page.getByPlaceholder("12345678").fill("12345678");
    await tap(page, "onboarding-payment-details-save");

    // Card-payments gate (#188) — skip Stripe; it stays activatable in Settings.
    await waitText(page, "Will you take card payments?", 60000);
    await tap(page, "onboarding-card-payments-no");
    expect(await bodyText(page)).not.toMatch(/internal server error|\b500\b|payment setup failed/i);
    // Final continue must be idempotent: rapid double activation should still
    // complete onboarding once and land on Dashboard (not Customers).
    await page.locator('[data-testid="onboarding-card-payments-continue"]').dblclick({ delay: 25 });
    // The signup trial takes the new business straight to the dashboard.
    await page.waitForURL(/\/dashboard(?:$|[?#/])/, { timeout: 60000 });
    expect(page.url()).not.toMatch(/\/customers(?:$|[?#/])/);
  });
});

test.describe.serial("H — Refine quote round-trip", () => {
  let tenant: Tenant;
  let quoteId: string;

  test.beforeAll(async () => {
    test.setTimeout(600_000);
    tenant = await createTestTenant("refine");
    const customer = { email: `refine-${Date.now()}@e2e.example.com`, fullName: "E2E Refine" };
    const lead = await seedLead(tenant, {
      title: "Refine baseline — kitchen sockets",
      category: "sockets",
      contact: {
        name: customer.fullName,
        email: customer.email,
        phone: "07700 900901",
        postcode: "SK8 3NJ",
      },
      urgency: "this_week",
      structuredData: { notes: "Two extra doubles in the kitchen." },
    });
    // Kick off the first AI quote so we have something to refine.
    const generated = (await api(tenant, "/quotes/generate", {
      method: "POST",
      body: { quote_request_id: lead.id },
    })) as { id: string };
    quoteId = generated.id;
  });

  test.slow();
  test("owner refines an AI-drafted quote and the totals update", async ({ page }) => {
    await loginAsTradeOwner(page, tenant);
    await page.goto(`/(trade)/quote/${quoteId}`, { waitUntil: "networkidle" });
    await waitText(page, "Review quote", 30000);

    // Capture the baseline total from the DB then submit a refine.
    const before = (await api(tenant, `/quotes/${quoteId}`)) as { total: string };
    await expect(page.getByTestId("ai-processing-refine")).toBeVisible();
    await fill(page, "refine-instructions", "Add a second RCBO on the new circuit for redundancy.");
    await tap(page, "refine-submit");

    // A slow refine shows the skeleton and leave-page banner (C10). The staging
    // double can finish before this assertion starts, so also accept the
    // completed feedback state; the API total assertion below remains required.
    const skeleton = page.locator('[data-testid="refine-skeleton"]');
    const feedback = page.getByTestId("refine-feedback-card");
    const firstState = await Promise.race([
      skeleton.waitFor({ state: "visible", timeout: 30000 }).then(() => "skeleton"),
      feedback.waitFor({ state: "visible", timeout: 30000 }).then(() => "complete"),
    ]);
    if (firstState === "skeleton") {
      await page.locator('[data-testid="refine-banner"]').waitFor({ state: "visible" });
    }

    // Refine calls Kimi (60-120s). Poll the API for the total to change.
    let after = before;
    const deadline = Date.now() + 240_000;
    while (Date.now() < deadline) {
      after = (await api(tenant, `/quotes/${quoteId}`)) as { total: string };
      if (after.total !== before.total) break;
      await sleep(3000);
    }
    expect(after.total, "refine did not change quote total").not.toBe(before.total);

    // The skeleton clears once the refined quote comes back.
    await page
      .locator('[data-testid="refine-skeleton"]')
      .waitFor({ state: "detached", timeout: 30000 });
  });
});

test.describe.serial("I — Multi-user tenant (owner + engineer)", () => {
  let tenant: Tenant;
  let engineerEmail: string;
  const engineerPassword = "EngineerTest1!";

  test.beforeAll(async () => {
    tenant = await createTestTenant("multi-user");
    engineerEmail = `engineer-${Date.now()}@e2e.example.com`;
    // Owner is created by createTestTenant. Provision the engineer via the
    // same /users endpoint the settings page uses.
    await api(tenant, "/users", {
      method: "POST",
      body: {
        email: engineerEmail,
        password: engineerPassword,
        full_name: "E2E Engineer",
        role: "engineer",
      },
    });
  });

  test("engineer logs in and lands on the dashboard", async ({ page }) => {
    // Engineer login reuses the trade login form; only the identity differs.
    await page.goto("/", { waitUntil: "networkidle" });
    await page
      .locator('[data-testid="role-select"]')
      .waitFor({ state: "visible", timeout: 120000 });
    await tap(page, "role-electrician");
    await tap(page, "entry-trade-login");
    await waitText(page, "Electrician login");
    await fill(page, "login-email", engineerEmail);
    await fill(page, "login-password", engineerPassword);
    await tap(page, "login-submit");
    await waitText(page, "Dashboard", 60000);
  });
});
