import { Modal, Pressable, View } from "react-native";
import { Button } from "../ui/Button";
import { Text } from "../ui/Text";
import { JobStatus } from "../../types";

export type ToolKitMenuProps = {
  visible: boolean;
  onClose: () => void;
  jobStatus?: JobStatus;
  onEicr?: () => void;
  onCosts?: () => void;
};

type ToolOption = {
  id: string;
  title: string;
  subtitle: string;
  testID: string;
  enabled: boolean;
  onPress: () => void;
};

export function ToolKitMenu({ visible, onClose, jobStatus, onEicr, onCosts }: ToolKitMenuProps) {
  const options: ToolOption[] = [
    {
      id: "eicr",
      title: "EICR / certificates",
      subtitle: "AI-assisted Amendment 4 report",
      testID: "tool-kit-eicr",
      enabled: jobStatus === "completed" && !!onEicr,
      onPress: () => {
        onEicr?.();
        onClose();
      },
    },
    {
      id: "costs",
      title: "Job costs & live margin",
      subtitle: "Materials, wholesaler bills and profit",
      testID: "tool-kit-costs",
      enabled: !!onCosts,
      onPress: () => {
        onCosts?.();
        onClose();
      },
    },
    {
      id: "testing",
      title: "Testing aids",
      subtitle: "Coming soon",
      testID: "tool-kit-testing",
      enabled: false,
      onPress: () => {},
    },
  ];

  return (
    <Modal visible={visible} transparent animationType="slide" onRequestClose={onClose}>
      <Pressable className="flex-1 justify-end bg-black/40" onPress={onClose}>
        <Pressable className="rounded-t-3xl bg-white p-4 gap-1" onPress={() => {}}>
          <Text variant="body" weight="semibold" align="center" className="pb-2">
            Tool Kit
          </Text>
          {options.map((option, index) => (
            <Pressable
              key={option.id}
              testID={option.testID}
              onPress={option.enabled ? option.onPress : undefined}
              className={`py-3 ${index !== options.length - 1 ? "border-b border-slate-200" : ""}`}
              style={{ opacity: option.enabled ? 1 : 0.5 }}
            >
              <Text variant="body" weight="semibold">
                {option.title}
              </Text>
              <Text variant="caption" color="secondary">
                {option.subtitle}
              </Text>
            </Pressable>
          ))}
          <View className="pt-2">
            <Button testID="tool-kit-cancel" title="Cancel" variant="outline" onPress={onClose} />
          </View>
        </Pressable>
      </Pressable>
    </Modal>
  );
}
