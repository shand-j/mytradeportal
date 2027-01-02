import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, expect, it, vi } from "vitest";
import { PortalQrSheet } from "./PortalQrSheet";

const setStringAsync = vi.fn(() => Promise.resolve(true));
vi.mock("expo-clipboard", () => ({
  setStringAsync: (...args: unknown[]) => setStringAsync(...(args as [])),
}));
vi.mock("../../api/businesses", () => ({
  fetchCurrentTenant: () =>
    Promise.resolve({ slug: "mtp-electrical", name: "MTP Electrical" }),
}));
vi.mock("../../theme/ThemeProvider", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../../theme/ThemeProvider")>();
  return {
    ...actual,
    useBusiness: () => ({ business: { slug: "mtp-electrical", name: "MTP Electrical" } }),
  };
});

describe("PortalQrSheet", () => {
  it("copies the booking page URL instead of opening the share sheet", async () => {
    const qc = new QueryClient();
    render(
      <QueryClientProvider client={qc}>
        <PortalQrSheet visible onClose={vi.fn()} />
      </QueryClientProvider>
    );
    await waitFor(() =>
      expect(screen.getByTestId("portal-url").textContent).toContain(
        "https://mtp-electrical.mytradeportal.co.uk"
      )
    );
    fireEvent.click(screen.getByTestId("qr-share-link"));
    await waitFor(() =>
      expect(setStringAsync).toHaveBeenCalledWith(
        "https://mtp-electrical.mytradeportal.co.uk"
      )
    );
    expect(screen.getByTestId("qr-link-copied")).toBeTruthy();
  });
});
