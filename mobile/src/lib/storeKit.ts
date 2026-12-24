import { Platform } from "react-native";
import {
  ErrorCode,
  fetchProducts,
  finishTransaction,
  getAvailablePurchases,
  initConnection,
  purchaseErrorListener,
  purchaseUpdatedListener,
  requestPurchase,
  showManageSubscriptionsIOS,
  type ProductSubscription,
  type Purchase,
} from "expo-iap";
import type { BillingPlanKey } from "../api/billing";
import {
  STOREKIT_PRODUCT_IDS,
  STOREKIT_PRODUCTS,
  storeKitProductDefinition,
  type StoreKitInterval,
} from "./storekitProducts";

const MOCK_STORE = process.env.EXPO_PUBLIC_STOREKIT_MOCK === "true";

export type StoreKitProduct = {
  productId: string;
  planKey: BillingPlanKey;
  name: string;
  interval: StoreKitInterval;
  displayPrice: string;
  periodLabel: string;
  trialDays: number;
};

function unavailable(): Error {
  return new Error("StoreKit subscriptions are available in the iOS app.");
}

function mockProducts(): StoreKitProduct[] {
  const prices = {
    sole_trader: { month: "£44.99", year: "£449.99" },
    pro: { month: "£69.99", year: "£699.99" },
    team: { month: "£139.99", year: "£1,399.99" },
  };
  return STOREKIT_PRODUCTS.map((product) => ({
    ...product,
    displayPrice: prices[product.planKey][product.interval],
    periodLabel: product.interval === "month" ? "per month" : "per year",
    trialDays: 14,
  }));
}

function trialDays(product: ProductSubscription): number {
  if (product.platform !== "ios" || product.introductoryPricePaymentModeIOS !== "free-trial") {
    return 0;
  }
  const period = product.introductoryPriceSubscriptionPeriodIOS;
  if (!period || period === "empty") return 0;
  const count = Number(product.introductoryPriceNumberOfPeriodsIOS ?? 1);
  const daysPerPeriod = { day: 1, week: 7, month: 30, year: 365 }[period];
  return count * daysPerPeriod;
}

export async function connectStoreKit(): Promise<void> {
  if (MOCK_STORE) return;
  if (Platform.OS !== "ios") throw unavailable();
  await initConnection();
}

export async function loadStoreKitProducts(): Promise<StoreKitProduct[]> {
  if (MOCK_STORE) return mockProducts();
  if (Platform.OS !== "ios") throw unavailable();
  const products = await fetchProducts({ skus: STOREKIT_PRODUCT_IDS, type: "subs" });
  return (products ?? []).flatMap((product): StoreKitProduct[] => {
    const definition = storeKitProductDefinition(product.id);
    if (!definition || product.type !== "subs") return [];
    return [{
      ...definition,
      displayPrice: product.displayPrice,
      periodLabel: definition.interval === "month" ? "per month" : "per year",
      trialDays: trialDays(product),
    }];
  });
}

export async function requestStoreKitPurchase(productId: string, tenantId: string): Promise<Purchase[]> {
  if (MOCK_STORE) return [mockPurchase(productId, tenantId)];
  if (Platform.OS !== "ios") throw unavailable();
  const result = await requestPurchase({
    request: { apple: { sku: productId, appAccountToken: tenantId } },
    type: "subs",
  });
  if (!result) return [];
  return Array.isArray(result) ? result : [result];
}

export async function getStoreKitRestorablePurchases(): Promise<Purchase[]> {
  if (MOCK_STORE) return [mockPurchase(STOREKIT_PRODUCT_IDS[2], "e2e-tenant")];
  if (Platform.OS !== "ios") throw unavailable();
  return getAvailablePurchases({
    onlyIncludeActiveItemsIOS: true,
    alsoPublishToEventListenerIOS: false,
  });
}

export async function finishStoreKitPurchase(purchase: Purchase): Promise<void> {
  if (MOCK_STORE) return;
  await finishTransaction({ purchase, isConsumable: false });
}

export async function openStoreKitSubscriptionManagement(): Promise<Purchase[]> {
  if (MOCK_STORE || Platform.OS !== "ios") return [];
  return showManageSubscriptionsIOS();
}

export function onStoreKitPurchase(listener: (purchase: Purchase) => void): { remove: () => void } {
  if (MOCK_STORE || Platform.OS !== "ios") return { remove: () => undefined };
  return purchaseUpdatedListener(listener);
}

export function onStoreKitPurchaseError(
  listener: (error: { code?: ErrorCode; message: string }) => void
): { remove: () => void } {
  if (MOCK_STORE || Platform.OS !== "ios") return { remove: () => undefined };
  return purchaseErrorListener(listener);
}

export function isStoreKitCancellation(error: unknown): boolean {
  return typeof error === "object" && error !== null && "code" in error && error.code === ErrorCode.UserCancelled;
}

function mockPurchase(productId: string, tenantId: string): Purchase {
  return {
    id: `e2e-${productId}`,
    transactionId: `e2e-${productId}`,
    productId,
    purchaseToken: "e2e-signed-transaction-not-a-real-purchase",
    appAccountToken: tenantId,
    transactionDate: Date.now(),
    purchaseState: "purchased",
    quantity: 1,
    store: "apple",
    storeId: "apple",
    platform: "ios",
    isAutoRenewing: true,
  } as Purchase;
}
