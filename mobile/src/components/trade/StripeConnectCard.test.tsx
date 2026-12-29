import { act, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { StripeConnectCard } from "./StripeConnectCard";
import { resetStores } from "../../test-utils";
import type { PaymentsStatus } from "../../api/payments";

const mockGet = vi.fn();

vi.mock("../../lib/apiClient", () => ({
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

vi.mock("../../hooks/useStripeConnectOnboarding", () => ({
  useStripeConnectOnboarding: () => ({
    start: vi.fn(),
    connecting: false,
    error: null,
    onboarding: null,
  }),
}));

function wrapper(client: QueryClient) {
  return function Wrapper({ children }: { children: ReactNode }) {
    return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
  };
}

const baseStatus: PaymentsStatus = {
  stripeConfigured: true,
  connected: false,
  stripeAccountId: null,
  detailsSubmitted: false,
  chargesEnabled: false,
  payoutsEnabled: false,
  onboardingComplete: false,
  acceptCardDefault: false,
  bnplEnabled: false,
};

describe("StripeConnectCard stale-status flash", () => {
  let client: QueryClient;

  beforeEach(() => {
    vi.clearAllMocks();
    resetStores();
    client = new QueryClient({
      defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
    });
  });

  it("does not present a stale 'Not connected' snapshot while refetching", async () => {
    const staleStatus: PaymentsStatus = { ...baseStatus };
    const freshStatus: PaymentsStatus = {
      ...baseStatus,
      connected: true,
      stripeAccountId: "acct_123",
      detailsSubmitted: true,
      payoutsEnabled: true,
    };

    let resolveFresh: ((value: PaymentsStatus) => void) | undefined;
    mockGet.mockImplementation(
      () => new Promise<PaymentsStatus>((resolve) => {
        resolveFresh = resolve;
      })
    );

    // Simulate stale cached data from a previous session/login.
    client.setQueryData(["payments", "status"], staleStatus);

    render(<StripeConnectCard />, {
      wrapper: wrapper(client),
    });

    // While the fresh request is outstanding, the stale snapshot must not be
    // rendered as the current status.
    expect(screen.queryByText("Not connected")).toBeNull();
    expect(screen.getByTestId("payments-status").textContent).toBe("Loading…");

    act(() => {
      resolveFresh?.(freshStatus);
    });

    await waitFor(() => expect(screen.getByText("Connected — restricted")).toBeTruthy());
    expect(mockGet).toHaveBeenCalledWith("/payments/status");
  });
});
