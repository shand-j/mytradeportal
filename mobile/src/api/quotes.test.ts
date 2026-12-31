import { beforeEach, describe, expect, it, vi } from "vitest";
import * as FileSystem from "expo-file-system/legacy";
import { downloadQuotePdf } from "./quotes";

vi.mock("expo-file-system/legacy", () => ({
  cacheDirectory: "file:///cache/",
  downloadAsync: vi.fn(),
}));

vi.mock("../lib/tokenStorage", () => ({
  tokenStorage: {
    getToken: vi.fn(async () => "test-token"),
    getTenantId: vi.fn(async () => "tenant-123"),
  },
}));

vi.mock("../lib/config", () => ({
  config: { apiBaseUrl: "https://api.example.test" },
}));

vi.mock("../lib/apiClient", () => ({
  AI_TIMEOUT_MS: 1000,
  api: { get: vi.fn(), post: vi.fn(), patch: vi.fn() },
}));

vi.mock("../lib/analytics", () => ({ trackAction: vi.fn() }));

describe("downloadQuotePdf (#695)", () => {
  beforeEach(() => vi.clearAllMocks());

  it("sends Authorization and X-Tenant-ID so the PDF endpoint does not 401", async () => {
    vi.mocked(FileSystem.downloadAsync).mockResolvedValue({
      status: 200,
      uri: "file:///cache/quote-q1.pdf",
    } as never);

    const uri = await downloadQuotePdf("q1");

    expect(uri).toBe("file:///cache/quote-q1.pdf");
    expect(FileSystem.downloadAsync).toHaveBeenCalledWith(
      "https://api.example.test/quotes/q1/pdf",
      "file:///cache/quote-q1.pdf",
      {
        headers: {
          Authorization: "Bearer test-token",
          "X-Tenant-ID": "tenant-123",
        },
      }
    );
  });
});
