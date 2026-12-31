import { beforeEach, describe, expect, it, vi } from "vitest";
import { api, ApiError } from "../lib/apiClient";
import { loginWithToken } from "./auth";
import { checkEmailAvailability, registerBusiness } from "./onboarding";

vi.mock("../lib/apiClient", () => ({
  api: { get: vi.fn(), post: vi.fn(), patch: vi.fn() },
  ApiError: class ApiError extends Error {
    status: number;
    detail: string;
    constructor(status: number, detail: string) {
      super(detail);
      this.status = status;
      this.detail = detail;
    }
  },
}));

vi.mock("./auth", () => ({ loginWithToken: vi.fn() }));

const input = {
  fullName: "Alex Volt",
  email: "alex@example.co.uk",
  password: "secure-password-123",
  phone: "07700900001",
  termsAccepted: true,
  planKey: "sole_trader" as const,
  tradingName: "Volt Test Electrical",
  address: "1 Test Street, Manchester",
  postcode: "M1 1AA",
};

describe("onboarding public signup (#689)", () => {
  beforeEach(() => vi.clearAllMocks());

  it("registers via /auth/signup with no setup-token header", async () => {
    vi.mocked(api.post).mockResolvedValue({ tenantSlug: "volt-test-abc123" });
    vi.mocked(api.patch).mockResolvedValue({});
    vi.mocked(loginWithToken).mockResolvedValue({
      user: { id: "u1" } as never,
      tenantSlug: "volt-test-abc123",
    });

    await registerBusiness(input);

    expect(api.post).toHaveBeenCalledWith(
      "/auth/signup",
      expect.objectContaining({
        businessName: "Volt Test Electrical",
        address: "1 Test Street, Manchester",
        postcode: "M1 1AA",
        interval: "month",
        source: "native_onboarding",
      }),
      { auth: false }
    );
    expect(loginWithToken).toHaveBeenCalledWith(
      input.email,
      input.password,
      "volt-test-abc123"
    );
  });

  it("re-records steps and retries launch on pending-steps rejection (#702)", async () => {
    let launchAttempts = 0;
    vi.mocked(api.post).mockImplementation(async (path: string) => {
      if (path === "/auth/signup") return { tenantSlug: "volt-test-abc123" };
      if (path === "/onboarding/launch") {
        launchAttempts += 1;
        if (launchAttempts === 1) {
          throw new ApiError(400, "Cannot launch; pending steps: business_identity");
        }
        return {};
      }
      return {};
    });
    vi.mocked(api.patch).mockResolvedValue({});
    vi.mocked(loginWithToken).mockResolvedValue({
      user: { id: "u1" } as never,
      tenantSlug: "volt-test-abc123",
    });

    await registerBusiness({
      ...input,
      identity: { tradingName: input.tradingName },
      compliance: { scheme: "niceic" },
      services: ["eicr"],
    });

    expect(launchAttempts).toBe(2);
    // Steps recorded twice: initial pass + recovery pass.
    const identityCalls = vi
      .mocked(api.patch)
      .mock.calls.filter(([path]) => path === "/onboarding/step/business_identity");
    expect(identityCalls).toHaveLength(2);
  });

  it("checks email availability via the public endpoint", async () => {
    vi.mocked(api.get).mockResolvedValue({ email: input.email, available: true });
    await expect(checkEmailAvailability(input.email)).resolves.toBe(true);
    expect(api.get).toHaveBeenCalledWith(
      `/auth/email-availability?email=${encodeURIComponent(input.email)}`,
      { auth: false }
    );
  });
});
