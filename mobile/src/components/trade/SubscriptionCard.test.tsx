import { fireEvent, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { SubscriptionCard } from "./SubscriptionCard";
import type { EntitlementRead, SubscriptionRead } from "../../api/billing";
import { renderWithProviders, testQueryClient } from "../../test-utils";

const cancelSubscriptionAtPeriodEnd = vi.fn();
const manageSubscriptions = vi.fn();

vi.mock("../../api/billing", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../../api/billing")>()),
  cancelSubscriptionAtPeriodEnd: (...args: unknown[]) => cancelSubscriptionAtPeriodEnd(...args),
}));

vi.mock("../../hooks/useSteeringFlag", () => ({
  useSteeringFlag: () => ({ allowExternalPurchase: false }),
}));

vi.mock("../../store/subscriptionStore", () => ({
  useSubscriptionStore: (selector: (state: unknown) => unknown) => selector({
    loading: false,
    manageSubscriptions,
  }),
}));

const subscription: SubscriptionRead = {
  id: "subscription-1",
  planKey: "pro",
  status: "active",
  paddleSubscriptionId: "sub_paddle_1",
  paddleCustomerId: "ctm_1",
  trialEndsAt: null,
  trialExtendedAt: null,
  currentPeriodStart: "2026-12-01T00:00:00Z",
  currentPeriodEnd: "2027-01-01T00:00:00Z",
  scheduledChangeAction: null,
  scheduledChangeAt: null,
  canceledAt: null,
  createdAt: "2026-12-01T00:00:00Z",
  updatedAt: "2026-12-01T00:00:00Z",
  seats: 5,
  seatsInUse: 1,
};

const appStoreEntitlement: EntitlementRead = {
  plan: "pro",
  channel: "app_store",
  productId: "com.mytradeportal.launch.pro_monthly",
  subscriptionId: "apple-1",
  status: "active",
  isActive: true,
  autoRenewEnabled: true,
  expiresAt: "2027-01-01T00:00:00Z",
  startedAt: "2026-12-01T00:00:00Z",
  canceledAt: null,
  updatedAt: "2026-12-01T00:00:00Z",
};

const trialingSubscription: SubscriptionRead = {
  ...subscription,
  status: "trialing",
  trialEndsAt: "2027-01-15T00:00:00Z",
  trialExtendedAt: "2026-12-20T00:00:00Z",
  currentPeriodStart: null,
  currentPeriodEnd: null,
};

describe("SubscriptionCard", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    testQueryClient.clear();
    cancelSubscriptionAtPeriodEnd.mockResolvedValue({
      ...subscription,
      scheduledChangeAction: "cancel",
    });
  });

  it("offers direct Paddle cancellation alongside an App Store entitlement", async () => {
    vi.spyOn(window, "confirm").mockReturnValue(true);
    await renderWithProviders(
      <SubscriptionCard subscription={subscription} entitlement={appStoreEntitlement} />
    );

    fireEvent.click(screen.getByTestId("settings-cancel-subscription"));

    await waitFor(() => expect(cancelSubscriptionAtPeriodEnd).toHaveBeenCalledOnce());
  });

  it("shows an extended trial end date with an extension marker", async () => {
    await renderWithProviders(<SubscriptionCard subscription={trialingSubscription} />);

    expect(screen.getByText("Free trial")).toBeTruthy();
    expect(screen.getByText(/Trial ends .*15 Jan.* · extended/)).toBeTruthy();
  });
});
