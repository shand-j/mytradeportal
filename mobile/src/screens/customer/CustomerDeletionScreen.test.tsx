import { fireEvent, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { CustomerDeletionScreen } from "./CustomerDeletionScreen";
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
    user: { id: "cust-1", email: "customer@example.com", fullName: "Customer User" },
    logout,
  }),
}));

const deleteCustomerAccount = vi.fn();
const fetchCustomerDeletionDisclosure = vi.fn();
const requestCustomerDeletionVerification = vi.fn();

vi.mock("../../api/accountDeletion", () => ({
  deleteCustomerAccount: (...args: unknown[]) => deleteCustomerAccount(...args),
  fetchCustomerDeletionDisclosure: () => fetchCustomerDeletionDisclosure(),
  requestCustomerDeletionVerification: () => requestCustomerDeletionVerification(),
}));

describe("CustomerDeletionScreen", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    testQueryClient.clear();
    resetStores();
  });

  function setupDisclosure() {
    fetchCustomerDeletionDisclosure.mockResolvedValue({
      requiredAcknowledgements: ["financial_record_retention"],
      accessDisclosure: "Access will be revoked.",
      retentionDisclosure: "Financial records are retained.",
    });
  }

  it("blocks submit when email, password and secret are missing", async () => {
    setupDisclosure();
    await renderWithProviders(<CustomerDeletionScreen />);
    await screen.findByText(/Loading deletion requirements/i);

    press("ack-financial_record_retention");

    expect(isDisabled(screen.getByTestId("delete-submit"))).toBe(true);
  });

  it("allows deletion with password", async () => {
    setupDisclosure();
    deleteCustomerAccount.mockResolvedValue({ status: "deleted" });
    await renderWithProviders(<CustomerDeletionScreen />);
    await screen.findByText(/Loading deletion requirements/i);

    changeText("delete-email", "customer@example.com");
    changeText("delete-password", "password");
    press("ack-financial_record_retention");

    press("delete-submit");
    await waitFor(() => expect(deleteCustomerAccount).toHaveBeenCalledTimes(1));
    expect(deleteCustomerAccount.mock.calls[0][0]).toMatchObject({
      confirmEmail: "customer@example.com",
      password: "password",
      acknowledgements: ["financial_record_retention"],
    });
    await waitForMutationsToSettle();
  });

  it("allows deletion with verification secret", async () => {
    setupDisclosure();
    requestCustomerDeletionVerification.mockResolvedValue({ expiresAt: new Date().toISOString() });
    deleteCustomerAccount.mockResolvedValue({ status: "deleted" });
    await renderWithProviders(<CustomerDeletionScreen />);
    await screen.findByText(/Loading deletion requirements/i);

    changeText("delete-email", "customer@example.com");
    press("send-verification");
    expect(await screen.findByText(/Verification code sent/i)).toBeTruthy();

    changeText("delete-secret", "secret-123");
    press("ack-financial_record_retention");

    press("delete-submit");
    await waitFor(() => expect(deleteCustomerAccount).toHaveBeenCalledTimes(1));
    expect(deleteCustomerAccount.mock.calls[0][0]).toMatchObject({
      confirmEmail: "customer@example.com",
      verificationSecret: "secret-123",
      acknowledgements: ["financial_record_retention"],
    });
    await waitForMutationsToSettle();
  });

  it("prevents duplicate verification requests", async () => {
    setupDisclosure();
    requestCustomerDeletionVerification.mockImplementation(
      () => new Promise((resolve) => setTimeout(() => resolve({ expiresAt: new Date().toISOString() }), 100))
    );
    await renderWithProviders(<CustomerDeletionScreen />);
    await screen.findByText(/Loading deletion requirements/i);

    press("send-verification");
    await waitFor(() => expect(isDisabled(screen.getByTestId("send-verification"))).toBe(true));
    await waitForMutationsToSettle();
  });

  it("prevents duplicate delete taps", async () => {
    setupDisclosure();
    deleteCustomerAccount.mockImplementation(
      () => new Promise((resolve) => setTimeout(() => resolve({ status: "deleted" }), 100))
    );
    await renderWithProviders(<CustomerDeletionScreen />);
    await screen.findByText(/Loading deletion requirements/i);

    changeText("delete-email", "customer@example.com");
    changeText("delete-password", "password");
    press("ack-financial_record_retention");

    press("delete-submit");
    await waitFor(() => expect(isDisabled(screen.getByTestId("delete-submit"))).toBe(true));
    await waitForMutationsToSettle();
  });

  it("shows network error and does not sign out", async () => {
    setupDisclosure();
    deleteCustomerAccount.mockRejectedValue(new NetworkError());
    await renderWithProviders(<CustomerDeletionScreen />);
    await screen.findByText(/Loading deletion requirements/i);

    changeText("delete-email", "customer@example.com");
    changeText("delete-password", "password");
    press("ack-financial_record_retention");

    press("delete-submit");
    expect(await screen.findByText(/Could not reach My Trade Portal/i)).toBeTruthy();
    expect(logout).not.toHaveBeenCalled();
    expect(mockReplace).not.toHaveBeenCalled();
    await waitForMutationsToSettle();
  });

  it("shows server error and does not sign out", async () => {
    setupDisclosure();
    deleteCustomerAccount.mockRejectedValue(new ApiError(401, "Password confirmation is required"));
    await renderWithProviders(<CustomerDeletionScreen />);
    await screen.findByText(/Loading deletion requirements/i);

    changeText("delete-email", "customer@example.com");
    changeText("delete-password", "wrong");
    press("ack-financial_record_retention");

    press("delete-submit");
    expect(await screen.findByText(/Password confirmation is required/i)).toBeTruthy();
    expect(logout).not.toHaveBeenCalled();
    expect(mockReplace).not.toHaveBeenCalled();
    await waitForMutationsToSettle();
  });

  it("signs out and replaces route only after successful deletion", async () => {
    setupDisclosure();
    deleteCustomerAccount.mockResolvedValue({ status: "deleted" });
    await renderWithProviders(<CustomerDeletionScreen />);
    await screen.findByText(/Loading deletion requirements/i);

    changeText("delete-email", "customer@example.com");
    changeText("delete-password", "password");
    press("ack-financial_record_retention");

    press("delete-submit");
    await waitFor(() => expect(logout).toHaveBeenCalledTimes(1));
    expect(mockReplace).toHaveBeenCalledWith("/");
    await waitForMutationsToSettle();
  });
});
