import { ReactNode } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, waitFor } from "@testing-library/react";
import { expect } from "vitest";
import { theme as defaultTheme } from "@mtp/shared-ts";
import { useBusinessStore } from "./stores/businessStore";

export const testQueryClient = new QueryClient({
  defaultOptions: {
    queries: { retry: false },
    mutations: { retry: false },
  },
});

export async function waitForMutationsToSettle() {
  await waitFor(() =>
    expect(
      testQueryClient.getMutationCache().getAll().every((m) => m.state.status !== "pending")
    ).toBe(true)
  );
}

export function resetStores() {
  useBusinessStore.setState({
    business: {
      slug: "demo-trade",
      code: "DEMO",
      name: "Demo Trade",
      logoUrl: undefined,
      primaryColor: "#0f172a",
      secondaryColor: "#64748b",
    },
    theme: defaultTheme,
    isLoading: false,
    error: null,
  });
}

export function renderWithProviders(ui: ReactNode) {
  return render(<QueryClientProvider client={testQueryClient}>{ui}</QueryClientProvider>);
}
