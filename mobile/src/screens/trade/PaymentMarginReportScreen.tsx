import { ScrollView, View } from "react-native";
import { Header } from "../../components/ui/Header";
import { Screen } from "../../components/ui/Screen";
import { Text } from "../../components/ui/Text";
import { usePaymentMarginReport } from "../../api/payments";
import { formatMoneyGBP } from "../../lib/format";

function penceToMoney(pence: number): string {
  return formatMoneyGBP(pence / 100);
}

function percentLabel(value: string): string {
  return `${value}%`;
}

function Card({
  title,
  children,
}: {
  title: string;
  children: React.ReactNode;
}) {
  return (
    <View className="rounded-2xl bg-slate-100 p-4 gap-3">
      <Text variant="caption" color="secondary">
        {title}
      </Text>
      {children}
    </View>
  );
}

export function PaymentMarginReportScreen({ onClose }: { onClose: () => void }) {
  const report = usePaymentMarginReport();

  return (
    <Screen>
      <Header testID="payment-margin-back" title="Card-payment margin" onBack={onClose} />
      <ScrollView className="flex-1" contentContainerClassName="gap-4 pb-6">
        <Text variant="body" color="secondary">
          Your payment-margin tier is based on the trailing 30 days of successful
          card payments. Fees fall as monthly card volume grows.
        </Text>

        {report.isLoading ? (
          <Text variant="body" color="secondary">
            Loading margin report…
          </Text>
        ) : report.error || !report.data ? (
          <Text testID="payment-margin-error" variant="body" color="warning">
            Couldn’t load the margin report. Check your connection and try again.
          </Text>
        ) : (
          <>
            <Card title="CURRENT TIER">
              <Text testID="payment-margin-tier" variant="title" weight="bold">
                {percentLabel(report.data.tierRatePercent)} + 20p
              </Text>
              <Text variant="body" color="secondary">
                {report.data.tierLabel.replace(/_/g, " ")}
              </Text>
              <Text variant="caption" color="secondary">
                Schedule {report.data.scheduleVersion}
              </Text>
            </Card>

            <Card title="TRAILING 30-DAY CARD VOLUME">
              <Text testID="payment-margin-volume" variant="title" weight="bold">
                {formatMoneyGBP(Number(report.data.volumeGbp))}
              </Text>
              {report.data.nextThresholdGbp && report.data.nextTierRatePercent && (
                <Text variant="body" color="secondary">
                  {formatMoneyGBP(Number(report.data.volumeToNextThresholdGbp))} to{" "}
                  {percentLabel(report.data.nextTierRatePercent)} + 20p
                </Text>
              )}
              <Text variant="caption" color="secondary">
                Progress to next tier: {report.data.progressPercent}%
              </Text>
            </Card>

            <Card title="EFFECTIVE FEE RATE (30 DAYS)">
              <Text testID="payment-margin-effective-rate" variant="title" weight="bold">
                {percentLabel(report.data.effectiveRatePercent)}
              </Text>
              <Text variant="caption" color="secondary">
                Net fees collected divided by net card volume.
              </Text>
            </Card>

            <Card title="PLATFORM FEES (30 DAYS)">
              <Text variant="caption" color="secondary">
                Fees, Stripe costs and reversals all use the same trailing 30-day
                window as the volume tier.
              </Text>
              <View className="flex-row justify-between">
                <Text variant="body" color="secondary">
                  Total collected
                </Text>
                <Text testID="payment-margin-total-fees" variant="body" weight="semibold">
                  {penceToMoney(report.data.totalFeesPence)}
                </Text>
              </View>
              <View className="flex-row justify-between">
                <Text variant="body" color="secondary">
                  Reversed on refunds
                </Text>
                <Text
                  testID="payment-margin-reversed-fees"
                  variant="body"
                  weight="semibold"
                  color="secondary"
                >
                  {penceToMoney(report.data.totalReversedFeesPence)}
                </Text>
              </View>
              <View className="flex-row justify-between border-t border-slate-200 pt-2">
                <Text variant="body" weight="semibold">
                  Net fees
                </Text>
                <Text testID="payment-margin-net-fees" variant="body" weight="bold">
                  {penceToMoney(report.data.netFeesPence)}
                </Text>
              </View>
              <View className="flex-row justify-between">
                <Text variant="body" color="secondary">
                  Stripe processing cost
                </Text>
                <Text testID="payment-margin-stripe-cost" variant="body" weight="semibold">
                  {penceToMoney(report.data.totalStripeCostPence)}
                </Text>
              </View>
              <View className="flex-row justify-between border-t border-slate-200 pt-2">
                <Text variant="body" weight="semibold">
                  Gross margin
                </Text>
                <Text testID="payment-margin-total-margin" variant="body" weight="bold">
                  {penceToMoney(report.data.totalMarginPence)}
                </Text>
              </View>
              {report.data.negativeMarginAlert && (
                <Text testID="payment-margin-negative-alert" variant="caption" color="warning">
                  One or more payments show a negative margin. Review cost alerts.
                </Text>
              )}
            </Card>

            <Card title="TOTAL COST VS TRADIFY">
              <View className="flex-row justify-between">
                <Text variant="body" color="secondary">
                  My Trade Portal
                </Text>
                <Text testID="payment-margin-our-total" variant="body" weight="semibold">
                  {penceToMoney(report.data.tradify.ourTotalCostPence)}/mo
                </Text>
              </View>
              <View className="flex-row justify-between">
                <Text variant="body" color="secondary">
                  Tradify ({report.data.tradify.tradifyUserCount} users @ {percentLabel(report.data.tradify.tradifyRatePercent)})
                </Text>
                <Text testID="payment-margin-tradify-total" variant="body" weight="semibold">
                  {penceToMoney(report.data.tradify.tradifyTotalCostPence)}/mo
                </Text>
              </View>
              <View className="flex-row justify-between border-t border-slate-200 pt-2">
                <Text variant="body" weight="semibold">
                  Monthly saving
                </Text>
                <Text
                  testID="payment-margin-monthly-saving"
                  variant="body"
                  weight="bold"
                  color={report.data.tradify.monthlySavingPence >= 0 ? "success" : "warning"}
                >
                  {penceToMoney(report.data.tradify.monthlySavingPence)}/mo
                </Text>
              </View>
            </Card>

            {!report.data.enabled && (
              <Text testID="payment-margin-disabled" variant="caption" color="warning">
                Payment-margin fees are currently disabled for your account.
              </Text>
            )}
            {report.data.enabled && !report.data.liveEnabled && (
              <Text testID="payment-margin-live-gate" variant="caption" color="secondary">
                Live card fees remain disabled until Stripe-cost and legal approval.
                Test/sandbox fees may still apply.
              </Text>
            )}
          </>
        )}
      </ScrollView>
    </Screen>
  );
}
