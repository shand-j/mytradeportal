import { useRouter } from "expo-router";
import { ScrollView, View } from "react-native";
import { Button } from "../../src/components/ui/Button";
import { Header } from "../../src/components/ui/Header";
import { Screen } from "../../src/components/ui/Screen";
import { Text } from "../../src/components/ui/Text";
import { SubscriptionCard } from "../../src/components/trade/SubscriptionCard";
import { useEntitlement, useSubscription } from "../../src/api/billing";
import { PlanPaymentStep } from "../../src/screens/onboarding/steps/PlanPaymentStep";

/**
 * Billing route with provider-appropriate status and management controls.
 * StoreKit subscriptions open Apple's management sheet; external purchase
 * links are region-gated by the shared subscription card and plan step.
 */
export default function BillingRoute() {
  const router = useRouter();
  const { data: subscription, isLoading } = useSubscription();
  const { data: entitlement, isLoading: entitlementLoading } = useEntitlement();

  return (
    <Screen>
      <Header title="Subscription" onBack={() => router.back()} />
      <View className="flex-1 pt-2">
        {isLoading || entitlementLoading ? (
          <Text variant="body" color="secondary">
            Loading your subscription…
          </Text>
        ) : subscription || entitlement ? (
          <ScrollView className="flex-1" keyboardShouldPersistTaps="handled">
            <View className="gap-4 pb-6">
              <Text variant="title" weight="bold">
                Your subscription
              </Text>
              <SubscriptionCard subscription={subscription ?? null} entitlement={entitlement} />
              <Button testID="billing-done" title="Done" onPress={() => router.back()} />
            </View>
          </ScrollView>
        ) : (
          <PlanPaymentStep onNext={() => router.back()} />
        )}
      </View>
    </Screen>
  );
}
