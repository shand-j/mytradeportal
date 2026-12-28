import * as FileSystem from "expo-file-system/legacy";
import { Platform } from "react-native";
import { ApiError } from "../lib/apiClient";
import { config } from "../lib/config";
import { tokenStorage } from "../lib/tokenStorage";

export async function downloadBusinessCsvExport(): Promise<string> {
  const [token, tenantId] = await Promise.all([
    tokenStorage.getToken(),
    tokenStorage.getTenantId(),
  ]);
  const headers: Record<string, string> = {};
  if (token) headers.Authorization = `Bearer ${token}`;
  if (tenantId) headers["X-Tenant-ID"] = tenantId;
  const url = `${config.apiBaseUrl}/export/my-data/csv`;

  if (Platform.OS === "web") {
    const response = await fetch(url, { headers });
    if (!response.ok) throw new ApiError(response.status, "Couldn't export your business data.");
    return URL.createObjectURL(await response.blob());
  }

  if (!FileSystem.cacheDirectory) throw new Error("Export storage is unavailable on this device.");
  const result = await FileSystem.downloadAsync(
    url,
    `${FileSystem.cacheDirectory}mytradeportal-export-${Date.now()}.zip`,
    { headers }
  );
  if (result.status !== 200) {
    throw new ApiError(result.status, "Couldn't export your business data.");
  }
  return result.uri;
}
