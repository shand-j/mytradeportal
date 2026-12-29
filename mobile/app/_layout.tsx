import { useEffect } from "react";
import { Stack } from "expo-router";
import { View } from "react-native";
import { SafeAreaProvider } from "react-native-safe-area-context";
import { StatusBar } from "expo-status-bar";
import { QueryClientProvider } from "@tanstack/react-query";
import { AuthProvider } from "../src/contexts/AuthContext";
import { ThemeProvider } from "../src/theme/ThemeProvider";
import { queryClient } from "../src/lib/queryClient";
import { AnalyticsLifecycle } from "../src/components/AnalyticsLifecycle";
import { AnalyticsErrorBoundary } from "../src/components/AnalyticsErrorBoundary";
import { OfflineLifecycle } from "../src/components/OfflineLifecycle";
import { OfflineBanner } from "../src/components/OfflineBanner";
import { useSubscriptionStore } from "../src/store/subscriptionStore";
import "../global.css";

export default function RootLayout() {
  const initializeSubscriptions = useSubscriptionStore((state) => state.initialize);
  useEffect(() => {
    initializeSubscriptions();
  }, [initializeSubscriptions]);

  return (
    <QueryClientProvider client={queryClient}>
      <SafeAreaProvider>
        <ThemeProvider>
          <AuthProvider>
            <AnalyticsErrorBoundary>
              <AnalyticsLifecycle />
              <OfflineLifecycle />
              <View style={{ flex: 1 }}>
                <Stack screenOptions={{ headerShown: false }}>
                  <Stack.Screen name="index" />
                </Stack>
              </View>
              <OfflineBanner />
              <StatusBar style="auto" />
            </AnalyticsErrorBoundary>
          </AuthProvider>
        </ThemeProvider>
      </SafeAreaProvider>
    </QueryClientProvider>
  );
}
