import { useRouter } from "expo-router";
import { useState } from "react";
import { Pressable, ScrollView, View } from "react-native";
import { Header } from "../../components/ui/Header";
import { Screen } from "../../components/ui/Screen";
import { Text } from "../../components/ui/Text";
import { StripeConnectCard } from "../../components/trade/StripeConnectCard";
import { Button } from "../../components/ui/Button";
import {
  STRIPE_DASHBOARD_URL,
  usePaymentsStatus,
  useUpdatePaymentsSettings,
} from "../../api/payments";
import { NetworkError } from "../../lib/apiClient";
import { openInAppBrowser } from "../../lib/inAppBrowser";

export type PaymentsSettingsScreenProps = {
  onClose: () => void;
};

export function PaymentsSettingsScreen({ onClose }: PaymentsSettingsScreenProps) {
  const router = useRouter();
  const statusQuery = usePaymentsStatus();
  const settingsMutation = useUpdatePaymentsSettings();
  const [error, setError] = useState<string | null>(null);
  const [openingDashboard, setOpeningDashboard] = useState(false);

  // Don't act on stale cached status while a fresh /payments/status request is
  // in flight (e.g. after a fresh login the cache may hold an old snapshot).
  const status = statusQuery.isFetching ? undefined : statusQuery.data;
  // The default toggle is the primary control for card payments and must only
  // be toggleable when Stripe is connected AND able to take card payments —
  // a connected-but-restricted account still can't accept charges.
  const cardsLive = Boolean(status?.connected && status.chargesEnabled);

  const toggleDefault = (value: boolean) => {
    setError(null);
    settingsMutation.mutate(
      { acceptCardDefault: value },
      {
        onError: (err) => {
          setError(
            err instanceof NetworkError
              ? "Can't reach the server. Check your connection and try again."
              : "Couldn't save the setting. Please try again."
          );
        },
      }
    );
  };

  const toggleBnpl = (value: boolean) => {
    setError(null);
    settingsMutation.mutate(
      { acceptCardDefault: status?.acceptCardDefault ?? false, bnplEnabled: value },
      {
        onError: (err) => {
          setError(
            err instanceof NetworkError
              ? "Can't reach the server. Check your connection and try again."
              : "Couldn't save the setting. Please try again."
          );
        },
      }
    );
  };

  const openDashboard = async () => {
    setError(null);
    setOpeningDashboard(true);
    try {
      await openInAppBrowser(STRIPE_DASHBOARD_URL);
    } catch {
      setError("Couldn't open your Stripe activity. Please try again.");
    } finally {
      setOpeningDashboard(false);
    }
  };

  return (
    <Screen>
      <Header testID="payments-back" title="Payments" onBack={onClose} />

      <ScrollView className="flex-1" contentContainerClassName="gap-4 pb-6">
        <Text variant="body" color="secondary">
          Take card payments on your invoices with Stripe.
        </Text>

        <StripeConnectCard />

        <View className="rounded-2xl bg-slate-100 p-4 gap-3">
          <Text variant="body" weight="semibold">
            New invoices
          </Text>
          <Text variant="caption" color="secondary">
            {cardsLive
              ? "New invoices offer online card, Apple Pay and Google Pay payments by default. You can override this per invoice."
              : "Connect Stripe above to let customers pay invoices online by card."}
          </Text>
          <Toggle
            testID="payments-accept-card-default"
            label="Accept card payments on new invoices"
            value={cardsLive ? (status?.acceptCardDefault ?? false) : false}
            disabled={!cardsLive || settingsMutation.isPending}
            onChange={toggleDefault}
          />
        </View>

        {status?.connected && (
          <View className="rounded-2xl bg-slate-100 p-4 gap-3">
            <Text variant="body" weight="semibold">
              Stripe activity
            </Text>
            <Text variant="caption" color="secondary">
              Check your balance, upcoming payouts and any actions Stripe needs from you.
            </Text>
            <Button
              testID="payments-view-stripe-activity"
              title={openingDashboard ? "Opening Stripe…" : "View payouts & Stripe activity"}
              variant="outline"
              disabled={openingDashboard}
              onPress={() => void openDashboard()}
            />
          </View>
        )}

        <View className="rounded-2xl bg-slate-100 p-4 gap-3">
          <Text variant="body" weight="semibold">
            Buy now, pay later
          </Text>
          <Text variant="caption" color="secondary">
            Let customers pay large invoices in instalments with Klarna or Clearpay.
            You pay the BNPL fee; customers see no surcharge. Only available on
            invoices of £1,000 or more.
          </Text>
          <View className="rounded-xl bg-white p-3 gap-1">
            <View className="flex-row justify-between">
              <Text variant="caption" color="secondary">
                Klarna
              </Text>
              <Text variant="caption" weight="semibold">
                5.49% + 35p
              </Text>
            </View>
            <View className="flex-row justify-between">
              <Text variant="caption" color="secondary">
                Clearpay
              </Text>
              <Text variant="caption" weight="semibold">
                6.50% + 30p
              </Text>
            </View>
            <Text variant="caption" color="secondary">
              Example £284.40 invoice: card fee £6.46, Klarna fee £15.97.
            </Text>
          </View>
          <Toggle
            testID="payments-bnpl-enabled"
            label="Offer Klarna/Clearpay on invoices of £1,000+"
            value={cardsLive ? (status?.bnplEnabled ?? false) : false}
            disabled={!cardsLive || settingsMutation.isPending}
            onChange={toggleBnpl}
          />
        </View>

        <View className="rounded-2xl bg-slate-100 p-4 gap-3">
          <Text variant="body" weight="semibold">
            Margin report
          </Text>
          <Text variant="caption" color="secondary">
            See your current card-payment tier, trailing 30-day volume and fees.
          </Text>
          <Button
            testID="payments-view-margin-report"
            title="View margin report"
            variant="outline"
            onPress={() => router.push("/(trade)/payment-margin")}
          />
        </View>

        {error && (
          <View className="rounded-2xl bg-amber-50 p-3">
            <Text testID="payments-error" variant="caption" color="warning">
              {error}
            </Text>
          </View>
        )}
      </ScrollView>
    </Screen>
  );
}

function Toggle({
  label,
  value,
  disabled,
  onChange,
  testID,
}: {
  label: string;
  value: boolean;
  disabled?: boolean;
  onChange: (value: boolean) => void;
  testID?: string;
}) {
  return (
    <Pressable testID={testID} disabled={disabled} onPress={() => onChange(!value)}>
      <View className={`flex-row items-center justify-between py-1 ${disabled ? "opacity-50" : ""}`}>
        <Text variant="body" style={{ flex: 1, paddingRight: 12 }}>
          {label}
        </Text>
        <View
          className={`w-12 h-7 rounded-full px-0.5 justify-center ${value ? "bg-primary" : "bg-slate-200"}`}
        >
          <View
            className="w-6 h-6 rounded-full bg-white"
            style={{ transform: [{ translateX: value ? 20 : 0 }] }}
          />
        </View>
      </View>
    </Pressable>
  );
}
