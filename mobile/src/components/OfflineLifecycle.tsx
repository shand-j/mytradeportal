import { useEffect } from "react";
import { AppState, Platform } from "react-native";
import { config } from "../lib/config";
import { useAuthStore } from "../stores/authStore";
import { useNetworkStore } from "../stores/networkStore";
import { useOfflineStore } from "../stores/offlineStore";

export function OfflineLifecycle() {
  const userId = useAuthStore((state) => state.user?.id);
  const role = useAuthStore((state) => state.role);

  useEffect(() => {
    void useOfflineStore.getState().refreshPending();
  }, [role, userId]);

  useEffect(() => {
    return useNetworkStore.subscribe((state) => {
      if (!state.isOnline) return;
      void useOfflineStore.getState().refreshPending().then(() => useOfflineStore.getState().flushQueue());
    });
  }, []);

  useEffect(() => {
    let disposed = false;

    const check = async () => {
      if (!config.apiBaseUrl) return;
      const controller = new AbortController();
      const timeout = setTimeout(() => controller.abort(), 5000);
      try {
        const response = await fetch(`${config.apiBaseUrl}/health`, {
          signal: controller.signal,
          headers: { Accept: "application/json" },
        });
        if (!disposed) useNetworkStore.getState().setOnline(response.ok);
      } catch {
        if (!disposed) useNetworkStore.getState().setOnline(false);
      } finally {
        clearTimeout(timeout);
      }
    };

    void check();
    const interval = setInterval(() => void check(), 30_000);
    const appState = AppState.addEventListener("change", (state) => {
      if (state === "active") void check();
    });
    const onOffline = () => useNetworkStore.getState().setOnline(false);
    const onOnline = () => void check();
    if (Platform.OS === "web") {
      window.addEventListener("offline", onOffline);
      window.addEventListener("online", onOnline);
    }

    return () => {
      disposed = true;
      clearInterval(interval);
      appState.remove();
      if (Platform.OS === "web") {
        window.removeEventListener("offline", onOffline);
        window.removeEventListener("online", onOnline);
      }
    };
  }, []);

  return null;
}
