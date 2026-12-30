import { Stack, usePathname, useRouter } from "expo-router";
import { useEffect, useRef } from "react";
import { View } from "react-native";
import { BottomTabBar } from "../../src/components/navigation/BottomTabBar";
import { NotificationWatcher } from "../../src/components/notifications/NotificationWatcher";
import { usePaywallStore } from "../../src/stores/paywallStore";
import { useAuth } from "../../src/contexts/AuthContext";

export default function TradeLayout() {
  const showTabBar = true;
  const router = useRouter();
  const pathname = usePathname();
  // Expo Router's useRouter identity is not stable across renders; route through
  // a ref so the paywall/auth-guard effects do not re-fire on every render and
  // trigger the refresh loop described in #313.
  const routerRef = useRef(router);
  routerRef.current = router;
  const { role, user, sessionRestored } = useAuth();
  const paywallRequired = usePaywallStore((s) => s.required);
  const isAuthenticatedTradeUser = role === "trade" && user !== null;

  useEffect(() => {
    if (sessionRestored && !isAuthenticatedTradeUser) {
      routerRef.current.replace("/");
    }
  }, [sessionRestored, isAuthenticatedTradeUser]);

  // Global billing enforcement. index.tsx only routes to /paywall when a 402
  // lands before it unmounts; an inactive tenant's first gated call 402s after
  // the dashboard has mounted (and route restoration skips index entirely), so
  // the gate lives here — it stays mounted for every trade screen and sends
  // the user to /paywall the moment any API call sets the flag.
  useEffect(() => {
    const deletionRoute = pathname.endsWith("/account-deletion");
    if (isAuthenticatedTradeUser && paywallRequired && !deletionRoute) {
      routerRef.current.replace("/paywall");
    }
  }, [isAuthenticatedTradeUser, paywallRequired, pathname]);

  if (!sessionRestored || !isAuthenticatedTradeUser) {
    return <View className="flex-1" />;
  }

  return (
    <View className="flex-1">
      <NotificationWatcher role="trade" />
      <Stack screenOptions={{ headerShown: false }}>
        <Stack.Screen name="dashboard" />
        <Stack.Screen name="quotes" />
        <Stack.Screen name="customers" />
        <Stack.Screen name="calendar" />
        <Stack.Screen name="inbox" />
        <Stack.Screen name="lead/[id]" />
        <Stack.Screen name="customer/[id]" />
        <Stack.Screen name="quote/[id]" />
        <Stack.Screen name="quote-intake" />
        <Stack.Screen name="request-info" />
        <Stack.Screen name="job/[id]" />
        <Stack.Screen name="job/new" />
        <Stack.Screen name="job-costing/[jobId]" />
        <Stack.Screen name="invoice/[id]" />
        <Stack.Screen name="invoice/new" />
        <Stack.Screen name="analytics" />
        <Stack.Screen name="invoices" />
        <Stack.Screen name="branding" />
        <Stack.Screen name="payment-details" />
        <Stack.Screen name="payment-margin" />
        <Stack.Screen name="accounting" />
        <Stack.Screen name="accounting/margins" />
        <Stack.Screen name="accounting/supplier-invoices" />
        <Stack.Screen name="follow-ups" />
        <Stack.Screen name="manual-lead" />
        <Stack.Screen name="settings" />
        <Stack.Screen name="toolkit" />
        <Stack.Screen name="account-deletion" />
        <Stack.Screen name="notifications" />
      </Stack>
      {showTabBar && <BottomTabBar variant="trade" />}
    </View>
  );
}
