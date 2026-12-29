import { useState } from "react";
import { Platform, ScrollView, Share, View } from "react-native";
import { useRouter } from "expo-router";
import {
  downloadMarginCsv,
  MarginFilters,
  useMarginReport,
} from "../../api/accounting";
import { Button } from "../../components/ui/Button";
import { FormField } from "../../components/ui/FormField";
import { Header } from "../../components/ui/Header";
import { Screen } from "../../components/ui/Screen";
import { Text } from "../../components/ui/Text";
import { formatMoneyGBP } from "../../lib/format";

const STATUSES = ["", "draft", "confirmed", "in_progress", "completed", "cancelled"];

function toIsoDate(value: string): string | undefined {
  if (!value.trim()) return undefined;
  const match = /^(\d{2})-(\d{2})-(\d{4})$/.exec(value);
  if (!match) return value;
  return `${match[3]}-${match[2]}-${match[1]}`;
}

function money(value: string): string {
  return formatMoneyGBP(Number(value));
}

export function MarginReportScreen({ onClose }: { onClose: () => void }) {
  const router = useRouter();
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [status, setStatus] = useState("");
  const [applied, setApplied] = useState<MarginFilters>({});
  const [exporting, setExporting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const report = useMarginReport(applied);

  const apply = () => {
    setError(null);
    setApplied({ dateFrom: toIsoDate(from), dateTo: toIsoDate(to), jobStatus: status || undefined });
  };

  const exportCsv = async () => {
    setExporting(true);
    setError(null);
    try {
      const uri = await downloadMarginCsv(applied);
      if (Platform.OS === "web") {
        const link = document.createElement("a");
        link.href = uri;
        link.download = "job-margins.csv";
        link.click();
        URL.revokeObjectURL(uri);
      } else {
        await Share.share({ url: uri, title: "Job margins CSV" });
      }
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Couldn't export the report. Check your connection and try again.");
    } finally {
      setExporting(false);
    }
  };

  return (
    <Screen>
      <Header testID="margin-report-back" title="Job margin report" onBack={onClose} />
      <ScrollView className="flex-1" contentContainerClassName="gap-4 pb-6">
        <Text variant="body" color="secondary">
          Live ex-VAT revenue, wholesaler costs and margin for every job. Dates filter job creation.
        </Text>
        <View className="rounded-2xl bg-slate-100 p-4 gap-3">
          <FormField testID="margin-date-from" label="Created from (DD-MM-YYYY)" value={from} onChangeText={setFrom} placeholder="01-01-2027" />
          <FormField testID="margin-date-to" label="Created to (DD-MM-YYYY)" value={to} onChangeText={setTo} placeholder="31-01-2027" />
          <View className="flex-row flex-wrap gap-2">
            {STATUSES.map((value) => (
              <Button
                key={value || "all"}
                testID={`margin-status-${value || "all"}`}
                title={value ? value.replace("_", " ") : "All statuses"}
                size="sm"
                variant={status === value ? "primary" : "outline"}
                onPress={() => setStatus(value)}
              />
            ))}
          </View>
          <Button testID="margin-apply-filters" title="Apply filters" onPress={apply} />
          <Button
            testID="margin-export-csv"
            title={exporting ? "Preparing CSV…" : "Export CSV"}
            variant="outline"
            disabled={exporting}
            onPress={() => void exportCsv()}
          />
          {error && <Text variant="caption" color="warning">{error}</Text>}
        </View>

        {report.isLoading ? (
          <Text variant="body" color="secondary">Loading report…</Text>
        ) : report.error || !report.data ? (
          <Text variant="body" color="warning">Couldn't load the margin report. Check the dates and try again.</Text>
        ) : (
          <>
            <View className="rounded-2xl bg-slate-100 p-4 gap-2">
              <Text variant="caption" color="secondary">FILTERED TOTAL · CURRENT REVENUE BASIS</Text>
              <Text testID="margin-report-total" variant="title" weight="bold">{money(report.data.totalMargin)}</Text>
              <Text variant="body" color={Number(report.data.totalMargin) < 0 ? "warning" : "success"}>
                {report.data.marginPercent == null ? "No revenue baseline" : `${report.data.marginPercent}% margin`}
              </Text>
              <Text variant="caption" color="secondary">
                Invoiced revenue {money(report.data.totalInvoicedRevenue)} · Supplier costs {money(report.data.totalSupplierCost)}
              </Text>
            </View>
            {report.data.jobs.length === 0 ? (
              <Text variant="body" color="secondary">No jobs match these filters.</Text>
            ) : (
              report.data.jobs.map((job) => (
                <Button
                  key={job.jobId}
                  testID={`margin-job-${job.jobId}`}
                  title={`${job.jobTitle} · ${money(job.marginAmount)}${job.marginPercent == null ? "" : ` · ${job.marginPercent}%`}`}
                  variant="outline"
                  onPress={() => router.push(`/(trade)/job-costing/${job.jobId}`)}
                />
              ))
            )}
          </>
        )}
      </ScrollView>
    </Screen>
  );
}
