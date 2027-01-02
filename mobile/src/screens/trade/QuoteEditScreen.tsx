import { useEffect, useMemo, useRef, useState } from "react";
import { Alert, Animated, ActionSheetIOS, KeyboardAvoidingView, Platform, Pressable, ScrollView, Share, StyleProp, TextInput, View, ViewStyle } from "react-native";
import { useQueryClient } from "@tanstack/react-query";
import { useRouter } from "expo-router";
import { Button } from "../../components/ui/Button";
import { AiProcessingNotice } from "../../components/ui/AiProcessingNotice";
import { HomeownerMessagingNotice } from "../../components/ui/HomeownerMessagingNotice";
import { Header } from "../../components/ui/Header";
import { Icon } from "../../components/ui/Icon";
import { IconButton } from "../../components/ui/IconButton";
import { Screen } from "../../components/ui/Screen";
import { SelectableChip } from "../../components/ui/SelectableChip";
import { Text } from "../../components/ui/Text";
import { VoiceInputButton } from "../../components/ui/VoiceInputButton";
import { ContactCustomerCard } from "../../components/trade/ContactCustomerCard";
import { Lead, Quote, QuoteLineItem } from "../../types";
import { downloadQuotePdf, updateQuote, useRateQuoteRefinement, useRefineQuote, useSendQuote, useUnlockQuote, useUpdateQuote } from "../../api/quotes";
import { useQuoteRoundingIncrement } from "../../api/businesses";
import { useLead } from "../../api/quoteRequests";
import { startDirectThread } from "../../api/communications";
import { ApiError, NetworkError, safeLlmErrorMessage } from "../../lib/apiClient";
import { formatMoneyGBP, roundUpToIncrement } from "../../lib/format";

const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

/** Debounce window for line-item auto-save. */
const AUTOSAVE_DELAY_MS = 1500;

function buildItems(seed: Quote | undefined): QuoteLineItem[] {
  return (
    seed?.lineItems ?? [
      {
        id: Date.now().toString(),
        kind: "labour",
        description: "",
        qty: "1",
        unit: "item",
        unitPrice: "0.00",
        aiGenerated: false,
      },
    ]
  );
}

/** Pulsing slate-200 block used by the refine skeleton placeholder. */
function PulseBlock({ style }: { style?: StyleProp<ViewStyle> }) {
  const opacity = useRef(new Animated.Value(1)).current;
  useEffect(() => {
    const loop = Animated.loop(
      Animated.sequence([
        Animated.timing(opacity, { toValue: 0.4, duration: 700, useNativeDriver: true }),
        Animated.timing(opacity, { toValue: 1, duration: 700, useNativeDriver: true }),
      ])
    );
    loop.start();
    return () => loop.stop();
  }, [opacity]);
  return (
    <Animated.View
      style={[{ backgroundColor: "#E2E8F0", borderRadius: 8 }, style, { opacity }]}
    />
  );
}

/** Skeleton rows shown in place of the line items while an AI refine runs. */
function RefineSkeleton() {
  // Refine is a live LLM round-trip: when it runs long, say so explicitly so
  // the screen reads as "working" rather than hung.
  const [isSlow, setIsSlow] = useState(false);
  useEffect(() => {
    const timer = setTimeout(() => setIsSlow(true), 30_000);
    return () => clearTimeout(timer);
  }, []);
  return (
    <View testID="refine-skeleton" className="gap-3">
      <View
        testID="refine-banner"
        className="rounded-xl border border-primary-100 bg-primary-50 p-3"
      >
        <Text variant="caption" color="secondary" align="center">
          {isSlow
            ? "Still working — the AI service is slow right now. This can take up to a couple of minutes."
            : "Regenerating… You can leave this page — you'll get a notification when the quote is ready."}
        </Text>
      </View>

      <PulseBlock style={{ height: 56 }} />

      {/* Assumptions / AI details placeholder */}
      <View className="rounded-xl bg-slate-100 p-3 gap-2">
        <PulseBlock style={{ height: 10, width: "78%" }} />
        <PulseBlock style={{ height: 10, width: "64%" }} />
        <PulseBlock style={{ height: 10, width: "71%" }} />
      </View>

      {[0, 1, 2].map((row) => (
        <View
          key={row}
          className="rounded-2xl border border-slate-200 bg-white p-3 gap-2"
        >
          <PulseBlock style={{ height: 12, width: "30%" }} />
          <PulseBlock style={{ height: 40 }} />
          <View className="flex-row gap-2">
            <PulseBlock style={{ height: 36, flex: 1 }} />
            <PulseBlock style={{ height: 36, flex: 1 }} />
            <PulseBlock style={{ height: 36, flex: 1.5 }} />
          </View>
        </View>
      ))}
    </View>
  );
}

export type QuoteEditScreenProps = {
  lead?: Lead;
  seed?: Quote;
  onClose: () => void;
  /** Connected mode: convert an approved/sent quote into an invoice. */
  onConvertToInvoice?: () => Promise<void>;
  /** Connected mode: convert an accepted quote into a scheduled job. */
  onConvertToJob?: () => Promise<void>;
  /** Id of the job already created from this quote, when one exists. */
  existingJobId?: string | null;
  /** True when the existing job is the tentative draft hold created at quote
   * acceptance — convert-to-job adopts and confirms it in place, so the
   * convert affordance stays offered (as "Confirm booking") for drafts. */
  existingJobIsDraft?: boolean;
  /** True after convert-to-job 409'd without a resolvable job (legacy quote). */
  jobConvertFailed?: boolean;
  /** True once a sent/paid invoice exists for this quote: edit + refine lock. */
  invoicedReadOnly?: boolean;
};

export function QuoteEditScreen({
  lead,
  seed,
  onClose,
  onConvertToInvoice,
  onConvertToJob,
  existingJobId,
  existingJobIsDraft,
  jobConvertFailed,
  invoicedReadOnly,
}: QuoteEditScreenProps) {
  const router = useRouter();
  const seedQuote = seed;
  const resolvedLead = lead;

  const sendQuoteMutation = useSendQuote();
  const updateQuoteMutation = useUpdateQuote();
  const [items, setItems] = useState<QuoteLineItem[]>(() => buildItems(seedQuote));
  const [converting, setConverting] = useState(false);
  const refineQuoteMutation = useRefineQuote();
  const [refineInstructions, setRefineInstructions] = useState("");
  const [refineError, setRefineError] = useState<string | null>(null);
  // Post-refine feedback: amends summary + refreshed confidence from the
  // refine response, plus the electrician's thumbs up/down (recorded via
  // POST /quotes/{id}/refine-rating). Dismissable; reappears after each refine.
  const rateRefinementMutation = useRateQuoteRefinement();
  const [refineOutcome, setRefineOutcome] = useState<{
    summary: string | null;
    confidence: number | null;
  } | null>(null);
  const [refineRating, setRefineRating] = useState<"up" | "down" | null>(null);
  const [refineRatingDismissed, setRefineRatingDismissed] = useState(false);
  const [sharing, setSharing] = useState(false);
  const [shareError, setShareError] = useState<string | null>(null);
  // AI assumptions/warnings and the secondary action buttons both start
  // collapsed so the quote itself fills the screen (issue #221).
  const [aiDetailsExpanded, setAiDetailsExpanded] = useState(false);
  const [actionsExpanded, setActionsExpanded] = useState(false);

  const isRealQuote = !!seedQuote && UUID_RE.test(seedQuote.id);
  // Lock on send (John, 2 Jan 2027): sent/accepted quotes are read-only
  // until explicitly unlocked; the server enforces it (409 quote_locked).
  // A sent/paid invoice locks permanently (409 quote_invoiced).
  const unlockQuoteMutation = useUnlockQuote();
  const [unlockedLocally, setUnlockedLocally] = useState(false);
  const locked = !!seedQuote?.locked && !unlockedLocally;
  const readOnly = !!invoicedReadOnly || locked;
  const handleUnlock = async () => {
    if (!seedQuote) return;
    try {
      await unlockQuoteMutation.mutateAsync(seedQuote.id);
      setUnlockedLocally(true);
    } catch (err) {
      Alert.alert(
        "Couldn't unlock quote",
        err instanceof ApiError ? err.detail : "Please try again."
      );
    }
  };

  // --- Debounced auto-save of line-item edits (real backend quotes only) ---
  const queryClient = useQueryClient();
  const [saveState, setSaveState] = useState<"idle" | "saving" | "saved" | "error">("idle");
  const [saveErrorMessage, setSaveErrorMessage] = useState<string | null>(null);
  // Snapshot of what the backend last saw. Null until the initial seed has
  // been recorded so mount never triggers a save.
  const lastSavedRef = useRef<QuoteLineItem[] | null>(null);
  // Next payload to persist: line items plus the VAT rate in effect when the
  // edit was made, so a VAT toggle queued mid-debounce is never lost.
  const pendingSaveRef = useRef<{ items: QuoteLineItem[]; vatRate: number } | null>(null);
  // Serialises saves so an auto-save never overlaps one already in flight.
  const saveChainRef = useRef<Promise<void>>(Promise.resolve());

  // The tenant's registered rate, as captured on the quote at creation. A
  // per-quote override may only lower/remove VAT (0), never raise it.
  const tenantVatRate = seedQuote?.vatRate ?? 0.2;
  const [vatRate, setVatRate] = useState(tenantVatRate);
  // Show the VAT selector whenever the tenant is VAT-registered (either the
  // quote still carries the tenant rate, or it was previously zero-rated and
  // can be restored).
  const isVatRegistered = tenantVatRate > 0 || vatRate > 0;

  const runPendingSave = () => {
    if (!seedQuote || !isRealQuote || readOnly) return;
    saveChainRef.current = saveChainRef.current.then(async () => {
      // Another edit may have queued a newer snapshot while we waited.
      const current = pendingSaveRef.current;
      if (!current) return;
      setSaveState("saving");
      try {
        await updateQuote(seedQuote.id, current.items, current.vatRate);
        lastSavedRef.current = current.items;
        pendingSaveRef.current = null;
        setSaveErrorMessage(null);
        setSaveState("saved");
        queryClient.invalidateQueries({ queryKey: ["quotes"] });
        queryClient.invalidateQueries({ queryKey: ["quote", seedQuote.id] });
      } catch (err) {
        setSaveErrorMessage(
          err instanceof ApiError
            ? err.detail
            : err instanceof NetworkError
              ? "Couldn't reach the server. Please check your connection and retry."
              : "Couldn't save your changes."
        );
        setSaveState("error");
      }
    });
  };

  useEffect(() => {
    if (!isRealQuote || readOnly) return;
    if (!lastSavedRef.current) {
      lastSavedRef.current = items;
      return;
    }
    if (items === lastSavedRef.current) return;
    pendingSaveRef.current = { items, vatRate };
    const timer = setTimeout(runPendingSave, AUTOSAVE_DELAY_MS);
    return () => clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [items, vatRate, isRealQuote]);

  /**
   * Switch between the tenant's registered rate and zero-rating (issue #110 —
   * fulfils the onboarding TaxVatStep "you'll confirm per quote" promise).
   * Persists immediately: a VAT toggle is a deliberate edit, not a keystroke,
   * so it must not wait for the line-item debounce.
   */
  const applyVatRate = (next: number) => {
    if (next === vatRate) return;
    setVatRate(next);
    if (!isRealQuote || readOnly) return;
    pendingSaveRef.current = { items, vatRate: next };
    runPendingSave();
  };

  /** Persist the current line items; cancels any queued auto-save of older edits. */
  const saveNow = async (): Promise<void> => {
    if (!isRealQuote) return;
    setSaveState("saving");
    pendingSaveRef.current = { items, vatRate };
    try {
      await updateQuoteMutation.mutateAsync({
        id: seedQuote.id,
        lineItems: items,
        vatRate,
      });
      // The manual save just persisted the current items — cancel any queued
      // auto-save of an older snapshot so it can't overwrite this write.
      pendingSaveRef.current = null;
      lastSavedRef.current = items;
      setSaveErrorMessage(null);
      setSaveState("saved");
    } catch (err) {
      setSaveErrorMessage(
        err instanceof ApiError
          ? err.detail
          : err instanceof NetworkError
            ? "Couldn't reach the server. Please check your connection and retry."
            : "Couldn't save your changes."
      );
      setSaveState("error");
      throw err;
    }
  };

  const handleSave = async () => {
    try {
      await saveNow();
      onClose();
    } catch (err) {
      Alert.alert("Couldn't save quote", err instanceof ApiError ? err.detail : "Please try again.");
    }
  };

  const doSend = async () => {
    if (!isRealQuote) return;
    try {
      // Sending always includes the latest edits.
      await saveNow();
      await sendQuoteMutation.mutateAsync(seedQuote.id);
      onClose();
    } catch (err) {
      Alert.alert("Couldn't send quote", err instanceof ApiError ? err.detail : "Please try again.");
    }
  };

  const handleSend = () => {
    // Alert.alert is a native-only API; on web the explicit button tap is the
    // confirmation (keeps the e2e flow working).
    if (Platform.OS === "web") {
      void doSend();
      return;
    }
    Alert.alert("Send quote?", `Send this quote to ${customerName}?`, [
      { text: "Cancel", style: "cancel" },
      { text: "Send", onPress: () => void doSend() },
    ]);
  };

  const handleConvertToInvoice = async () => {
    if (!onConvertToInvoice) return;
    setConverting(true);
    try {
      await onConvertToInvoice();
    } finally {
      setConverting(false);
    }
  };

  const handleConvertToJob = async () => {
    if (!onConvertToJob) return;
    setConverting(true);
    try {
      await onConvertToJob();
    } finally {
      setConverting(false);
    }
  };

  const handleShare = async () => {
    if (!seedQuote) return;
    setSharing(true);
    setShareError(null);
    try {
      const pdfUri = await downloadQuotePdf(seedQuote.id);
      const total = formatMoneyGBP(totals.total);
      await Share.share({
        url: pdfUri,
        title: `Quote: ${seedQuote.title}`,
        message: `Quote for ${seedQuote.title} — ${total}${vatRate > 0 ? " inc VAT" : ""}`,
      });
    } catch (err) {
      setShareError(err instanceof Error ? err.message : "Couldn't share this quote.");
    } finally {
      setSharing(false);
    }
  };

  // iOS: one "Convert to…" button opens an ActionSheet; Job navigates to the
  // prefilled new-job page, Invoice converts in place. A draft hold (created
  // at acceptance) is confirmed in place instead — convert-to-job adopts it.
  const handleConvertSheet = () => {
    if (!seedQuote) return;
    const actions: { label: string; run: () => void }[] = [];
    if (canCreateJobFromQuote) {
      actions.push(
        existingJobIsDraft
          ? { label: "Confirm booking", run: () => void handleConvertToJob() }
          : {
              label: "Job",
              run: () =>
                router.push({ pathname: "/(trade)/job/new", params: { quoteId: seedQuote.id } }),
            }
      );
    }
    if (showConvertToInvoice) {
      actions.push({ label: "Invoice", run: () => void handleConvertToInvoice() });
    }
    ActionSheetIOS.showActionSheetWithOptions(
      {
        title: "Convert to…",
        options: ["Cancel", ...actions.map((a) => a.label)],
        cancelButtonIndex: 0,
      },
      (index) => {
        if (index > 0) actions[index - 1].run();
      }
    );
  };

  const handleRefine = async () => {
    if (!seedQuote) return;
    setRefineError(null);
    try {
      const updated = await refineQuoteMutation.mutateAsync({
        id: seedQuote.id,
        instructions: refineInstructions.trim(),
      });
      // mapQuote carries the refined line items plus the refreshed AI metadata
      // (aiConfidence, aiRefineSummary) — apply both so the review UI and the
      // feedback card reflect what the server actually stored.
      setItems(updated.lineItems);
      setRefineOutcome({
        summary: updated.aiRefineSummary ?? null,
        confidence: updated.aiConfidence ?? null,
      });
      setRefineRating(null);
      setRefineRatingDismissed(false);
      setRefineInstructions("");
    } catch (err) {
      const message =
        err instanceof NetworkError
          ? "Refining took too long or the connection dropped. Your quote is unchanged — please try again."
          : err instanceof ApiError
            ? safeLlmErrorMessage(
                err,
                "Couldn't refine the quote. Your existing quote is unchanged — please try again."
              )
            : "Couldn't refine the quote. Please try again.";
      setRefineError(message);
    }
  };

  const handleRefineRating = async (rating: "up" | "down") => {
    if (!seedQuote) return;
    // Optimistic: a failed POST reverts so the electrician can retry.
    setRefineRating(rating);
    try {
      await rateRefinementMutation.mutateAsync({ id: seedQuote.id, rating });
    } catch {
      setRefineRating(null);
    }
  };

  // The backend re-applies the tenant's rounding increment on every save, so
  // the preview must round the same way or it disagrees with the stored total.
  const roundingIncrement = useQuoteRoundingIncrement();
  const totals = useMemo(() => {
    const subtotal = items.reduce((sum, item) => {
      const qty = parseFloat(item.qty) || 0;
      const price = parseFloat(item.unitPrice) || 0;
      return sum + qty * price;
    }, 0);
    const vat = subtotal * vatRate;
    const rawTotal = subtotal + vat;
    const total = roundUpToIncrement(rawTotal, roundingIncrement);
    return { subtotal, vat, uplift: total - rawTotal, total };
  }, [items, vatRate, roundingIncrement]);

  const updateItem = (id: string, field: keyof QuoteLineItem, value: string) => {
    // Editing a line makes it manual: clear the AI flag so a later refine
    // preserves it instead of regenerating over the edit.
    setItems((prev) =>
      prev.map((item) => (item.id === id ? { ...item, [field]: value, aiGenerated: false } : item))
    );
  };

  const addLine = () => {
    setItems((prev) => [
      ...prev,
      { id: Date.now().toString(), kind: "labour", description: "", qty: "1", unit: "item", unitPrice: "0.00", aiGenerated: false },
    ]);
  };

  const removeItem = (id: string) => {
    setItems((prev) => prev.filter((item) => item.id !== id));
  };

  const title = resolvedLead?.title ?? seedQuote?.title ?? "Review quote";
  const postcode = resolvedLead?.postcode ?? seedQuote?.postcode ?? "—";
  const customerName = resolvedLead?.customerName ?? seedQuote?.customerName ?? "Customer";
  const confidence = seedQuote?.aiConfidence ?? null;

  const aiWarnings = seedQuote?.aiWarnings ?? [];
  const aiAssumptions = seedQuote?.aiAssumptions ?? [];
  const aiNotes = seedQuote?.aiNotes ?? null;
  const isCatalogueMiss =
    seedQuote?.retrievalStatus === "no_index" || seedQuote?.retrievalStatus === "skipped_no_key";
  const showAiDetails =
    aiWarnings.length > 0 || aiAssumptions.length > 0 || aiNotes != null || isCatalogueMiss;

  const isSent = seedQuote?.status === "sent";
  const isAccepted = seedQuote?.status === "accepted";
  // Terminal statuses never offer convert actions — the quote's journey is over.
  const isTerminal =
    seedQuote?.status === "rejected" ||
    seedQuote?.status === "invoiced" ||
    seedQuote?.status === "cancelled";
  const acceptedDates = seedQuote?.acceptedDates ?? [];
  // Convert-to-invoice stays reachable for quotes that predate the
  // quote → job → invoice flow (sent quotes, or accepted quotes whose
  // convert-to-job hit a 409 without a resolvable job).
  const showConvertToInvoice =
    !!onConvertToInvoice &&
    !isTerminal &&
    seedQuote?.status !== "draft" &&
    !existingJobId &&
    (!isAccepted || !!jobConvertFailed);
  // An acceptance-time draft hold never suppresses convert-to-job: the
  // endpoint adopts and confirms the draft in place (DEFECT-005). Only a real
  // (non-draft) existing job hides it.
  const showConvertToJob =
    !!onConvertToJob &&
    !isTerminal &&
    isAccepted &&
    (!existingJobId || !!existingJobIsDraft) &&
    !jobConvertFailed;
  // The iOS sheet's Job option routes to the prefilled job-create page, which
  // marks off-app-agreed sent quotes as accepted during conversion — so it can
  // be offered for sent quotes too. The web convert-to-job button converts in
  // place and stays approved-only. Draft holds take the same in-place confirm
  // on both platforms.
  const canCreateJobFromQuote =
    !!onConvertToJob &&
    !isTerminal &&
    (isAccepted || isSent) &&
    (!existingJobId || !!existingJobIsDraft) &&
    !jobConvertFailed;

  // Collapsed AI details badge: one per rendered line.
  const aiDetailCount =
    aiWarnings.length +
    aiAssumptions.length +
    (isCatalogueMiss ? 1 : 0) +
    (aiNotes != null ? 1 : 0);

  // Bottom bar: a single primary action (Send for drafts, Save once sent) with
  // everything else behind a "More actions" disclosure, so the button cluster
  // no longer fills half the screen — or covers it with the keyboard open.
  const showSendPrimary = !readOnly && !isSent;
  const showSavePrimary = !readOnly && isSent;
  const showSaveSecondary = !readOnly && !isSent;
  const hasConvertActions =
    Platform.OS === "web"
      ? showConvertToJob || showConvertToInvoice
      : canCreateJobFromQuote || showConvertToInvoice;
  const secondaryActionCount =
    (showSaveSecondary ? 1 : 0) + 1 + (existingJobId ? 1 : 0) + (hasConvertActions ? 1 : 0) + 1;
  const hasPrimaryAction = showSendPrimary || showSavePrimary;
  const showMoreToggle = hasPrimaryAction || secondaryActionCount > 1;
  const secondaryActionsVisible = actionsExpanded || !showMoreToggle;

  const quoteRequestId = seedQuote?.quoteRequestId ?? resolvedLead?.id;
  const isRefining = refineQuoteMutation.isPending;

  // Reachability for the chat entry point below: the lead prop (quote-intake
  // flow) or the source quote request (quote detail flow). Only an explicit
  // `false` gates chat — older backends omit the field.
  const { lead: fetchedLead } = useLead(resolvedLead ? undefined : quoteRequestId);
  const chatLead = resolvedLead ?? fetchedLead;
  const chatUnavailable = chatLead?.customerReachable === false;

  // C7: "Request more info" opens the chat with the customer. Quotes without a
  // linked thread (legacy/lead-less quotes) find-or-create one via the CRM
  // contact; only contacts with no app account stay disabled.
  const customerContactId = seedQuote?.customerId;
  const canMessageCustomer = Boolean(quoteRequestId || customerContactId);
  const openCustomerChat = async () => {
    try {
      const threadId =
        quoteRequestId ??
        (customerContactId ? (await startDirectThread(customerContactId)).quoteRequestId : null);
      if (threadId) {
        router.push({ pathname: "/(trade)/messages", params: { quoteRequestId: threadId } });
      }
    } catch (err) {
      Alert.alert(
        "Couldn't open the chat",
        err instanceof ApiError ? err.detail : "Please try again."
      );
    }
  };

  return (
    <Screen>
      <Header testID="quote-edit-back" title="Review quote" onBack={onClose} />

      <KeyboardAvoidingView
        style={{ flex: 1 }}
        behavior={Platform.OS === "ios" ? "padding" : undefined}
      >
      <ScrollView
        className="flex-1"
        style={{ minHeight: 0 }}
        contentContainerClassName="gap-3 pb-4"
        keyboardShouldPersistTaps="handled"
      >
        <View className="rounded-xl bg-slate-100 p-3 gap-1">
          <Text variant="body" weight="semibold">
            {title}
          </Text>
          <Text variant="caption" color="secondary">
            {customerName} · {postcode}
          </Text>
          {seedQuote?.status && (
            <View className="self-start rounded-md bg-slate-200 px-2 py-1 mt-1">
              <Text testID="quote-status" variant="caption" weight="semibold" color="secondary">
                {seedQuote.status.toUpperCase()}
                {locked ? " · LOCKED" : ""}
              </Text>
            </View>
          )}
          {confidence != null && (
            <View className="self-start rounded-md bg-accent-100 px-2 py-1 mt-1">
              <Text variant="caption" color="secondary">
                AI confidence {Math.round(confidence * 100)}%
              </Text>
            </View>
          )}
        </View>

        {readOnly && (
          <View
            testID="quote-invoiced-readonly"
            className="rounded-xl border border-slate-200 bg-slate-100 p-3"
          >
            <Text variant="caption" color="secondary" align="center">
              Invoiced — read-only. The invoice has been sent, so this quote can no longer be edited.
            </Text>
          </View>
        )}

        {locked && !invoicedReadOnly && (
          <View
            testID="quote-locked"
            className="rounded-xl border border-slate-200 bg-slate-100 p-3 gap-2"
          >
            <Text variant="caption" color="secondary" align="center">
              This quote has been {seedQuote?.status === "accepted" ? "accepted" : "sent"} and is
              locked. Unlock it to make changes — sending again re-locks it.
            </Text>
            <Button
              testID="quote-unlock"
              title={unlockQuoteMutation.isPending ? "Unlocking…" : "Unlock quote"}
              variant="outline"
              disabled={unlockQuoteMutation.isPending || !isRealQuote}
              onPress={() => void handleUnlock()}
            />
          </View>
        )}

        {acceptedDates.length > 0 && (
          <View
            testID="quote-accepted-dates"
            className="rounded-xl border border-success-100 bg-success-50 p-3 gap-1"
          >
            <Text variant="caption" weight="semibold" color="secondary">
              Customer's confirmed dates
            </Text>
            <Text variant="caption" color="secondary">
              {acceptedDates.join(", ")}
            </Text>
          </View>
        )}

        {isRefining ? (
          <RefineSkeleton />
        ) : (
          <>
        {showAiDetails && (
          <View className="rounded-xl bg-amber-50 p-3 gap-2">
            <Pressable
              testID="quote-ai-details-toggle"
              accessibilityRole="button"
              accessibilityLabel="AI assumptions and notes"
              onPress={() => setAiDetailsExpanded((prev) => !prev)}
            >
              <View className="flex-row items-center justify-between">
                <View className="flex-row items-center gap-2">
                  <Text variant="caption" weight="semibold" color="secondary">
                    AI assumptions & notes
                  </Text>
                  <View className="rounded-full bg-amber-100 px-2 py-0.5">
                    <Text testID="quote-ai-details-count" variant="label" color="secondary">
                      {aiDetailCount}
                    </Text>
                  </View>
                </View>
                <Icon
                  name={aiDetailsExpanded ? "chevron-up" : "chevron-down"}
                  size={16}
                  color="#B45309"
                />
              </View>
            </Pressable>
            {aiDetailsExpanded && (
              <View className="gap-2">
                {aiWarnings.map((warning) => (
                  <Text key={warning} variant="caption" color="warning">
                    • {warning}
                  </Text>
                ))}
                {aiAssumptions.map((assumption) => (
                  <Text key={assumption} variant="caption" color="secondary">
                    • Assumed: {assumption}
                  </Text>
                ))}
                {isCatalogueMiss && (
                  <Text variant="caption" color="warning">
                    Priced from AI knowledge — no catalogue match
                  </Text>
                )}
                {aiNotes != null && (
                  <Text variant="caption" color="secondary">
                    {aiNotes}
                  </Text>
                )}
              </View>
            )}
          </View>
        )}

        {(seedQuote?.aiGenerated || items.some((item) => item.aiGenerated)) && (
          <View
            testID="electrical-draft-warning"
            className="rounded-xl border border-warning-200 bg-amber-50 p-3"
          >
            <Text variant="caption" color="warning" weight="semibold">
              Draft quoting aid only — verify all BS 7671, Part P, sizing, and pricing details on site before ordering or installing.
            </Text>
          </View>
        )}

        {items.map((item, index) => (
          <View key={item.id} className="rounded-2xl border border-slate-200 bg-white p-3 gap-2">
            <View className="flex-row items-center justify-between">
              <View className="flex-row items-center gap-1">
                <Text variant="caption" color="secondary">
                  Line {index + 1}
                </Text>
                {item.aiGenerated && (
                  <Icon name="sparkles" size={12} color="#D97706" />
                )}
              </View>
              {!readOnly && (
                <IconButton icon="close" size={18} color="#6B7280" onPress={() => removeItem(item.id)} />
              )}
            </View>

            <TextInput
              testID={`quote-line-description-${index}`}
              className="h-10 rounded-lg border border-slate-200 px-3 text-sm text-slate-900"
              value={item.description}
              onChangeText={(value) => updateItem(item.id, "description", value)}
              placeholder="Description"
              editable={!readOnly}
            />

            <View className="flex-row flex-wrap gap-2">
              <View className="min-w-[70px] flex-1">
                <Text variant="caption" color="secondary">
                  Qty
                </Text>
                <TextInput
                  className="h-9 rounded-lg border border-slate-200 px-3 text-sm text-slate-900"
                  value={item.qty}
                  onChangeText={(value) => updateItem(item.id, "qty", value)}
                  keyboardType="decimal-pad"
                  editable={!readOnly}
                />
              </View>
              <View className="min-w-[70px] flex-1">
                <Text variant="caption" color="secondary">
                  Unit
                </Text>
                <TextInput
                  className="h-9 rounded-lg border border-slate-200 px-3 text-sm text-slate-900"
                  value={item.unit}
                  onChangeText={(value) => updateItem(item.id, "unit", value)}
                  editable={!readOnly}
                />
              </View>
              <View className="min-w-[100px] flex-[1.5]">
                <Text variant="caption" color="secondary">
                  Price (£)
                </Text>
                <TextInput
                  className="h-9 rounded-lg border border-slate-200 px-3 text-sm text-slate-900"
                  value={item.unitPrice}
                  onChangeText={(value) => updateItem(item.id, "unitPrice", value)}
                  keyboardType="decimal-pad"
                  editable={!readOnly}
                />
              </View>
            </View>
          </View>
        ))}

        {!readOnly && <Button title="+ Add line item" variant="outline" onPress={addLine} />}
          </>
        )}

        {!readOnly && seedQuote?.aiGenerated && isRealQuote && (
          <View className="rounded-2xl border border-slate-200 bg-white p-3 gap-2">
            <View className="flex-row items-center justify-between">
              <Text variant="body" weight="semibold">
                Refine with AI
              </Text>
              <VoiceInputButton
                testID="refine-instructions-voice"
                value={refineInstructions}
                onChangeText={setRefineInstructions}
                disabled={refineQuoteMutation.isPending}
              />
            </View>
            <AiProcessingNotice context="refine" />
            <TextInput
              testID="refine-instructions"
              className="h-20 rounded-lg border border-slate-200 px-3 pt-2 text-sm text-slate-900"
              value={refineInstructions}
              onChangeText={setRefineInstructions}
              placeholder="e.g. Add a second consumer unit, reduce labour to 4 hours..."
              multiline
              textAlignVertical="top"
            />
            {refineError && (
              <View className="rounded-2xl bg-amber-50 p-3">
                <Text testID="refine-error" variant="caption" color="warning">
                  {refineError}
                </Text>
              </View>
            )}
            <Button
              testID="refine-submit"
              title={refineQuoteMutation.isPending ? "Refining…" : "Refine quote"}
              size="sm"
              disabled={refineQuoteMutation.isPending || !refineInstructions.trim()}
              onPress={handleRefine}
            />
          </View>
        )}

        {!readOnly &&
          isRealQuote &&
          !refineRatingDismissed &&
          (refineOutcome?.summary ?? seedQuote?.aiRefineSummary) != null && (
            <View
              testID="refine-feedback-card"
              className="rounded-2xl border border-slate-200 bg-white p-3 gap-2"
            >
              <View className="flex-row items-center justify-between">
                <View className="flex-row items-center gap-1.5">
                  <Icon name="sparkles" size={14} color="#D97706" />
                  <Text variant="body" weight="semibold">
                    Refined by AI
                  </Text>
                </View>
                <IconButton
                  icon="close"
                  size={16}
                  color="#6B7280"
                  onPress={() => setRefineRatingDismissed(true)}
                  accessibilityLabel="Dismiss refine feedback"
                />
              </View>
              <Text testID="refine-summary" variant="caption" color="secondary">
                {refineOutcome?.summary ?? seedQuote?.aiRefineSummary}
              </Text>
              {(refineOutcome?.confidence ?? seedQuote?.aiConfidence) != null && (
                <Text testID="refine-confidence" variant="caption" color="secondary">
                  AI confidence{" "}
                  {Math.round(
                    ((refineOutcome?.confidence ?? seedQuote?.aiConfidence) as number) * 100
                  )}
                  %
                </Text>
              )}
              {(refineRating ?? (refineOutcome == null ? (seedQuote?.aiRefineRating ?? null) : null)) !=
              null ? (
                <Text testID="refine-rating-thanks" variant="caption" color="secondary">
                  Thanks — your feedback was recorded.
                </Text>
              ) : (
                <View className="flex-row items-center gap-2">
                  <Text variant="caption" color="secondary">
                    Was this refine helpful?
                  </Text>
                  <Pressable
                    testID="refine-rate-up"
                    accessibilityLabel="Rate refine thumbs up"
                    disabled={rateRefinementMutation.isPending}
                    onPress={() => void handleRefineRating("up")}
                    className="h-8 w-8 items-center justify-center rounded-full border border-slate-200"
                  >
                    <Icon name="thumbs-up" size={16} color="#059669" />
                  </Pressable>
                  <Pressable
                    testID="refine-rate-down"
                    accessibilityLabel="Rate refine thumbs down"
                    disabled={rateRefinementMutation.isPending}
                    onPress={() => void handleRefineRating("down")}
                    className="h-8 w-8 items-center justify-center rounded-full border border-slate-200"
                  >
                    <Icon name="thumbs-down" size={16} color="#DC2626" />
                  </Pressable>
                </View>
              )}
            </View>
          )}
      </ScrollView>

      <View className="border-t border-slate-200 bg-white pt-3 pb-2 gap-3">
        {isRealQuote && saveState !== "idle" && (
          <View className="flex-row items-center justify-between gap-2">
            <Text
              testID="quote-autosave-status"
              variant="caption"
              color={saveState === "error" ? "warning" : "secondary"}
            >
              {saveState === "saving"
                ? "Saving…"
                : saveState === "saved"
                  ? "Saved ✓"
                  : saveErrorMessage ?? "Couldn't save your changes."}
            </Text>
            {saveState === "error" && (
              <Button
                testID="quote-autosave-retry"
                title="Retry"
                variant="outline"
                size="sm"
                onPress={runPendingSave}
              />
            )}
          </View>
        )}
        {isVatRegistered && !readOnly && (
          <View className="flex-row items-center justify-between gap-2">
            <Text variant="caption" color="secondary">
              VAT treatment
            </Text>
            <View className="flex-row gap-2">
              <SelectableChip
                testID="quote-vat-standard"
                label={`VAT ${(tenantVatRate * 100).toFixed(0)}%`}
                selected={vatRate !== 0}
                onPress={() => applyVatRate(tenantVatRate)}
              />
              <SelectableChip
                testID="quote-vat-zero-rated"
                label="Zero-rated 0%"
                selected={vatRate === 0}
                onPress={() => applyVatRate(0)}
              />
            </View>
          </View>
        )}
        <View className="flex-row items-end justify-between gap-3">
          {isRefining ? (
            <PulseBlock style={{ height: 40, flex: 1 }} />
          ) : (
            <>
          <View>
            <Text variant="caption" color="secondary">
              Subtotal
            </Text>
            <Text variant="caption" color="secondary">
              {formatMoneyGBP(totals.subtotal)}
            </Text>
          </View>
          {isVatRegistered && (
            <View>
              <Text variant="caption" color="secondary">
                VAT ({(vatRate * 100).toFixed(0)}%)
              </Text>
              <Text variant="caption" color="secondary">
                {formatMoneyGBP(totals.vat)}
              </Text>
            </View>
          )}
          {totals.uplift > 0.004 && (
            <View>
              <Text variant="caption" color="secondary">
                Rounded up
              </Text>
              <Text variant="caption" color="secondary">
                +{formatMoneyGBP(totals.uplift)}
              </Text>
            </View>
          )}
          <View className="items-end">
            <Text variant="caption" color="secondary">
              Total
            </Text>
            <Text variant="title" weight="bold">
              {formatMoneyGBP(totals.total)}
            </Text>
          </View>
            </>
          )}
        </View>

        {showSendPrimary && <HomeownerMessagingNotice />}

        {(hasPrimaryAction || showMoreToggle) && (
          <View className="flex-row gap-2">
            {showSendPrimary && (
              <View className="flex-1">
                <Button
                  testID="quote-approve-send"
                  title={sendQuoteMutation.isPending ? "Sending…" : "Send quote"}
                  disabled={sendQuoteMutation.isPending || updateQuoteMutation.isPending || !isRealQuote}
                  onPress={handleSend}
                />
              </View>
            )}
            {showSavePrimary && (
              <View className="flex-1">
                <Button
                  testID="quote-save"
                  title={updateQuoteMutation.isPending ? "Saving…" : "Save changes"}
                  disabled={updateQuoteMutation.isPending || sendQuoteMutation.isPending || !isRealQuote}
                  onPress={() => void handleSave()}
                />
              </View>
            )}
            {showMoreToggle && (
              <View className={hasPrimaryAction ? undefined : "flex-1"}>
                <Button
                  testID="quote-more-actions"
                  title={actionsExpanded ? "Fewer actions" : "More actions"}
                  variant="outline"
                  onPress={() => setActionsExpanded((prev) => !prev)}
                />
              </View>
            )}
          </View>
        )}

        {secondaryActionsVisible && (
          <>
        {Platform.OS !== "web" && isRealQuote && (
          <Button
            testID="quote-share"
            title={sharing ? "Preparing…" : "Share quote"}
            variant="outline"
            disabled={sharing}
            onPress={() => void handleShare()}
          />
        )}
        {shareError && (
          <Text testID="quote-share-error" variant="caption" color="warning" align="center">
            {shareError}
          </Text>
        )}
        {showSaveSecondary && (
          <Button
            testID="quote-save"
            title={updateQuoteMutation.isPending ? "Saving…" : "Save changes"}
            variant="outline"
            disabled={updateQuoteMutation.isPending || sendQuoteMutation.isPending || !isRealQuote}
            onPress={() => void handleSave()}
          />
        )}
        {chatUnavailable && chatLead ? (
          // No app account: chat never reaches this customer, so offer
          // phone/email follow-up instead of the chat entry point.
          <ContactCustomerCard
            name={chatLead.customerName}
            phone={chatLead.customerPhone}
            email={chatLead.customerEmail}
            preferredMethod={chatLead.contactPreferredMethod}
          />
        ) : (
          <>
            <Button
              testID="quote-request-info"
              title={isSent ? "Send follow-up" : "Request more info"}
              variant="outline"
              disabled={!canMessageCustomer}
              onPress={() => void openCustomerChat()}
            />
            {!canMessageCustomer && (
              <Text testID="quote-request-info-empty" variant="caption" color="secondary" align="center">
                No linked customer conversation
              </Text>
            )}
          </>
        )}

        {existingJobId && (
          <Button
            testID="quote-view-job"
            title="View job"
            variant="outline"
            onPress={() => router.push(`/(trade)/job/${existingJobId}`)}
          />
        )}
        {Platform.OS === "web" ? (
          <>
            {showConvertToJob && (
              <Button
                testID="quote-convert-job"
                title={
                  converting ? "Converting…" : existingJobIsDraft ? "Confirm booking" : "Convert to job"
                }
                disabled={converting}
                onPress={handleConvertToJob}
              />
            )}
            {showConvertToInvoice && (
              <Button
                testID="quote-convert-invoice"
                title={converting ? "Converting…" : "Convert to invoice"}
                variant="outline"
                disabled={converting}
                onPress={handleConvertToInvoice}
              />
            )}
          </>
        ) : (
          (canCreateJobFromQuote || showConvertToInvoice) && (
            <Button
              testID="quote-convert"
              title={converting ? "Converting…" : "Convert to…"}
              disabled={converting}
              onPress={handleConvertSheet}
            />
          )
        )}
          </>
        )}
      </View>
      </KeyboardAvoidingView>
    </Screen>
  );
}
