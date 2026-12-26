import { fireEvent, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AccountDeletionScreen } from "./AccountDeletionScreen";
import { ApiError, NetworkError } from "../../lib/apiClient";
import {
  renderWithProviders,
  resetStores,
  testQueryClient,
  waitForMutationsToSettle,
} from "../../test-utils";

function isDisabled(element: HTMLElement) {
  return (
    element.hasAttribute("disabled") ||
    element.getAttribute("aria-disabled") === "true" ||
    element.getAttribute("data-disabled") === "true"
  );
}

function changeText(testId: string, value: string) {
  const input = screen.getByTestId(testId);
  fireEvent.change(input, { target: { value } });
}

function press(testId: string) {
  fireEvent.click(screen.getByTestId(testId));
}

const mockReplace = vi.fn();
const mockBack = vi.fn();
const logout = vi.fn();

vi.mock("expo-router", () => ({
  useRouter: () => ({ replace: mockReplace, back: mockBack }),
}));

vi.mock("../../contexts/AuthContext", () => ({
  useAuth: () => ({
    user: { id: "user-1", email: "owner@demo.trade", fullName: "Demo Owner" },
    logout,
  }),
}));

const deleteAccount = vi.fn();
const fetchAccountDeletionDisclosure = vi.fn();

vi.mock("../../api/accountDeletion", () => ({
  deleteAccount: (...args: unknown[]) => deleteAccount(...args),
  fetchAccountDeletionDisclosure: () => fetchAccountDeletionDisclosure(),
}));

describe("AccountDeletionScreen", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    testQueryClient.clear();
    resetStores();
  });

  function setupDisclosure(channels: Array<{ channel: string; subscriptionId: string }>) {
    fetchAccountDeletionDisclosure.mockResolvedValue({
      tenantId: "tenant-1",
      requiredAcknowledgements: ["local_access_revocation", "financial_record_retention"],
      localAccessDisclosure: "Local access will be revoked.",
      retentionDisclosure: "Financial records are retained.",
      billingChannels: channels.map((c) => ({
        channel: c.channel,
        subscriptionId: c.subscriptionId,
        status: "active",
        expiresAt: null,
        autoRenewEnabled: true,
        acknowledgement: `${c.channel}_cancellation`,
        disclosure: `Active ${c.channel} subscription disclosure.`,
      })),
    });
  }

  it("renders Paddle disclosure", async () => {
    setupDisclosure([{ channel: "paddle", subscriptionId: "sub-1" }]);
    await renderWithProviders(<AccountDeletionScreen />);
    expect(await screen.findByText("Paddle subscription")).toBeTruthy();
    expect(screen.getByText("Active paddle subscription disclosure.")).toBeTruthy();
  });

  it("renders App Store disclosure", async () => {
    setupDisclosure([{ channel: "app_store", subscriptionId: "sub-2" }]);
    await renderWithProviders(<AccountDeletionScreen />);
    expect(await screen.findByText("App Store subscription")).toBeTruthy();
    expect(screen.getByText("Auto-renew: On")).toBeTruthy();
  });

  it("renders mixed Paddle and App Store disclosures", async () => {
    setupDisclosure([
      { channel: "paddle", subscriptionId: "sub-1" },
      { channel: "app_store", subscriptionId: "sub-2" },
    ]);
    await renderWithProviders(<AccountDeletionScreen />);
    expect(await screen.findByText("Paddle subscription")).toBeTruthy();
    expect(screen.getByText("App Store subscription")).toBeTruthy();
  });

  it("blocks submit when password is missing", async () => {
    setupDisclosure([]);
    await renderWithProviders(<AccountDeletionScreen />);
    await screen.findByText(/Loading deletion requirements/i);

    changeText("delete-slug", "demo-trade");
    press("ack-local_access_revocation");
    press("ack-financial_record_retention");

    expect(isDisabled(screen.getByTestId("delete-submit"))).toBe(true);
  });

  it("blocks submit when slug is missing", async () => {
    setupDisclosure([]);
    await renderWithProviders(<AccountDeletionScreen />);
    await screen.findByText(/Loading deletion requirements/i);

    changeText("delete-password", "password");
    press("ack-local_access_revocation");
    press("ack-financial_record_retention");

    expect(isDisabled(screen.getByTestId("delete-submit"))).toBe(true);
  });

  it("blocks submit when acknowledgements are missing", async () => {
    setupDisclosure([]);
    await renderWithProviders(<AccountDeletionScreen />);
    await screen.findByText(/Loading deletion requirements/i);

    changeText("delete-password", "password");
    changeText("delete-slug", "demo-trade");

    expect(isDisabled(screen.getByTestId("delete-submit"))).toBe(true);
  });

  it("prevents duplicate taps while deleting", async () => {
    setupDisclosure([]);
    deleteAccount.mockImplementation(
      () => new Promise((resolve) => setTimeout(() => resolve({ status: "deleted" }), 100))
    );
    await renderWithProviders(<AccountDeletionScreen />);
    await screen.findByText(/Loading deletion requirements/i);

    changeText("delete-password", "password");
    changeText("delete-slug", "demo-trade");
    press("ack-local_access_revocation");
    press("ack-financial_record_retention");

    const submit = screen.getByTestId("delete-submit");
    expect(isDisabled(submit)).toBe(false);

    press("delete-submit");
    await waitFor(() => expect(isDisabled(screen.getByTestId("delete-submit"))).toBe(true));
    await waitForMutationsToSettle();
  });

  it("shows network error and does not sign out", async () => {
    setupDisclosure([]);
    deleteAccount.mockRejectedValue(new NetworkError());
    await renderWithProviders(<AccountDeletionScreen />);
    await screen.findByText(/Loading deletion requirements/i);

    changeText("delete-password", "password");
    changeText("delete-slug", "demo-trade");
    press("ack-local_access_revocation");
    press("ack-financial_record_retention");

    press("delete-submit");
    expect(await screen.findByText(/Could not reach My Trade Portal/i)).toBeTruthy();
    expect(logout).not.toHaveBeenCalled();
    expect(mockReplace).not.toHaveBeenCalled();
    await waitForMutationsToSettle();
  });

  it("shows server error and does not sign out", async () => {
    setupDisclosure([]);
    deleteAccount.mockRejectedValue(new ApiError(400, "Slug does not match"));
    await renderWithProviders(<AccountDeletionScreen />);
    await screen.findByText(/Loading deletion requirements/i);

    changeText("delete-password", "password");
    changeText("delete-slug", "demo-trade");
    press("ack-local_access_revocation");
    press("ack-financial_record_retention");

    press("delete-submit");
    expect(await screen.findByText(/Slug does not match/i)).toBeTruthy();
    expect(logout).not.toHaveBeenCalled();
    expect(mockReplace).not.toHaveBeenCalled();
    await waitForMutationsToSettle();
  });

  it("signs out and replaces route only after successful deletion", async () => {
    setupDisclosure([]);
    deleteAccount.mockResolvedValue({ status: "deleted" });
    await renderWithProviders(<AccountDeletionScreen />);
    await screen.findByText(/Loading deletion requirements/i);

    changeText("delete-password", "password");
    changeText("delete-slug", "demo-trade");
    press("ack-local_access_revocation");
    press("ack-financial_record_retention");

    press("delete-submit");
    await waitFor(() => expect(logout).toHaveBeenCalledTimes(1));
    expect(mockReplace).toHaveBeenCalledWith("/");
    await waitForMutationsToSettle();
  });
});
