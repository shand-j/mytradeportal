import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Alert, Platform, View } from "react-native";
import { Text } from "../ui/Text";
import { Button } from "../ui/Button";
import {
  cancelSubscriptionAtPeriodEnd,
  planDisplayName,
  type EntitlementRead,
  type SubscriptionRead,
} from "../../api/billing";
import { parseServerDate } from "../../lib/datetime";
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
  const { allowExternalPurchase } = useSteeringFlag();
  const queryClient = useQueryClient();
  const [cancelling, setCancelling] = useState(false);
  const [cancelError, setCancelError] = useState<string | null>(null);
  const manageSubscriptions = useSubscriptionStore((state) => state.manageSubscriptions);
  const loading = useSubscriptionStore((state) => state.loading);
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
  const trialExtended = Boolean(subscription?.trialExtendedAt);
  const trialLeft =
    !appStoreEntitlement &&
    subscription?.status === "trialing" &&
    !lapsed &&
    subscription.trialEndsAt
      ? `Trial ends ${parseServerDate(subscription.trialEndsAt)?.toLocaleDateString("en-GB", {
          day: "numeric",
          month: "short",
        }) ?? "—"}${trialExtended ? " · extended" : ""}`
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
  const canCancelPaddle = Boolean(
    subscription?.paddleSubscriptionId &&
    ["active", "past_due"].includes(subscription.status) &&
    subscription.scheduledChangeAction !== "cancel"
  );

  const confirmCancellation = async () => {
    setCancelling(true);
    setCancelError(null);
    try {
      await cancelSubscriptionAtPeriodEnd();
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["billing", "subscription"] }),
        queryClient.invalidateQueries({ queryKey: ["billing", "entitlement"] }),
      ]);
    } catch {
      setCancelError("Could not cancel your subscription. Please try again.");
    } finally {
      setCancelling(false);
    }
  };

  const handleCancel = () => {
    const message = "Cancellation takes effect at the end of your current paid period. You will keep access until then and can export your business data from More.";
    if (Platform.OS === "web") {
      if (window.confirm(message)) void confirmCancellation();
      return;
    }
    Alert.alert("Cancel subscription?", message, [
      { text: "Keep subscription", style: "cancel" },
      { text: "Cancel at period end", style: "destructive", onPress: () => void confirmCancellation() },
    ]);
  };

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
          Your subscription status updates automatically.
        </Text>
      )}
      {subscription?.scheduledChangeAction === "cancel" && (
        <Text variant="caption" color="secondary">
          Cancellation is scheduled for the end of your current paid period.
        </Text>
      )}
      {canCancelPaddle && (
        <Button
          testID="settings-cancel-subscription"
          title={cancelling ? "Cancelling…" : "Cancel subscription"}
          variant="ghost"
          disabled={cancelling}
          onPress={handleCancel}
        />
      )}
      {cancelError && (
        <Text testID="settings-cancel-error" variant="caption" color="warning">
          {cancelError}
        </Text>
      )}
    </View>
  );
}
