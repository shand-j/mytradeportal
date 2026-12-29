import { create } from "zustand";
import { api, NetworkError } from "../lib/apiClient";
import { readOfflineJson, writeOfflineJson } from "../lib/offlineStorage";
import { tokenStorage } from "../lib/tokenStorage";
import { queryClient } from "../lib/queryClient";
import type { ApiJob, UpdateJobInput } from "../api/jobs";
import { useAuthStore } from "./authStore";
import { useNetworkStore } from "./networkStore";

type Scope = { tenantId: string; userId: string };
type CachedJobs = { savedAt: string; jobs: ApiJob[] };
type CachedJob = { savedAt: string; job: ApiJob };

export type QueuedJobEdit = {
  id: string;
  jobId: string;
  patch: UpdateJobInput;
  createdAt: string;
  sequence: number;
  attempts: number;
  lastError: string | null;
};

type OfflineState = {
  activeScope: string | null;
  pendingCount: number;
  syncing: boolean;
  syncError: string | null;
  refreshPending: () => Promise<void>;
  queueJobEdit: (jobId: string, patch: UpdateJobInput) => Promise<ApiJob>;
  flushQueue: () => Promise<void>;
};

function scopeKey(scope: Scope): string {
  return `${scope.tenantId}:${scope.userId}`;
}

function jobsKey(scope: Scope, assignedUserId?: string): string {
  return `jobs-v1-${scopeKey(scope)}-${assignedUserId ?? "all"}`;
}

function jobKey(scope: Scope, jobId: string): string {
  return `job-v1-${scopeKey(scope)}-${jobId}`;
}

function queueKey(scope: Scope): string {
  return `job-edits-v1-${scopeKey(scope)}`;
}

async function currentScope(): Promise<Scope | null> {
  const auth = useAuthStore.getState();
  if (auth.role !== "trade" || !auth.user) return null;
  const tenantId = await tokenStorage.getTenantId();
  return tenantId ? { tenantId, userId: auth.user.id } : null;
}

async function readQueue(scope: Scope): Promise<QueuedJobEdit[]> {
  const queue = await readOfflineJson<QueuedJobEdit[]>(queueKey(scope));
  return Array.isArray(queue)
    ? queue.sort(
        (a, b) =>
          (a.sequence ?? 0) - (b.sequence ?? 0) ||
          a.createdAt.localeCompare(b.createdAt) ||
          a.id.localeCompare(b.id)
      )
    : [];
}

async function writeQueue(scope: Scope, queue: QueuedJobEdit[]): Promise<void> {
  await writeOfflineJson(queueKey(scope), queue);
  const current = await currentScope();
  if (current && scopeKey(current) === scopeKey(scope)) {
    useOfflineStore.setState({
      activeScope: scopeKey(scope),
      pendingCount: queue.length,
    });
  }
}

async function cacheJob(scope: Scope, job: ApiJob): Promise<void> {
  await writeOfflineJson<CachedJob>(jobKey(scope, job.id), {
    savedAt: new Date().toISOString(),
    job,
  });
  const cached = await readOfflineJson<CachedJobs>(jobsKey(scope));
  const jobs = cached?.jobs ?? [];
  const next = [job, ...jobs.filter((item) => item.id !== job.id)].slice(0, 100);
  await writeOfflineJson<CachedJobs>(jobsKey(scope), {
    savedAt: new Date().toISOString(),
    jobs: next,
  });
}

async function cachedJob(scope: Scope, jobId: string): Promise<ApiJob | null> {
  const detail = await readOfflineJson<CachedJob>(jobKey(scope, jobId));
  if (detail?.job) return detail.job;
  const list = await readOfflineJson<CachedJobs>(jobsKey(scope));
  return list?.jobs.find((job) => job.id === jobId) ?? null;
}

export async function cacheJobs(jobs: ApiJob[], assignedUserId?: string): Promise<void> {
  const scope = await currentScope();
  if (!scope) return;
  await writeOfflineJson<CachedJobs>(jobsKey(scope, assignedUserId), {
    savedAt: new Date().toISOString(),
    jobs: jobs.slice(0, 100),
  });
}

export async function readCachedJobs(
  assignedUserId?: string
): Promise<{ jobs: ApiJob[]; savedAt: string } | null> {
  const scope = await currentScope();
  if (!scope) return null;
  const cached = await readOfflineJson<CachedJobs>(jobsKey(scope, assignedUserId));
  return cached ? { jobs: cached.jobs, savedAt: cached.savedAt } : null;
}

export async function cacheJobDetail(job: ApiJob): Promise<void> {
  const scope = await currentScope();
  if (scope) await cacheJob(scope, job);
}

export async function readCachedJobDetail(jobId: string): Promise<ApiJob | null> {
  const scope = await currentScope();
  return scope ? cachedJob(scope, jobId) : null;
}

let flushInFlight: Promise<void> | null = null;

export const useOfflineStore = create<OfflineState>((set, get) => ({
  activeScope: null,
  pendingCount: 0,
  syncing: false,
  syncError: null,

  refreshPending: async () => {
    const scope = await currentScope();
    const nextScope = scope ? scopeKey(scope) : null;
    const sameScope = get().activeScope === nextScope;
    set({
      activeScope: nextScope,
      pendingCount: scope ? (await readQueue(scope)).length : 0,
      syncError: sameScope ? get().syncError : null,
    });
  },

  queueJobEdit: async (jobId, patch) => {
    const scope = await currentScope();
    if (!scope) throw new NetworkError("Sign in before editing this job");
    const queue = await readQueue(scope);
    const edit: QueuedJobEdit = {
      id: `${Date.now()}-${Math.random().toString(36).slice(2)}`,
      jobId,
      patch,
      createdAt: new Date().toISOString(),
      sequence: Math.max(0, ...queue.map((item) => item.sequence ?? 0)) + 1,
      attempts: 0,
      lastError: null,
    };
    await writeQueue(scope, [...queue, edit]);
    useNetworkStore.getState().setOnline(false);

    const existing = await cachedJob(scope, jobId);
    if (!existing) {
      throw new NetworkError("Your edit is saved on this device and will sync when you reconnect");
    }
    const updated = { ...existing, ...patch };
    await cacheJob(scope, updated);
    return updated;
  },

  flushQueue: async () => {
    if (flushInFlight) return flushInFlight;
    flushInFlight = (async () => {
      const initialScope = await currentScope();
      if (!initialScope || !useNetworkStore.getState().isOnline) return;
      set({ syncing: true, syncError: null });
      try {
        const initialQueue = await readQueue(initialScope);
        for (const edit of initialQueue) {
          const activeScope = await currentScope();
          if (!activeScope || scopeKey(activeScope) !== scopeKey(initialScope)) return;
          try {
            const updated = await api.patch<ApiJob>(`/jobs/${edit.jobId}`, edit.patch);
            await cacheJob(initialScope, updated);
            const latest = await readQueue(initialScope);
            await writeQueue(
              initialScope,
              latest.filter((item) => item.id !== edit.id)
            );
            await Promise.all([
              queryClient.invalidateQueries({ queryKey: ["jobs"] }),
              queryClient.invalidateQueries({ queryKey: ["job", edit.jobId] }),
              queryClient.invalidateQueries({ queryKey: ["availability"] }),
            ]);
          } catch (error) {
            const latest = await readQueue(initialScope);
            const isNetwork = error instanceof NetworkError;
            const message = isNetwork
              ? "Still offline. Pending edits will retry when you reconnect."
              : error instanceof Error
                ? error.message
                : "The server rejected an edit. It remains on this device.";
            await writeQueue(
              initialScope,
              latest.map((item) =>
                item.id === edit.id
                  ? {
                      ...item,
                      attempts: item.attempts + 1,
                      lastError: message,
                    }
                  : item
              )
            );
            if (isNetwork) useNetworkStore.getState().setOnline(false);
            set({ syncError: message });
            break;
          }
        }
      } finally {
        set({ syncing: false });
      }
    })();
    void flushInFlight.finally(() => {
      flushInFlight = null;
    });
    return flushInFlight;
  },
}));
