import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { SettingsScreen } from "./SettingsScreen";

const mockPush = vi.fn();

vi.mock("expo-router", () => ({
  useRouter: () => ({ push: mockPush, replace: vi.fn(), back: vi.fn() }),
}));
vi.mock("../../contexts/AuthContext", () => ({
  useAuth: () => ({
    user: { fullName: "Test Owner", email: "owner@test.example" },
    logout: vi.fn(),
  }),
}));
vi.mock("../../theme/ThemeProvider", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../../theme/ThemeProvider")>();
  return {
    ...actual,
    useBusiness: () => ({
      business: { name: "Test Electrical", code: "123456" },
      setBusiness: vi.fn(),
    }),
  };
});
vi.mock("../../api/billing", () => ({
  useSubscription: () => ({ data: null, isLoading: true }),
  useEntitlement: () => ({ data: null, isLoading: true }),
}));
vi.mock("../../components/trade/PortalQrSheet", () => ({ PortalQrSheet: () => null }));
vi.mock("../../hooks/useSteeringFlag", () => ({
  useSteeringFlag: () => ({ allowExternalPurchase: false }),
}));

describe("SettingsScreen Tool Kit entry (#698)", () => {
  it("shows a clearly labelled Tool Kit entry that opens the Tool Kit", () => {
    render(<SettingsScreen />);

    expect(screen.getByText("Tool Kit")).toBeTruthy();
    fireEvent.click(screen.getByTestId("more-open-tool-kit"));
    expect(mockPush).toHaveBeenCalledWith("/(trade)/toolkit");
  });
});
