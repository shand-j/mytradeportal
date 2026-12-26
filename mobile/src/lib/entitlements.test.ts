import { describe, expect, it } from "vitest";
import type { EntitlementChannelRead, EntitlementRead } from "../api/billing";
import { findAppStorePurchaseEntitlement } from "./entitlements";

function channel(
  name: "paddle" | "app_store",
  productId: string,
  isActive = true
): EntitlementChannelRead {
  return {
    plan: "pro",
    channel: name,
    productId,
    subscriptionId: `${name}-subscription`,
    status: isActive ? "active" : "expired",
    isActive,
    expiresAt: null,
    startedAt: null,
    canceledAt: null,
    updatedAt: "2026-12-25T00:00:00",
  };
}

describe("App Store purchase entitlement selection", () => {
  it("finds the App Store channel when Paddle is the effective entitlement", () => {
    const appStore = channel("app_store", "mtp.pro.monthly");
    const entitlement: EntitlementRead = {
      ...channel("paddle", "pri_pro_monthly"),
      channels: [channel("paddle", "pri_pro_monthly"), appStore],
    };

    expect(findAppStorePurchaseEntitlement(entitlement, "mtp.pro.monthly")).toEqual(appStore);
  });

  it("supports the original top-level App Store response", () => {
    const entitlement = channel("app_store", "mtp.pro.monthly");
    expect(findAppStorePurchaseEntitlement(entitlement, "mtp.pro.monthly")).toEqual(entitlement);
  });

  it("rejects other products and inactive App Store channels", () => {
    const entitlement: EntitlementRead = {
      ...channel("paddle", "pri_pro_monthly"),
      channels: [
        channel("paddle", "pri_pro_monthly"),
        channel("app_store", "mtp.team.monthly"),
        channel("app_store", "mtp.pro.monthly", false),
      ],
    };

    expect(findAppStorePurchaseEntitlement(entitlement, "mtp.pro.monthly")).toBeNull();
    expect(findAppStorePurchaseEntitlement(null, "mtp.pro.monthly")).toBeNull();
  });
});
