import { useQuery } from "@tanstack/react-query";
import { useFeatureFlags } from "../api/featureFlags";
import { detectStorefrontCountry, shouldShowExternalPurchase } from "../lib/storefront";

export function useSteeringFlag() {
  const { data: featureFlags } = useFeatureFlags();
  const storefront = useQuery({
    queryKey: ["app-store-storefront"],
    queryFn: detectStorefrontCountry,
    staleTime: Infinity,
    retry: false,
  });
  const ukSteeringOverride = featureFlags?.ukExternalPurchaseSteering === true;

  return {
    storefrontCountry: storefront.data ?? null,
    isLoading: storefront.isLoading,
    allowExternalPurchase: shouldShowExternalPurchase(storefront.data, ukSteeringOverride),
    ukSteeringOverride,
  };
}
