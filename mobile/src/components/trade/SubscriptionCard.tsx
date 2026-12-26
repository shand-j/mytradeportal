import { Platform, View } from "react-native";
import { Text } from "../ui/Text";
import { Button } from "../ui/Button";
import {
  planDisplayName,
  type EntitlementRead,
  type SubscriptionRead,
} from "../../api/billing";
import { parseServerDate } from "../../lib/datetime";
import { useFeatureFlags } from "../../api/featureFlags";
import { useSteeringFlag } from "../../hooks/useSteeringFlag";
import { useSubscriptionStore } from "../../store/subscriptionStore";
import { openInAppBrowser } from "../../lib/inAppBrowser";
import { config } from "../../lib/config";

const STATUS_LABELS: Record<string, string> = {
  incomplete: "Setup incomplete",
  trialing: "Free trial",
  trial_expired: "Trial expired",
  active: "Active",
  past_due: "Payment past due",
  paused: "Paused",
  canceled: "Cancelled",
  expired: "Expired",
  grace: "Grace period",
  refunded: "Refunded",
  billing_retry: "Retrying payment",
};

/** Shared by Settings and the /(trade)/billing route. */
export function SubscriptionCard({
  subscription,
  entitlement,
}: {
  subscription: SubscriptionRead | null;
  entitlement?: EntitlementRead | null;
}) {
  const { data: featureFlags } = useFeatureFlags();
  const { allowExternalPurchase } = useSteeringFlag();
  const manageSubscriptions = useSubscriptionStore((state) => state.manageSubscriptions);
  const loading = useSubscriptionStore((state) => state.loading);
  const paddleBillingEnabled = featureFlags?.paddleBilling === true;
  const appStoreEntitlement = entitlement?.channel === "app_store" ? entitlement : null;
  const planKey = appStoreEntitlement?.plan ?? subscription?.planKey ?? entitlement?.plan ?? "pro";
  const trialEndMs = subscription?.trialEndsAt
    ? parseServerDate(subscription.trialEndsAt)?.getTime()
    : undefined;
  const lapsed =
    subscription?.status === "trial_expired" ||
    (subscription?.status === "trialing" && trialEndMs != null && trialEndMs <= Date.now());
  const effectiveStatus =
    appStoreEntitlement?.status ??
    (subscription ? (lapsed ? "trial_expired" : subscription.status) : entitlement?.status) ??
    "incomplete";
  const trialLeft =
    !appStoreEntitlement &&
    subscription?.status === "trialing" &&
    !lapsed &&
    subscription.trialEndsAt
      ? `Trial ends ${parseServerDate(subscription.trialEndsAt)?.toLocaleDateString("en-GB", {
          day: "numeric",
          month: "short",
        }) ?? "—"}`
      : null;
  const periodEnd = appStoreEntitlement?.expiresAt ?? subscription?.currentPeriodEnd ?? entitlement?.expiresAt;
  const renews = entitlement
    ? entitlement.isActive
    : subscription?.status === "active" || subscription?.status === "past_due";
  const renewsAt = renews && periodEnd
    ? `Renews ${parseServerDate(periodEnd)?.toLocaleDateString("en-GB", {
        day: "numeric",
        month: "short",
      }) ?? "—"}`
    : null;

  return (
    <View className="rounded-2xl bg-slate-100 p-4 gap-2">
      <View className="flex-row items-center justify-between">
        <Text variant="body" weight="semibold">
          Subscription
        </Text>
        <View className="rounded-full bg-white px-2 py-0.5">
          <Text testID="settings-subscription-status" variant="caption" weight="semibold">
            {STATUS_LABELS[effectiveStatus] ?? effectiveStatus}
          </Text>
        </View>
      </View>
      <Text testID="settings-subscription-plan" variant="body">
        {planDisplayName(planKey)} plan
      </Text>
      {trialLeft && (
        <Text variant="caption" color="secondary">
          {trialLeft}
        </Text>
      )}
      {renewsAt && (
        <Text variant="caption" color="secondary">
          {renewsAt}
        </Text>
      )}
      {effectiveStatus === "incomplete" && (
        <Text variant="caption" color="warning">
          Your subscription isn't active yet. Open your subscription plans to finish setting it up.
        </Text>
      )}
      {appStoreEntitlement ? (
        <>
          <Text variant="caption" color="secondary">
            This plan is billed by Apple. Manage renewal or cancellation in your App Store account settings.
          </Text>
          {Platform.OS === "ios" && (
            <Button
              testID="settings-manage-subscriptions"
              title="Manage Subscriptions"
              variant="outline"
              disabled={loading}
              onPress={() => void manageSubscriptions()}
            />
          )}
        </>
      ) : allowExternalPurchase ? (
        <Button
          testID="settings-manage-external-subscription"
          title="Manage at mytradeportal.co.uk"
          variant="outline"
          onPress={() => void openInAppBrowser(config.subscribeUrl)}
        />
      ) : (
        <Text variant="caption" color="secondary">
          {paddleBillingEnabled
            ? "Your subscription status updates automatically."
            : "Free beta access is currently enabled for your account."}
        </Text>
      )}
    </View>
  );
}
