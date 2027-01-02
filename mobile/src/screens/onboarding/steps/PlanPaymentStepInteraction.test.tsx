import { fireEvent, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { renderWithProviders, testQueryClient } from "../../../test-utils";
import { PlanPaymentStep } from "./PlanPaymentStep";

vi.mock("../../../api/billing", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../../../api/billing")>()),
  useBillingPlans: () => ({ data: undefined }),
}));

vi.mock("../../../hooks/useSteeringFlag", () => ({
  useSteeringFlag: () => ({ allowExternalPurchase: false }),
}));

describe("PlanPaymentStep selection", () => {
  it("preselects the featured tier so Continue is live on arrival (#690)", async () => {
    const onNext = vi.fn();
    await renderWithProviders(<PlanPaymentStep onNext={onNext} />);

    fireEvent.click(screen.getByTestId("plan-continue"));
    expect(onNext).toHaveBeenCalledWith({ planKey: "pro" });

    fireEvent.click(screen.getByTestId("plan-pro"));
    fireEvent.click(screen.getByTestId("plan-continue"));

    expect(onNext).toHaveBeenCalledWith({ planKey: "pro" });
    testQueryClient.clear();
  });

  it("keeps the persisted tier locked after registration", async () => {
    const onNext = vi.fn();
    await renderWithProviders(
      <PlanPaymentStep data={{ planKey: "pro" }} selectionLocked onNext={onNext} />
    );

    fireEvent.click(screen.getByTestId("plan-team"));
    fireEvent.click(screen.getByTestId("plan-continue"));

    expect(onNext).toHaveBeenCalledWith({ planKey: "pro" });
    testQueryClient.clear();
  });

  it("shows plan prices and trial-end price even without external purchase (UK)", async () => {
    const onNext = vi.fn();
    await renderWithProviders(<PlanPaymentStep onNext={onNext} />);

    // Steering flag is mocked false: prices must still show (displaying a
    // price is not steering), with annual and trial-end price per plan.
    expect(screen.getByText("£39")).toBeTruthy();
    expect(screen.getByText("£59")).toBeTruthy();
    expect(screen.getByText("£119")).toBeTruthy();
    expect(screen.getByText(/or £390\/year/)).toBeTruthy();
    expect(screen.getByText(/or £590\/year/)).toBeTruthy();
    expect(screen.getByText(/or £1190\/year/)).toBeTruthy();
    expect(screen.getByText(/14-day free trial, then £59\/business\/mo/)).toBeTruthy();
    // No VAT claim until Paddle tax treatment is confirmed.
    expect(screen.queryByText(/no VAT/i)).toBeNull();
    expect(screen.queryByText(/Purchase on mytradeportal/i)).toBeNull();
    testQueryClient.clear();
  });

  it("preserves the selected tier when opening App Store options", async () => {
    const onNext = vi.fn();
    await renderWithProviders(<PlanPaymentStep onNext={onNext} />);

    fireEvent.click(screen.getByTestId("plan-team"));
    fireEvent.click(screen.getByTestId("plan-store-options"));

    expect(onNext).toHaveBeenCalledWith({
      planKey: "team",
      showSubscriptionOptions: true,
    });
    testQueryClient.clear();
  });
});
