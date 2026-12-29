import { useState } from "react";
import { ScrollView, View } from "react-native";
import { Button } from "../../components/ui/Button";
import { FormField } from "../../components/ui/FormField";
import { Header } from "../../components/ui/Header";
import { Screen } from "../../components/ui/Screen";
import { Text } from "../../components/ui/Text";
import {
  CostCategory,
  SupplierInvoiceLine,
  useCreateSupplierInvoice,
  useJobMargin,
  useSupplierInvoices,
} from "../../api/accounting";
import { ApiError } from "../../lib/apiClient";
import { formatDateUK, formatMoneyGBP } from "../../lib/format";

const CATEGORIES: CostCategory[] = ["materials", "labour", "plant", "waste", "other"];

type DraftLine = SupplierInvoiceLine & { key: number };

function money(value: string | null | undefined): string {
  return value == null ? "Not available" : formatMoneyGBP(Number(value));
}

function newLine(key: number): DraftLine {
  return { key, description: "", category: "materials", quantity: "1", unitCost: "" };
}

export function JobCostingScreen({ jobId, onClose }: { jobId: string; onClose: () => void }) {
  const marginQuery = useJobMargin(jobId);
  const billsQuery = useSupplierInvoices(jobId);
  const createBill = useCreateSupplierInvoice(jobId);
  const [formOpen, setFormOpen] = useState(false);
  const [supplierName, setSupplierName] = useState("");
  const [invoiceNumber, setInvoiceNumber] = useState("");
  const [issueDate, setIssueDate] = useState(new Date().toISOString().slice(0, 10));
  const [vatRate, setVatRate] = useState("0.20");
  const [lines, setLines] = useState<DraftLine[]>([newLine(1)]);
  const [error, setError] = useState<string | null>(null);

  const updateLine = (key: number, patch: Partial<DraftLine>) => {
    setLines((current) => current.map((line) => (line.key === key ? { ...line, ...patch } : line)));
  };

  const submit = async () => {
    setError(null);
    if (!supplierName.trim() || !invoiceNumber.trim()) {
      setError("Enter the supplier and wholesaler invoice number.");
      return;
    }
    if (
      lines.some(
        (line) =>
          !line.description.trim() ||
          !line.quantity.trim() ||
          !line.unitCost.trim() ||
          !Number.isFinite(Number(line.quantity)) ||
          Number(line.quantity) <= 0 ||
          !Number.isFinite(Number(line.unitCost)) ||
          Number(line.unitCost) < 0
      )
    ) {
      setError("Every line needs a description, a quantity above zero and a valid unit cost.");
      return;
    }
    if (!/^\d{4}-\d{2}-\d{2}$/.test(issueDate) || !vatRate.trim() || !Number.isFinite(Number(vatRate))) {
      setError("Use an ISO invoice date and a valid VAT rate.");
      return;
    }
    try {
      await createBill.mutateAsync({
        supplierName: supplierName.trim(),
        invoiceNumber: invoiceNumber.trim(),
        issueDate,
        vatRate,
        lines: lines.map(({ description, category, quantity, unitCost }) => ({
          description: description.trim(),
          category,
          quantity,
          unitCost,
        })),
      });
      setFormOpen(false);
      setSupplierName("");
      setInvoiceNumber("");
      setLines([newLine(Date.now())]);
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.detail : "Couldn't save the wholesaler invoice.");
    }
  };

  const margin = marginQuery.data;
  return (
    <Screen>
      <Header testID="job-costing-back" title="Job costs & margin" onBack={onClose} />
      <ScrollView className="flex-1" contentContainerClassName="gap-4 pb-6">
        {marginQuery.isLoading ? (
          <Text variant="body" color="secondary">Calculating live margin…</Text>
        ) : marginQuery.error || !margin ? (
          <Text variant="body" color="warning">Couldn't load the live job margin. Try again when online.</Text>
        ) : (
          <>
            <View className="rounded-2xl bg-slate-100 p-4 gap-2">
              <Text variant="caption" color="secondary">CURRENT MARGIN · EX VAT</Text>
              <Text testID="job-margin-value" variant="title" weight="bold">
                {money(margin.marginAmount)}
              </Text>
              <Text testID="job-margin-percent" variant="body" color={Number(margin.marginAmount) < 0 ? "warning" : "success"}>
                {margin.marginPercent == null ? "No revenue baseline" : `${margin.marginPercent}% margin`}
              </Text>
              <Text variant="caption" color="secondary">
                {margin.revenueBasis === "invoiced" ? "Invoiced" : margin.revenueBasis === "quoted" ? "Accepted quote" : "No"} revenue {money(margin.marginRevenue)} · Supplier costs {money(margin.supplierCost)}
              </Text>
              {margin.projectedMargin != null && margin.revenueBasis === "invoiced" && (
                <Text variant="caption" color="secondary">Projected against quote: {money(margin.projectedMargin)}</Text>
              )}
            </View>
            <View className="flex-row flex-wrap gap-2">
              {Object.entries(margin.costByCategory).map(([category, amount]) => (
                <View key={category} className="rounded-full bg-slate-100 px-3 py-2">
                  <Text variant="caption">{category}: {money(amount)}</Text>
                </View>
              ))}
            </View>
          </>
        )}

        <View className="gap-3">
          <View className="flex-row items-center justify-between">
            <Text variant="subtitle" weight="semibold">Wholesaler invoices</Text>
            <Text variant="caption" color="secondary">{billsQuery.data?.length ?? 0}</Text>
          </View>
          <Text variant="caption" color="secondary">
            Costs update margin immediately. Xero bills sync into this list when connected.
          </Text>
          <Button
            testID="supplier-invoice-add-toggle"
            title={formOpen ? "Cancel" : "Add wholesaler invoice"}
            variant={formOpen ? "outline" : "primary"}
            onPress={() => setFormOpen((open) => !open)}
          />
          {formOpen && (
            <View className="rounded-2xl bg-slate-100 p-4 gap-3">
              <FormField testID="supplier-name" label="Supplier" value={supplierName} onChangeText={setSupplierName} placeholder="CEF" />
              <FormField testID="supplier-invoice-number" label="Invoice number" value={invoiceNumber} onChangeText={setInvoiceNumber} placeholder="INV-1001" />
              <FormField testID="supplier-invoice-date" label="Invoice date" value={issueDate} onChangeText={setIssueDate} placeholder="YYYY-MM-DD" />
              <FormField testID="supplier-vat-rate" label="VAT rate (0.20 = 20%)" value={vatRate} onChangeText={setVatRate} keyboardType="decimal-pad" />
              {lines.map((line, index) => (
                <View key={line.key} className="rounded-xl bg-white p-3 gap-3">
                  <Text variant="body" weight="semibold">Cost line {index + 1}</Text>
                  <FormField
                    testID={`supplier-line-description-${index}`}
                    label="Description"
                    value={line.description}
                    onChangeText={(description) => updateLine(line.key, { description })}
                  />
                  <View className="flex-row flex-wrap gap-2">
                    {CATEGORIES.map((category) => (
                      <Button
                        key={category}
                        testID={`supplier-line-category-${category}-${index}`}
                        title={category}
                        size="sm"
                        variant={line.category === category ? "primary" : "outline"}
                        onPress={() => updateLine(line.key, { category })}
                      />
                    ))}
                  </View>
                  <FormField
                    testID={`supplier-line-quantity-${index}`}
                    label="Quantity"
                    value={line.quantity}
                    onChangeText={(quantity) => updateLine(line.key, { quantity })}
                    keyboardType="decimal-pad"
                  />
                  <FormField
                    testID={`supplier-line-cost-${index}`}
                    label="Unit cost ex VAT (£)"
                    value={line.unitCost}
                    onChangeText={(unitCost) => updateLine(line.key, { unitCost })}
                    keyboardType="decimal-pad"
                  />
                  {lines.length > 1 && (
                    <Button
                      testID={`supplier-line-remove-${index}`}
                      title="Remove line"
                      variant="outline"
                      size="sm"
                      onPress={() => setLines((current) => current.filter((item) => item.key !== line.key))}
                    />
                  )}
                </View>
              ))}
              <Button
                testID="supplier-line-add"
                title="Add another cost line"
                variant="outline"
                size="sm"
                onPress={() => setLines((current) => [...current, newLine(Date.now())])}
              />
              {error && <Text variant="caption" color="warning">{error}</Text>}
              <Button
                testID="supplier-invoice-save"
                title={createBill.isPending ? "Saving…" : "Save invoice and update margin"}
                disabled={createBill.isPending}
                onPress={() => void submit()}
              />
            </View>
          )}
          {(billsQuery.data ?? []).map((bill) => (
            <View key={bill.id} testID={`supplier-invoice-${bill.id}`} className="rounded-2xl bg-slate-100 p-4 gap-2">
              <View className="flex-row items-center justify-between gap-2">
                <Text variant="body" weight="semibold" className="flex-1">{bill.supplierName} · {bill.invoiceNumber}</Text>
                <Text variant="body" weight="semibold">{money(bill.subtotal)}</Text>
              </View>
              <Text variant="caption" color="secondary">
                {formatDateUK(bill.issueDate)} · {bill.status} · {bill.source === "xero" ? "Xero" : "Manual"} · ex VAT
              </Text>
              {bill.lines.map((line, index) => (
                <Text key={line.id ?? index} variant="caption" color="secondary">
                  {line.description} · {line.category} · {line.quantity} × {money(line.unitCost)}
                </Text>
              ))}
            </View>
          ))}
        </View>
      </ScrollView>
    </Screen>
  );
}
