import { useLocalSearchParams, useRouter } from "expo-router";
import { useQueryClient } from "@tanstack/react-query";
import { LeadDetailScreen } from "../../../src/screens/trade/LeadDetailScreen";
import { updateLead, useLead } from "../../../src/api/quoteRequests";

export default function LeadDetailRoute() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const router = useRouter();
  const queryClient = useQueryClient();

  const { lead: realLead } = useLead(id);

  if (!realLead) return null;

  return (
    <LeadDetailScreen
      lead={realLead}
      onBack={() => router.back()}
      onGenerateQuote={() => router.push(`/(trade)/quote-intake?leadId=${realLead.id}`)}
      onOpenChat={(l) => router.push(`/(trade)/messages?quoteRequestId=${l.id}`)}
      onMarkDead={async (lead) => {
        await updateLead(lead.id, { status: "closed" });
        await queryClient.invalidateQueries({ queryKey: ["quote-requests"] });
      }}
    />
  );
}
