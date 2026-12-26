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
  deleteCustomerAccount,
  fetchCustomerDeletionDisclosure,
  requestCustomerDeletionVerification,
} from "../../api/accountDeletion";
import { ApiError, NetworkError } from "../../lib/apiClient";

export function CustomerDeletionScreen() {
  const router = useRouter();
  const { user, logout } = useAuth();
  const { business, setBusiness } = useBusiness();
  const [confirmEmail, setConfirmEmail] = useState("");
  const [password, setPassword] = useState("");
  const [verificationSecret, setVerificationSecret] = useState("");
  const [acknowledgements, setAcknowledgements] = useState<Record<string, boolean>>({});
  const [localError, setLocalError] = useState<string | null>(null);
  const [verificationSent, setVerificationSent] = useState(false);

  const disclosureQuery = useQuery({
    queryKey: ["customer-deletion-disclosure"],
    queryFn: fetchCustomerDeletionDisclosure,
  });

  const required = useMemo(
    () => disclosureQuery.data?.requiredAcknowledgements ?? [],
    [disclosureQuery.data]
  );

  const missing = useMemo(
    () => required.filter((key) => !acknowledgements[key]),
    [required, acknowledgements]
  );

  const verificationMutation = useMutation({
    mutationFn: requestCustomerDeletionVerification,
    onSuccess: () => {
      setVerificationSent(true);
      setLocalError(null);
    },
    onError: (error) => {
      if (error instanceof NetworkError) {
        setLocalError("Could not reach My Trade Portal. Check your connection and try again.");
      } else if (error instanceof ApiError) {
        setLocalError(error.detail || "Could not send verification code.");
      } else {
        setLocalError("Could not send verification code.");
      }
    },
  });

  const deleteMutation = useMutation({
    mutationFn: deleteCustomerAccount,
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

  const hasPassword = password.length > 0;
  const hasSecret = verificationSecret.length > 0;
  const canSubmit =
    confirmEmail.length > 0 &&
    required.length > 0 &&
    missing.length === 0 &&
    (hasPassword || hasSecret) &&
    !deleteMutation.isPending;

  const handleToggle = (key: string, value: boolean) => {
    setAcknowledgements((prev) => ({ ...prev, [key]: value }));
  };

  const handleSendVerification = () => {
    setLocalError(null);
    verificationMutation.mutate();
  };

  const handleDelete = () => {
    setLocalError(null);
    if (!canSubmit) return;
    deleteMutation.mutate({
      confirmEmail,
      password: hasPassword ? password : undefined,
      verificationSecret: hasSecret ? verificationSecret : undefined,
      acknowledgements: required.filter((key) => acknowledgements[key]),
    });
  };

  return (
    <Screen>
      <Header title="Delete account" onBack={() => router.back()} />
      <ScrollView className="flex-1" contentContainerClassName="gap-4 pb-6">
        <View className="rounded-2xl bg-slate-100 p-4 gap-2">
          <Text variant="body" weight="semibold">
            Delete your customer account
          </Text>
          <Text variant="caption" color="secondary">
            {user?.fullName}
          </Text>
          <Text variant="caption" color="secondary">
            {user?.email}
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
                {disclosureQuery.data.accessDisclosure}
              </Text>
              <Text variant="caption" color="secondary">
                {disclosureQuery.data.retentionDisclosure}
              </Text>
            </View>

            <View className="rounded-2xl bg-slate-100 p-4 gap-3">
              <Text variant="body" weight="semibold">
                Required acknowledgement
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
            testID="delete-email"
            label="Confirm your email"
            value={confirmEmail}
            onChangeText={setConfirmEmail}
            keyboardType="email-address"
            autoCapitalize="none"
          />
          <FormField
            testID="delete-password"
            label="Password (if you have one)"
            value={password}
            onChangeText={setPassword}
            secureTextEntry
            autoCapitalize="none"
          />

          <View className="gap-2">
            <Text variant="caption" color="secondary">
              Passwordless account? Request a one-time verification code by email instead.
            </Text>
            <Button
              testID="send-verification"
              title={verificationMutation.isPending ? "Sending…" : "Send verification code"}
              variant="outline"
              disabled={verificationMutation.isPending || verificationSent}
              onPress={handleSendVerification}
            />
            {verificationSent && (
              <Text variant="caption" color="success">
                Verification code sent. Check your email.
              </Text>
            )}
            <FormField
              testID="delete-secret"
              label="Verification code"
              value={verificationSecret}
              onChangeText={setVerificationSecret}
              autoCapitalize="none"
            />
          </View>
        </View>

        {localError && (
          <View className="rounded-xl bg-red-50 p-3">
            <Text testID="delete-error" variant="body" color="warning">
              {localError}
            </Text>
          </View>
        )}

        <Button
          testID="delete-submit"
          title={deleteMutation.isPending ? "Deleting…" : "Permanently delete account"}
          disabled={!canSubmit || deleteMutation.isPending}
          onPress={handleDelete}
        />
      </ScrollView>
    </Screen>
  );
}
