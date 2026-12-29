import { useState } from "react";
import { ScrollView, View } from "react-native";
import { useQuery } from "@tanstack/react-query";
import { fetchJobs } from "../../api/jobs";
import {
  useSupplierInvoices,
  useUpdateSupplierInvoice,
} from "../../api/accounting";
import { Button } from "../../components/ui/Button";
import { Header } from "../../components/ui/Header";
import { Screen } from "../../components/ui/Screen";
import { Text } from "../../components/ui/Text";
import { formatDateUK, formatMoneyGBP } from "../../lib/format";

export function SupplierInvoicesScreen({ onClose }: { onClose: () => void }) {
  const [unallocatedOnly, setUnallocatedOnly] = useState(true);
  const bills = useSupplierInvoices(undefined, unallocatedOnly);
  const jobs = useQuery({ queryKey: ["jobs", "all"], queryFn: () => fetchJobs() });
  const update = useUpdateSupplierInvoice();
  const [assigning, setAssigning] = useState<string | null>(null);
  const jobNames = Object.fromEntries((jobs.data ?? []).map((job) => [job.id, job.title]));

  const assign = async (billId: string, jobId: string) => {
    setAssigning(billId);
    try {
      await update.mutateAsync({ id: billId, jobId });
    } finally {
      setAssigning(null);
    }
  };

  return (
    <Screen>
      <Header testID="supplier-invoices-back" title="Wholesaler invoices" onBack={onClose} />
      <ScrollView className="flex-1" contentContainerClassName="gap-4 pb-6">
        <Text variant="body" color="secondary">
          Allocate imported Xero bills to jobs to include their ex-VAT cost in live margins.
        </Text>
        <View className="flex-row gap-2">
          <Button
            testID="supplier-filter-unallocated"
            title="Needs allocation"
            size="sm"
            variant={unallocatedOnly ? "primary" : "outline"}
            onPress={() => setUnallocatedOnly(true)}
          />
          <Button
            testID="supplier-filter-all"
            title="All invoices"
            size="sm"
            variant={!unallocatedOnly ? "primary" : "outline"}
            onPress={() => setUnallocatedOnly(false)}
          />
        </View>
        {bills.isLoading ? (
          <Text variant="body" color="secondary">Loading wholesaler invoices…</Text>
        ) : bills.error ? (
          <Text variant="body" color="warning">Couldn't load wholesaler invoices. Try again when online.</Text>
        ) : bills.data?.length === 0 ? (
          <Text testID="supplier-invoices-empty" variant="body" color="secondary">
            {unallocatedOnly ? "Every imported invoice is allocated to a job." : "No wholesaler invoices yet."}
          </Text>
        ) : (
          bills.data?.map((bill) => (
            <View key={bill.id} testID={`supplier-allocation-${bill.id}`} className="rounded-2xl bg-slate-100 p-4 gap-3">
              <View className="flex-row justify-between gap-2">
                <Text variant="body" weight="semibold" className="flex-1">{bill.supplierName} · {bill.invoiceNumber}</Text>
                <Text variant="body" weight="semibold">{formatMoneyGBP(Number(bill.subtotal))}</Text>
              </View>
              <Text variant="caption" color="secondary">
                {formatDateUK(bill.issueDate)} · ex VAT · {bill.source === "xero" ? "Xero" : "Manual"}
              </Text>
              <Text variant="caption" color="secondary">
                {bill.jobId ? `Allocated to ${jobNames[bill.jobId] ?? "job"}` : "Not allocated to a job"}
              </Text>
              {!bill.jobId && (
                <View className="gap-2">
                  <Text variant="label" weight="semibold">Allocate to job</Text>
                  {(jobs.data ?? []).map((job) => (
                    <Button
                      key={job.id}
                      testID={`supplier-allocate-${bill.id}-${job.id}`}
                      title={assigning === bill.id && update.isPending ? "Allocating…" : job.title}
                      variant="outline"
                      size="sm"
                      disabled={update.isPending}
                      onPress={() => void assign(bill.id, job.id)}
                    />
                  ))}
                  {jobs.data?.length === 0 && <Text variant="caption">Create a job before allocating this invoice.</Text>}
                </View>
              )}
            </View>
          ))
        )}
        {update.error && <Text variant="caption" color="warning">Couldn't allocate the invoice. Please try again.</Text>}
      </ScrollView>
    </Screen>
  );
}
