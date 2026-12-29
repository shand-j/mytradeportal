import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, NetworkError } from "../lib/apiClient";

/** Camelized PaymentStatusRead from GET /payments/status. */
export type PaymentsStatus = {
  stripeConfigured: boolean;
  connected: boolean;
  stripeAccountId: string | null;
  detailsSubmitted: boolean;
  chargesEnabled: boolean;
  payoutsEnabled: boolean;
  onboardingComplete: boolean;
  /** Tenant-level default for offering card payment on new invoices. */
  acceptCardDefault: boolean;
  /** Tenant-level opt-in for offering BNPL (Klarna/Clearpay) on invoices. */
  bnplEnabled: boolean;
};

export type TradifyComparison = {
  ourSubscriptionPence: number;
  ourCardFeesPence: number;
  ourTotalCostPence: number;
  tradifySubscriptionPence: number;
  tradifyCardFeesPence: number;
  tradifyTotalCostPence: number;
  monthlySavingPence: number;
  tradifyUserCount: number;
  tradifyRatePercent: string;
};

export type PaymentMarginReport = {
  scheduleVersion: string;
  enabled: boolean;
  liveEnabled: boolean;
  volumeGbp: string;
  tierIndex: number;
  tierLabel: string;
  tierRatePercent: string;
  tierFixedPence: number;
  nextThresholdGbp: string | null;
  nextTierRatePercent: string | null;
  volumeToNextThresholdGbp: string;
  progressPercent: string;
  effectiveRatePercent: string;
  totalFeesPence: number;
  totalReversedFeesPence: number;
  netFeesPence: number;
  totalStripeCostPence: number;
  totalMarginPence: number;
  negativeMarginAlert: boolean;
  tradify: TradifyComparison;
};

export type ConnectStripeRead = {
  onboardingUrl: string;
};

export type ConnectSessionRead = {
  clientSecret: string;
  expiresAt: number;
  stripeAccountId: string;
  publishableKey: string;
};

export const STRIPE_DASHBOARD_URL = "https://www.mytradeportal.co.uk/payments/dashboard";

export async function createConnectSession(
  components: "onboarding" | "dashboard" = "onboarding"
): Promise<ConnectSessionRead> {
  return api.post<ConnectSessionRead>("/payments/connect/session", { components });
}

/** Public landing origin hosting the Stripe deep-link bounce page. */
const LANDING_BASE_URL = "https://www.mytradeportal.co.uk";

/**
 * Wrap an app deep link (mtp://...) in the https bounce page URL. Stripe's
 * AccountLink API rejects non-http(s) return/refresh URLs, so onboarding
 * returns via the landing page, which immediately navigates to the deep
 * link — the in-app auth-session browser intercepts it and closes back into
 * the app.
 */
export function stripeBounceUrl(next: string): string {
  return `${LANDING_BASE_URL}/payments/stripe-bounce?next=${encodeURIComponent(next)}`;
}

export async function getPaymentsStatus(): Promise<PaymentsStatus> {
  return api.get<PaymentsStatus>("/payments/status");
}

/**
 * Create (or reuse) the tenant's Stripe Express account and return its hosted
 * onboarding URL. The tradie completes onboarding in the in-app browser, then
 * Stripe redirects to the return URL — https bounce URLs wrapping the app's
 * deep links (mtp://payments/...) so the flow lands back inside the app.
 */
export async function connectStripe(input?: {
  returnUrl?: string;
  refreshUrl?: string;
}): Promise<ConnectStripeRead> {
  return api.post<ConnectStripeRead>("/payments/connect", input ?? {});
}

/** Set the tenant-level defaults for card and BNPL payments on invoices. */
export async function updatePaymentsSettings(input: {
  acceptCardDefault: boolean;
  bnplEnabled?: boolean;
}): Promise<PaymentsStatus> {
  return api.patch<PaymentsStatus>("/payments/settings", input);
}

export async function getPaymentMarginReport(): Promise<PaymentMarginReport> {
  return api.get<PaymentMarginReport>("/payments/margin");
}

export function usePaymentsStatus() {
  return useQuery({
    queryKey: ["payments", "status"],
    queryFn: getPaymentsStatus,
    // Payment status is short and authoritative: always fetch fresh when the
    // screen mounts so a stale "Not connected" snapshot is never shown, and
    // retry transient network failures that can happen on the first request
    // after a fresh login.
    staleTime: 0,
    refetchOnMount: "always",
    retry: (failureCount, error) => {
      if (error instanceof NetworkError) return failureCount < 3;
      return false;
    },
  });
}

export function usePaymentMarginReport() {
  return useQuery({
    queryKey: ["payments", "margin"],
    queryFn: getPaymentMarginReport,
    staleTime: 60_000,
    retry: (failureCount, error) => {
      if (error instanceof NetworkError) return failureCount < 3;
      return false;
    },
  });
}

export function useUpdatePaymentsSettings() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: updatePaymentsSettings,
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["payments", "status"] });
      qc.invalidateQueries({ queryKey: ["invoices"] });
    },
  });
}
