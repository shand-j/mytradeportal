import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { PaymentMarginReport } from "../../api/payments";
import { PaymentMarginReportScreen } from "./PaymentMarginReportScreen";

const mockGet = vi.fn();

vi.mock("../../lib/apiClient", () => ({
  api: { get: (...args: unknown[]) => mockGet(...args) },
  NetworkError: class NetworkError extends Error {},
}));

const report: PaymentMarginReport = {
  scheduleVersion: "2026-12-29-478",
  enabled: true,
  liveEnabled: false,
  volumeGbp: "2500.00",
  tierIndex: 0,
  tierLabel: "under_5000",
  tierRatePercent: "2.2",
  tierFixedPence: 20,
  nextThresholdGbp: "5000.00",
  nextTierRatePercent: "2.0",
  volumeToNextThresholdGbp: "2500.00",
  progressPercent: "50.00",
  effectiveRatePercent: "2.300",
  totalFeesPence: 6000,
  totalReversedFeesPence: 500,
  netFeesPence: 5500,
  totalStripeCostPence: 4000,
  totalMarginPence: 1500,
  negativeMarginAlert: false,
  tradify: {
    ourSubscriptionPence: 5900,
    ourCardFeesPence: 5500,
    ourTotalCostPence: 11400,
    tradifySubscriptionPence: 11100,
    tradifyCardFeesPence: 4250,
    tradifyTotalCostPence: 15350,
    monthlySavingPence: 3950,
    tradifyUserCount: 3,
    tradifyRatePercent: "1.7",
  },
};

describe("PaymentMarginReportScreen", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockGet.mockResolvedValue(report);
  });

  it("shows tier progress, reconciled margin and total-cost comparison", async () => {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const wrapper = ({ children }: { children: ReactNode }) => (
      <QueryClientProvider client={client}>{children}</QueryClientProvider>
    );

    render(<PaymentMarginReportScreen onClose={vi.fn()} />, { wrapper });

    expect((await screen.findByTestId("payment-margin-tier")).textContent).toBe("2.2% + 20p");
    expect(screen.getByText(/£2,500\.00 to 2\.0% \+ 20p/)).toBeTruthy();
    expect(screen.getByTestId("payment-margin-stripe-cost").textContent).toBe("£40.00");
    expect(screen.getByTestId("payment-margin-total-margin").textContent).toBe("£15.00");
    expect(screen.getByTestId("payment-margin-monthly-saving").textContent).toBe("£39.50/mo");
    expect(screen.getByTestId("payment-margin-live-gate").textContent).toContain(
      "Live card fees remain disabled"
    );
    expect(mockGet).toHaveBeenCalledWith("/payments/margin");
  });
});
