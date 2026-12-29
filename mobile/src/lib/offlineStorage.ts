import { Platform } from "react-native";

function storageKey(key: string): string {
  return `mtp-offline-${key.replace(/[^a-zA-Z0-9_-]/g, "-")}.json`;
}

export async function readOfflineJson<T>(key: string): Promise<T | null> {
  if (Platform.OS === "web") {
    const raw = globalThis.localStorage?.getItem(storageKey(key));
    if (!raw) return null;
    try {
      return JSON.parse(raw) as T;
    } catch {
      return null;
    }
  }

  const { File, Paths } = await import("expo-file-system");
  const file = new File(Paths.document, storageKey(key));
  if (!file.exists) return null;
  try {
    return JSON.parse(await file.text()) as T;
  } catch {
    return null;
  }
}

export async function writeOfflineJson<T>(key: string, value: T): Promise<void> {
  const raw = JSON.stringify(value);
  if (Platform.OS === "web") {
    globalThis.localStorage?.setItem(storageKey(key), raw);
    return;
  }

  const { File, Paths } = await import("expo-file-system");
  await new File(Paths.document, storageKey(key)).write(raw);
}

export async function removeOfflineJson(key: string): Promise<void> {
  if (Platform.OS === "web") {
    globalThis.localStorage?.removeItem(storageKey(key));
    return;
  }

  const { File, Paths } = await import("expo-file-system");
  const file = new File(Paths.document, storageKey(key));
  if (file.exists) file.delete();
}
