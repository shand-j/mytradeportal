import { useState } from "react";
import {
  KeyboardAvoidingView,
  Linking,
  Modal,
  Platform,
  Pressable,
  ScrollView,
  Share,
  View,
} from "react-native";
import * as ImagePicker from "expo-image-picker";
import { useLocalSearchParams, useRouter } from "expo-router";
import { WebView } from "react-native-webview";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import {
  CERTIFICATE_ATTESTATION,
  draftCertificate,
  downloadCertificatePdf,
  issueCertificate,
  retryRemedialQuote,
  updateCertificate,
  type ApiCertificate,
  type CertificateCircuit,
  type CertificateObservation,
  type CertificatePayload,
} from "../../api/certificates";
import { attachJobMedia, useJobDetail } from "../../api/jobs";
import { uploadFileToApi } from "../../api/uploads";
import { useAuthStore } from "../../stores/authStore";
import { ApiError } from "../../lib/apiClient";
import { CircuitFormModal } from "../../components/trade/CircuitFormModal";
import { AiProcessingNotice } from "../../components/ui/AiProcessingNotice";
import { Button } from "../../components/ui/Button";
import { FormField } from "../../components/ui/FormField";
import { Header } from "../../components/ui/Header";
import { IconButton } from "../../components/ui/IconButton";
import { Screen } from "../../components/ui/Screen";
import { Text } from "../../components/ui/Text";
import { VoiceInputButton } from "../../components/ui/VoiceInputButton";

function errorMessage(error: unknown): string {
  if (error instanceof ApiError) return error.detail;
  return error instanceof Error ? error.message : "Please try again.";
}

function ukDateToIso(value: string): string | null {
  const trimmed = value.trim();
  if (!trimmed) return null;
  const match = /^(\d{2})-(\d{2})-(\d{4})$/.exec(trimmed);
  return match ? `${match[3]}-${match[2]}-${match[1]}` : trimmed;
}

function displayDate(value: string | null): string {
  if (!value) return "";
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value);
  return match ? `${match[3]}-${match[2]}-${match[1]}` : value;
}

const emptyObservation = (): CertificateObservation => ({
  code: "C3",
  description: "",
  circuitReference: "",
  location: "",
  remedialAction: "",
});

export function CertificateIntakeScreen() {
  const router = useRouter();
  const insets = useSafeAreaInsets();
  const { jobId } = useLocalSearchParams<{ jobId: string }>();
  const { raw: job, isLoading } = useJobDetail(jobId);
  const user = useAuthStore((state) => state.user);
  const [transcript, setTranscript] = useState("");
  const [mediaAssetId, setMediaAssetId] = useState<string | undefined>();
  const [certificate, setCertificate] = useState<ApiCertificate | null>(null);
  const [payload, setPayload] = useState<CertificatePayload | null>(null);
  const [attested, setAttested] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [pdfUri, setPdfUri] = useState<string | null>(null);
  const [circuitModalOpen, setCircuitModalOpen] = useState(false);
  const [editingCircuitIndex, setEditingCircuitIndex] = useState<number | null>(
    null
  );

  const generate = async () => {
    if (!jobId || transcript.trim().length < 5) return;
    setBusy(true);
    setError(null);
    try {
      const result = await draftCertificate({ jobId, transcript: transcript.trim(), mediaAssetId });
      setCertificate(result);
      // Identity fields are prefilled server-side from the job, customer
      // record and business profile (see aiMetadata.prefillSources).
      setPayload(result.payload);
    } catch (cause) {
      setError(errorMessage(cause));
    } finally {
      setBusy(false);
    }
  };

  const addPhoto = async () => {
    if (!jobId) return;
    setError(null);
    const permission = await ImagePicker.requestMediaLibraryPermissionsAsync();
    if (!permission.granted) {
      setError("Photo library access denied. You can still dictate the report without a photo.");
      return;
    }
    const result = await ImagePicker.launchImageLibraryAsync({
      mediaTypes: ImagePicker.MediaTypeOptions.Images,
      quality: 0.7,
      allowsMultipleSelection: false,
    });
    if (result.canceled || !result.assets[0]) return;
    setBusy(true);
    try {
      const asset = result.assets[0];
      const uploaded = await uploadFileToApi("/files/upload", {
        uri: asset.uri,
        name: asset.fileName ?? `consumer-unit-${Date.now()}.jpg`,
        type: asset.mimeType ?? "image/jpeg",
      });
      const updated = await attachJobMedia(jobId, {
        fileUrl: uploaded.url,
        fileKey: uploaded.key,
        mimeType: asset.mimeType ?? "image/jpeg",
        sizeBytes: asset.fileSize ?? undefined,
        kind: "general",
      });
      const media = updated.mediaAssets?.find((item) => item.fileKey === uploaded.key);
      setMediaAssetId(media?.id ?? updated.mediaAssets?.at(-1)?.id);
      if (!media && !updated.mediaAssets?.length) {
        throw new Error("The photo was uploaded but could not be linked to this job.");
      }
    } catch (cause) {
      setError(errorMessage(cause));
    } finally {
      setBusy(false);
    }
  };

  const setField = <K extends keyof CertificatePayload>(key: K, value: CertificatePayload[K]) => {
    setPayload((current) => (current ? { ...current, [key]: value } : current));
    setAttested(false);
  };

  const saveReview = async (): Promise<ApiCertificate | null> => {
    if (!certificate || !payload) return null;
    const updated = await updateCertificate(certificate.id, payload);
    setCertificate(updated);
    setPayload(updated.payload);
    return updated;
  };

  const issue = async () => {
    if (!certificate || !payload || !attested) return;
    setBusy(true);
    setError(null);
    try {
      await saveReview();
      const issued = await issueCertificate(
        certificate.id,
        payload.inspectorName.trim() || user?.fullName || ""
      );
      setCertificate(issued);
      setPayload(issued.payload);
    } catch (cause) {
      setError(errorMessage(cause));
    } finally {
      setBusy(false);
    }
  };

  const openPdf = async () => {
    if (!certificate) return;
    setBusy(true);
    setError(null);
    try {
      setPdfUri(await downloadCertificatePdf(certificate.id));
    } catch (cause) {
      setError(errorMessage(cause));
    } finally {
      setBusy(false);
    }
  };

  const sharePdf = async () => {
    if (!certificate || !pdfUri) return;
    setBusy(true);
    setError(null);
    try {
      if (Platform.OS === "web") {
        await Linking.openURL(pdfUri);
      } else {
        await Share.share({ url: pdfUri, title: "EICR A4 report" });
      }
    } catch (cause) {
      setError(errorMessage(cause));
    } finally {
      setBusy(false);
    }
  };

  const retryQuote = async () => {
    if (!certificate) return;
    setBusy(true);
    setError(null);
    try {
      setCertificate(await retryRemedialQuote(certificate.id));
    } catch (cause) {
      setError(errorMessage(cause));
    } finally {
      setBusy(false);
    }
  };

  const updateObservation = (index: number, patch: Partial<CertificateObservation>) => {
    if (!payload) return;
    setField(
      "observations",
      payload.observations.map((observation, position) =>
        position === index ? { ...observation, ...patch } : observation
      )
    );
  };

  const openAddCircuit = () => {
    setEditingCircuitIndex(null);
    setCircuitModalOpen(true);
  };

  const openEditCircuit = (index: number) => {
    setEditingCircuitIndex(index);
    setCircuitModalOpen(true);
  };

  const saveCircuit = (circuit: CertificateCircuit) => {
    if (!payload) return;
    if (editingCircuitIndex === null) {
      setField("circuits", [...payload.circuits, circuit]);
    } else {
      setField(
        "circuits",
        payload.circuits.map((c, i) => (i === editingCircuitIndex ? circuit : c))
      );
    }
    setCircuitModalOpen(false);
    setEditingCircuitIndex(null);
  };

  const cancelCircuit = () => {
    setCircuitModalOpen(false);
    setEditingCircuitIndex(null);
  };

  const issued = certificate?.status === "issued";

  return (
    <Screen>
      <Header title="Amendment 4 EICR" onBack={() => router.back()} />
      <KeyboardAvoidingView
        style={{ flex: 1 }}
        behavior={Platform.OS === "ios" ? "padding" : undefined}
      >
        <ScrollView
          className="flex-1"
          contentContainerClassName="gap-4 pb-8"
          keyboardShouldPersistTaps="handled"
        >
        <Text variant="body" color="secondary">
          {job?.title ?? (isLoading ? "Loading job…" : "Inspection report")}
        </Text>
        <AiProcessingNotice context="certificate" />
        {error && (
          <Text testID="certificate-error" variant="caption" color="warning">
            {error}
          </Text>
        )}

        {!certificate && job && (
          <View className="gap-1 rounded-2xl bg-slate-100 p-4" testID="certificate-prefill-summary">
            <Text variant="body" weight="semibold">Report details from this job</Text>
            <Text variant="caption" color="secondary">
              {`Client: ${job.customer.name}`}
            </Text>
            <Text variant="caption" color="secondary">
              {`Installation: ${[job.address || job.customer.address, job.postcode || job.customer.postcode].filter(Boolean).join(", ") || "Not recorded on job or customer"}`}
            </Text>
            <Text variant="caption" color="secondary">
              These are pulled into the report automatically and stay editable.
            </Text>
          </View>
        )}

        {!certificate && (
          <>
            <View className="gap-2 rounded-2xl bg-slate-100 p-4">
              <Text variant="body" weight="semibold">
                Dictate or enter inspection results
              </Text>
              <FormField
                label="Inspection and test notes"
                value={transcript}
                onChangeText={setTranscript}
                placeholder="Example: Circuit 1 has no RCD protection, code C2…"
                multiline
                numberOfLines={7}
                testID="certificate-transcript"
              />
              <VoiceInputButton
                value={transcript}
                onChangeText={setTranscript}
                testID="certificate-dictate"
                disabled={busy}
              />
              <Button
                testID="certificate-add-photo"
                title={mediaAssetId ? "Consumer unit photo attached" : "Add consumer unit photo"}
                variant="outline"
                disabled={busy}
                onPress={() => void addPhoto()}
              />
              <Button
                testID="certificate-generate"
                title={busy ? "Drafting…" : "Draft EICR with AI"}
                disabled={busy || transcript.trim().length < 5}
                onPress={() => void generate()}
              />
            </View>
          </>
        )}

        {certificate && payload && (
          <>
            <View className="gap-2 rounded-2xl bg-amber-50 p-4">
              <Text variant="body" weight="semibold">
                {issued ? `Issued ${certificate.certificateNumber}` : "Draft: verify every field"}
              </Text>
              <Text variant="caption" color="secondary">
                AI cannot establish compliance. Check the actual inspection, measurements, current
                BS 7671 requirements and every C1/C2 remedial line before issue.
              </Text>
            </View>

            {certificate.generationError && (
              <Text variant="caption" color="warning">
                {certificate.generationError}
              </Text>
            )}

            <FormField label="Client name" value={payload.clientName} onChangeText={(v) => setField("clientName", v)} editable={!issued} testID="certificate-client-name" />
            <FormField label="Client address" value={payload.clientAddress} onChangeText={(v) => setField("clientAddress", v)} editable={!issued} testID="certificate-client-address" />
            <FormField label="Installation address" value={payload.installationAddress} onChangeText={(v) => setField("installationAddress", v)} editable={!issued} testID="certificate-installation-address" />
            <FormField label="Client email" value={payload.clientEmail} onChangeText={(v) => setField("clientEmail", v)} editable={!issued} testID="certificate-client-email" />
            <FormField label="Client phone" value={payload.clientPhone} onChangeText={(v) => setField("clientPhone", v)} editable={!issued} testID="certificate-client-phone" />
            <FormField label="Job reference" value={payload.jobReference} onChangeText={(v) => setField("jobReference", v)} editable={!issued} testID="certificate-job-reference" />
            <FormField label="Reason for report" value={payload.reasonForReport} onChangeText={(v) => setField("reasonForReport", v)} editable={!issued} testID="certificate-reason" />
            <FormField label="Premises type" value={payload.premisesType} onChangeText={(v) => setField("premisesType", v)} editable={!issued} testID="certificate-premises-type" />
            {certificate.aiMetadata.prefillSources && (
              <Text variant="caption" color="secondary" testID="certificate-prefill-sources">
                {`Prefilled from job/customer/business records: ${Object.entries(certificate.aiMetadata.prefillSources).map(([field, source]) => `${field} (${source})`).join(", ")}. Check and edit anything that has changed.`}
              </Text>
            )}
            <FormField label="Inspection date (DD-MM-YYYY)" value={displayDate(payload.inspectionDate)} onChangeText={(v) => setField("inspectionDate", ukDateToIso(v))} editable={!issued} testID="certificate-inspection-date" />
            <FormField label="Inspector name" value={payload.inspectorName} onChangeText={(v) => setField("inspectorName", v)} editable={!issued} testID="certificate-inspector-name" />
            <FormField label="Inspector company" value={payload.inspectorCompany} onChangeText={(v) => setField("inspectorCompany", v)} editable={!issued} testID="certificate-inspector-company" />
            <FormField label="Company address" value={payload.inspectorAddress} onChangeText={(v) => setField("inspectorAddress", v)} editable={!issued} testID="certificate-inspector-address" />
            <FormField label="Company contact" value={payload.inspectorContact} onChangeText={(v) => setField("inspectorContact", v)} editable={!issued} testID="certificate-inspector-contact" />
            <FormField label="Qualification / scheme reference" value={payload.qualificationReference} onChangeText={(v) => setField("qualificationReference", v)} editable={!issued} testID="certificate-qualification" />
            <FormField label="Extent covered" value={payload.extent} onChangeText={(v) => setField("extent", v)} editable={!issued} testID="certificate-extent" />
            <FormField label="Operational limitations" value={payload.limitations} onChangeText={(v) => setField("limitations", v)} editable={!issued} testID="certificate-limitations" />
            <FormField label="Supply and distribution details" value={payload.supplyDetails} onChangeText={(v) => setField("supplyDetails", v)} editable={!issued} testID="certificate-supply" />
            <FormField label="Next inspection date (DD-MM-YYYY)" value={displayDate(payload.nextInspectionDate)} onChangeText={(v) => setField("nextInspectionDate", ukDateToIso(v))} editable={!issued} testID="certificate-next-inspection" />

            <View className="gap-2">
              <Text variant="body" weight="semibold">Overall assessment</Text>
              {(["needs_review", "satisfactory", "unsatisfactory"] as const).map((value) => (
                <Button
                  key={value}
                  testID={`certificate-assessment-${value}`}
                  title={value === "needs_review" ? "Needs review" : value === "satisfactory" ? "Satisfactory" : "Unsatisfactory"}
                  variant={payload.overallAssessment === value ? "primary" : "outline"}
                  disabled={issued}
                  onPress={() => setField("overallAssessment", value)}
                />
              ))}
            </View>

            <View className="gap-3 rounded-2xl bg-slate-100 p-4">
              <Text variant="body" weight="semibold">Circuit details and test results</Text>
              {payload.circuits.map((circuit, index) => (
                <Pressable
                  key={index}
                  testID={`certificate-circuit-${index}`}
                  onPress={() => openEditCircuit(index)}
                  disabled={issued}
                >
                  <View className="flex-row items-center justify-between gap-3 rounded-xl border border-slate-200 bg-white px-4 py-3">
                    <View className="flex-1">
                      <Text variant="body" weight="semibold" numberOfLines={1}>
                        {circuit.circuitReference || `Circuit ${index + 1}`}
                      </Text>
                      {circuit.description ? (
                        <Text variant="caption" color="secondary" numberOfLines={1}>
                          {circuit.description}
                        </Text>
                      ) : null}
                    </View>
                    <Text variant="caption" color="secondary">Edit</Text>
                  </View>
                </Pressable>
              ))}
              {!issued && (
                <Button
                  testID="certificate-add-circuit"
                  title="Add circuit"
                  variant="outline"
                  onPress={openAddCircuit}
                />
              )}
            </View>

            <View className="gap-3 rounded-2xl bg-slate-100 p-4">
              <Text variant="body" weight="semibold">Observations</Text>
              {payload.observations.map((observation, index) => (
                <View key={index} className="gap-2 border-b border-slate-200 pb-3">
                  <Text variant="body" weight="semibold">{observation.code}</Text>
                  <FormField label="Observation" value={observation.description} onChangeText={(v) => updateObservation(index, { description: v })} editable={!issued} testID={`certificate-observation-${index}-description`} />
                  <FormField label="Circuit reference" value={observation.circuitReference} onChangeText={(v) => updateObservation(index, { circuitReference: v })} editable={!issued} testID={`certificate-observation-${index}-circuit`} />
                  <FormField label="Location" value={observation.location} onChangeText={(v) => updateObservation(index, { location: v })} editable={!issued} testID={`certificate-observation-${index}-location`} />
                  <FormField label="Remedial action" value={observation.remedialAction} onChangeText={(v) => updateObservation(index, { remedialAction: v })} editable={!issued} testID={`certificate-observation-${index}-remedial`} />
                </View>
              ))}
              {!issued && (
                <Button
                  testID="certificate-add-observation"
                  title="Add observation"
                  variant="outline"
                  onPress={() => setField("observations", [...payload.observations, emptyObservation()])}
                />
              )}
            </View>

            <FormField label="Report notes" value={payload.notes} onChangeText={(v) => setField("notes", v)} editable={!issued} testID="certificate-notes" />

            {certificate.remedialQuoteId && (
              <Button
                testID="certificate-remedial-quote"
                title="Review remedial quote"
                variant="outline"
                onPress={() => router.push(`/(trade)/quote/${certificate.remedialQuoteId}`)}
              />
            )}
            {certificate.remedialQuoteError && (
              <Button
                testID="certificate-retry-quote"
                title="Retry remedial quote"
                variant="outline"
                disabled={busy}
                onPress={() => void retryQuote()}
              />
            )}

            {!issued && (
              <>
                <Button
                  testID="certificate-save-review"
                  title={busy ? "Saving…" : "Save reviewed report"}
                  variant="outline"
                  disabled={busy}
                  onPress={() => {
                    setBusy(true);
                    setError(null);
                    void saveReview()
                      .catch((cause) => setError(errorMessage(cause)))
                      .finally(() => setBusy(false));
                  }}
                />
                <Button
                  testID="certificate-attestation"
                  title={attested ? "Verification confirmed" : "Confirm I have verified this report"}
                  variant="outline"
                  onPress={() => setAttested((current) => !current)}
                />
                <Text variant="caption" color="secondary">{CERTIFICATE_ATTESTATION}</Text>
                <Button
                  testID="certificate-issue"
                  title="Issue signed A4 report"
                  disabled={busy || !attested}
                  onPress={() => void issue()}
                />
              </>
            )}
            <Button
              testID="certificate-view-pdf"
              title={busy ? "Loading…" : issued ? "View issued A4 PDF" : "Preview A4 PDF"}
              variant="outline"
              disabled={busy}
              onPress={() => void openPdf()}
            />
          </>
        )}
      </ScrollView>
      </KeyboardAvoidingView>

      <CircuitFormModal
        visible={circuitModalOpen}
        initial={
          editingCircuitIndex !== null && payload
            ? payload.circuits[editingCircuitIndex]
            : null
        }
        onSave={saveCircuit}
        onCancel={cancelCircuit}
      />

      <Modal visible={!!pdfUri} animationType="slide" onRequestClose={() => setPdfUri(null)}>
        <View style={{ flex: 1, paddingTop: insets.top, paddingBottom: insets.bottom }}>
          <Header
            title="EICR A4 PDF"
            onBack={() => setPdfUri(null)}
            rightAction={
              <IconButton
                testID="certificate-share-pdf"
                icon="share"
                accessibilityLabel="Share PDF"
                onPress={() => void sharePdf()}
              />
            }
          />
          {pdfUri && (
            <WebView
              source={{ uri: pdfUri }}
              originWhitelist={["*"]}
              allowFileAccess
              style={{ flex: 1 }}
            />
          )}
        </View>
      </Modal>
    </Screen>
  );
}
