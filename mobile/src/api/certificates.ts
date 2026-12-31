import { Platform } from "react-native";
import * as FileSystem from "expo-file-system/legacy";
import { api, ApiError } from "../lib/apiClient";
import { config } from "../lib/config";
import { tokenStorage } from "../lib/tokenStorage";

export type ObservationCode = "C1" | "C2" | "C3" | "FI";

export type CertificateObservation = {
  code: ObservationCode;
  description: string;
  circuitReference: string;
  location: string;
  remedialAction: string;
};

export type CertificateCircuit = {
  circuitReference: string;
  description: string;
  protectiveDevice: string;
  ratingAmps: string;
  zsOhms: string;
  insulationResistanceMegohms: string;
  polarityVerified: boolean | null;
  rcdTripMs: string;
  notes: string;
};

export type CertificatePayload = {
  clientName: string;
  clientAddress: string;
  clientEmail: string;
  clientPhone: string;
  installationAddress: string;
  jobReference: string;
  reasonForReport: string;
  premisesType: string;
  inspectionDate: string | null;
  inspectorName: string;
  inspectorCompany: string;
  inspectorAddress: string;
  inspectorContact: string;
  qualificationReference: string;
  extent: string;
  limitations: string;
  overallAssessment: "satisfactory" | "unsatisfactory" | "needs_review";
  nextInspectionDate: string | null;
  supplyDetails: string;
  observations: CertificateObservation[];
  circuits: CertificateCircuit[];
  notes: string;
};

export type ApiCertificate = {
  id: string;
  jobId: string;
  contactId: string;
  remedialQuoteId: string | null;
  remedialQuoteError: string | null;
  certificateNumber: string | null;
  standard: string;
  status: "draft" | "issued";
  payload: CertificatePayload;
  generationError: string | null;
  aiMetadata: {
    sourceTranscript?: string;
    photoObservations?: string[];
    reviewRequired?: boolean;
    prefillSources?: Record<string, string>;
  };
  issuedByName: string | null;
  issuedAt: string | null;
};

export const CERTIFICATE_ATTESTATION =
  "I have verified this report against the inspection, test results and current BS 7671 requirements.";

export async function draftCertificate(input: {
  jobId: string;
  transcript: string;
  mediaAssetId?: string;
}): Promise<ApiCertificate> {
  return api.post<ApiCertificate>("/certificates/draft", input);
}

export async function updateCertificate(
  id: string,
  payload: CertificatePayload
): Promise<ApiCertificate> {
  return api.patch<ApiCertificate>(`/certificates/${id}`, { payload });
}

export async function issueCertificate(id: string, signerName: string): Promise<ApiCertificate> {
  return api.post<ApiCertificate>(`/certificates/${id}/issue`, {
    signerName,
    attestation: CERTIFICATE_ATTESTATION,
  });
}

export async function retryRemedialQuote(id: string): Promise<ApiCertificate> {
  return api.post<ApiCertificate>(`/certificates/${id}/remedial-quote`);
}

export async function downloadCertificatePdf(id: string): Promise<string> {
  const [token, tenantId] = await Promise.all([
    tokenStorage.getToken(),
    tokenStorage.getTenantId(),
  ]);
  const headers: Record<string, string> = {};
  if (token) headers.Authorization = `Bearer ${token}`;
  if (tenantId) headers["X-Tenant-ID"] = tenantId;
  const url = `${config.apiBaseUrl}/certificates/${id}/pdf`;

  if (Platform.OS === "web") {
    const response = await fetch(url, { headers });
    if (!response.ok) throw new ApiError(response.status, "Couldn't load the certificate PDF.");
    return URL.createObjectURL(await response.blob());
  }

  if (!FileSystem.cacheDirectory) throw new Error("PDF storage is unavailable on this device.");
  const result = await FileSystem.downloadAsync(
    url,
    `${FileSystem.cacheDirectory}certificate-${id}.pdf`,
    { headers }
  );
  if (result.status !== 200) {
    throw new ApiError(result.status, "Couldn't load the certificate PDF.");
  }
  return result.uri;
}
