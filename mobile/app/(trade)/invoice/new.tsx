import { useLocalSearchParams, useRouter } from "expo-router";
import { InvoiceCreateScreen } from "../../../src/screens/trade/InvoiceCreateScreen";
import { useJobDetail } from "../../../src/api/jobs";
import { Header } from "../../../src/components/ui/Header";
import { Screen } from "../../../src/components/ui/Screen";
import { Text } from "../../../src/components/ui/Text";

export default function InvoiceCreateRoute() {
  const router = useRouter();
  const { jobId, contactId, title, customerName } = useLocalSearchParams<{
    jobId?: string;
    contactId?: string;
    title?: string;
    customerName?: string;
  }>();
  const { raw: job, isLoading } = useJobDetail(jobId);
  const resolvedContactId = contactId ?? job?.customer.id;

  if (!resolvedContactId) {
    return (
      <Screen>
        <Header title="New invoice" onBack={() => router.back()} />
        <Text variant="caption" color="secondary" align="center">
          {isLoading ? "Loading job…" : "The job or customer for this invoice could not be loaded."}
        </Text>
      </Screen>
    );
  }

  return (
    <InvoiceCreateScreen
      jobId={jobId}
      contactId={resolvedContactId}
      jobTitle={title ?? job?.title}
      customerName={customerName ?? job?.customer.name}
      onClose={() => router.back()}
    />
  );
}
