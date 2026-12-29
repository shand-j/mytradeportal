import { waitFor } from "@testing-library/react";
import { beforeEach, afterEach, describe, expect, it, vi } from "vitest";
import { api, ApiError, NetworkError } from "../lib/apiClient";
import { sessionCache } from "../lib/sessionCache";
import { tokenStorage } from "../lib/tokenStorage";
import type { ApiJob } from "../api/jobs";
import * as authApi from "../api/auth";
import { useAuthStore } from "./authStore";
import { useNetworkStore } from "./networkStore";
import {
  cacheJobs,
  cacheJobDetail,
  readCachedJobDetail,
  readCachedJobs,
  useOfflineStore,
} from "./offlineStore";

const user = {
  id: "user-a",
  email: "owner@example.com",
  fullName: "Offline Owner",
  role: "owner" as const,
};

const job: ApiJob = {
  id: "job-1",
  quoteId: null,
  title: "Consumer unit replacement",
  description: "Replace the existing board",
  status: "scheduled",
  scheduledStart: "2027-01-04T09:00:00",
  scheduledEnd: "2027-01-04T12:00:00",
  completedAt: null,
  notes: null,
  measurements: [],
  assignedUserId: user.id,
  assignedTo: user.fullName,
  photos: [],
  customer: {
    id: "contact-1",
    name: "Cached Customer",
    email: "customer@example.com",
    phone: null,
    address: "1 Test Street",
    postcode: "SK8 7GF",
  },
};

async function useSession(tenantId = "tenant-a", userId = user.id) {
  await tokenStorage.save("test-token", tenantId);
  useAuthStore.setState({
    role: "trade",
    user: { ...user, id: userId },
    sessionRestored: true,
    onboardingComplete: true,
  });
}

describe("offline jobs and edit queue", () => {
  beforeEach(async () => {
    window.localStorage.clear();
    useAuthStore.setState({
      role: "guest",
      user: null,
      sessionRestored: false,
      onboardingComplete: false,
      isRegistering: false,
      loading: false,
    });
    useNetworkStore.setState({ isOnline: true });
    useOfflineStore.setState({
      activeScope: null,
      pendingCount: 0,
      syncing: false,
      syncError: null,
    });
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("reads cached jobs only for the same tenant and user", async () => {
    await useSession();
    await cacheJobs([job]);
    await cacheJobDetail(job);

    expect(await readCachedJobs()).toMatchObject({ jobs: [job] });
    expect(await readCachedJobDetail(job.id)).toEqual(job);

    await useSession("tenant-a", "user-b");
    expect(await readCachedJobs()).toBeNull();
    expect(await readCachedJobDetail(job.id)).toBeNull();

    await useSession("tenant-b", "user-a");
    expect(await readCachedJobs()).toBeNull();

    useAuthStore.setState({ role: "guest", user: null });
    expect(await readCachedJobs()).toBeNull();
  });

  it("queues edits, applies them to the cache and replays them in order", async () => {
    await useSession();
    await cacheJobDetail(job);
    await useOfflineStore.getState().queueJobEdit(job.id, { notes: "First edit" });
    await useOfflineStore.getState().queueJobEdit(job.id, { notes: "Second edit" });

    expect(useOfflineStore.getState().pendingCount).toBe(2);
    expect((await readCachedJobDetail(job.id))?.notes).toBe("Second edit");

    const patch = vi.spyOn(api, "patch").mockImplementation(async (_path, body) => ({
      ...job,
      ...(body as object),
    }));
    useNetworkStore.setState({ isOnline: true });
    await useOfflineStore.getState().flushQueue();

    expect(patch.mock.calls.map((call) => call[1])).toEqual([
      { notes: "First edit" },
      { notes: "Second edit" },
    ]);
    expect(useOfflineStore.getState().pendingCount).toBe(0);
  });

  it("keeps edits pending after network failure and retries successfully", async () => {
    await useSession();
    await cacheJobDetail(job);
    await useOfflineStore.getState().queueJobEdit(job.id, { notes: "Keep this edit" });
    const patch = vi.spyOn(api, "patch").mockRejectedValueOnce(new NetworkError());

    useNetworkStore.setState({ isOnline: true });
    await useOfflineStore.getState().flushQueue();

    expect(useOfflineStore.getState().pendingCount).toBe(1);
    expect(useOfflineStore.getState().syncError).toContain("Still offline");

    patch.mockResolvedValue({ ...job, notes: "Keep this edit" });
    useNetworkStore.setState({ isOnline: true });
    await useOfflineStore.getState().flushQueue();

    expect(useOfflineStore.getState().pendingCount).toBe(0);
  });

  it("keeps a rejected edit visible with its server error", async () => {
    await useSession();
    await cacheJobDetail(job);
    await useOfflineStore.getState().queueJobEdit(job.id, { notes: "Needs review" });
    vi.spyOn(api, "patch").mockRejectedValue(new ApiError(409, "Schedule conflict", "schedule_conflict"));
    useNetworkStore.setState({ isOnline: true });

    await useOfflineStore.getState().flushQueue();

    expect(useOfflineStore.getState().pendingCount).toBe(1);
    expect(useOfflineStore.getState().syncError).toBe("Schedule conflict");
  });

  it("restores a cached session offline and clears access on sign-out", async () => {
    await tokenStorage.save("test-token", "tenant-a");
    await sessionCache.save({ user, tenantId: "tenant-a", role: "trade" });
    vi.spyOn(authApi, "fetchMe").mockRejectedValue(new NetworkError());

    await expect(useAuthStore.getState().restoreSession()).resolves.toBe(true);
    expect(useAuthStore.getState().user).toEqual(user);
    expect(useAuthStore.getState().role).toBe("trade");

    useAuthStore.getState().logout();
    await waitFor(async () => {
      expect(await sessionCache.read()).toBeNull();
      expect(await tokenStorage.getToken()).toBeNull();
    });
  });
});
