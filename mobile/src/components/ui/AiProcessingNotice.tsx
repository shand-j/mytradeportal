import { View } from "react-native";
import { Icon } from "./Icon";
import { Text } from "./Text";

export type AiProcessingNoticeProps = {
  context: "generate" | "refine" | "intake" | "photos" | "certificate";
  testID?: string;
};

const COPY = {
  generate:
    "AI processing: job details and attached photos are sent to a third-party AI provider to prepare the draft. Review every line before sending.",
  refine:
    "AI processing: quote details and your instructions are sent to a third-party AI provider. Review every change before sending.",
  intake:
    "AI processing: your description and photos are sent to a third-party AI provider to assess the request and prepare a draft. The electrician reviews the quote before sending it.",
  photos:
    "Photos are shared with the electrician. Optional AI photo analysis runs only when an approved UK/EEA processing route is enabled. Avoid documents or personal information in photos.",
  certificate:
    "AI processing: dictated results and eligible selected photos may be used to draft this report. Photos require an approved UK/EEA processing route. AI cannot certify compliance. A competent electrician must verify every field, test result and observation before issue.",
} as const;

export function AiProcessingNotice({ context, testID }: AiProcessingNoticeProps) {
  return (
    <View
      testID={testID ?? `ai-processing-${context}`}
      className="flex-row items-start gap-2 rounded-xl bg-slate-100 p-3"
    >
      <Icon name="sparkles" size={15} color="#475569" />
      <Text variant="caption" color="secondary" className="flex-1">
        {COPY[context]}
      </Text>
    </View>
  );
}
