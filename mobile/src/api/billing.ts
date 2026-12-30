import { useQuery } from "@tanstack/react-query";
import { parseServerDate } from "../lib/datetime";
import { api } from "../lib/apiClient";

export type PlanKey = "starter" | "pro" | "business";

// Current tier keys from GET /billing/plans. The mapping normalises legacy
// Paddle plan keys and current StoreKit/Paddle tier keys onto one display tier.
export type BillingPlanKey = "sole_trader" | "pro" | "team";

/** A subscription's legacy plan key → tier. */
export const SUBSCRIPTION_TIER_KEY: Record<PlanKey, BillingPlanKey> = {
  starter: "sole_trader",
  pro: "pro",
  business: "team",
};

/**
 * Map a (possibly legacy) subscription plan_key onto a current tier key —
 * mirrors resolve_plan_key in services/api/app/plans.py. Legacy subscriptions
 * carry starter|pro|business; current ones store the tier key directly, so both
 * key sets must resolve.
 */
export function resolvePlanKey(key: string): BillingPlanKey {
  return SUBSCRIPTION_TIER_KEY[key as PlanKey] ?? (key as BillingPlanKey);
}

/**
 * Tier display names — mirrors the `name` field of GET /billing/plans and the
 * pricing page (web/landing …/constants/pricing-tiers.ts). Use this instead
 * of prettifying the raw plan key ("sole_trader" → "Sole Trader", not
 * "Sole_trader").
 */
export const PLAN_DISPLAY_NAMES: Record<BillingPlanKey, string> = {
  sole_trader: "Sole Trader",
  pro: "Pro",
  team: "Team",
};

/** Display name for any (legacy or tier) subscription plan key. */
export function planDisplayName(key: string): string {
  return PLAN_DISPLAY_NAMES[resolvePlanKey(key)] ?? key;
}

export type BillingPlan = {
  key: BillingPlanKey;
  name: string;
  monthlyPriceEnv: string;
  annualPriceEnv: string;
  monthlyPriceGbp: number;
  annualPriceGbp: number;
  /** Staff seats included in the tier (max active users + pending invites). */
  seats: number;
  featured: boolean;
  trialDays: number;
  trialExtensionDays: number;
  trialExtensionSentAiQuotes: number;
};

export async function getBillingPlans(): Promise<BillingPlan[]> {
  return api.get<BillingPlan[]>("/billing/plans");
}

export function useBillingPlans() {
  return useQuery({
    queryKey: ["billing", "plans"],
    queryFn: getBillingPlans,
    // Static catalog; callers fall back to a local copy on failure, so one
    // retry is plenty and a stale cache is harmless.
    staleTime: 1000 * 60 * 60,
    retry: 1,
  });
}

export type SubscriptionRead = {
  id: string;
  /** Legacy (starter|pro|business) or current tier key — use resolvePlanKey. */
  planKey: PlanKey | BillingPlanKey;
  status: "incomplete" | "trialing" | "trial_expired" | "active" | "past_due" | "paused" | "canceled";
  paddleSubscriptionId: string | null;
  paddleCustomerId: string | null;
  trialEndsAt: string | null;
  /** ISO timestamp when the 3-AI-quote trial extension fired, if any. */
  trialExtendedAt: string | null;
  currentPeriodStart: string | null;
  currentPeriodEnd: string | null;
  scheduledChangeAction: string | null;
  scheduledChangeAt: string | null;
  canceledAt: string | null;
  createdAt: string;
  updatedAt: string;
  /** Staff seats included in the plan (sole_trader 1, pro 5, team 15). */
  seats: number;
  /** Active users + pending invites — the count the seat cap gates on. */
  seatsInUse: number;
};

export async function getSubscription(): Promise<SubscriptionRead | null> {
  return api.get<SubscriptionRead | null>("/billing/subscription");
}

export async function cancelSubscriptionAtPeriodEnd(): Promise<SubscriptionRead> {
  return api.post<SubscriptionRead>("/billing/cancel-at-period-end");
}

/**
 * Mirror of the server's ``is_subscription_active`` (app/routers/billing.py):
 * trialing counts only while ``trialEndsAt`` is still in the future. The two
 * MUST agree — when the paywall's check is looser than the middleware's, a
 * lapsed-trial tenant bounces between /paywall and the dashboard: the paywall
 * releases on "trialing", the first gated call 402s, and the gate routes
 * straight back.
 */
export function isSubscriptionActive(subscription: SubscriptionRead | null | undefined): boolean {
  if (!subscription) return false;
  if (!["trialing", "active", "past_due"].includes(subscription.status)) return false;
  if (subscription.status === "trialing" && subscription.trialEndsAt) {
    const trialEndsAt = parseServerDate(subscription.trialEndsAt);
    if (!trialEndsAt) return false;
    return trialEndsAt.getTime() > Date.now();
  }
  return true;
}

export type EntitlementChannelRead = {
  plan: string;
  channel: "paddle" | "app_store";
  productId: string;
  subscriptionId: string;
  status: "active" | "canceled" | "expired" | "grace" | "refunded" | "billing_retry";
  isActive: boolean;
  autoRenewEnabled?: boolean | null;
  expiresAt: string | null;
  startedAt: string | null;
  canceledAt: string | null;
  localAccessRevokedAt?: string | null;
  cancellationPendingAt?: string | null;
  providerError?: string | null;
  updatedAt: string;
};

export type EntitlementRead = EntitlementChannelRead & {
  channels?: EntitlementChannelRead[];
};

export async function getEntitlement(): Promise<EntitlementRead | null> {
  return api.get<EntitlementRead | null>("/billing/entitlement");
}

export function useEntitlement(options?: { pollWhileInactive?: boolean }) {
  return useQuery({
    queryKey: ["billing", "entitlement"],
    queryFn: getEntitlement,
    refetchInterval: (query) =>
      options?.pollWhileInactive && !query.state.data?.isActive ? 3000 : false,
  });
}

export type BillingPortalSessionRead = {
  portalUrl: string;
};

/** Mint a short-lived Paddle customer-portal URL (manage/cancel subscription). */
export async function createPortalSession(): Promise<BillingPortalSessionRead> {
  return api.post<BillingPortalSessionRead>("/billing/portal-session");
}

export function useSubscription(options?: { pollWhileInactive?: boolean }) {
  return useQuery({
    queryKey: ["billing", "subscription"],
    queryFn: getSubscription,
    // A completed Paddle checkout arrives via webhook — poll for a few
    // seconds after the user returns from the checkout URL. With
    // pollWhileInactive (the paywall), keep polling on ANY inactive status so
    // the screen self-clears when a web checkout lands — an expired trial
    // still reads "trialing" server-side, so "incomplete" alone misses it.
    refetchInterval: (query) => {
      const data = query.state.data;
      if (!data) return false;
      if (data.status === "incomplete") return 3000;
      if (options?.pollWhileInactive && !isSubscriptionActive(data)) return 3000;
      return false;
    },
  });
}

/**
 * True when the tenant's subscription tier includes more than one staff seat
 * (seat counts come from GET /billing/plans — the per-plan source of truth).
 * False while either query is loading or when there is no subscription, so
 * single-seat tenants never see team-only UI.
 */
export function useMultiSeatPlan(): boolean {
  const subscription = useSubscription();
  const plans = useBillingPlans();
  const planKey = subscription.data?.planKey;
  if (!planKey) return false;
  const tier = plans.data?.find((p) => p.key === resolvePlanKey(planKey));
  return (tier?.seats ?? 1) > 1;
}
