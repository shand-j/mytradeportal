import { Alert, Pressable, StyleSheet } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { Text } from "./ui/Text";
import { useNetworkStore } from "../stores/networkStore";
import { useOfflineStore } from "../stores/offlineStore";

export function OfflineBanner() {
  const insets = useSafeAreaInsets();
  const isOnline = useNetworkStore((state) => state.isOnline);
  const pendingCount = useOfflineStore((state) => state.pendingCount);
  const syncing = useOfflineStore((state) => state.syncing);
  const syncError = useOfflineStore((state) => state.syncError);

  if (isOnline && pendingCount === 0 && !syncError) return null;

  const editsLabel = `${pendingCount} ${pendingCount === 1 ? "edit" : "edits"}`;
  const message = syncError
    ? syncError
    : !isOnline
      ? pendingCount > 0
        ? `Offline. ${editsLabel} saved on this device will sync when you reconnect.`
        : "Offline. Recently loaded jobs are available; online-only actions need a connection."
      : syncing
        ? `Syncing ${editsLabel}…`
        : `${editsLabel} waiting to sync.`;

  const retry = () => {
    if (!syncError) return;
    Alert.alert("Pending job edits", syncError, [
      {
        text: "Retry sync",
        onPress: () => {
          useNetworkStore.getState().setOnline(true);
          void useOfflineStore.getState().flushQueue();
        },
      },
    ]);
  };

  return (
    <Pressable
      testID="offline-banner"
      accessibilityRole="alert"
      accessibilityLabel={message}
      onPress={retry}
      style={[styles.banner, { top: insets.top + 56 }]}
    >
      <Text variant="caption" style={styles.text}>
        {message}
      </Text>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  banner: {
    position: "absolute",
    left: 16,
    right: 16,
    zIndex: 1000,
    borderRadius: 10,
    backgroundColor: "#0F1E26",
    paddingHorizontal: 14,
    paddingVertical: 10,
  },
  text: {
    color: "#FFFFFF",
    textAlign: "center",
  },
});
