import { useState } from "react";
import { Alert, Platform, ScrollView, View } from "react-native";
import * as WebBrowser from "expo-web-browser";
import { Header } from "../../components/ui/Header";
import { Screen } from "../../components/ui/Screen";
import { Text } from "../../components/ui/Text";
import { Button } from "../../components/ui/Button";
import { Icon } from "../../components/ui/Icon";
import { ApiError, NetworkError } from "../../lib/apiClient";
import { parseServerDate } from "../../lib/datetime";
import {
  ACCOUNTING_PROVIDERS,
  PROVIDER_DISPLAY_NAMES,
  type AccountingProvider,
  type AccountingProviderStatus,
  useAccountingProviders,
  useDisconnectAccountingProvider,
  useSyncAccountingProvider,
  usePaymentAccounts,
  useSelectPaymentAccount,
  useAccountingConflicts,
  useResolveAccountingConflict,
  useSupplierInvoices,
  authorizeAccountingProvider,
} from "../../api/accounting";

export type AccountingSettingsScreenProps = {
  onClose: () => void;
  onOpenMargins: () => void;
  onOpenSupplierInvoices: () => void;
};

function errorMessage(err: unknown, fallback: string): string {
  if (err instanceof ApiError) return err.detail;
  if (err instanceof NetworkError) return "Can't reach the server. Check your connection and try again.";
  if (err instanceof Error) return err.message;
  return fallback;
}

function isProviderNotConfigured(err: unknown): boolean {
  return (
    err instanceof ApiError &&
    (err.code === "provider_not_configured" || err.detail === "provider_not_configured")
  );
}

function formatDateTimeUK(value: string | null | undefined): string {
  if (!value) return "—";
  const date = parseServerDate(value);
  if (!date) return "—";
  return date.toLocaleString("en-GB", {
    day: "2-digit",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function StatusBadge({ connected, unavailable }: { connected: boolean; unavailable: boolean }) {
  if (unavailable) {
    return (
      <View className="rounded-full bg-slate-200 px-2 py-0.5">
        <Text variant="caption" weight="semibold" color="secondary">
          Unavailable
        </Text>
      </View>
    );
  }
  return (
    <View className={`rounded-full px-2 py-0.5 ${connected ? "bg-emerald-100" : "bg-slate-200"}`}>
      <Text
        variant="caption"
        weight="semibold"
        color={connected ? "success" : "secondary"}
      >
        {connected ? "Connected" : "Not connected"}
      </Text>
    </View>
  );
}

type ProviderCardProps = {
  status?: AccountingProviderStatus;
  unavailable: boolean;
  onConnect: () => void;
  onSync: () => void;
  onDisconnect: () => void;
  loadingConnect: boolean;
  loadingSync: boolean;
  loadingDisconnect: boolean;
};

function ProviderCard({
  status,
  unavailable,
  onConnect,
  onSync,
  onDisconnect,
  loadingConnect,
  loadingSync,
  loadingDisconnect,
}: ProviderCardProps) {
  const provider = status?.provider;
  const displayName = provider ? PROVIDER_DISPLAY_NAMES[provider] : "";
  const connected = status?.connected ?? false;
  const anyLoading = loadingConnect || loadingSync || loadingDisconnect;

  return (
    <View className="rounded-2xl bg-slate-100 p-4 gap-3">
      <View className="flex-row items-center justify-between">
        <View className="flex-row items-center gap-2">
          <Icon name="document" size={22} color="#374151" />
          <Text variant="body" weight="semibold">
            {displayName}
          </Text>
        </View>
        <StatusBadge connected={connected} unavailable={unavailable} />
      </View>

      {unavailable ? (
        <Text variant="caption" color="secondary">
          This integration isn't available for your account yet. Contact support if you need it.
        </Text>
      ) : connected && status?.providerAccountName ? (
        <Text variant="caption" color="secondary">
          Connected organisation: {status.providerAccountName}
        </Text>
      ) : (
        <Text variant="caption" color="secondary">
          Connect your {displayName} account to sync invoices, contacts and payments.
        </Text>
      )}

      {!unavailable && connected && (
        <>
          <View className="gap-1">
            <Text variant="caption" color="secondary">
              Last sync: {formatDateTimeUK(status?.lastSyncAt)}
            </Text>
            {status?.lastSyncStatus && (
              <Text variant="caption" color="secondary">
                Status: {status.lastSyncStatus}
              </Text>
            )}
            {status?.lastSyncError && (
              <Text variant="caption" color="warning">
                Error: {status.lastSyncError}
              </Text>
            )}
          </View>
          <Button
            testID={`accounting-provider-${provider}-sync`}
            title={loadingSync ? "Syncing…" : "Sync now"}
            disabled={anyLoading}
            onPress={onSync}
          />
          <Button
            testID={`accounting-provider-${provider}-disconnect`}
            title={loadingDisconnect ? "Disconnecting…" : "Disconnect"}
            variant="outline"
            disabled={anyLoading}
            onPress={onDisconnect}
          />
        </>
      )}

      {!unavailable && !connected && (
        <Button
          testID={`accounting-provider-${provider}-connect`}
          title={loadingConnect ? "Opening…" : `Connect ${displayName}`}
          disabled={anyLoading}
          onPress={onConnect}
        />
      )}
    </View>
  );
}

function XeroReconciliation({ status }: { status: AccountingProviderStatus }) {
  const accounts = usePaymentAccounts("xero", status.connected);
  const selectAccount = useSelectPaymentAccount("xero");
  const conflicts = useAccountingConflicts("xero", status.connected);
  const resolve = useResolveAccountingConflict("xero");
  const sync = useSyncAccountingProvider();
  const [showAccounts, setShowAccounts] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const chooseConflict = async (id: string, kind: string, direction: "local" | "remote") => {
    setError(null);
    const conflict = conflicts.data?.find((item) => item.id === id && item.kind === kind);
    if (!conflict) return;
    try {
      await resolve.mutateAsync({ conflict, direction });
      if (direction === "local") await sync.mutateAsync("xero");
    } catch (caught) {
      setError(errorMessage(caught, "Couldn't resolve this sync conflict."));
    }
  };

  return (
    <View className="rounded-2xl bg-slate-100 p-4 gap-3">
      <Text variant="body" weight="semibold">Xero reconciliation</Text>
      <Text variant="caption" color="secondary">
        Two-way sync covers contacts, sales invoices, payments and wholesaler bills. Records changed on both sides wait for your decision.
      </Text>
      <Text variant="caption" color="secondary">
        Payment account: {status.paymentAccountName ?? "Not selected"}
        {status.paymentAccountCode ? ` (${status.paymentAccountCode})` : ""}
      </Text>
      <Button
        testID="xero-payment-account-toggle"
        title={showAccounts ? "Hide payment accounts" : status.paymentAccountId ? "Change payment account" : "Select payment account"}
        variant="outline"
        size="sm"
        onPress={() => setShowAccounts((open) => !open)}
      />
      {showAccounts && accounts.isLoading && <Text variant="caption">Loading Xero accounts…</Text>}
      {showAccounts && (accounts.data ?? []).map((account) => (
        <Button
          key={account.id}
          testID={`xero-payment-account-${account.id}`}
          title={`${account.name}${account.code ? ` · ${account.code}` : ""}`}
          variant={account.id === status.paymentAccountId ? "primary" : "outline"}
          size="sm"
          disabled={selectAccount.isPending}
          onPress={() => {
            setError(null);
            selectAccount.mutate(account, {
              onSuccess: () => setShowAccounts(false),
              onError: (caught) => setError(errorMessage(caught, "Couldn't select this Xero account.")),
            });
          }}
        />
      ))}
      {showAccounts && accounts.error && (
        <Text variant="caption" color="warning">Couldn't load Xero payment accounts.</Text>
      )}
      {(conflicts.data ?? []).map((conflict) => (
        <View key={conflict.id} testID={`accounting-conflict-${conflict.id}`} className="rounded-xl bg-amber-50 p-3 gap-2">
          <Text variant="caption" color="warning">{conflict.syncError}</Text>
          <View className="flex-row gap-2">
            <Button
              testID={`accounting-conflict-${conflict.id}-local`}
              title="Use app version"
              size="sm"
              disabled={resolve.isPending || sync.isPending}
              onPress={() => void chooseConflict(conflict.id, conflict.kind, "local")}
            />
            <Button
              testID={`accounting-conflict-${conflict.id}-remote`}
              title="Use Xero version"
              size="sm"
              variant="outline"
              disabled={resolve.isPending || sync.isPending}
              onPress={() => void chooseConflict(conflict.id, conflict.kind, "remote")}
            />
          </View>
        </View>
      ))}
      {error && <Text testID="xero-reconciliation-error" variant="caption" color="warning">{error}</Text>}
    </View>
  );
}

export function AccountingSettingsScreen({
  onClose,
  onOpenMargins,
  onOpenSupplierInvoices,
}: AccountingSettingsScreenProps) {
  const providersQuery = useAccountingProviders();
  const disconnectMutation = useDisconnectAccountingProvider();
  const syncMutation = useSyncAccountingProvider();
  const unallocatedBills = useSupplierInvoices(undefined, true);
  const [connectingProvider, setConnectingProvider] = useState<AccountingProvider | null>(null);
  const [unavailableProviders, setUnavailableProviders] = useState<Set<AccountingProvider>>(new Set());
  const [actionErrors, setActionErrors] = useState<Partial<Record<AccountingProvider, string>>>({});

  const providers = providersQuery.data ?? [];
  const providerByKey = Object.fromEntries(providers.map((p) => [p.provider, p])) as Record<
    AccountingProvider,
    AccountingProviderStatus | undefined
  >;

  const setError = (provider: AccountingProvider, message: string | null) => {
    setActionErrors((prev) => {
      const next = { ...prev };
      if (message) {
        next[provider] = message;
      } else {
        delete next[provider];
      }
      return next;
    });
  };

  const markUnavailable = (provider: AccountingProvider) => {
    setUnavailableProviders((prev) => new Set([...prev, provider]));
  };

  const handleConnect = async (provider: AccountingProvider) => {
    setError(provider, null);
    setConnectingProvider(provider);
    try {
      const { authorizationUrl } = await authorizeAccountingProvider(provider);
      await WebBrowser.openBrowserAsync(authorizationUrl);
      // Refresh status when the browser returns (or on the next focus in web).
      await providersQuery.refetch();
    } catch (err) {
      if (isProviderNotConfigured(err)) {
        markUnavailable(provider);
      } else {
        setError(provider, errorMessage(err, `Couldn't connect ${PROVIDER_DISPLAY_NAMES[provider]}. Please try again.`));
      }
    } finally {
      setConnectingProvider(null);
    }
  };

  const confirmDisconnect = (provider: AccountingProvider) => {
    const displayName = PROVIDER_DISPLAY_NAMES[provider];
    const doDisconnect = () => {
      setError(provider, null);
      disconnectMutation.mutate(provider, {
        onError: (err) => {
          if (isProviderNotConfigured(err)) {
            markUnavailable(provider);
          } else {
            setError(provider, errorMessage(err, `Couldn't disconnect ${displayName}. Please try again.`));
          }
        },
      });
    };

    if (Platform.OS === "web") {
      doDisconnect();
      return;
    }

    Alert.alert(
      `Disconnect ${displayName}?`,
      "This stops syncing. You can reconnect at any time.",
      [
        { text: "Cancel", style: "cancel" },
        { text: "Disconnect", style: "destructive", onPress: doDisconnect },
      ]
    );
  };

  const handleSync = (provider: AccountingProvider) => {
    setError(provider, null);
    syncMutation.mutate(provider, {
      onError: (err) => {
        if (isProviderNotConfigured(err)) {
          markUnavailable(provider);
        } else {
          setError(provider, errorMessage(err, `Couldn't sync ${PROVIDER_DISPLAY_NAMES[provider]}. Please try again.`));
        }
      },
    });
  };

  return (
    <Screen>
      <Header testID="accounting-back" title="Accounting" onBack={onClose} />

      <ScrollView className="flex-1" contentContainerClassName="gap-4 pb-6">
        <Text variant="body" color="secondary">
          Connect your accounting software to keep invoices and contacts in sync.
        </Text>

        {providersQuery.isLoading ? (
          <View className="rounded-2xl bg-slate-100 p-4">
            <Text variant="body" color="secondary">
              Loading integrations…
            </Text>
          </View>
        ) : providersQuery.error ? (
          <View className="rounded-2xl bg-amber-50 p-3">
            <Text testID="accounting-error" variant="caption" color="warning">
              {errorMessage(providersQuery.error, "Couldn't load accounting integrations. Please try again.")}
            </Text>
          </View>
        ) : (
          ACCOUNTING_PROVIDERS.map((provider) => {
            const status = providerByKey[provider];
            const unavailable = unavailableProviders.has(provider);
            return (
              <View key={provider} testID={`accounting-provider-${provider}`} className="gap-2">
                <ProviderCard
                  status={status}
                  unavailable={unavailable}
                  onConnect={() => void handleConnect(provider)}
                  onSync={() => handleSync(provider)}
                  onDisconnect={() => confirmDisconnect(provider)}
                  loadingConnect={connectingProvider === provider}
                  loadingSync={syncMutation.isPending && syncMutation.variables === provider}
                  loadingDisconnect={disconnectMutation.isPending && disconnectMutation.variables === provider}
                />
                {actionErrors[provider] && (
                  <View className="rounded-2xl bg-amber-50 p-3">
                    <Text
                      testID={`accounting-provider-${provider}-error`}
                      variant="caption"
                      color="warning"
                    >
                      {actionErrors[provider]}
                    </Text>
                  </View>
                )}
              </View>
            );
          })
        )}
        {providerByKey.xero?.connected && <XeroReconciliation status={providerByKey.xero} />}
        <View className="rounded-2xl bg-slate-100 p-4 gap-3">
          <Text variant="body" weight="semibold">Costs & reporting</Text>
          <Text variant="caption" color="secondary">
            Track live job margins against itemised wholesaler invoices, allocate Xero bills and export a filtered report.
          </Text>
          <Button
            testID="accounting-open-margins"
            title="Job margin report"
            onPress={onOpenMargins}
          />
          <Button
            testID="accounting-open-supplier-invoices"
            title={`Wholesaler invoices · ${unallocatedBills.data?.length ?? 0} need allocation`}
            variant="outline"
            onPress={onOpenSupplierInvoices}
          />
        </View>
      </ScrollView>
    </Screen>
  );
}
