import { create } from "zustand";
import type { Purchase } from "expo-iap";
import {
  getEntitlement,
  resolvePlanKey,
  type BillingPlanKey,
  type EntitlementRead,
} from "../api/billing";
import { findAppStorePurchaseEntitlement } from "../lib/entitlements";
import { ApiError } from "../lib/apiClient";
import { queryClient } from "../lib/queryClient";
import {
  connectStoreKit,
  finishStoreKitPurchase,
  getStoreKitRestorablePurchases,
  isStoreKitCancellation,
  loadStoreKitProducts,
  onStoreKitPurchase,
  onStoreKitPurchaseError,
  openStoreKitSubscriptionManagement,
  requestStoreKitPurchase,
  type StoreKitProduct,
} from "../lib/storeKit";
import { storeKitProductDefinition } from "../lib/storekitProducts";
import { tokenStorage } from "../lib/tokenStorage";

export type SubscriptionState = {
  products: StoreKitProduct[];
  activeEntitlement: EntitlementRead | null;
  loading: boolean;
  error: string | null;
  purchasedPlan: BillingPlanKey | null;
  initialize: () => void;
  loadProducts: () => Promise<void>;
  purchase: (productId: string) => Promise<EntitlementRead | null>;
  restorePurchases: () => Promise<EntitlementRead | null>;
  manageSubscriptions: () => Promise<void>;
  clearError: () => void;
};

let listenersInstalled = false;
let connection: Promise<void> | null = null;
const acknowledgements = new Map<string, Promise<EntitlementRead | null>>();

function errorMessage(error: unknown): string {
  if (isStoreKitCancellation(error)) return "";
  if (error instanceof ApiError) return error.detail;
  if (error instanceof Error) return error.message;
  return "The App Store purchase could not be completed. Please try again.";
}

async function ensureConnection(): Promise<void> {
  if (!connection) {
    connection = connectStoreKit().catch((error: unknown) => {
      connection = null;
      throw error;
    });
  }
  return connection;
}

const ENTITLEMENT_POLL_ATTEMPTS = 15;
const ENTITLEMENT_POLL_INTERVAL_MS = 1000;

async function waitForAppStoreEntitlement(productId: string): Promise<EntitlementRead | null> {
  for (let attempt = 0; attempt < ENTITLEMENT_POLL_ATTEMPTS; attempt += 1) {
    const entitlement = await getEntitlement();
    const appStoreEntitlement = findAppStorePurchaseEntitlement(entitlement, productId);
    if (appStoreEntitlement) {
      return appStoreEntitlement;
    }
    if (attempt < ENTITLEMENT_POLL_ATTEMPTS - 1) {
      await new Promise((resolve) => setTimeout(resolve, ENTITLEMENT_POLL_INTERVAL_MS));
    }
  }
  return null;
}

export const useSubscriptionStore = create<SubscriptionState>((set, get) => {
  const acknowledge = (purchase: Purchase): Promise<EntitlementRead | null> => {
    const key = purchase.transactionId || purchase.id;
    const existing = acknowledgements.get(key);
    if (existing) return existing;
    const task = (async () => {
      const entitlement = await waitForAppStoreEntitlement(purchase.productId);
      if (!entitlement) return null;
      await finishStoreKitPurchase(purchase);
      set({
        activeEntitlement: entitlement,
        purchasedPlan: resolvePlanKey(entitlement.plan),
        error: null,
      });
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["billing", "entitlement"] }),
        queryClient.invalidateQueries({ queryKey: ["billing", "subscription"] }),
      ]);
      return entitlement;
    })().finally(() => acknowledgements.delete(key));
    acknowledgements.set(key, task);
    return task;
  };

  const acknowledgeAll = async (purchases: Purchase[]): Promise<EntitlementRead | null> => {
    let entitlement: EntitlementRead | null = null;
    for (const purchase of purchases) {
      if (!storeKitProductDefinition(purchase.productId)) continue;
      entitlement = await acknowledge(purchase);
    }
    return entitlement;
  };

  return {
    products: [],
    activeEntitlement: null,
    loading: false,
    error: null,
    purchasedPlan: null,

    initialize: () => {
      if (listenersInstalled) return;
      listenersInstalled = true;
      onStoreKitPurchase((purchase) => {
        void acknowledge(purchase).catch((error: unknown) => {
          set({ loading: false, error: errorMessage(error) });
        });
      });
      onStoreKitPurchaseError((error) => {
        set({ loading: false, error: errorMessage(error) });
      });
    },

    loadProducts: async () => {
      get().initialize();
      set({ loading: true, error: null });
      try {
        await ensureConnection();
        const products = await loadStoreKitProducts();
        if (products.length === 0) throw new Error("No App Store subscription products are available yet.");
        set({ products, loading: false });
      } catch (error) {
        set({ loading: false, error: errorMessage(error) });
      }
    },

    purchase: async (productId) => {
      get().initialize();
      set({ loading: true, error: null });
      try {
        await ensureConnection();
        const tenantId = await tokenStorage.getTenantId();
        if (!tenantId) throw new Error("Sign in to your business before subscribing.");
        const purchases = await requestStoreKitPurchase(productId, tenantId);
        const entitlement = await acknowledgeAll(purchases);
        set({
          loading: false,
          error:
            purchases.length > 0 && !entitlement
              ? "Your purchase is being confirmed by the App Store. It will unlock automatically when confirmation arrives."
              : null,
        });
        return entitlement;
      } catch (error) {
        set({ loading: false, error: errorMessage(error) });
        return null;
      }
    },

    restorePurchases: async () => {
      get().initialize();
      set({ loading: true, error: null });
      try {
        await ensureConnection();
        const purchases = await getStoreKitRestorablePurchases();
        const entitlement = await acknowledgeAll(purchases);
        set({
          loading: false,
          error: entitlement ? null : "No active My Trade Portal subscription was found for this Apple account.",
        });
        return entitlement;
      } catch (error) {
        set({ loading: false, error: errorMessage(error) });
        return null;
      }
    },

    manageSubscriptions: async () => {
      set({ loading: true, error: null });
      try {
        await ensureConnection();
        const purchases = await openStoreKitSubscriptionManagement();
        await acknowledgeAll(purchases);
        await Promise.all([
          queryClient.invalidateQueries({ queryKey: ["billing", "entitlement"] }),
          queryClient.invalidateQueries({ queryKey: ["billing", "subscription"] }),
        ]);
        set({ loading: false });
      } catch (error) {
        set({ loading: false, error: errorMessage(error) });
      }
    },

    clearError: () => set({ error: null }),
  };
});
