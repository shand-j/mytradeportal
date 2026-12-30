import { Platform } from "react-native";
import { requireNativeModule } from "expo-modules-core";

export type SharedInItem =
  | { type: "text"; value: string }
  | { type: "url"; value: string }
  | { type: "image"; value: string };

const ShareInModule = Platform.OS === "ios" ? requireNativeModule("ShareInModule") : null;

export async function getSharedItems(): Promise<SharedInItem[]> {
  if (!ShareInModule) return [];
  return (await ShareInModule.getSharedItems()) as SharedInItem[];
}

export async function clearSharedItems(): Promise<void> {
  if (!ShareInModule) return;
  await ShareInModule.clearSharedItems();
}
