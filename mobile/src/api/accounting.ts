import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../lib/apiClient";

export type AccountingProvider = "xero" | "quickbooks";

export const ACCOUNTING_PROVIDERS: AccountingProvider[] = ["xero", "quickbooks"];

export const PROVIDER_DISPLAY_NAMES: Record<AccountingProvider, string> = {
  xero: "Xero",
  quickbooks: "QuickBooks",
};

export type AccountingProviderStatus = {
  provider: AccountingProvider;
  status: string;
  connected: boolean;
  providerAccountId: string | null;
  providerAccountName: string | null;
  scope: string | null;
  lastSyncAt: string | null;
  lastSyncStatus: string | null;
  lastSyncError: string | null;
};

export type AccountingAuthorizeResponse = {
  authorizationUrl: string;
  state: string;
};

export type AccountingSyncResponse = {
  status: string;
  provider: AccountingProvider;
  summary: Record<string, unknown> | null;
  lastSyncAt: string | null;
  lastSyncError: string | null;
};

export async function getAccountingProviders(): Promise<AccountingProviderStatus[]> {
  return api.get<AccountingProviderStatus[]>("/accounting/providers");
}

export async function authorizeAccountingProvider(
  provider: AccountingProvider
): Promise<AccountingAuthorizeResponse> {
  return api.get<AccountingAuthorizeResponse>(`/accounting/${provider}/authorize`);
}

export async function disconnectAccountingProvider(provider: AccountingProvider): Promise<void> {
  await api.post<void>(`/accounting/${provider}/disconnect`);
}

export async function getAccountingProviderStatus(
  provider: AccountingProvider
): Promise<AccountingProviderStatus> {
  return api.get<AccountingProviderStatus>(`/accounting/${provider}/status`);
}

export async function syncAccountingProvider(
  provider: AccountingProvider
): Promise<AccountingSyncResponse> {
  return api.post<AccountingSyncResponse>(`/accounting/${provider}/sync`);
}

export function useAccountingProviders() {
  return useQuery({
    queryKey: ["accounting", "providers"],
    queryFn: getAccountingProviders,
  });
}

export function useAccountingProviderStatus(provider: AccountingProvider) {
  return useQuery({
    queryKey: ["accounting", provider, "status"],
    queryFn: () => getAccountingProviderStatus(provider),
    enabled: !!provider,
  });
}

export function useDisconnectAccountingProvider() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: disconnectAccountingProvider,
    onSuccess: (_, provider) => {
      void queryClient.invalidateQueries({ queryKey: ["accounting", "providers"] });
      void queryClient.invalidateQueries({ queryKey: ["accounting", provider, "status"] });
    },
  });
}

export function useSyncAccountingProvider() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: syncAccountingProvider,
    onSuccess: (_, provider) => {
      void queryClient.invalidateQueries({ queryKey: ["accounting", "providers"] });
      void queryClient.invalidateQueries({ queryKey: ["accounting", provider, "status"] });
    },
  });
}
