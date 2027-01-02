import { useState } from "react";
import { Pressable, ScrollView, View } from "react-native";
import { Button } from "../../../components/ui/Button";
import { Icon } from "../../../components/ui/Icon";
import { Text } from "../../../components/ui/Text";
import { useBillingPlans, type BillingPlan, type BillingPlanKey } from "../../../api/billing";
import { useSteeringFlag } from "../../../hooks/useSteeringFlag";
import { openInAppBrowser } from "../../../lib/inAppBrowser";
import { config } from "../../../lib/config";

type Plan = {
  key: BillingPlanKey;
  name: string;
  price: string;
  annualPrice: string;
  cadence: string;
  tagline: string;
  features: string[];
  highlighted?: boolean;
};

type PlanPaymentStepProps = {
  data?: Record<string, unknown>;
  onNext: (data?: Record<string, unknown>) => void;
  isFinalizing?: boolean;
  selectionLocked?: boolean;
};

// Static copy of the confirmed tier catalog — mirrors GET /billing/plans.
// Used verbatim when the endpoint is unreachable (onboarding must never be
// blocked on this fetch) and as the source of taglines/feature copy when it
// succeeds (the endpoint carries numbers, not marketing copy).
export const FALLBACK_PLANS: BillingPlan[] = [
  {
    key: "sole_trader",
    name: "Sole Trader",
    monthlyPriceEnv: "PADDLE_PRICE_ID_SOLE_TRADER_MONTH",
    annualPriceEnv: "PADDLE_PRICE_ID_SOLE_TRADER_YEAR",
    monthlyPriceGbp: 39,
    annualPriceGbp: 390,
    seats: 1,
    featured: false,
    trialDays: 14,
    trialExtensionDays: 30,
    trialExtensionSentAiQuotes: 3,
  },
  {
    key: "pro",
    name: "Pro",
    monthlyPriceEnv: "PADDLE_PRICE_ID_PRO_MONTH",
    annualPriceEnv: "PADDLE_PRICE_ID_PRO_YEAR",
    monthlyPriceGbp: 59,
    annualPriceGbp: 590,
    seats: 5,
    featured: true,
    trialDays: 14,
    trialExtensionDays: 30,
    trialExtensionSentAiQuotes: 3,
  },
  {
    key: "team",
    name: "Team",
    monthlyPriceEnv: "PADDLE_PRICE_ID_TEAM_MONTH",
    annualPriceEnv: "PADDLE_PRICE_ID_TEAM_YEAR",
    monthlyPriceGbp: 119,
    annualPriceGbp: 1190,
    seats: 15,
    featured: false,
    trialDays: 14,
    trialExtensionDays: 30,
    trialExtensionSentAiQuotes: 3,
  },
];

const TAGLINES: Record<BillingPlanKey, string> = {
  sole_trader: "For sole traders getting started",
  pro: "For growing electrical businesses",
  team: "For multi-engineer teams",
};

function toDisplayPlan(plan: BillingPlan): Plan {
  const aiLine = "AI quote drafts included, subject to fair use";
  const seatLine = plan.seats === 1 ? "1 user" : `Up to ${plan.seats} users`;
  const featuresByKey: Record<BillingPlanKey, string[]> = {
    sole_trader: [
      seatLine,
      aiLine,
      "Quotes, jobs & invoicing",
      "Branded customer portal",
      "Online card payments",
    ],
    pro: [
      "Everything in Sole Trader",
      seatLine,
      "Photo & drawing analysis",
      "AI-assisted EICR certificates",
      "Customer chat assistant",
      "Team assignment & shared calendar",
    ],
    team: [
      "Everything in Pro",
      seatLine,
      "Staff roles & permissions",
      "Team reports",
      "Priority support",
    ],
  };
  return {
    key: plan.key,
    name: plan.name,
    price: `£${plan.monthlyPriceGbp}`,
    annualPrice: `£${plan.annualPriceGbp}/year`,
    cadence: "/business/mo",
    tagline: TAGLINES[plan.key],
    features: featuresByKey[plan.key],
    highlighted: plan.featured,
  };
}

export function PlanPaymentStep({
  data,
  onNext,
  isFinalizing = false,
  selectionLocked = false,
}: PlanPaymentStepProps) {
  const plansQuery = useBillingPlans();
  const { allowExternalPurchase } = useSteeringFlag();
  const catalog = plansQuery.data ?? FALLBACK_PLANS;
  const plans = catalog.map(toDisplayPlan);
  const trialDays = catalog[0]?.trialDays ?? 14;
  const initialPlan = data?.planKey;
  // Preselect the featured plan: it is rendered highlighted/MOST POPULAR on
  // arrival, so Continue must be live without re-tapping the apparent choice
  // (#690 P1 dead Continue).
  const [selectedPlan, setSelectedPlan] = useState<BillingPlanKey | null>(
    initialPlan === "sole_trader" || initialPlan === "pro" || initialPlan === "team"
      ? initialPlan
      : (catalog.find((plan) => plan.featured)?.key ?? "pro")
  );

  return (
    <ScrollView className="flex-1" keyboardShouldPersistTaps="handled">
      <View className="gap-4 pb-6">
        <Text variant="title" weight="bold">
          Choose your plan
        </Text>
        <Text variant="body" color="secondary">
          {allowExternalPurchase
            ? `Every plan starts with a ${trialDays}-day free trial, with no card needed until the trial ends. Prices below are per business — you can subscribe in the app or on our website.`
            : `Every plan starts with a ${trialDays}-day free trial, with no card needed until the trial ends. Prices below are per business.`}
        </Text>
        {selectionLocked && (
          <Text variant="caption" color="secondary">
            This tier was saved with your account. You can change a paid subscription later from
            Settings.
          </Text>
        )}

        {plans.map((p) => (
          <Pressable
            key={p.key}
            testID={`plan-${p.key}`}
            accessibilityRole="button"
            accessibilityLabel={`Select ${p.name}`}
            accessibilityState={{ selected: selectedPlan === p.key, disabled: selectionLocked }}
            disabled={selectionLocked}
            onPress={() => setSelectedPlan(p.key)}
            className="rounded-2xl border p-4"
            style={{
              borderColor: selectedPlan === p.key ? "#D97706" : p.highlighted ? "#0F1E26" : "#E5E7EB",
              borderWidth: selectedPlan === p.key || p.highlighted ? 2 : 1,
              backgroundColor: selectedPlan === p.key ? "#FFFBEB" : "#FFFFFF",
            }}
          >
            <View className="flex-row items-center justify-between">
              <View className="flex-row items-center gap-2">
                <Text variant="body" weight="bold">
                  {p.name}
                </Text>
                {p.highlighted && (
                  <View className="rounded-full bg-accent-500 px-2 py-0.5">
                    <Text variant="caption" style={{ color: "#0F1E26", fontSize: 10 }}>
                      MOST POPULAR
                    </Text>
                  </View>
                )}
              </View>
              <View className="flex-row items-baseline">
                <Text variant="title" weight="bold" color="primary">
                  {p.price}
                </Text>
                <Text variant="caption" color="secondary">
                  {p.cadence}
                </Text>
              </View>
            </View>
            <Text variant="caption" color="secondary">
              {p.tagline} · or {p.annualPrice}
            </Text>
            <Text variant="caption" color="secondary">
              {trialDays}-day free trial, then {p.price}
              {p.cadence}
            </Text>
            <View className="mt-3 gap-1.5">
              {p.features.map((f) => (
                <View key={f} className="flex-row items-center gap-2">
                  <Icon name="checkmark" size={14} color="#10B981" />
                  <Text variant="caption" color="secondary">
                    {f}
                  </Text>
                </View>
              ))}
            </View>
          </Pressable>
        ))}

        <View className="flex-row items-center justify-center gap-1">
          <Icon name="info" size={14} color="#6B7280" />
          <Text variant="caption" color="secondary" align="center">
            One subscription per business. App Store prices may differ.
          </Text>
        </View>
        {allowExternalPurchase && (
          <Button
            testID="plan-external-purchase"
            title="Purchase on mytradeportal.co.uk"
            variant="outline"
            onPress={() => void openInAppBrowser(config.subscribeUrl)}
          />
        )}

        <Button
          testID="plan-continue"
          title="Continue with free trial"
          disabled={isFinalizing || !selectedPlan}
          onPress={() => selectedPlan && onNext({ planKey: selectedPlan })}
        />
        <Button
          testID="plan-store-options"
          title="View App Store subscription options"
          variant="outline"
          disabled={isFinalizing || !selectedPlan}
          onPress={() =>
            selectedPlan &&
            onNext({ planKey: selectedPlan, showSubscriptionOptions: true })
          }
        />
      </View>
    </ScrollView>
  );
}
