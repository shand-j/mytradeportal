import type { BillingPlanKey } from "../api/billing";

export type StoreKitInterval = "month" | "year";

export type StoreKitProductDefinition = {
  productId: string;
  planKey: BillingPlanKey;
  name: "Sole" | "Pro" | "Team";
  interval: StoreKitInterval;
};

export const STOREKIT_SUBSCRIPTION_GROUP_ID = "com.mytradeportal.launch.subscriptions";

export const STOREKIT_PRODUCTS: StoreKitProductDefinition[] = [
  { productId: "com.mytradeportal.launch.sole_monthly", planKey: "sole_trader", name: "Sole", interval: "month" },
  { productId: "com.mytradeportal.launch.sole_annual", planKey: "sole_trader", name: "Sole", interval: "year" },
  { productId: "com.mytradeportal.launch.pro_monthly", planKey: "pro", name: "Pro", interval: "month" },
  { productId: "com.mytradeportal.launch.pro_annual", planKey: "pro", name: "Pro", interval: "year" },
  { productId: "com.mytradeportal.launch.team_monthly", planKey: "team", name: "Team", interval: "month" },
  { productId: "com.mytradeportal.launch.team_annual", planKey: "team", name: "Team", interval: "year" },
];

export const STOREKIT_PRODUCT_IDS = STOREKIT_PRODUCTS.map((product) => product.productId);

export function storeKitProductDefinition(productId: string): StoreKitProductDefinition | undefined {
  return STOREKIT_PRODUCTS.find((product) => product.productId === productId);
}
