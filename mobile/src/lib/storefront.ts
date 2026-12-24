import { Platform } from "react-native";
import Constants from "expo-constants";
import { getStorefront } from "expo-iap";
import { normalizeStorefrontCountry } from "./steering";

export { isUkOrEuStorefront, normalizeStorefrontCountry, shouldShowExternalPurchase } from "./steering";

export async function detectStorefrontCountry(): Promise<string | null> {
  const extra = Constants.expoConfig?.extra as { storefrontCountryOverride?: unknown } | undefined;
  let override = process.env.EXPO_PUBLIC_STOREFRONT_COUNTRY ?? extra?.storefrontCountryOverride;
  if (process.env.EXPO_PUBLIC_STOREKIT_MOCK === "true" && Platform.OS === "web") {
    override = globalThis.localStorage?.getItem("mtp.storefrontCountry") ?? override;
  }
  const normalizedOverride = normalizeStorefrontCountry(
    typeof override === "string" ? override : null
  );
  if (normalizedOverride) return normalizedOverride;
  if (Platform.OS !== "ios") return null;
  try {
    return normalizeStorefrontCountry(await getStorefront());
  } catch {
    return null;
  }
}
