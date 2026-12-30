import { useEffect, useMemo, useState } from "react";
import { Alert, KeyboardAvoidingView, Linking, Modal, Platform, Pressable, ScrollView, TextInput, View } from "react-native";
import { ToolKitMenu } from "../../components/trade/ToolKitMenu";
import DateTimePicker from "@react-native-community/datetimepicker";
import { useQuery } from "@tanstack/react-query";
import { AuthenticatedImage } from "../../components/ui/AuthenticatedImage";
import { Button } from "../../components/ui/Button";
import { FormField } from "../../components/ui/FormField";
import { Header } from "../../components/ui/Header";
import { Text } from "../../components/ui/Text";
import { Screen } from "../../components/ui/Screen";
import { fetchQuote } from "../../api/quotes";
import {
  JobPhotoKind,
  JobVisionDiagnostics,
  JobVisionTesting,
  MeasurementEntry,
} from "../../api/jobs";
import { useQuoteRoundingIncrement } from "../../api/businesses";
import { ApiError } from "../../lib/apiClient";
import { parseServerDate, toLocalIsoDate } from "../../lib/datetime";
import { formatDateNumericUK, formatMoneyGBP, roundUpToIncrement } from "../../lib/format";
import { openNavigation } from "../../lib/navigation";
import { Job, JobStatus } from "../../types";

function pad(n: number): string {
  return String(n).padStart(2, "0");
}

function toHHMM(d: Date): string {
  return `${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

function scheduleDateToIso(value: string): string | null {
  if (/^\d{4}-\d{2}-\d{2}$/.test(value)) return value;
  const match = /^(\d{2})-(\d{2})-(\d{4})$/.exec(value);
  if (!match) return null;
  const day = Number(match[1]);
  const month = Number(match[2]);
  const year = Number(match[3]);
  const date = new Date(year, month - 1, day);
  if (date.getFullYear() !== year || date.getMonth() !== month - 1 || date.getDate() !== day) {
    return null;
  }
  return `${year}-${pad(month)}-${pad(day)}`;
}

function errorMessage(err: unknown, fallback: string): string {
  if (err instanceof ApiError) return err.detail;
  if (err instanceof Error) return err.message;
  return fallback;
}

const STATUS_COPY: Record<JobStatus, string> = {
  draft: "Draft",
  confirmed: "Confirmed",
  in_progress: "In progress",
  completed: "Completed",
  cancelled: "Cancelled",
};

const STATUS_COLORS: Record<JobStatus, string> = {
  draft: "#FFFBEB", // warning surface — tentative until confirmed via the quote
  confirmed: "#E2E8EB", // info-100 slate
  in_progress: "#FFFBEB", // warning surface
  completed: "#ECFDF5", // success surface
  cancelled: "#FEF2F2", // error surface
};

type InvoiceItem = { id: string; description: string; amount: number };

/** A job photo with its before/after/general label. */
type JobPhoto = { id: string; url: string; kind: JobPhotoKind };

const PHOTO_KIND_LABELS: Record<JobPhotoKind, string> = {
  before: "Before",
  after: "After",
  general: "General",
};

/** Display order for the grouped photo sections. */
const PHOTO_KIND_ORDER: JobPhotoKind[] = ["before", "after", "general"];

type JobUpdatePatch = {
  notes?: string;
  /** Replaces the job's measurements list. */
  measurements?: MeasurementEntry[];
  assignedUserId?: string | null;
  /** ISO datetimes — scheduling/rescheduling the job. */
  scheduledStart?: string;
  scheduledEnd?: string;
};

type JobDetailScreenProps = {
  job: Job;
  /** Header back button — returns to the previous screen (quote-context nav). */
  onClose: () => void;
  /** Footer "Close" action after completion — exits to the dashboard tab. */
  onExitToDashboard: () => void;
  /** Persist the on-site line items as a real invoice. */
  onSubmitInvoice?: (
    lineItems: { description: string; amount: number }[],
    total: number
  ) => void | Promise<void>;
  /** Open the create-invoice page (prefilled from the job's quote when it has
   * one; AI-assisted draft for quote-less jobs). */
  onCreateInvoiceAi?: () => void;
  /** Start an AI-assisted EICR draft using this job's evidence. */
  onCreateCertificate?: () => void;
  /** Open itemised wholesaler costs and the live job margin. */
  onManageCosts?: () => void;
  /** Persist status transitions on the backend. */
  onStart?: () => Promise<void>;
  onComplete?: () => Promise<void>;
  /** Confirm an acceptance-time draft hold in place (the backend's
   * convert-to-job adopts it, keeping the customer's preferred dates). */
  onConfirmDraft?: () => Promise<void>;
  /** Id of the invoice already created for this job's quote, when one exists. */
  existingInvoiceId?: string | null;
  /** VAT rate applied to ad-hoc invoice previews (from the source quote). */
  vatRate?: number;
  /** Navigate to the existing invoice. */
  onViewInvoice?: () => void;
  /** Persist notes/assignee changes (PATCH /jobs/{id}). */
  onUpdateJob?: (patch: JobUpdatePatch) => Promise<void>;
  /** Tenant staff members available for assignment. */
  members?: { id: string; fullName: string }[];
  /** Notes saved on the backend job record. */
  initialNotes?: string | null;
  /** Measurements saved on the backend job record. */
  initialMeasurements?: MeasurementEntry[];
  /** Raw scheduled window from the backend job record (null when unscheduled). */
  scheduledStart?: string | null;
  scheduledEnd?: string | null;
  /** Photos carried over from the source quote, with before/after labels. */
  photos?: JobPhoto[];
  /** Pick + upload a new job photo with the given kind (enables the upload UI). */
  onAddPhoto?: (kind: JobPhotoKind) => Promise<void>;
  /** Ask the backend for a diagnostic draft aid from a job photo. */
  onAnalyzeDiagnostics?: (mediaAssetId: string) => Promise<JobVisionDiagnostics>;
  /** Ask the backend for a test-result transcription draft from a job photo. */
  onAnalyzeTesting?: (mediaAssetId: string) => Promise<JobVisionTesting>;
  busy?: boolean;
  /** Customer contact details for the message button (N5 contact preference). */
  contactEmail?: string | null;
  preferredContactMethod?: string | null;
  /** True when the customer has a registered app account (in-app chat works). */
  hasAccount?: boolean;
  /** Open (find-or-create) the in-app chat thread with this customer. */
  onOpenChat?: () => Promise<void>;
};

export function JobDetailScreen({
  job,
  onClose,
  onExitToDashboard,
  onSubmitInvoice,
  onCreateInvoiceAi,
  onCreateCertificate,
  onManageCosts,
  onStart,
  onComplete,
  onConfirmDraft,
  existingInvoiceId,
  vatRate,
  onViewInvoice,
  onUpdateJob,
  members,
  initialNotes,
  initialMeasurements,
  scheduledStart,
  scheduledEnd,
  photos,
  onAddPhoto,
  onAnalyzeDiagnostics,
  onAnalyzeTesting,
  busy,
  contactEmail,
  preferredContactMethod,
  hasAccount,
  onOpenChat,
}: JobDetailScreenProps) {
  const [status, setStatus] = useState<JobStatus>(job.status);
  const [notes, setNotes] = useState(initialNotes ?? "");
  const [notesDirty, setNotesDirty] = useState(false);
  const [savingNotes, setSavingNotes] = useState(false);
  const [measurements, setMeasurements] = useState<MeasurementEntry[]>(initialMeasurements ?? []);
  const [measurementsDirty, setMeasurementsDirty] = useState(false);
  const [savingMeasurements, setSavingMeasurements] = useState(false);
  const [assignedTo, setAssignedTo] = useState(job.assignedTo);
  const [assigneePickerOpen, setAssigneePickerOpen] = useState(false);
  const [savingAssignee, setSavingAssignee] = useState(false);
  const [items, setItems] = useState<InvoiceItem[]>([]);
  const [submitting, setSubmitting] = useState(false);
  const [confirmingDraft, setConfirmingDraft] = useState(false);
  const [showSchedDatePicker, setShowSchedDatePicker] = useState(false);
  const [showSchedTimePicker, setShowSchedTimePicker] = useState(false);
  const [showSchedModal, setShowSchedModal] = useState(false);
  const [pendingSchedDate, setPendingSchedDate] = useState<Date>(new Date());
  const [schedDate, setSchedDate] = useState("");
  const [schedTime, setSchedTime] = useState("");
  const [savingSchedule, setSavingSchedule] = useState(false);
  const [photoKind, setPhotoKind] = useState<JobPhotoKind>("general");
  const [addingPhoto, setAddingPhoto] = useState(false);
  const [visionMode, setVisionMode] = useState<"diagnostics" | "testing" | null>(null);
  const [visionLoading, setVisionLoading] = useState(false);
  const [visionResult, setVisionResult] = useState<JobVisionDiagnostics | JobVisionTesting | null>(null);
  const [visionError, setVisionError] = useState<string | null>(null);
  const [toolKitOpen, setToolKitOpen] = useState(false);

  // The job record loads asynchronously — adopt server notes until the user
  // starts editing.
  useEffect(() => {
    if (!notesDirty) setNotes(initialNotes ?? "");
  }, [initialNotes, notesDirty]);
  useEffect(() => {
    if (!measurementsDirty) setMeasurements(initialMeasurements ?? []);
  }, [initialMeasurements, measurementsDirty]);
  useEffect(() => setAssignedTo(job.assignedTo), [job.assignedTo]);

  // Quote-less jobs have no priced lines to inherit: the electrician builds the
  // invoice on the AI create-invoice page (or by hand below).
  const hasQuote = job.quoteId !== "";

  // The attributed quote's lines/totals seed the invoice summary; the backend
  // mirrors them exactly onto the invoice (rounding uplift included).
  const sourceQuoteQuery = useQuery({
    queryKey: ["quote", job.quoteId],
    queryFn: () => fetchQuote(job.quoteId),
    enabled: hasQuote,
  });
  const sourceQuote = sourceQuoteQuery.data;

  // Quote-less invoices are scratch invoices: the backend rounds the total up
  // once at creation per the tenant setting, so the preview must round too.
  const roundingIncrement = useQuoteRoundingIncrement();
  const totals = useMemo(() => {
    const subtotal = items.reduce((sum, i) => sum + i.amount, 0);
    const vat = subtotal * (vatRate ?? 0.2);
    const rawTotal = subtotal + vat;
    const total = roundUpToIncrement(rawTotal, roundingIncrement);
    return { subtotal, vat, uplift: total - rawTotal, total };
  }, [items, vatRate, roundingIncrement]);

  const handleStart = async () => {
    try {
      if (onStart) {
        await onStart();
      }
      setStatus("in_progress");
    } catch (err) {
      Alert.alert("Couldn't start the job", errorMessage(err, "Please try again."));
    }
  };

  const handleComplete = async () => {
    try {
      if (onComplete) {
        await onComplete();
      }
      setStatus("completed");
    } catch (err) {
      Alert.alert("Couldn't complete the job", errorMessage(err, "Please try again."));
    }
  };

  const handleConfirmDraft = async () => {
    if (!onConfirmDraft) return;
    setConfirmingDraft(true);
    try {
      await onConfirmDraft();
      setStatus("confirmed");
    } catch (err) {
      Alert.alert("Couldn't confirm the booking", errorMessage(err, "Please try again."));
    } finally {
      setConfirmingDraft(false);
    }
  };

  const handleSaveNotes = async () => {
    if (!onUpdateJob) return;
    setSavingNotes(true);
    try {
      await onUpdateJob({ notes });
      setNotesDirty(false);
    } catch (err) {
      Alert.alert("Couldn't save the notes", errorMessage(err, "Please try again."));
    } finally {
      setSavingNotes(false);
    }
  };

  const updateMeasurement = (index: number, field: keyof MeasurementEntry, value: string) => {
    setMeasurements((prev) =>
      prev.map((entry, i) => (i === index ? { ...entry, [field]: value } : entry))
    );
    setMeasurementsDirty(true);
  };

  const removeMeasurement = (index: number) => {
    setMeasurements((prev) => prev.filter((_, i) => i !== index));
    setMeasurementsDirty(true);
  };

  const handleSaveMeasurements = async () => {
    if (!onUpdateJob) return;
    // Blank rows are dropped rather than rejected — the API requires a
    // non-empty label and value on every stored entry.
    const cleaned = measurements
      .map((entry) => ({ label: entry.label.trim(), value: entry.value.trim() }))
      .filter((entry) => entry.label !== "" && entry.value !== "");
    setSavingMeasurements(true);
    try {
      await onUpdateJob({ measurements: cleaned });
      setMeasurements(cleaned);
      setMeasurementsDirty(false);
    } catch (err) {
      Alert.alert("Couldn't save the measurements", errorMessage(err, "Please try again."));
    } finally {
      setSavingMeasurements(false);
    }
  };

  const handleSelectAssignee = async (userId: string | null, name: string) => {
    setAssigneePickerOpen(false);
    if (!onUpdateJob) {
      setAssignedTo(name);
      return;
    }
    setSavingAssignee(true);
    try {
      await onUpdateJob({ assignedUserId: userId });
      setAssignedTo(name);
    } catch (err) {
      Alert.alert("Couldn't update the assignee", errorMessage(err, "Please try again."));
    } finally {
      setSavingAssignee(false);
    }
  };

  // Rescheduling keeps the job's current span; an unscheduled job gets 2h.
  const scheduleDurationMs = useMemo(() => {
    const start = parseServerDate(scheduledStart);
    const end = parseServerDate(scheduledEnd);
    if (start && end) {
      const span = end.getTime() - start.getTime();
      if (span > 0) return span;
    }
    return 2 * 60 * 60 * 1000;
  }, [scheduledStart, scheduledEnd]);

  const openSchedulePicker = () => {
    const base = parseServerDate(scheduledStart) ?? new Date();
    setPendingSchedDate(base);
    setSchedDate(formatDateNumericUK(base));
    setSchedTime(toHHMM(base));
    if (Platform.OS === "web") setShowSchedModal(true);
    else setShowSchedDatePicker(true);
  };

  const onSchedPickerValueChange = (_event: unknown, selected?: Date) => {
    if (selected) setPendingSchedDate(selected);
  };

  const saveSchedule = async (dateStr: string, timeStr: string) => {
    if (!onUpdateJob) return;
    const isoDate = scheduleDateToIso(dateStr);
    const start = isoDate ? new Date(`${isoDate}T${timeStr}:00`) : new Date(NaN);
    if (!isoDate || !/^\d{2}:\d{2}$/.test(timeStr) || Number.isNaN(start.getTime())) {
      Alert.alert("That date/time isn't valid", "Use DD-MM-YYYY for the date and HH:MM for the time.");
      return;
    }
    const end = new Date(start.getTime() + scheduleDurationMs);
    setSavingSchedule(true);
    try {
      await onUpdateJob({
        scheduledStart: start.toISOString(),
        scheduledEnd: end.toISOString(),
      });
      setShowSchedModal(false);
    } catch (err) {
      Alert.alert("Couldn't schedule the job", errorMessage(err, "Please try again."));
    } finally {
      setSavingSchedule(false);
    }
  };

  const handleSubmitInvoice = async () => {
    if (hasQuote && onCreateInvoiceAi) {
      // Jobs with an attributed quote build the invoice on the create-invoice
      // page, prefilled with the quote's lines/total (editable before send) —
      // never a blind £0.00 create-and-send from here.
      onCreateInvoiceAi();
      return;
    }
    if (!hasQuote && items.length === 0) {
      // N19: quote-less jobs build their invoice on the AI create-invoice page.
      if (onCreateInvoiceAi) {
        onCreateInvoiceAi();
        return;
      }
      Alert.alert(
        "No quote attached",
        "This job has no quote attached, so there are no priced lines to invoice. Add the job's line items above first, then create the invoice."
      );
      return;
    }
    setSubmitting(true);
    try {
      await onSubmitInvoice?.(
        items.map((i) => ({ description: i.description, amount: i.amount })),
        totals.total
      );
    } catch (err) {
      Alert.alert("Couldn't create the invoice", errorMessage(err, "Please try again."));
    } finally {
      setSubmitting(false);
    }
  };

  const navigateToAddress = async () => {
    const opened = await openNavigation(job.address, job.postcode);
    if (!opened) {
      Alert.alert("Cannot open maps", "No maps application is available on this device.");
    }
  };

  const callCustomer = () =>
    Linking.openURL(`tel:${job.phone.replace(/\s/g, "")}`).catch(() =>
      Alert.alert("Cannot place call", "No dialler is available on this device.")
    );

  const textCustomer = () =>
    Linking.openURL(`sms:${job.phone.replace(/\s/g, "")}`).catch(() =>
      Alert.alert("Cannot send message", "No messaging app is available on this device.")
    );

  const emailCustomer = () =>
    Linking.openURL(`mailto:${contactEmail}`).catch(() =>
      Alert.alert("Cannot send email", "No mail app is available on this device.")
    );

  const openChat = async () => {
    if (!onOpenChat) return false;
    try {
      await onOpenChat();
      return true;
    } catch (err) {
      if (err instanceof ApiError && err.status === 400) return false;
      Alert.alert("Couldn't open the chat", errorMessage(err, "Please try again."));
      return true; // surfaced already — don't cascade into more fallbacks
    }
  };

  /**
   * N5: the message button honours the customer's preferred contact method.
   * in_app_chat → the in-app conversation; email → mailto:; phone → sms:.
   * Unset preference falls back to in-app chat (registered customers), then
   * email; each preference degrades the same way when its channel is missing.
   */
  const messageCustomer = async () => {
    const preference = preferredContactMethod ?? "";
    if (preference === "phone") {
      textCustomer();
      return;
    }
    if (preference === "email" && contactEmail) {
      await emailCustomer();
      return;
    }
    if (hasAccount && (await openChat())) return;
    if (contactEmail) {
      await emailCustomer();
      return;
    }
    Alert.alert(
      "No way to message",
      "This customer has no app account and no email address on file — try calling them instead."
    );
  };

  const handleAddPhoto = async () => {
    if (!onAddPhoto) return;
    setAddingPhoto(true);
    try {
      await onAddPhoto(photoKind);
    } catch (err) {
      Alert.alert("Couldn't add the photo", errorMessage(err, "Please try again."));
    } finally {
      setAddingPhoto(false);
    }
  };

  const firstPhotoId = photos && photos.length > 0 ? photos[0].id : null;

  const handleAnalyze = async (mode: "diagnostics" | "testing") => {
    if (!firstPhotoId) return;
    setVisionMode(mode);
    setVisionLoading(true);
    setVisionResult(null);
    setVisionError(null);
    try {
      const result =
        mode === "diagnostics"
          ? await onAnalyzeDiagnostics?.(firstPhotoId)
          : await onAnalyzeTesting?.(firstPhotoId);
      if (result) {
        setVisionResult(result);
      } else {
        setVisionError("Vision analysis is not available.");
      }
    } catch (err) {
      setVisionError(errorMessage(err, "Couldn't analyse the photo. Please try again."));
    } finally {
      setVisionLoading(false);
    }
  };

  const addLineItem = () => {
    setItems((prev) => [
      ...prev,
      { id: Date.now().toString(), description: "", amount: 0 },
    ]);
  };

  const updateItem = (id: string, field: keyof InvoiceItem, value: string) => {
    setItems((prev) =>
      prev.map((item) =>
        item.id === id
          ? { ...item, [field]: field === "amount" ? parseFloat(value) || 0 : value }
          : item
      )
    );
  };

  return (
    <Screen>
      <Header title="Job detail" onBack={onClose} />

      <KeyboardAvoidingView
        style={{ flex: 1 }}
        behavior={Platform.OS === "ios" ? "padding" : undefined}
      >
      <ScrollView
        className="flex-1"
        contentContainerClassName="gap-4 pb-4"
        keyboardShouldPersistTaps="handled"
      >
        <View className="flex-row items-center justify-between rounded-2xl bg-slate-100 p-4">
          <Text variant="body" weight="semibold" numberOfLines={1} className="flex-1">
            {job.title}
          </Text>
          <View className="rounded-lg px-2 py-1" style={{ backgroundColor: STATUS_COLORS[status] }}>
            <Text variant="caption" color="secondary">
              {STATUS_COPY[status].toUpperCase()}
            </Text>
          </View>
        </View>

        <View className="rounded-2xl bg-slate-100 p-4 gap-2">
          {scheduledStart ? (
            <>
              <Text variant="body" weight="semibold">
                {formatDateNumericUK(scheduledStart ?? job.date)}, {job.time}
                {job.endTime ? ` – ${job.endTime}` : ""}
              </Text>
              <Text variant="caption" color="secondary">
                {status === "confirmed"
                  ? "Confirmed with customer"
                  : status === "draft"
                    ? "Tentative — not on the calendar until confirmed"
                    : "Status updated in app"}
              </Text>
              {onUpdateJob && status !== "cancelled" && status !== "completed" && (
                <Button
                  testID="job-reschedule-button"
                  title="Reschedule"
                  variant="outline"
                  size="sm"
                  onPress={openSchedulePicker}
                />
              )}
            </>
          ) : (
            <>
              <Text variant="body" weight="semibold">
                Not scheduled yet
              </Text>
              <Text variant="caption" color="secondary">
                Pick a date and time to put this job on the calendar.
              </Text>
              {onUpdateJob && status !== "cancelled" && status !== "completed" && (
                <Button
                  testID="job-schedule-button"
                  title={savingSchedule ? "Scheduling…" : "Schedule job"}
                  size="sm"
                  disabled={savingSchedule}
                  onPress={openSchedulePicker}
                />
              )}
            </>
          )}
        </View>

        {status === "draft" && (
          <View
            testID="job-draft-notice"
            className="rounded-2xl border border-amber-200 bg-amber-50 p-4 gap-2"
          >
            <Text variant="body" weight="semibold">
              Draft booking
            </Text>
            <Text variant="caption" color="secondary">
              Drafted automatically from the customer's first choice when they accepted the
              quote. Confirm it to book the job in, or reschedule first — it never blocks the
              calendar until then.
            </Text>
            {(sourceQuote?.acceptedDates ?? []).length > 0 && (
              <>
                <Text variant="caption" weight="semibold" color="secondary">
                  Customer's preferred dates
                </Text>
                <Text testID="job-draft-preferred-dates" variant="caption" color="secondary">
                  {(sourceQuote?.acceptedDates ?? []).join(", ")}
                </Text>
              </>
            )}
          </View>
        )}

        <View className="rounded-2xl bg-slate-100 p-4 gap-2">
          <Text variant="body" weight="semibold">
            Customer
          </Text>
          <Text variant="body">{job.customerName}</Text>
          <Text variant="caption" color="secondary">
            {job.phone}
          </Text>
          <View className="flex-row gap-2 pt-1">
            <Button title="Call" variant="outline" size="sm" onPress={callCustomer} />
            <Button title="Message" variant="outline" size="sm" onPress={() => void messageCustomer()} />
          </View>
        </View>

        <View className="rounded-2xl bg-slate-100 p-4 gap-3">
          <Text variant="body" weight="semibold">
            Address
          </Text>
          <Text variant="body">
            {[job.address, job.postcode].filter((part) => part.trim().length > 0).join(", ") || "No address on file"}
          </Text>
          {job.address.trim().length > 0 || job.postcode.trim().length > 0 ? (
            <Button testID="job-navigate" title="Navigate" onPress={() => void navigateToAddress()} />
          ) : null}
        </View>

        <View className="rounded-2xl bg-slate-100 p-4 gap-3">
          <View className="flex-row items-center justify-between">
            <Text variant="body" weight="semibold">
              Assigned to
            </Text>
            {/* Team gating: a tenant with one active user (every sole_trader
                plan) has nothing to reassign — the API auto-assigns that user,
                so the Change action only appears once there is real choice. */}
            {members && members.length > 1 && (
              <Pressable
                testID="job-assignee-edit"
                onPress={() => setAssigneePickerOpen((open) => !open)}
              >
                <Text variant="caption" color="primary">
                  {assigneePickerOpen ? "Done" : "Change"}
                </Text>
              </Pressable>
            )}
          </View>
          <Text testID="job-assignee-name" variant="body">
            {savingAssignee ? "Saving…" : assignedTo || "Unassigned"}
          </Text>
          {assigneePickerOpen && members && (
            <View className="flex-row flex-wrap gap-2">
              <Button
                testID="job-assignee-none"
                title="Unassigned"
                size="sm"
                variant={assignedTo === "" ? "primary" : "outline"}
                onPress={() => void handleSelectAssignee(null, "")}
              />
              {members.map((member) => (
                <Button
                  key={member.id}
                  testID={`job-assignee-${member.id}`}
                  title={member.fullName}
                  size="sm"
                  variant={assignedTo === member.fullName ? "primary" : "outline"}
                  onPress={() => void handleSelectAssignee(member.id, member.fullName)}
                />
              ))}
            </View>
          )}
        </View>

        {(photos && photos.length > 0) || onAddPhoto ? (
          <View className="rounded-2xl bg-slate-100 p-4 gap-3">
            <Text variant="body" weight="semibold">
              Photos
            </Text>
            {PHOTO_KIND_ORDER.map((kind) => {
              const group = (photos ?? []).filter((photo) => photo.kind === kind);
              if (group.length === 0) return null;
              return (
                <View key={kind} className="gap-2">
                  <Text variant="caption" color="secondary">
                    {PHOTO_KIND_LABELS[kind]}
                  </Text>
                  <ScrollView horizontal showsHorizontalScrollIndicator={false}>
                    <View className="flex-row gap-2">
                      {group.map((photo, index) => (
                        <AuthenticatedImage
                          key={photo.id}
                          testID={`job-photo-${kind}-${index}`}
                          uri={photo.url}
                          style={{ width: 96, height: 96, borderRadius: 12 }}
                          contentFit="cover"
                          accessibilityLabel={`${PHOTO_KIND_LABELS[kind]} photo ${index + 1}`}
                        />
                      ))}
                    </View>
                  </ScrollView>
                </View>
              );
            })}
            {onAddPhoto && (
              <>
                <View className="flex-row gap-2">
                  {PHOTO_KIND_ORDER.map((kind) => (
                    <Button
                      key={kind}
                      testID={`job-photo-kind-${kind}`}
                      title={PHOTO_KIND_LABELS[kind]}
                      size="sm"
                      variant={photoKind === kind ? "primary" : "outline"}
                      onPress={() => setPhotoKind(kind)}
                    />
                  ))}
                </View>
                <Button
                  testID="job-photo-add"
                  title={addingPhoto ? "Uploading…" : `Add ${photoKind} photo`}
                  variant="outline"
                  size="sm"
                  disabled={addingPhoto}
                  onPress={() => void handleAddPhoto()}
                />
              </>
            )}
            {(onAnalyzeDiagnostics || onAnalyzeTesting) && firstPhotoId && (
              <View className="gap-2">
                <Text variant="caption" color="secondary">
                  AI draft aid — verify every suggestion before acting
                </Text>
                <View className="flex-row gap-2">
                  {onAnalyzeDiagnostics && (
                    <Button
                      testID="job-vision-diagnostics"
                      title={visionMode === "diagnostics" && visionLoading ? "Analysing…" : "Diagnose"}
                      variant="outline"
                      size="sm"
                      disabled={visionLoading}
                      onPress={() => void handleAnalyze("diagnostics")}
                    />
                  )}
                  {onAnalyzeTesting && (
                    <Button
                      testID="job-vision-testing"
                      title={visionMode === "testing" && visionLoading ? "Reading…" : "Read test results"}
                      variant="outline"
                      size="sm"
                      disabled={visionLoading}
                      onPress={() => void handleAnalyze("testing")}
                    />
                  )}
                </View>
                {visionError && (
                  <View testID="job-vision-error" className="rounded-xl bg-amber-50 p-3">
                    <Text variant="caption" color="warning">
                      {visionError}
                    </Text>
                  </View>
                )}
                {!visionLoading && visionResult && (
                  <View testID="job-vision-result" className="rounded-xl border border-warning-200 bg-amber-50 p-3 gap-2">
                    <Text variant="caption" weight="semibold" color="warning">
                      Draft aid — electrician to verify
                    </Text>
                    {"suggestions" in visionResult && visionResult.suggestions.length > 0 && (
                      <View className="gap-1">
                        {visionResult.suggestions.map((s, i) => (
                          <Text key={i} variant="caption" color="secondary">
                            • {s}
                          </Text>
                        ))}
                      </View>
                    )}
                    {"readings" in visionResult && visionResult.readings.length > 0 && (
                      <View className="gap-1">
                        {visionResult.readings.map((r, i) => (
                          <Text key={i} variant="caption" color="secondary">
                            • {r.label}: {r.value} {r.unit}
                          </Text>
                        ))}
                      </View>
                    )}
                    {visionResult.summary ? (
                      <Text variant="caption" color="secondary">
                        {visionResult.summary}
                      </Text>
                    ) : null}
                    {visionResult.safetyNotes ? (
                      <Text variant="caption" color="warning">
                        Safety note: {visionResult.safetyNotes}
                      </Text>
                    ) : null}
                    {visionResult.confidence ? (
                      <Text variant="caption" color="secondary">
                        Confidence: {visionResult.confidence}
                      </Text>
                    ) : null}
                  </View>
                )}
              </View>
            )}
          </View>
        ) : null}

        <View className="rounded-2xl bg-slate-100 p-4 gap-2">
          <Text variant="body" weight="semibold">
            Measurements
          </Text>
          {measurements.length === 0 && (
            <Text testID="job-measurements-empty" variant="caption" color="secondary">
              No measurements recorded yet.
            </Text>
          )}
          {measurements.map((entry, index) => (
            <View key={index} className="flex-row items-center gap-2">
              <TextInput
                testID={`job-measurement-label-${index}`}
                className="h-10 flex-1 rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-900"
                value={entry.label}
                onChangeText={(value) => updateMeasurement(index, "label", value)}
                placeholder="Label (e.g. Cable run)"
              />
              <TextInput
                testID={`job-measurement-value-${index}`}
                className="h-10 flex-1 rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-900"
                value={entry.value}
                onChangeText={(value) => updateMeasurement(index, "value", value)}
                placeholder="Value (e.g. 12 m)"
              />
              <Pressable
                testID={`job-measurement-remove-${index}`}
                accessibilityLabel={`Remove measurement ${index + 1}`}
                onPress={() => removeMeasurement(index)}
              >
                <Text variant="body" weight="semibold" color="primary">
                  ✕
                </Text>
              </Pressable>
            </View>
          ))}
          <Button
            testID="job-measurement-add"
            title="+ Add measurement"
            variant="outline"
            size="sm"
            onPress={() => {
              setMeasurements((prev) => [...prev, { label: "", value: "" }]);
              setMeasurementsDirty(true);
            }}
          />
          {onUpdateJob && measurementsDirty && (
            <Button
              testID="job-measurements-save"
              title={savingMeasurements ? "Saving…" : "Save measurements"}
              size="sm"
              disabled={savingMeasurements}
              onPress={() => void handleSaveMeasurements()}
            />
          )}
        </View>

        <View className="rounded-2xl bg-slate-100 p-4 gap-2">
          <Text variant="body" weight="semibold">
            Notes
          </Text>
          <TextInput
            testID="job-notes-input"
            className="min-h-20 rounded-xl border border-slate-200 bg-white p-3 text-base text-slate-900"
            value={notes}
            onChangeText={(value) => {
              setNotes(value);
              setNotesDirty(true);
            }}
            placeholder="Access details, AI assumptions, customer requests…"
            multiline
            textAlignVertical="top"
          />
          {onUpdateJob && notesDirty && (
            <Button
              testID="job-notes-save"
              title={savingNotes ? "Saving…" : "Save notes"}
              size="sm"
              disabled={savingNotes}
              onPress={() => void handleSaveNotes()}
            />
          )}
        </View>

        {(onCreateCertificate || onManageCosts) && (
          <View className="rounded-2xl bg-slate-100 p-4 gap-3">
            <Text variant="body" weight="semibold">
              Tool Kit
            </Text>
            <Button
              testID="job-tool-kit-button"
              title="Open tool kit"
              variant="outline"
              onPress={() => setToolKitOpen(true)}
            />
          </View>
        )}
        <ToolKitMenu
          visible={toolKitOpen}
          onClose={() => setToolKitOpen(false)}
          jobStatus={status}
          onEicr={onCreateCertificate}
          onCosts={onManageCosts}
        />

        {status === "completed" && (
          <>
            {existingInvoiceId ? (
              <View className="rounded-2xl bg-slate-100 p-4 gap-2">
                <Text variant="body" weight="semibold">
                  Invoice
                </Text>
                <Text variant="caption" color="secondary">
                  An invoice already exists for this job's quote.
                </Text>
              </View>
            ) : (
            <View className="rounded-2xl bg-slate-100 p-4 gap-3">
              <View className="flex-row items-center justify-between">
                <Text variant="body" weight="semibold">
                  Invoice items
                </Text>
                <Text variant="caption" color="secondary">
                  {hasQuote ? "from approved quote" : "no quote attached"}
                </Text>
              </View>
              {hasQuote ? (
                <>
                  <Text variant="caption" color="secondary">
                    The quote's lines prefill the invoice — you can review and edit them on the
                    next screen before sending.
                  </Text>
                  {(sourceQuote?.lineItems ?? []).map((li, index) => (
                    <View key={li.id ?? index} className="flex-row justify-between gap-2">
                      <Text variant="caption" className="flex-1">
                        {li.description}
                      </Text>
                      <Text variant="caption" color="secondary">
                        {parseFloat(li.quantity) || 0} ×{" "}
                        {formatMoneyGBP(parseFloat(li.unitPrice) || 0)}
                      </Text>
                    </View>
                  ))}
                  {sourceQuote && (
                    <>
                      <View className="my-1 h-px bg-slate-200" />
                      <View className="flex-row justify-between">
                        <Text variant="caption" color="secondary">
                          Subtotal
                        </Text>
                        <Text variant="caption" color="secondary">
                          {formatMoneyGBP(parseFloat(sourceQuote.subtotal) || 0)}
                        </Text>
                      </View>
                      <View className="flex-row justify-between">
                        <Text variant="caption" color="secondary">
                          VAT
                        </Text>
                        <Text variant="caption" color="secondary">
                          {formatMoneyGBP(parseFloat(sourceQuote.vatAmount) || 0)}
                        </Text>
                      </View>
                      <View className="flex-row justify-between">
                        <Text variant="body" weight="bold">
                          Total
                        </Text>
                        <Text variant="title" weight="bold" color="primary">
                          {formatMoneyGBP(parseFloat(sourceQuote.total) || 0)}
                        </Text>
                      </View>
                    </>
                  )}
                </>
              ) : (
                <>
              <Text variant="caption" color="secondary">
                This job has no quote attached — add the job's line items below, or build the
                invoice with AI.
              </Text>
              {items.map((item) => (
                <View key={item.id} className="gap-2">
                  <TextInput
                    testID={`job-invoice-description-${item.id}`}
                    className="h-10 rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-900"
                    value={item.description}
                    onChangeText={(value) => updateItem(item.id, "description", value)}
                    placeholder="Description"
                  />
                  <TextInput
                    testID={`job-invoice-amount-${item.id}`}
                    className="h-10 rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-900"
                    value={item.amount.toString()}
                    onChangeText={(value) => updateItem(item.id, "amount", value)}
                    placeholder="Amount"
                    keyboardType="decimal-pad"
                  />
                </View>
              ))}

              <Button
                testID="job-add-variation"
                title="+ Add line item"
                variant="outline"
                size="sm"
                onPress={addLineItem}
              />

              <View className="my-1 h-px bg-slate-200" />
              <View className="flex-row justify-between">
                <Text variant="caption" color="secondary">
                  Subtotal
                </Text>
                <Text variant="caption" color="secondary">
                  £{totals.subtotal.toFixed(2)}
                </Text>
              </View>
              <View className="flex-row justify-between">
                <Text variant="caption" color="secondary">
                  VAT ({((vatRate ?? 0.2) * 100).toFixed(0)}%)
                </Text>
                <Text variant="caption" color="secondary">
                  £{totals.vat.toFixed(2)}
                </Text>
              </View>
              {totals.uplift > 0.004 && (
                <View className="flex-row justify-between">
                  <Text variant="caption" color="secondary">
                    Rounded up
                  </Text>
                  <Text variant="caption" color="secondary">
                    +£{totals.uplift.toFixed(2)}
                  </Text>
                </View>
              )}
              <View className="flex-row justify-between">
                <Text variant="body" weight="bold">
                  Total
                </Text>
                <Text variant="title" weight="bold" color="primary">
                  £{totals.total.toFixed(2)}
                </Text>
              </View>
                </>
              )}
            </View>
            )}
          </>
        )}
      </ScrollView>

      <View className="border-t border-slate-200 bg-white pt-4 pb-2 gap-3">
        {status === "draft" && onConfirmDraft && (
          <Button
            testID="job-confirm-draft"
            title={confirmingDraft ? "Confirming…" : "Confirm & schedule"}
            disabled={confirmingDraft}
            onPress={() => void handleConfirmDraft()}
          />
        )}
        {status === "confirmed" && (
          <Button
            testID="job-start"
            title={busy ? "Starting…" : "Start job"}
            disabled={busy}
            onPress={handleStart}
          />
        )}
        {status === "in_progress" && (
          <Button
            testID="job-complete"
            title={busy ? "Updating…" : "Mark complete"}
            disabled={busy}
            onPress={handleComplete}
          />
        )}
        {status === "completed" && (
          <>
            {existingInvoiceId ? (
              <Button
                testID="job-view-invoice"
                title="View invoice"
                variant="outline"
                onPress={onViewInvoice}
              />
            ) : (
              <>
                {!hasQuote && onCreateInvoiceAi && (
                  <Button
                    testID="job-create-invoice-ai"
                    title="Create invoice with AI"
                    onPress={onCreateInvoiceAi}
                  />
                )}
                <Button
                  testID="job-create-invoice"
                  title={
                    hasQuote
                      ? "Create invoice"
                      : submitting
                        ? "Creating invoice…"
                        : `Create & send invoice · £${totals.total.toFixed(2)}`
                  }
                  variant={!hasQuote && onCreateInvoiceAi ? "outline" : "primary"}
                  disabled={submitting}
                  onPress={handleSubmitInvoice}
                />
              </>
            )}
            <Button title="Close" variant="outline" onPress={onExitToDashboard} />
          </>
        )}
        {status === "cancelled" && (
          <Button title="Re-open" variant="outline" onPress={() => setStatus("confirmed")} />
        )}
      </View>
      </KeyboardAvoidingView>

      {Platform.OS === "web" ? (
        <Modal
          visible={showSchedModal}
          transparent
          animationType="fade"
          onRequestClose={() => setShowSchedModal(false)}
        >
          <Pressable
            className="flex-1 justify-center bg-black/40 p-4"
            onPress={() => setShowSchedModal(false)}
          >
            <Pressable className="gap-3 self-center rounded-3xl bg-white p-4" onPress={() => {}}>
              <Text variant="body" weight="semibold">
                {scheduledStart ? "Reschedule job" : "Schedule job"}
              </Text>
              <FormField
                testID="job-schedule-date"
                label="Date"
                value={schedDate}
                onChangeText={setSchedDate}
                placeholder="DD-MM-YYYY"
                autoCapitalize="none"
                maxLength={10}
              />
              <FormField
                testID="job-schedule-time"
                label="Start time"
                value={schedTime}
                onChangeText={setSchedTime}
                placeholder="HH:MM"
                autoCapitalize="none"
                maxLength={5}
              />
              <Button
                testID="job-schedule-save"
                title={savingSchedule ? "Saving…" : "Save"}
                disabled={savingSchedule}
                onPress={() => void saveSchedule(schedDate.trim(), schedTime.trim())}
              />
            </Pressable>
          </Pressable>
        </Modal>
      ) : (
        <>
          <Modal
            visible={showSchedDatePicker}
            transparent
            animationType="slide"
            onRequestClose={() => setShowSchedDatePicker(false)}
          >
            <Pressable
              className="flex-1 justify-end bg-black/40"
              onPress={() => setShowSchedDatePicker(false)}
            >
              <Pressable className="rounded-t-3xl bg-white pb-8" onPress={() => {}}>
                <View className="flex-row items-center justify-between px-4 py-3">
                  <Text variant="body" weight="semibold">
                    Job date
                  </Text>
                  <Pressable
                    testID="job-schedule-date-done"
                    onPress={() => {
                      setShowSchedDatePicker(false);
                      setShowSchedTimePicker(true);
                    }}
                  >
                    <Text variant="body" weight="semibold" color="primary">
                      Done
                    </Text>
                  </Pressable>
                </View>
                <DateTimePicker
                  value={pendingSchedDate}
                  mode="date"
                  display="spinner"
                  onChange={onSchedPickerValueChange}
                />
              </Pressable>
            </Pressable>
          </Modal>

          <Modal
            visible={showSchedTimePicker}
            transparent
            animationType="slide"
            onRequestClose={() => setShowSchedTimePicker(false)}
          >
            <Pressable
              className="flex-1 justify-end bg-black/40"
              onPress={() => setShowSchedTimePicker(false)}
            >
              <Pressable className="rounded-t-3xl bg-white pb-8" onPress={() => {}}>
                <View className="flex-row items-center justify-between px-4 py-3">
                  <Text variant="body" weight="semibold">
                    Start time
                  </Text>
                  <Pressable
                    testID="job-schedule-time-done"
                    onPress={() => {
                      setShowSchedTimePicker(false);
                      void saveSchedule(toLocalIsoDate(pendingSchedDate), toHHMM(pendingSchedDate));
                    }}
                  >
                    <Text variant="body" weight="semibold" color="primary">
                      Done
                    </Text>
                  </Pressable>
                </View>
                <DateTimePicker
                  value={pendingSchedDate}
                  mode="time"
                  display="spinner"
                  onChange={onSchedPickerValueChange}
                />
              </Pressable>
            </Pressable>
          </Modal>
        </>
      )}
    </Screen>
  );
}
