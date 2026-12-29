import { Platform } from "react-native";
import * as FileSystem from "expo-file-system/legacy";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, ApiError } from "../lib/apiClient";
import { config } from "../lib/config";
import { tokenStorage } from "../lib/tokenStorage";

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
  paymentAccountId: string | null;
  paymentAccountCode: string | null;
  paymentAccountName: string | null;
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

export type PaymentAccount = {
  id: string;
  code: string | null;
  name: string;
  currencyCode: string | null;
};

export type AccountingConflict = {
  id: string;
  kind: "contacts" | "invoices" | "payments" | "supplier_invoices";
  localId: string;
  providerId: string;
  syncStatus: string;
  syncError: string | null;
  updatedAt: string;
};

export type CostCategory = "materials" | "labour" | "plant" | "waste" | "other";

export type SupplierInvoiceLine = {
  id?: string;
  description: string;
  category: CostCategory;
  quantity: string;
  unitCost: string;
  total?: string;
};

export type SupplierInvoice = {
  id: string;
  jobId: string | null;
  supplierName: string;
  invoiceNumber: string;
  issueDate: string;
  dueDate: string | null;
  status: string;
  currencyCode: string;
  subtotal: string;
  vatRate: string;
  vatAmount: string;
  total: string;
  source: string;
  notes: string | null;
  lines: SupplierInvoiceLine[];
  createdAt: string;
  updatedAt: string;
};

export type JobMargin = {
  jobId: string;
  jobTitle: string;
  jobStatus: string;
  currencyCode: string;
  quotedRevenue: string;
  invoicedRevenue: string;
  marginRevenue: string;
  revenueBasis: "invoiced" | "quoted" | "none";
  supplierCost: string;
  marginAmount: string;
  marginPercent: string | null;
  projectedMargin: string | null;
  supplierInvoiceCount: number;
  costByCategory: Partial<Record<CostCategory, string>>;
};

export type MarginReport = {
  jobs: JobMargin[];
  totalInvoicedRevenue: string;
  totalSupplierCost: string;
  totalMargin: string;
  marginPercent: string | null;
};

export type CreateSupplierInvoiceInput = {
  supplierName: string;
  invoiceNumber: string;
  issueDate: string;
  dueDate?: string | null;
  status?: "draft" | "authorised" | "paid";
  currencyCode?: string;
  vatRate: string;
  notes?: string | null;
  lines: SupplierInvoiceLine[];
};

export type MarginFilters = {
  dateFrom?: string;
  dateTo?: string;
  jobStatus?: string;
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
  return api.post<AccountingSyncResponse>(`/accounting/${provider}/sync`, undefined, {
    timeoutMs: 120000,
  });
}

export function useAccountingProviders() {
  return useQuery({ queryKey: ["accounting", "providers"], queryFn: getAccountingProviders });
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
      void queryClient.invalidateQueries({ queryKey: ["accounting"] });
      void queryClient.invalidateQueries({ queryKey: ["accounting", provider, "status"] });
    },
  });
}

export function useSyncAccountingProvider() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: syncAccountingProvider,
    onSuccess: (_, provider) => {
      void queryClient.invalidateQueries({ queryKey: ["accounting"] });
      void queryClient.invalidateQueries({ queryKey: ["jobs"] });
      void queryClient.invalidateQueries({ queryKey: ["invoices"] });
      void queryClient.invalidateQueries({ queryKey: ["accounting", provider, "status"] });
    },
  });
}

export function usePaymentAccounts(provider: AccountingProvider, enabled: boolean) {
  return useQuery({
    queryKey: ["accounting", provider, "payment-accounts"],
    queryFn: () => api.get<PaymentAccount[]>(`/accounting/${provider}/payment-accounts`),
    enabled,
  });
}

export function useSelectPaymentAccount(provider: AccountingProvider) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (account: PaymentAccount) =>
      api.patch<AccountingProviderStatus>(`/accounting/${provider}/payment-account`, {
        accountId: account.id,
        accountCode: account.code,
      }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["accounting"] });
    },
  });
}

export function useAccountingConflicts(provider: AccountingProvider, enabled: boolean) {
  return useQuery({
    queryKey: ["accounting", provider, "conflicts"],
    queryFn: () => api.get<AccountingConflict[]>(`/accounting/${provider}/conflicts`),
    enabled,
  });
}

export function useResolveAccountingConflict(provider: AccountingProvider) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ conflict, direction }: { conflict: AccountingConflict; direction: "local" | "remote" }) =>
      api.post<{ status: string }>(
        `/accounting/${provider}/conflicts/${conflict.kind}/${conflict.id}/resolve`,
        { direction }
      ),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["accounting"] });
    },
  });
}

export function useJobMargin(jobId: string) {
  return useQuery({ queryKey: ["job-margin", jobId], queryFn: () => getJobMargin(jobId) });
}

export async function getJobMargin(jobId: string): Promise<JobMargin> {
  return api.get<JobMargin>(`/jobs/${jobId}/margin`);
}

export function useSupplierInvoices(jobId?: string, unallocated = false) {
  return useQuery({
    queryKey: ["supplier-invoices", jobId ?? "all", unallocated],
    queryFn: () =>
      jobId
        ? api.get<SupplierInvoice[]>(`/jobs/${jobId}/supplier-invoices`)
        : api.get<SupplierInvoice[]>(`/accounting/supplier-invoices${unallocated ? "?unallocated=true" : ""}`),
  });
}

export function useCreateSupplierInvoice(jobId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (input: CreateSupplierInvoiceInput) =>
      api.post<SupplierInvoice>(`/jobs/${jobId}/supplier-invoices`, input),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["supplier-invoices"] });
      void queryClient.invalidateQueries({ queryKey: ["job-margin", jobId] });
      void queryClient.invalidateQueries({ queryKey: ["margin-report"] });
    },
  });
}

export function useUpdateSupplierInvoice() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ id, jobId }: { id: string; jobId: string | null }) =>
      api.patch<SupplierInvoice>(`/accounting/supplier-invoices/${id}`, { jobId }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["supplier-invoices"] });
      void queryClient.invalidateQueries({ queryKey: ["job-margin"] });
      void queryClient.invalidateQueries({ queryKey: ["margin-report"] });
    },
  });
}

function filterQuery(filters: MarginFilters): string {
  const params = new URLSearchParams();
  if (filters.dateFrom) params.set("date_from", filters.dateFrom);
  if (filters.dateTo) params.set("date_to", filters.dateTo);
  if (filters.jobStatus) params.set("job_status", filters.jobStatus);
  const value = params.toString();
  return value ? `?${value}` : "";
}

export function useMarginReport(filters: MarginFilters) {
  return useQuery({
    queryKey: ["margin-report", filters],
    queryFn: () => api.get<MarginReport>(`/accounting/margins${filterQuery(filters)}`),
  });
}

export async function downloadMarginCsv(filters: MarginFilters): Promise<string> {
  const [token, tenantId] = await Promise.all([
    tokenStorage.getToken(),
    tokenStorage.getTenantId(),
  ]);
  const url = `${config.apiBaseUrl}/accounting/margins.csv${filterQuery(filters)}`;
  const headers: Record<string, string> = {};
  if (token) headers.Authorization = `Bearer ${token}`;
  if (tenantId) headers["X-Tenant-ID"] = tenantId;
  if (Platform.OS === "web") {
    const response = await fetch(url, { headers });
    if (!response.ok) throw new ApiError(response.status, "Couldn't export job margins.");
    return URL.createObjectURL(await response.blob());
  }
  if (!FileSystem.cacheDirectory) throw new Error("Export storage is unavailable on this device.");
  const result = await FileSystem.downloadAsync(
    url,
    `${FileSystem.cacheDirectory}job-margins-${Date.now()}.csv`,
    { headers }
  );
  if (result.status !== 200) throw new ApiError(result.status, "Couldn't export job margins.");
  return result.uri;
}
