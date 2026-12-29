import type { AppRole, User } from "../types";
import { readOfflineJson, removeOfflineJson, writeOfflineJson } from "./offlineStorage";

export type CachedSession = {
  user: User;
  tenantId: string;
  role: Exclude<AppRole, "guest">;
};

const SESSION_KEY = "session-v1";

export const sessionCache = {
  read: () => readOfflineJson<CachedSession>(SESSION_KEY),

  async save(session: CachedSession): Promise<void> {
    await writeOfflineJson(SESSION_KEY, session);
  },

  clear: () => removeOfflineJson(SESSION_KEY),
};
