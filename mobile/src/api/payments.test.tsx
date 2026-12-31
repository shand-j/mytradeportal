import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { renderHook, waitFor } from "@testing-library/react";
import { type ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { stripeBounceUrl, usePaymentsStatus, type PaymentsStatus } from "./payments";
import { ApiError, NetworkError } from "../lib/apiClient";

const mockGet = vi.fn();

vi.mock("../lib/apiClient", () => ({
  api: {
    get: (...args: unknown[]) => mockGet(...args),
    post: vi.fn(),
    patch: vi.fn(),
    delete: vi.fn(),
  },
  NetworkError: class NetworkError extends Error {
    constructor(message = "Network unavailable") {
      super(message);
      this.name = "NetworkError";
    }
  },
  ApiError: class ApiError extends Error {
    status: number;
    detail: string;
    code: string | null;
    constructor(status: number, detail: string, code: string | null = null) {
      super(detail);
      this.name = "ApiError";
      this.status = status;
      this.detail = detail;
      this.code = code;
    }
  },
}));

const status: PaymentsStatus = {
  stripeConfigured: true,
  connected: true,
  stripeAccountId: "acct_123",
  detailsSubmitted: true,
  chargesEnabled: false,
  payoutsEnabled: true,
  onboardingComplete: false,
  acceptCardDefault: false,
  bnplEnabled: false,
};

function wrapper(client: QueryClient) {
  return function Wrapper({ children }: { children: ReactNode }) {
    return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
  };
}

describe("usePaymentsStatus", () => {
  let client: QueryClient;

  beforeEach(() => {
    mockGet.mockReset();
    client = new QueryClient({
      defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
    });
  });

  it("retries transient NetworkErrors and returns fresh status", async () => {
    let calls = 0;
    mockGet.mockImplementation(() => {
      calls++;
      if (calls === 1) {
        return Promise.reject(new NetworkError());
      }
      return Promise.resolve(status);
    });

    const { result } = renderHook(() => usePaymentsStatus(), {
      wrapper: wrapper(client),
    });

    await waitFor(() => expect(result.current.isSuccess).toBe(true), { timeout: 10_000 });
    expect(calls).toBe(2);
    expect(result.current.data).toEqual(status);
  });

  it("does not retry client/auth errors", async () => {
    let calls = 0;
    mockGet.mockImplementation(() => {
      calls++;
      return Promise.reject(new ApiError(401, "Unauthorized", "unauthorized"));
    });

    const { result } = renderHook(() => usePaymentsStatus(), {
      wrapper: wrapper(client),
    });

    await waitFor(() => expect(result.current.isError).toBe(true));
    expect(calls).toBe(1);
    expect(result.current.error).toBeInstanceOf(ApiError);
  });

});

describe("stripeBounceUrl", () => {
  it("wraps an mtp:// deep link in the landing bounce page", () => {
    expect(stripeBounceUrl("mtp://payments/stripe-return")).toBe(
      "https://www.mytradeportal.co.uk/payments/stripe-bounce?next=mtp%3A%2F%2Fpayments%2Fstripe-return"
    );
  });

  it("encodes query parameters in the deep link", () => {
    expect(stripeBounceUrl("mtp://payments/stripe-return?result=success")).toBe(
      "https://www.mytradeportal.co.uk/payments/stripe-bounce?next=mtp%3A%2F%2Fpayments%2Fstripe-return%3Fresult%3Dsuccess"
    );
  });
});
