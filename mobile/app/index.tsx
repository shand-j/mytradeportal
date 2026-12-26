import { useEffect, useRef } from "react";
import { useRouter } from "expo-router";
import { EntryScreen } from "../src/screens/entry/EntryScreen";
import { useAuth } from "../src/contexts/AuthContext";
import { useBusinessStore } from "../src/stores/businessStore";
import { usePaywallStore } from "../src/stores/paywallStore";
import { config } from "../src/lib/config";
import { useFeatureFlags } from "../src/api/featureFlags";

export default function Index() {
  const { isAuthenticated, role, onboardingComplete, isRegistering } = useAuth();
  const paywallRequired = usePaywallStore((s) => s.required);
  const router = useRouter();
  // Expo Router's useRouter identity can change between renders; routing through
  // a ref keeps the entry redirect effect from re-firing on every render and
  // avoids the refresh loop reported in #313.
  const routerRef = useRef(router);
  routerRef.current = router;
  const business = useBusinessStore((state) => state.business);
  const loadBusiness = useBusinessStore((state) => state.loadBusiness);
  const { data: featureFlags } = useFeatureFlags();
  const paddleBillingEnabled = featureFlags?.paddleBilling === true;

  // White-label bootstrap: a per-tenant build targets one business slug. When
  // connected, fetch its public config once and theme the app for that tenant.
  useEffect(() => {
    if (config.businessSlug && !business) {
      void loadBusiness(config.businessSlug);
    }
  }, [business, loadBusiness]);

  useEffect(() => {
    // Registration sets isRegistering before a user exists, so route into the
    // onboarding wizard on that alone.
    if (role === "trade" && isRegistering) {
      routerRef.current.replace("/onboarding");
      return;
    }
    if (isAuthenticated && role !== "guest") {
      if (role === "trade" && paddleBillingEnabled && paywallRequired) {
        routerRef.current.replace("/paywall");
      } else if (role === "trade" && !onboardingComplete) {
        // Registered but never finished onboarding: resume at the right step.
        routerRef.current.replace("/onboarding?resume=1");
      } else if (role === "trade") {
        routerRef.current.replace("/(trade)/dashboard");
      } else if (role === "customer") {
        routerRef.current.replace("/(customer)/requests");
      }
    }
  }, [isAuthenticated, role, onboardingComplete, isRegistering, paywallRequired, paddleBillingEnabled]);

  return <EntryScreen />;
}
