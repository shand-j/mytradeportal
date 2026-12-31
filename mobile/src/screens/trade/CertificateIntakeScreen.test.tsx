import { fireEvent, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { CertificateIntakeScreen } from "./CertificateIntakeScreen";
import {
  renderWithProviders,
  resetStores,
  testQueryClient,
} from "../../test-utils";

const mockBack = vi.fn();

vi.mock("expo", () => ({
  registerRootComponent: vi.fn(),
  requireNativeModule: () => ({}),
}));

vi.mock("expo-speech-recognition", () => ({
  useSpeechRecognitionEvent: vi.fn(() => null),
  ExpoSpeechRecognitionModule: {
    requestPermissionsAsync: vi.fn(() => Promise.resolve({ granted: true })),
    start: vi.fn(() => Promise.resolve()),
    stop: vi.fn(() => Promise.resolve()),
  },
}));

vi.mock("expo-router", () => ({
  useRouter: () => ({ back: mockBack }),
  useLocalSearchParams: () => ({ jobId: "job-1" }),
}));

vi.mock("expo-image-picker", () => ({
  requestMediaLibraryPermissionsAsync: vi.fn(() =>
    Promise.resolve({ granted: true })
  ),
  launchImageLibraryAsync: vi.fn(() =>
    Promise.resolve({ canceled: true, assets: [] })
  ),
  MediaTypeOptions: { Images: "Images" },
}));

vi.mock("react-native-webview", () => ({
  WebView: () => null,
}));

vi.mock("../../stores/authStore", () => ({
  useAuthStore: (selector: (state: { user: unknown }) => unknown) =>
    selector({ user: { id: "user-1", fullName: "Demo Inspector" } }),
}));

const mockJob = {
  id: "job-1",
  title: "EICR inspection",
  customer: { id: "cust-1", name: "Demo Customer", address: "1 Test Lane" },
};

const useJobDetail = vi.fn();

vi.mock("../../api/jobs", () => ({
  useJobDetail: (id: string | undefined) => useJobDetail(id),
  attachJobMedia: vi.fn(),
}));

vi.mock("../../api/uploads", () => ({
  uploadFileToApi: vi.fn(),
}));

vi.mock("../../api/certificates", async () => {
  const actual = await vi.importActual<typeof import("../../api/certificates")>(
    "../../api/certificates"
  );
  return {
    ...actual,
    draftCertificate: vi.fn(),
    updateCertificate: vi.fn(),
    issueCertificate: vi.fn(),
    downloadCertificatePdf: vi.fn(),
    retryRemedialQuote: vi.fn(),
  };
});

function changeText(testId: string, value: string) {
  const input = screen.getByTestId(testId);
  fireEvent.change(input, { target: { value } });
}

function press(testId: string) {
  fireEvent.click(screen.getByTestId(testId));
}

function baseCertificate() {
  return {
    id: "cert-1",
    jobId: "job-1",
    contactId: "cust-1",
    remedialQuoteId: null,
    remedialQuoteError: null,
    certificateNumber: null,
    standard: "BS 7671",
    status: "draft",
    generationError: null,
    aiMetadata: {},
    issuedByName: null,
    issuedAt: null,
    payload: {
      clientName: "Demo Customer",
      clientAddress: "1 Test Lane",
      installationAddress: "1 Test Lane",
      inspectionDate: null,
      inspectorName: "",
      qualificationReference: "",
      extent: "",
      limitations: "",
      overallAssessment: "needs_review" as const,
      nextInspectionDate: null,
      supplyDetails: "",
      observations: [],
      circuits: [],
      notes: "",
    },
  };
}

describe("CertificateIntakeScreen", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    testQueryClient.clear();
    resetStores();
    useJobDetail.mockReturnValue({ raw: mockJob, isLoading: false });
  });

  it("opens the circuit form modal and saves a circuit", async () => {
    const certificate = baseCertificate();
    renderWithProviders(<CertificateIntakeScreen />);

    // Generate the draft by simulating the certificate state transition.
    // The screen manages certificate/payload internally, so we drive it through
    // the draft API mock by re-rendering with a wrapped component is not needed;
    // instead we rely on the public UI. Because certificate generation is async,
    // we mock the API and trigger the generate flow.
    const { draftCertificate } = await import("../../api/certificates");
    (draftCertificate as ReturnType<typeof vi.fn>).mockResolvedValue(certificate);

    changeText("certificate-transcript", "Circuit 1 has no RCD");
    press("certificate-generate");

    await waitFor(() =>
      expect(screen.queryByText("Draft: verify every field")).toBeTruthy()
    );

    press("certificate-add-circuit");
    expect(screen.getByTestId("circuit-form-save")).toBeTruthy();
    expect(screen.getByTestId("circuit-form-cancel")).toBeTruthy();

    changeText("circuit-form-reference", "Circuit 1");
    changeText("circuit-form-description", "Kitchen sockets");
    changeText("circuit-form-device", "RCBO");
    changeText("circuit-form-rating", "32");
    changeText("circuit-form-zs", "0.45");
    changeText("circuit-form-ir", "500");
    changeText("circuit-form-rcd", "22");

    press("circuit-form-save");

    await waitFor(() =>
      expect(screen.getByTestId("certificate-circuit-0")).toBeTruthy()
    );
    expect(screen.getByText("Circuit 1")).toBeTruthy();
    expect(screen.getByText("Kitchen sockets")).toBeTruthy();
  });

  it("cancels the circuit form modal without adding a circuit", async () => {
    const certificate = baseCertificate();
    const { draftCertificate } = await import("../../api/certificates");
    (draftCertificate as ReturnType<typeof vi.fn>).mockResolvedValue(certificate);

    renderWithProviders(<CertificateIntakeScreen />);

    changeText("certificate-transcript", "Circuit 1 has no RCD");
    press("certificate-generate");

    await waitFor(() =>
      expect(screen.queryByText("Draft: verify every field")).toBeTruthy()
    );

    press("certificate-add-circuit");
    expect(screen.getByTestId("circuit-form-save")).toBeTruthy();

    changeText("circuit-form-reference", "Discarded circuit");
    press("circuit-form-cancel");

    await waitFor(() =>
      expect(screen.queryByText("Discarded circuit")).toBeNull()
    );
  });
});
