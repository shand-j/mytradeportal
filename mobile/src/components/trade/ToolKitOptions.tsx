import { Pressable, View } from "react-native";
import { Text } from "../ui/Text";
import { JobStatus } from "../../types";

export type ToolKitOptionsProps = {
  jobStatus?: JobStatus;
  onEicr?: () => void;
  onCosts?: () => void;
  onAfterPress?: () => void;
};

type ToolOption = {
  id: string;
  title: string;
  availableSubtitle: string;
  unavailableSubtitle: string;
  testID: string;
  enabled: boolean;
  onPress?: () => void;
};

export function ToolKitOptions({
  jobStatus,
  onEicr,
  onCosts,
  onAfterPress,
}: ToolKitOptionsProps) {
  const options: ToolOption[] = [
    {
      id: "eicr",
      title: "EICR / certificates",
      availableSubtitle: "AI-assisted Amendment 4 report",
      unavailableSubtitle:
        jobStatus === "completed" ? "AI-assisted Amendment 4 report" : "Open from a completed job",
      testID: "tool-kit-eicr",
      enabled: jobStatus === "completed" && !!onEicr,
      onPress: onEicr,
    },
    {
      id: "costs",
      title: "Job costs & live margin",
      availableSubtitle: "Materials, wholesaler bills and profit",
      unavailableSubtitle: "Open from a job",
      testID: "tool-kit-costs",
      enabled: !!onCosts,
      onPress: onCosts,
    },
    {
      id: "testing",
      title: "Testing aids",
      availableSubtitle: "Coming soon",
      unavailableSubtitle: "Coming soon",
      testID: "tool-kit-testing",
      enabled: false,
      onPress: undefined,
    },
  ];

  const handlePress = (handler?: () => void) => {
    handler?.();
    onAfterPress?.();
  };

  return (
    <View className="gap-1">
      {options.map((option, index) => (
        <Pressable
          key={option.id}
          testID={option.testID}
          onPress={option.enabled ? () => handlePress(option.onPress) : undefined}
          className={`py-3 ${index !== options.length - 1 ? "border-b border-slate-200" : ""}`}
          style={{ opacity: option.enabled ? 1 : 0.5 }}
          accessibilityRole="button"
          accessibilityState={{ disabled: !option.enabled }}
        >
          <Text variant="body" weight="semibold">
            {option.title}
          </Text>
          <Text variant="caption" color="secondary">
            {option.enabled ? option.availableSubtitle : option.unavailableSubtitle}
          </Text>
        </Pressable>
      ))}
    </View>
  );
}
