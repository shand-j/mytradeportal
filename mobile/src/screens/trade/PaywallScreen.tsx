import { useEffect, useState } from "react";
import { Linking, Platform, Pressable, ScrollView, Share, View } from "react-native";
import { useRouter } from "expo-router";
import { Button } from "../../components/ui/Button";
import { Icon } from "../../components/ui/Icon";
import { Screen } from "../../components/ui/Screen";
import { Text } from "../../components/ui/Text";
import {
  isSubscriptionActive,
  PLAN_DISPLAY_NAMES,
  resolvePlanKey,
  useEntitlement,
  useSubscription,
} from "../../api/billing";
import { useAuth } from "../../contexts/AuthContext";
import { useBusiness } from "../../theme/ThemeProvider";
import { usePaywallStore } from "../../stores/paywallStore";
import { useSubscriptionStore } from "../../store/subscriptionStore";
import { useSteeringFlag } from "../../hooks/useSteeringFlag";
import { config } from "../../lib/config";
import { openInAppBrowser } from "../../lib/inAppBrowser";
import { downloadBusinessCsvExport } from "../../api/dataExport";

export function PaywallScreen() {
  const router = useRouter();
  const setRequired = usePaywallStore((s) => s.setRequired);
  const { logout } = useAuth();
  const { setBusiness } = useBusiness();
  const { data: subscription } = useSubscription({ pollWhileInactive: true });
  const { data: serverEntitlement } = useEntitlement({ pollWhileInactive: true });
  const { allowExternalPurchase } = useSteeringFlag();
  const products = useSubscriptionStore((state) => state.products);
  const activeEntitlement = useSubscriptionStore((state) => state.activeEntitlement);
  const loading = useSubscriptionStore((state) => state.loading);
  const error = useSubscriptionStore((state) => state.error);
  const loadProducts = useSubscriptionStore((state) => state.loadProducts);
  const purchase = useSubscriptionStore((state) => state.purchase);
  const restorePurchases = useSubscriptionStore((state) => state.restorePurchases);
  const manageSubscriptions = useSubscriptionStore((state) => state.manageSubscriptions);
  const [exporting, setExporting] = useState(false);
  const [exportError, setExportError] = useState<string | null>(null);

  const entitlement = serverEntitlement === undefined ? activeEntitlement : serverEntitlement;
  const hasBillingRecord = Boolean(subscription || entitlement);
  const planKey = entitlement?.plan ?? subscription?.planKey ?? "pro";
  const tierKey = hasBillingRecord ? resolvePlanKey(planKey) : undefined;
  const planName = tierKey ? PLAN_DISPLAY_NAMES[tierKey] : undefined;
  const active = entitlement ? entitlement.isActive : isSubscriptionActive(subscription);
  const trialExpired =
    subscription?.status === "trial_expired" ||
    (subscription?.status === "trialing" &&
      !active &&
      subscription.trialEndsAt != null &&
      new Date(subscription.trialEndsAt).getTime() <= Date.now());
  useEffect(() => {
    void loadProducts();
  }, [loadProducts]);

  useEffect(() => {
    if (active) {
      setRequired(false);
      router.replace("/(trade)/dashboard");
    }
  }, [active, router, setRequired]);

  const signInAgain = () => {
    setBusiness(null);
    logout();
    router.replace("/");
  };

  const exportData = async () => {
    if (exporting) return;
    setExporting(true);
    setExportError(null);
    try {
      const uri = await downloadBusinessCsvExport();
      if (Platform.OS === "web") {
        await Linking.openURL(uri);
      } else {
        await Share.share({ url: uri, title: "My Trade Portal business data" });
      }
    } catch {
      setExportError("Could not export your business data. Please try again.");
    } finally {
      setExporting(false);
    }
  };

  return (
    <Screen>
      <ScrollView className="flex-1" contentContainerClassName="gap-4 pb-8">
        <View className="items-center gap-3 pt-4">
          <View className="h-16 w-16 items-center justify-center rounded-full bg-accent-50">
            <Icon name="shield" size={28} color="#0F1E26" />
          </View>
          <Text variant="title" weight="bold" align="center">
            {trialExpired ? "Your free trial has ended" : "Choose your plan"}
          </Text>
          <Text variant="body" color="secondary" align="center">
            {hasBillingRecord
              ? `Your ${planName ?? "current"} plan is not active. Subscribe with your Apple account to keep using My Trade Portal.`
              : "Unlock quotes, jobs, invoicing, and your customer portal with a My Trade Portal subscription."}
          </Text>
        </View>

        <View testID="paywall-products" className="gap-3">
          {[...products]
            .sort((a, b) => Number(a.interval === "month") - Number(b.interval === "month"))
            .map((product) => (
            <View
              key={product.productId}
              testID={`paywall-product-${product.planKey}-${product.interval}`}
              className="gap-3 rounded-2xl border border-slate-200 bg-white p-4"
            >
              <View className="flex-row items-center justify-between">
                <View>
                  <Text variant="body" weight="bold">
                    {product.name}
                  </Text>
                  <Text variant="caption" color="secondary">
                    {product.interval === "month" ? "Monthly subscription" : "Annual subscription · 2 months free"}
                  </Text>
                </View>
                <View className="items-end">
                  <Text variant="title" weight="bold" color="primary">
                    {product.displayPrice}
                  </Text>
                  <Text variant="caption" color="secondary">
                    {product.periodLabel}
                  </Text>
                </View>
              </View>
              <Text testID={`paywall-trial-${product.planKey}-${product.interval}`} variant="caption" color="secondary">
                {product.trialDays > 0
                  ? `${product.trialDays}-day free trial for eligible new subscribers, then ${product.displayPrice} ${product.periodLabel}.`
                  : `${product.displayPrice} ${product.periodLabel}.`}
              </Text>
              <Button
                testID={`paywall-purchase-${product.planKey}-${product.interval}`}
                title={loading ? "Please wait…" : `Subscribe to ${product.name}`}
                disabled={loading}
                onPress={() => void purchase(product.productId)}
              />
            </View>
          ))}
        </View>

        {loading && products.length === 0 && (
          <Text variant="body" color="secondary" align="center">
            Loading App Store plans…
          </Text>
        )}
        {!loading && products.length === 0 && !error && (
          <Text testID="paywall-no-products" variant="body" color="secondary" align="center">
            App Store subscription options aren&apos;t available right now. Your free
            trial still works — you can subscribe later from Settings.
          </Text>
        )}
        {error ? (
          <Text testID="paywall-error" variant="caption" color="warning" align="center">
            {error}
          </Text>
        ) : null}

        <Button
          testID="paywall-restore"
          title="Restore Purchases"
          variant="outline"
          disabled={loading}
          onPress={() => void restorePurchases()}
        />
        {Platform.OS === "ios" && (
          <Button
            testID="paywall-manage-subscriptions"
            title="Manage Subscriptions"
            variant="ghost"
            disabled={loading}
            onPress={() => void manageSubscriptions()}
          />
        )}
        {allowExternalPurchase && (
          <Button
            testID="paywall-external-purchase"
            title="Purchase on mytradeportal.co.uk"
            variant="outline"
            onPress={() => void openInAppBrowser(config.subscribeUrl)}
          />
        )}

        <View className="gap-2 rounded-2xl bg-slate-100 p-4">
          <Text variant="caption" weight="semibold">
            Subscription and trial terms
          </Text>
          <Text testID="paywall-auto-renewal-disclosure" variant="caption" color="secondary">
            Payment is charged to your Apple account at confirmation of purchase. Subscriptions automatically renew at the displayed price and period unless cancelled at least 24 hours before the end of the current period. Your account is charged for renewal within 24 hours before the period ends.
          </Text>
          <Text variant="caption" color="secondary">
            Manage or cancel in your App Store account settings. Cancellation takes effect at the end of the current paid period.
          </Text>
          <Text testID="paywall-trial-extension-disclosure" variant="caption" color="secondary">
            Eligible new subscribers receive a 14-day free trial. Send 3 AI quotes during your trial to extend your app access to 30 days. Apple introductory-offer eligibility and billing are governed by the App Store terms shown at purchase.
          </Text>
        </View>

        <View className="flex-row justify-center gap-4">
          <Pressable testID="paywall-terms" onPress={() => void openInAppBrowser(config.termsUrl)}>
            <Text variant="caption" color="primary" weight="semibold">
              Terms of Service
            </Text>
          </Pressable>
          <Pressable testID="paywall-privacy" onPress={() => void openInAppBrowser(config.privacyUrl)}>
            <Text variant="caption" color="primary" weight="semibold">
              Privacy notice
            </Text>
          </Pressable>
        </View>

        <Button
          testID="paywall-export-data"
          title={exporting ? "Preparing export…" : "Export business data"}
          variant="outline"
          disabled={exporting}
          onPress={() => void exportData()}
        />
        {exportError && (
          <Text testID="paywall-export-error" variant="caption" color="warning" align="center">
            {exportError}
          </Text>
        )}
        <Button testID="paywall-sign-in" title="Sign in" variant="ghost" onPress={signInAgain} />
        <Button
          testID="paywall-delete-account"
          title="Delete account"
          variant="ghost"
          onPress={() => router.push("/(trade)/account-deletion")}
        />
        <Text variant="caption" color="secondary" align="center">
          Already subscribed with a different account? Sign in again to switch.
        </Text>
      </ScrollView>
    </Screen>
  );
}
