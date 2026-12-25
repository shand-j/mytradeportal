import type { EntitlementChannelRead, EntitlementRead } from "../api/billing";

export function findAppStorePurchaseEntitlement(
  entitlement: EntitlementRead | null,
  productId: string
): EntitlementChannelRead | null {
  if (!entitlement) return null;
  return (
    [entitlement, ...(entitlement.channels ?? [])].find(
      (candidate) =>
        candidate.channel === "app_store" &&
        candidate.productId === productId &&
        candidate.isActive
    ) ?? null
  );
}
