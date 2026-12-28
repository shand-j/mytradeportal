import { View } from "react-native";
import { Icon } from "./Icon";
import { Text } from "./Text";

export function HomeownerMessagingNotice() {
  return (
    <View
      testID="homeowner-messaging-notice"
      className="flex-row items-start gap-2 rounded-xl bg-slate-100 p-3"
    >
      <Icon name="info" size={15} color="#475569" />
      <Text variant="caption" color="secondary" className="flex-1">
        Only send job-related messages to accurate customer contact details. Do not send unsolicited marketing.
      </Text>
    </View>
  );
}
