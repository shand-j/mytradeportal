import { useMemo, useState } from "react";
import { ScrollView, View } from "react-native";
import { useRouter } from "expo-router";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Button } from "../../components/ui/Button";
import { Checkbox } from "../../components/ui/Checkbox";
import { FormField } from "../../components/ui/FormField";
import { Header } from "../../components/ui/Header";
import { Screen } from "../../components/ui/Screen";
import { Text } from "../../components/ui/Text";
import { useAuth } from "../../contexts/AuthContext";
import { useBusiness } from "../../theme/ThemeProvider";
import {
  deleteAccount,
  fetchAccountDeletionDisclosure,
  type AccountDeletionChannel,
} from "../../api/accountDeletion";
import { ApiError, NetworkError } from "../../lib/apiClient";

function ChannelDisclosure({ channel }: { channel: AccountDeletionChannel }) {
  return (
    <View className="gap-2 rounded-xl border border-slate-200 bg-white p-4">
      <Text variant="body" weight="semibold">
        {channel.channel === "paddle" ? "Paddle subscription" : "App Store subscription"}
      </Text>
      <Text variant="caption" color="secondary">
        {channel.disclosure}
      </Text>
      {channel.channel === "app_store" && channel.autoRenewEnabled !== null && (
        <Text variant="caption" color="secondary">
          Auto-renew: {channel.autoRenewEnabled ? "On" : "Off"}
        </Text>
      )}
    </View>
  );
}

export function AccountDeletionScreen() {
  const router = useRouter();
  const { user, logout } = useAuth();
  const { business, setBusiness } = useBusiness();
  const [password, setPassword] = useState("");
  const [confirmSlug, setConfirmSlug] = useState("");
  const [reason, setReason] = useState("");
  const [acknowledgements, setAcknowledgements] = useState<Record<string, boolean>>({});
  const [localError, setLocalError] = useState<string | null>(null);

  const disclosureQuery = useQuery({
    queryKey: ["account-deletion-disclosure"],
    queryFn: fetchAccountDeletionDisclosure,
  });

  const required = useMemo(() => disclosureQuery.data?.requiredAcknowledgements ?? [], [disclosureQuery.data]);

  const missing = useMemo(
    () => required.filter((key) => !acknowledgements[key]),
    [required, acknowledgements]
  );

  const mutation = useMutation({
    mutationFn: deleteAccount,
    onSuccess: () => {
      setBusiness(null);
      logout();
      router.replace("/");
    },
    onError: (error) => {
      if (error instanceof NetworkError) {
        setLocalError("Could not reach My Trade Portal. Check your connection and try again.");
      } else if (error instanceof ApiError) {
        setLocalError(error.detail || "Account deletion failed. Please try again.");
      } else {
        setLocalError("Account deletion failed. Please try again.");
      }
    },
  });

  const canSubmit =
    password.length > 0 &&
    confirmSlug.length > 0 &&
    required.length > 0 &&
    missing.length === 0 &&
    !mutation.isPending;

  const handleToggle = (key: string, value: boolean) => {
    setAcknowledgements((prev) => ({ ...prev, [key]: value }));
  };

  const handleDelete = () => {
    setLocalError(null);
    if (!canSubmit) return;
    mutation.mutate({
      password,
      confirmSlug,
      reason,
      acknowledgements: required.filter((key) => acknowledgements[key]),
    });
  };

  return (
    <Screen>
      <Header title="Delete account" onBack={() => router.back()} />
      <ScrollView className="flex-1" contentContainerClassName="gap-4 pb-6">
        <View className="rounded-2xl bg-slate-100 p-4 gap-2">
          <Text variant="body" weight="semibold">
            You are about to permanently delete your account
          </Text>
          <Text variant="caption" color="secondary">
            {user?.fullName ?? "Signed-in user"} · {user?.email}
          </Text>
          <Text variant="caption" color="secondary">
            Business: {business?.name ?? "Unknown"}
          </Text>
        </View>

        {disclosureQuery.isLoading && (
          <Text variant="body" color="secondary">
            Loading deletion requirements…
          </Text>
        )}

        {disclosureQuery.data && (
          <View className="gap-4">
            <View className="rounded-2xl bg-slate-100 p-4 gap-3">
              <Text variant="body" weight="semibold">
                What happens next
              </Text>
              <Text variant="caption" color="secondary">
                {disclosureQuery.data.localAccessDisclosure}
              </Text>
              <Text variant="caption" color="secondary">
                {disclosureQuery.data.retentionDisclosure}
              </Text>
            </View>

            {disclosureQuery.data.billingChannels.map((channel) => (
              <ChannelDisclosure key={channel.channel} channel={channel} />
            ))}

            <View className="rounded-2xl bg-slate-100 p-4 gap-3">
              <Text variant="body" weight="semibold">
                Required acknowledgements
              </Text>
              {required.map((key) => (
                <Checkbox
                  key={key}
                  testID={`ack-${key}`}
                  label={key.replace(/_/g, " ")}
                  checked={!!acknowledgements[key]}
                  onChange={(value) => handleToggle(key, value)}
                />
              ))}
            </View>
          </View>
        )}

        <View className="gap-3 rounded-2xl bg-slate-100 p-4">
          <Text variant="body" weight="semibold">
            Confirm deletion
          </Text>
          <FormField
            testID="delete-password"
            label="Password"
            value={password}
            onChangeText={setPassword}
            secureTextEntry
            autoCapitalize="none"
          />
          <FormField
            testID="delete-slug"
            label={`Type your business slug to confirm (${business?.slug ?? "slug"})`}
            value={confirmSlug}
            onChangeText={setConfirmSlug}
            autoCapitalize="none"
          />
          <FormField
            testID="delete-reason"
            label="Reason (optional)"
            value={reason}
            onChangeText={setReason}
            multiline
            numberOfLines={3}
          />
        </View>

        {localError && (
          <View className="rounded-xl bg-error-50 p-3">
            <Text testID="delete-error" variant="body" color="warning">
              {localError}
            </Text>
          </View>
        )}

        <Button
          testID="delete-submit"
          title={mutation.isPending ? "Deleting…" : "Permanently delete account"}
          disabled={!canSubmit || mutation.isPending}
          onPress={handleDelete}
        />
      </ScrollView>
    </Screen>
  );
}
