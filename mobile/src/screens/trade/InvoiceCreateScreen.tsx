import { useEffect, useMemo, useRef, useState } from "react";
import { KeyboardAvoidingView, Platform, ScrollView, TextInput, View } from "react-native";
import { useRouter } from "expo-router";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Button } from "../../components/ui/Button";
import { Header } from "../../components/ui/Header";
import { Icon } from "../../components/ui/Icon";
import { IconButton } from "../../components/ui/IconButton";
import { Screen } from "../../components/ui/Screen";
import { Text } from "../../components/ui/Text";
import { fetchQuote, generateQuoteForContact } from "../../api/quotes";
import { createInvoice } from "../../api/invoices";
import { useJobDetail } from "../../api/jobs";
import { ApiError } from "../../lib/apiClient";
import { formatMoneyGBP } from "../../lib/format";
import { useTenantVatRate } from "../../api/businesses";

type EditableLine = {
  id: string;
  description: string;
  qty: string;
  unitPrice: string;
};

function blankLine(): EditableLine {
  // Price starts blank (placeholder shows 0.00): a prefilled "0.00" forces
  // the electrician to delete it before typing, and typed digits append
  // after it on the decimal pad (#741).
  return { id: Date.now().toString(), description: "", qty: "1", unitPrice: "" };
}

export type InvoiceCreateScreenProps = {
  /** Job the invoice is for (quote-less jobs reach this page). */
  jobId?: string;
  contactId: string;
  /** Job title — seeds the AI description. */
  jobTitle?: string;
  customerName?: string;
  onClose: () => void;
};

/**
 * Create-invoice page. For jobs with an attributed quote the quote's lines
 * and totals prefill the editor (editable before send); quote-less jobs start
 * empty and can build lines with the AI quote-generation pipeline. The CTA
 * creates a draft invoice, then hands off to the invoice page for review +
 * sending.
 */
export function InvoiceCreateScreen({
  jobId,
  contactId,
  jobTitle,
  customerName,
  onClose,
}: InvoiceCreateScreenProps) {
  const router = useRouter();
  const queryClient = useQueryClient();

  // A job raised from a quote carries quote_id; its lines/total prefill the
  // editor so the invoice starts from what the customer accepted (£0.00
  // empty-invoice fix). Quote-less jobs skip this entirely.
  const { raw: jobRaw } = useJobDetail(jobId);
  const jobQuoteId = jobRaw?.quoteId ?? null;
  const sourceQuoteQuery = useQuery({
    queryKey: ["quote", jobQuoteId],
    queryFn: () => fetchQuote(jobQuoteId as string),
    enabled: !!jobQuoteId,
  });

  const [description, setDescription] = useState(jobTitle ?? "");
  const [lines, setLines] = useState<EditableLine[]>([blankLine()]);
  const [sourceQuoteId, setSourceQuoteId] = useState<string | null>(null);
  const [generatedQuoteId, setGeneratedQuoteId] = useState<string | null>(null);
  const [vatRate, setVatRate] = useState<number | null>(null);
  const tenantVatRate = useTenantVatRate();
  const effectiveVatRate = vatRate ?? tenantVatRate ?? null;
  // Total of the quote the current (unedited) lines came from, incl. any
  // rounding uplift — shown instead of a locally recomputed total so the
  // footer matches what the backend will mirror onto the invoice.
  const [matchedQuoteTotal, setMatchedQuoteTotal] = useState<number | null>(null);
  const [generating, setGenerating] = useState(false);
  const [creating, setCreating] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const seededQuoteRef = useRef<string | null>(null);
  // Set on any manual edit / AI generation so a late-arriving quote fetch
  // never clobbers lines the electrician already touched.
  const userTouchedRef = useRef(false);
  useEffect(() => {
    const quote = sourceQuoteQuery.data;
    if (!quote || seededQuoteRef.current === quote.id || userTouchedRef.current) return;
    seededQuoteRef.current = quote.id;
    setSourceQuoteId(quote.id);
    const parsedVat = parseFloat(quote.vatRate);
    setVatRate(Number.isFinite(parsedVat) ? parsedVat : null);
    const parsedTotal = parseFloat(quote.total);
    setMatchedQuoteTotal(Number.isFinite(parsedTotal) ? parsedTotal : null);
    setLines(
      (quote.lineItems ?? []).map((li) => ({
        id: li.id,
        description: li.description,
        qty: String(li.quantity),
        unitPrice: String(li.unitPrice),
      }))
    );
  }, [sourceQuoteQuery.data]);

  const subtotal = useMemo(
    () =>
      lines.reduce((sum, line) => {
        const qty = parseFloat(line.qty) || 0;
        const price = parseFloat(line.unitPrice) || 0;
        return sum + qty * price;
      }, 0),
    [lines]
  );

  const updateLine = (id: string, field: keyof EditableLine, value: string) => {
    userTouchedRef.current = true;
    setMatchedQuoteTotal(null);
    setLines((prev) => prev.map((line) => (line.id === id ? { ...line, [field]: value } : line)));
  };

  const removeLine = (id: string) => {
    userTouchedRef.current = true;
    setMatchedQuoteTotal(null);
    setLines((prev) => prev.filter((line) => line.id !== id));
  };

  const handleGenerate = async () => {
    if (description.trim().length < 5) {
      setError("Describe the work in a few words so the AI can price it.");
      return;
    }
    setError(null);
    setGenerating(true);
    userTouchedRef.current = true;
    try {
      const quote = await generateQuoteForContact({
        contactId,
        description: description.trim(),
      });
      setGeneratedQuoteId(quote.id);
      const parsedVat = parseFloat(quote.vatRate);
      setVatRate(Number.isFinite(parsedVat) ? parsedVat : null);
      const parsedTotal = parseFloat(quote.total);
      setMatchedQuoteTotal(Number.isFinite(parsedTotal) ? parsedTotal : null);
      setLines(
        (quote.lineItems ?? []).map((li) => ({
          id: li.id,
          description: li.description,
          qty: String(li.quantity),
          unitPrice: String(li.unitPrice),
        }))
      );
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.detail
          : "Couldn't generate the invoice lines. Please try again."
      );
    } finally {
      setGenerating(false);
    }
  };

  const handleCreate = async () => {
    setError(null);
    const validLines = lines.filter((line) => line.description.trim() !== "");
    const quoteId = generatedQuoteId ?? sourceQuoteId;
    if (!quoteId && validLines.length === 0) {
      setError("Generate lines with AI or add at least one line item.");
      return;
    }
    setCreating(true);
    try {
      const invoice = await createInvoice({
        contactId,
        jobId,
        quoteId: quoteId ?? undefined,
        lineItems: validLines.map((line) => ({
          description: line.description.trim(),
          quantity: parseFloat(line.qty) || 1,
          unitPrice: parseFloat(line.unitPrice) || 0,
        })),
      });
      queryClient.invalidateQueries({ queryKey: ["invoices"] });
      queryClient.invalidateQueries({ queryKey: ["jobs"] });
      router.replace(`/(trade)/invoice/${invoice.id}`);
    } catch (err) {
      setError(
        err instanceof ApiError ? err.detail : "Couldn't create the invoice. Please try again."
      );
    } finally {
      setCreating(false);
    }
  };

  return (
    <Screen>
      <Header testID="invoice-create-back" title="New invoice" onBack={onClose} />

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
              {jobTitle ?? "Invoice"}
            </Text>
            {customerName ? (
              <Text variant="caption" color="secondary">
                {customerName}
              </Text>
            ) : null}
          </View>

          <View className="rounded-2xl border border-slate-200 bg-white p-3 gap-2">
            <Text variant="body" weight="semibold">
              Build with AI
            </Text>
            <TextInput
              testID="invoice-ai-description"
              className="h-20 rounded-lg border border-slate-200 px-3 pt-2 text-sm text-slate-900"
              value={description}
              onChangeText={setDescription}
              placeholder="Describe the work done, e.g. Replaced consumer unit and added two sockets…"
              multiline
              textAlignVertical="top"
            />
            <Button
              testID="invoice-ai-generate"
              title={generating ? "Generating…" : "Generate line items"}
              size="sm"
              disabled={generating}
              onPress={() => void handleGenerate()}
            />
          </View>

          {lines.map((line, index) => (
            <View
              key={line.id}
              className="rounded-2xl border border-slate-200 bg-white p-3 gap-2"
            >
              <View className="flex-row items-center justify-between">
                <View className="flex-row items-center gap-1">
                  <Text variant="caption" color="secondary">
                    Line {index + 1}
                  </Text>
                  {generatedQuoteId || sourceQuoteId ? (
                    <Icon name="sparkles" size={12} color="#D97706" />
                  ) : null}
                </View>
                <IconButton
                  icon="close"
                  size={18}
                  color="#6B7280"
                  onPress={() => removeLine(line.id)}
                />
              </View>

              <TextInput
                testID={`invoice-line-description-${index}`}
                className="h-10 rounded-lg border border-slate-200 px-3 text-sm text-slate-900"
                value={line.description}
                onChangeText={(value) => updateLine(line.id, "description", value)}
                placeholder="Description"
              />

              <View className="flex-row gap-2">
                <View className="flex-1">
                  <Text variant="caption" color="secondary">
                    Qty
                  </Text>
                  <TextInput
                    testID={`invoice-line-qty-${index}`}
                    className="h-9 rounded-lg border border-slate-200 px-3 text-sm text-slate-900"
                    value={line.qty}
                    onChangeText={(value) => updateLine(line.id, "qty", value)}
                    keyboardType="decimal-pad"
                  />
                </View>
                <View className="flex-[1.5]">
                  <Text variant="caption" color="secondary">
                    Price (£)
                  </Text>
                  <TextInput
                    testID={`invoice-line-price-${index}`}
                    className="h-9 rounded-lg border border-slate-200 px-3 text-sm text-slate-900"
                    value={line.unitPrice}
                    onChangeText={(value) => updateLine(line.id, "unitPrice", value)}
                    placeholder="0.00"
                    keyboardType="decimal-pad"
                  />
                </View>
              </View>
            </View>
          ))}

          <Button
            testID="invoice-add-line"
            title="+ Add line item"
            variant="outline"
            onPress={() => {
              userTouchedRef.current = true;
              setMatchedQuoteTotal(null);
              setLines((prev) => [...prev, blankLine()]);
            }}
          />

          {error && (
            <View className="rounded-2xl bg-amber-50 p-3">
              <Text testID="invoice-create-error" variant="caption" color="warning">
                {error}
              </Text>
            </View>
          )}
        </ScrollView>

        <View className="border-t border-slate-200 bg-white pt-3 pb-2 gap-3">
          <View className="flex-row items-end justify-between gap-3">
            <View>
              <Text variant="caption" color="secondary">
                Subtotal
              </Text>
              <Text variant="caption" color="secondary">
                {formatMoneyGBP(subtotal)}
              </Text>
            </View>
            <View className="items-end">
              <Text variant="caption" color="secondary">
                {matchedQuoteTotal !== null
                  ? "Total as quoted"
                  : effectiveVatRate !== null && effectiveVatRate > 0
                    ? `Total incl. VAT (${(effectiveVatRate * 100).toFixed(0)}%)`
                    : "Total"}
              </Text>
              <Text variant="title" weight="bold" testID="invoice-create-total">
                {matchedQuoteTotal !== null
                  ? formatMoneyGBP(matchedQuoteTotal)
                  : effectiveVatRate !== null
                    ? formatMoneyGBP(subtotal * (1 + effectiveVatRate))
                    : formatMoneyGBP(subtotal)}
              </Text>
            </View>
          </View>
          <Button
            testID="invoice-create-submit"
            title={creating ? "Creating…" : "Create invoice"}
            disabled={creating || generating}
            onPress={() => void handleCreate()}
          />
        </View>
      </KeyboardAvoidingView>
    </Screen>
  );
}
