import { vi, afterEach } from "vitest";
import { cleanup } from "@testing-library/react";

afterEach(() => cleanup());

process.env.EXPO_OS = "ios";
(globalThis as any).__DEV__ = process.env.NODE_ENV !== "production";

class EventEmitter {
  addListener = vi.fn(() => ({ remove: vi.fn() }));
  removeAllListeners = vi.fn();
}
class NativeModule {}
class SharedObject {}
class SharedRef {}

(globalThis as any).expo = {
  modules: {},
  EventEmitter,
  NativeModule,
  SharedObject,
  SharedRef,
};

vi.mock("expo-modules-core", () => ({
  EventEmitter,
  NativeModule,
  SharedObject,
  SharedRef,
  Platform: { OS: "ios" },
  uuid: () => "uuid",
  requireNativeModule: () => ({}),
  requireOptionalNativeModule: () => null,
  requireNativeViewManager: () => () => null,
}));

vi.mock("expo-secure-store", () => ({
  getItemAsync: vi.fn(),
  setItemAsync: vi.fn(),
  deleteItemAsync: vi.fn(),
}));

vi.mock("expo-constants", () => ({
  default: {
    expoConfig: { extra: {} },
    statusBarHeight: 0,
    manifest: {},
  },
}));

vi.mock("expo-updates", () => ({
  checkForUpdateAsync: vi.fn(),
  fetchUpdateAsync: vi.fn(),
  reloadAsync: vi.fn(),
}));

vi.mock("expo-file-system", () => ({
  documentDirectory: "/tmp/",
  getInfoAsync: vi.fn(),
  readAsStringAsync: vi.fn(),
  writeAsStringAsync: vi.fn(),
  deleteAsync: vi.fn(),
}));

vi.mock("@expo/vector-icons", () => ({
  Ionicons: () => null,
}));

vi.mock("react-native-safe-area-context", () => ({
  SafeAreaProvider: ({ children }: { children: any }) => children,
  useSafeAreaInsets: () => ({ top: 0, bottom: 0, left: 0, right: 0 }),
}));
