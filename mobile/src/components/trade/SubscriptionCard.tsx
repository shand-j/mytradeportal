import { Platform, View } from "react-native";
import { Text } from "../ui/Text";
import { Button } from "../ui/Button";
import { planDisplayName, type SubscriptionRead } from "../../api/billing";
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
};

/** Shared by Settings and the /(trade)/billing route. */
export function SubscriptionCard({ subscription }: { subscription: SubscriptionRead }) {
  const { data: featureFlags } = useFeatureFlags();
  const { allowExternalPurchase } = useSteeringFlag();
  const manageSubscriptions = useSubscriptionStore((state) => state.manageSubscriptions);
  const loading = useSubscriptionStore((state) => state.loading);
  const paddleBillingEnabled = featureFlags?.paddleBilling === true;
  // A "trialing" row past its trialEndsAt is effectively expired (the server
  // sweep flips it to trial_expired, but a stale row should never badge as an
  // active free trial).
  const trialEndMs = subscription.trialEndsAt
    ? parseServerDate(subscription.trialEndsAt)?.getTime()
    : undefined;
  const lapsed =
    subscription.status === "trial_expired" ||
    (subscription.status === "trialing" && trialEndMs != null && trialEndMs <= Date.now());
  const effectiveStatus = lapsed ? "trial_expired" : subscription.status;
  const trialLeft =
    subscription.status === "trialing" && !lapsed && subscription.trialEndsAt
      ? `Trial ends ${parseServerDate(subscription.trialEndsAt)?.toLocaleDateString("en-GB", {
          day: "numeric",
          month: "short",
        }) ?? "—"}`
      : null;
  const renewsAt =
    (subscription.status === "active" || subscription.status === "past_due") &&
    subscription.currentPeriodEnd
      ? `Renews ${parseServerDate(subscription.currentPeriodEnd)?.toLocaleDateString("en-GB", {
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
            {STATUS_LABELS[effectiveStatus] ?? subscription.status}
          </Text>
        </View>
      </View>
      <Text testID="settings-subscription-plan" variant="body">
        {planDisplayName(subscription.planKey)} plan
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
      {subscription.status === "incomplete" && (
        <Text variant="caption" color="warning">
          Your subscription isn't active yet. Open your subscription plans to finish setting it up.
        </Text>
      )}
      {subscription.provider === "storekit" ? (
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
