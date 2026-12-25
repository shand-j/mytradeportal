import { Platform } from "react-native";
import * as FileSystem from "expo-file-system/legacy";
import * as SecureStore from "expo-secure-store";

const DRAFT_KEY = "mtp_onboarding_draft_v1";
const PASSWORD_KEY = "mtp_onboarding_password_v1";
const DRAFT_PATH = FileSystem.documentDirectory
  ? `${FileSystem.documentDirectory}onboarding-draft.json`
  : null;

export type OnboardingDraft = {
  stepIndex: number;
  data: Record<string, unknown>;
};

let pendingWrite: Promise<void> = Promise.resolve();

function enqueue(operation: () => Promise<void>): Promise<void> {
  const result = pendingWrite.then(operation, operation);
  pendingWrite = result.catch(() => undefined);
  return result;
}

async function readDraft(): Promise<OnboardingDraft | null> {
  if (Platform.OS === "web") {
    const raw = globalThis.localStorage?.getItem(DRAFT_KEY);
    return raw ? (JSON.parse(raw) as OnboardingDraft) : null;
  }
  if (!DRAFT_PATH) return null;
  const raw = await FileSystem.readAsStringAsync(DRAFT_PATH);
  const draft = JSON.parse(raw) as OnboardingDraft;
  const password = await SecureStore.getItemAsync(PASSWORD_KEY);
  if (password) {
    const account = (draft.data.account ?? {}) as Record<string, unknown>;
    draft.data = { ...draft.data, account: { ...account, password } };
  }
  return draft;
}

export const onboardingDraftStorage = {
  async load(): Promise<OnboardingDraft | null> {
    try {
      const draft = await readDraft();
      if (
        !draft ||
        !Number.isInteger(draft.stepIndex) ||
        !draft.data ||
        typeof draft.data !== "object"
      ) {
        return null;
      }
      return draft;
    } catch {
      return null;
    }
  },

  async save(draft: OnboardingDraft): Promise<void> {
    await enqueue(async () => {
      if (Platform.OS === "web") {
        globalThis.localStorage?.setItem(DRAFT_KEY, JSON.stringify(draft));
        return;
      }
      if (!DRAFT_PATH) return;
      const account = (draft.data.account ?? {}) as Record<string, unknown>;
      const { password, ...accountWithoutPassword } = account;
      if (typeof password === "string" && password) {
        await SecureStore.setItemAsync(PASSWORD_KEY, password);
      }
      await FileSystem.writeAsStringAsync(
        DRAFT_PATH,
        JSON.stringify({
          ...draft,
          data: { ...draft.data, account: accountWithoutPassword },
        })
      );
    }).catch(() => undefined);
  },

  async clear(): Promise<void> {
    await enqueue(async () => {
      if (Platform.OS === "web") {
        globalThis.localStorage?.removeItem(DRAFT_KEY);
        return;
      }
      await Promise.all([
        DRAFT_PATH
          ? FileSystem.deleteAsync(DRAFT_PATH, { idempotent: true })
          : Promise.resolve(),
        SecureStore.deleteItemAsync(PASSWORD_KEY),
      ]);
    }).catch(() => undefined);
  },
};
