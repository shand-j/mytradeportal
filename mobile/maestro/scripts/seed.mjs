/**
 * Seed / reset helper for the Maestro smoke suite.
 *
 * Idempotent: safe to run repeatedly. It ensures a single test contact and a
 * completed test job exist for the demo tenant and prints environment variables
 * that the Maestro flows consume. Old data created by previous Maestro runs is
 * soft-cleaned so the suite does not accumulate noise.
 */

const API_BASE = process.env.MAESTRO_API_BASE ?? "http://localhost:8002";
const TENANT_SLUG = process.env.MAESTRO_TENANT_SLUG ?? "demo";
const ADMIN_EMAIL = process.env.MAESTRO_TRADE_EMAIL ?? "owner@demo.trade";
const ADMIN_PASSWORD = process.env.MAESTRO_TRADE_PASSWORD ?? "demo123";

const TEST_CONTACT_EMAIL = "maestro-smoke@example.test";
const TEST_CONTACT_NAME = "Maestro Smoke Customer";

async function api(path, { method = "GET", body, auth } = {}) {
  const headers = { Accept: "application/json" };
  if (body) headers["Content-Type"] = "application/json";
  if (auth) {
    headers["Authorization"] = `Bearer ${auth.token}`;
    headers["X-Tenant-ID"] = auth.tenantId;
  }
  const res = await fetch(`${API_BASE}${path}`, {
    method,
    headers,
    body: body ? JSON.stringify(body) : undefined,
  });
  const text = await res.text();
  const payload = text ? JSON.parse(text) : null;
  if (!res.ok) {
    throw new Error(`${method} ${path} -> ${res.status}: ${text}`);
  }
  return payload;
}

async function login() {
  const tokenRes = await api("/auth/token", {
    method: "POST",
    auth: false,
    body: { email: ADMIN_EMAIL, password: ADMIN_PASSWORD },
  });
  const tenantId = tokenRes.user?.tenant_id ?? tokenRes.user?.tenantId;
  const tenantSlug = tokenRes.tenant_slug ?? TENANT_SLUG;
  return {
    token: tokenRes.access_token,
    tenantId,
    tenantSlug,
  };
}

async function findTestContact(auth) {
  const contacts = await api("/contacts", { auth });
  return contacts.find((c) => c.email === TEST_CONTACT_EMAIL);
}

async function cleanupOldSmokeData(auth) {
  // Delete stale invoices/quotes/jobs tied to the smoke contact so the next
  // run starts from a known state. This is best-effort; foreign-key chains are
  // handled by backend ON DELETE where configured.
  const contact = await findTestContact(auth);
  if (!contact) return;

  for (const endpoint of ["/invoices", "/quotes", "/jobs"]) {
    const rows = await api(endpoint, { auth });
    for (const row of rows) {
      if (row.contact_id === contact.id || row.contactId === contact.id) {
        try {
          await api(`${endpoint}/${row.id}`, { method: "DELETE", auth });
        } catch {
          // Some entities do not support DELETE; leave them.
        }
      }
    }
  }
}

async function assertCertificatePlan(auth) {
  const subscription = await api("/billing/subscription", { auth });
  const planKey = subscription.plan_key ?? subscription.planKey ?? "";
  if (!["pro", "team", "business"].includes(planKey)) {
    throw new Error(
      `Maestro certificate flow requires a Pro/Team plan; demo tenant is on ${planKey}. ` +
        "Set SEED_PLAN_KEY=pro when seeding the demo tenant, or upgrade via billing."
    );
  }
}

async function createCompletedJob(auth, contact) {
  const start = new Date();
  start.setMinutes(0, 0, 0);
  const end = new Date(start.getTime() + 2 * 60 * 60 * 1000);
  const job = await api("/jobs", {
    method: "POST",
    auth,
    body: {
      contact_id: contact.id,
      title: "Maestro EICR inspection",
      description: "Completed job for certificate smoke flow.",
      scheduled_start: start.toISOString(),
      scheduled_end: end.toISOString(),
    },
  });
  await api(`/jobs/${job.id}/complete`, { method: "POST", auth });
  return job;
}

async function createSmokeQuote(auth, contact) {
  const quote = await api("/quotes", {
    method: "POST",
    auth,
    body: {
      contact_id: contact.id,
      title: "Maestro share-out quote",
      description: "Smoke test quote for share-out flow.",
      line_items: [
        { description: "Smoke test line", quantity: 1, unit_price: "100.00", unit: "item" },
      ],
    },
  });
  // Convert-to-job is only offered for sent/accepted quotes (#741), so
  // mark the smoke quote sent. Email to the .test contact is non-fatal.
  await api(`/quotes/${quote.id}/send`, { method: "POST", auth });
  return quote;
}

async function main() {
  const auth = await login();
  await cleanupOldSmokeData(auth);

  let contact = await findTestContact(auth);
  if (!contact) {
    contact = await api("/contacts", {
      method: "POST",
      auth,
      body: {
        name: TEST_CONTACT_NAME,
        email: TEST_CONTACT_EMAIL,
        phone: "07700 900000",
        postcode: "M20 1AA",
        address: "1 Maestro Road, Manchester",
      },
    });
  }

  await assertCertificatePlan(auth);
  const job = await createCompletedJob(auth, contact);
  const quote = await createSmokeQuote(auth, contact);

  // Print shell-compatible exports for the GitHub Actions workflow to source.
  console.log(`MAESTRO_API_BASE=${API_BASE}`);
  console.log(`MAESTRO_TENANT_SLUG=${auth.tenantSlug}`);
  console.log(`MAESTRO_CONTACT_ID=${contact.id}`);
  console.log(`MAESTRO_CUSTOMER_NAME=${encodeURIComponent(contact.name)}`);
  console.log(`MAESTRO_JOB_ID=${job.id}`);
  console.log(`MAESTRO_QUOTE_ID=${quote.id}`);
}

main().catch((err) => {
  console.error(err.message);
  process.exit(1);
});
