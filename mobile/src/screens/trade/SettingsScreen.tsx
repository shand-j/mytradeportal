import { useRouter } from "expo-router";
import { useState } from "react";
import { Linking, Platform, Pressable, ScrollView, Share, View } from "react-native";
import { ToolKitSheet } from "../../components/trade/ToolKitSheet";
import { Button } from "../../components/ui/Button";
import { Header } from "../../components/ui/Header";
import { Screen } from "../../components/ui/Screen";
import { Text } from "../../components/ui/Text";
import { useAuth } from "../../contexts/AuthContext";
import { useBusiness } from "../../theme/ThemeProvider";
import { useEntitlement, useSubscription } from "../../api/billing";
import { api, ApiError } from "../../lib/apiClient";
import { openCalendarSubscription } from "../../api/calendar";
import { downloadBusinessCsvExport } from "../../api/dataExport";
import { config } from "../../lib/config";
import { openInAppBrowser } from "../../lib/inAppBrowser";
import { PortalQrSheet } from "../../components/trade/PortalQrSheet";
import { SubscriptionCard } from "../../components/trade/SubscriptionCard";
import { useSteeringFlag } from "../../hooks/useSteeringFlag";

function SubscriptionSection() {
  const router = useRouter();
  const { data, isLoading } = useSubscription();
  const { data: entitlement, isLoading: entitlementLoading } = useEntitlement();
  const { allowExternalPurchase } = useSteeringFlag();

  if (isLoading || entitlementLoading) {
    return null;
  }

  if (!data && !entitlement) {
    return (
      <View className="rounded-2xl bg-slate-100 p-4 gap-2">
        <Text variant="body" weight="semibold">
          Subscription
        </Text>
        <Text variant="caption" color="secondary">
          You don't have an active plan yet. Choose a plan to start your 14-day free trial.
        </Text>
        <Button
          testID="settings-view-plans"
          title="View subscription plans"
          variant="outline"
          onPress={() => router.push("/paywall")}
        />
        {allowExternalPurchase && (
          <Button
            testID="settings-external-purchase"
            title="Purchase on mytradeportal.co.uk"
            variant="outline"
            onPress={() => void openInAppBrowser(config.subscribeUrl)}
          />
        )}
      </View>
    );
  }

  return <SubscriptionCard subscription={data ?? null} entitlement={entitlement} />;
}

export function SettingsScreen() {
  const router = useRouter();
  const { user, logout } = useAuth();
  const { business, setBusiness } = useBusiness();
  const [calendarLinkLoading, setCalendarLinkLoading] = useState(false);
  const [calendarLinkError, setCalendarLinkError] = useState<string | null>(null);
  const [showQrSheet, setShowQrSheet] = useState(false);
  const [exportLoading, setExportLoading] = useState(false);
  const [exportError, setExportError] = useState<string | null>(null);
  const [toolKitOpen, setToolKitOpen] = useState(false);
  const { allowExternalPurchase } = useSteeringFlag();

  const handleCalendarSubscription = async () => {
    setCalendarLinkError(null);
    setCalendarLinkLoading(true);
    try {
      await openCalendarSubscription();
    } catch (error) {
      setCalendarLinkError(
        error instanceof ApiError && error.status === 402
          ? allowExternalPurchase
            ? "An active subscription is required for calendar sync — subscribe at mytradeportal.co.uk."
            : "An active subscription is required for calendar sync. View your subscription plans above."
          : "Could not load your calendar link. Please try again."
      );
    } finally {
      setCalendarLinkLoading(false);
    }
  };

  const handleLogout = () => {
    setBusiness(null);
    logout();
    router.replace("/");
  };

  const handleShareCode = async () => {
    if (!business?.code) return;
    await Share.share({
      message: `Find me on My Trade Portal with code ${business.code}`,
    });
  };

  const handleDataExport = async () => {
    if (exportLoading) return;
    setExportLoading(true);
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
      setExportLoading(false);
    }
  };

  const sections = [
    {
      title: "Workspace",
      items: [
        {
          title: "Customers",
          subtitle: "Customer records and contact details",
          onPress: () => router.push("/(trade)/customers"),
        },
        {
          title: "Messages",
          subtitle: "Customer conversations",
          onPress: () => router.push("/(trade)/inbox"),
        },
        {
          title: "Share your booking page",
          subtitle: "QR code + link for customers",
          onPress: () => setShowQrSheet(true),
        },
      ],
    },
    {
      title: "Tool Kit",
      items: [
        {
          title: "EICR & certificates",
          subtitle: "AI-assisted certificates and testing tools",
          onPress: () => setToolKitOpen(true),
        },
      ],
    },
    {
      title: "Business",
      items: [
        {
          title: "Revenue & costs",
          subtitle: "Paid revenue, outstanding, profit",
          onPress: () => router.push("/(trade)/analytics"),
        },
        {
          title: "Business profile & branding",
          subtitle: business?.name ?? "Name, logo, colour, quote PDF",
          onPress: () => router.push("/(trade)/branding"),
        },
        {
          title: "Team",
          subtitle: "Invite users, see pending invites",
          onPress: () => router.push("/(trade)/team"),
        },
      ],
    },
    {
      title: "Money",
      items: [
        {
          title: "Invoices",
          subtitle: "Raise, track & mark paid",
          onPress: () => router.push("/(trade)/invoices"),
        },
        {
          title: "Payment details",
          subtitle: "Bank transfer details shown on invoices",
          onPress: () => router.push("/(trade)/payment-details"),
        },
        {
          title: "Payments",
          subtitle: "Card payments via Stripe, payouts",
          onPress: () => router.push("/(trade)/payments"),
        },
        {
          title: "Accounting",
          subtitle: "Xero, QuickBooks, wholesaler costs & job margins",
          onPress: () => router.push("/(trade)/accounting"),
        },
      ],
    },
    {
      title: "Preferences & support",
      items: [
        {
          title: "Follow-up settings",
          subtitle: "Reminders, quote rounding, AI quote style",
          onPress: () => router.push("/(trade)/follow-ups"),
        },
        {
          title: "Working hours",
          subtitle: "Working day times & days for scheduling",
          onPress: () => router.push("/(trade)/working-hours"),
        },
        {
          title: exportLoading ? "Preparing export…" : "Export business data",
          subtitle: "Contacts, quotes, jobs and invoices as CSV files",
          onPress: () => void handleDataExport(),
        },
        {
          title: "Help & guides",
          subtitle: "Step-by-step guides for every feature",
          onPress: () => void openInAppBrowser(config.helpUrl),
        },
        {
          title: "Terms of Service",
          subtitle: "Platform terms",
          onPress: () => void openInAppBrowser(config.termsUrl),
        },
        {
          title: "Privacy notice",
          subtitle: "How My Trade Portal handles data",
          onPress: () => void openInAppBrowser(config.privacyUrl),
        },
        {
          title: "Fair-use policy",
          subtitle: "AI and platform fair-use terms",
          onPress: () => void openInAppBrowser(config.fairUseUrl),
        },
        {
          title: "Delete account",
          subtitle: "Permanently delete this business account",
          onPress: () => router.push("/(trade)/account-deletion"),
        },
      ],
    },
  ];

  return (
    <Screen>
      <Header title="More" />

      <ScrollView className="flex-1" contentContainerClassName="gap-4 pb-4">
        <Text variant="body" color="secondary">
          Customers, messages, business tools, and settings in one place.
        </Text>

        <View className="rounded-2xl bg-slate-100 p-4 gap-2">
          <Text variant="body" weight="semibold">
            Signed in as
          </Text>
          <Text variant="body">{user?.fullName ?? "Guest"}</Text>
          <Text variant="caption" color="secondary">
            {user?.email ?? "Not signed in"}
          </Text>
          <Text variant="caption" color="secondary">
            Business: {business?.name ?? "None selected"}
          </Text>
        </View>

        {business?.code ? (
          <View className="rounded-2xl bg-slate-100 p-4 gap-3">
            <Text variant="body" weight="semibold">
              Customer code
            </Text>
            <Text variant="caption" color="secondary">
              Share this 6-digit code with customers so they can find your business in the app.
            </Text>
            <View className="flex-row items-center justify-between rounded-xl bg-white px-4 py-3">
              <Text testID="settings-customer-code" variant="title" weight="bold" style={{ letterSpacing: 4 }}>
                {business.code}
              </Text>
              <Button title="Share" onPress={handleShareCode} />
            </View>
          </View>
        ) : null}

        <SubscriptionSection />

        {sections.map((group) => (
          <View key={group.title} className="rounded-2xl bg-slate-100 p-4 gap-3">
            <Text variant="body" weight="semibold">
              {group.title}
            </Text>
            <View>
              {group.items.map((section, index) => (
                <Pressable
                  key={section.title}
                  testID={`more-${section.title.toLowerCase().replaceAll(/[^a-z0-9]+/g, "-")}`}
                  onPress={section.onPress}
                >
                  <View className={`py-3 ${index !== group.items.length - 1 ? "border-b border-slate-200" : ""}`}>
                    <Text variant="body" weight="semibold">
                      {section.title}
                    </Text>
                    <Text variant="caption" color="secondary">
                      {section.subtitle}
                    </Text>
                  </View>
                </Pressable>
              ))}
            </View>
          </View>
        ))}

        {exportError && (
          <Text testID="settings-export-error" variant="caption" color="warning">
            {exportError}
          </Text>
        )}

        <Pressable
          testID="settings-calendar-subscription"
          disabled={calendarLinkLoading}
          onPress={handleCalendarSubscription}
        >
          <View className="rounded-2xl bg-slate-100 p-4 gap-2">
            <Text variant="body" weight="semibold">
              {calendarLinkLoading ? "Loading…" : "Calendar subscription"}
            </Text>
            <Text variant="caption" color="secondary">
              Subscribe from Apple or Google Calendar to see booked jobs in your calendar app.
            </Text>
            {calendarLinkError && (
              <Text variant="caption" color="warning">
                {calendarLinkError}
              </Text>
            )}
          </View>
        </Pressable>

        <Button testID="settings-logout" title="Log out" variant="outline" onPress={handleLogout} />
      </ScrollView>

      <PortalQrSheet visible={showQrSheet} onClose={() => setShowQrSheet(false)} />
      <ToolKitSheet open={toolKitOpen} onClose={() => setToolKitOpen(false)} />
    </Screen>
  );
}
