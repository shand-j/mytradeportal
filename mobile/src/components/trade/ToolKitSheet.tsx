import { Modal, Pressable, ScrollView, View } from "react-native";
import { Button } from "../ui/Button";
import { Header } from "../ui/Header";
import { Icon } from "../ui/Icon";
import { Screen } from "../ui/Screen";
import { Text } from "../ui/Text";

type ToolItem = {
  id: string;
  title: string;
  subtitle: string;
  icon: "document" | "clipboard" | "hardware" | "shield";
  enabled: boolean;
  testID: string;
  onPress: () => void;
};

type ToolKitSheetProps = {
  open: boolean;
  onClose: () => void;
  jobId?: string;
  onCreateCertificate?: () => void;
};

export function ToolKitSheet({ open, onClose, jobId, onCreateCertificate }: ToolKitSheetProps) {
  const tools: ToolItem[] = [
    {
      id: "eicr",
      title: "Amendment 4 EICR",
      subtitle: jobId ? "AI-assisted condition report" : "Open from a completed job",
      icon: "document",
      enabled: !!jobId && !!onCreateCertificate,
      testID: "tool-kit-eicr",
      onPress: () => {
        onClose();
        onCreateCertificate?.();
      },
    },
    {
      id: "eic",
      title: "Electrical Installation Certificate (EIC)",
      subtitle: "Coming soon",
      icon: "clipboard",
      enabled: false,
      testID: "tool-kit-eic",
      onPress: () => {},
    },
    {
      id: "minor-works",
      title: "Minor Works Certificate",
      subtitle: "Coming soon",
      icon: "clipboard",
      enabled: false,
      testID: "tool-kit-minor-works",
      onPress: () => {},
    },
    {
      id: "testing",
      title: "Testing tools",
      subtitle: "Coming soon",
      icon: "hardware",
      enabled: false,
      testID: "tool-kit-testing",
      onPress: () => {},
    },
  ];

  return (
    <Modal visible={open} animationType="slide" onRequestClose={onClose}>
      <Screen>
        <Header title="Tool Kit" onBack={onClose} />
        <ScrollView className="flex-1" contentContainerClassName="gap-4 p-4 pb-8">
          <Text variant="body" color="secondary">
            Job-specific tools and certificates. Open a job to use its context-aware tools.
          </Text>
          {tools.map((tool) => (
            <Pressable
              key={tool.id}
              testID={tool.testID}
              disabled={!tool.enabled}
              onPress={tool.onPress}
            >
              <View
                className={`flex-row items-center gap-3 rounded-2xl bg-slate-100 p-4 ${!tool.enabled ? "opacity-50" : ""}`}
              >
                <Icon name={tool.icon} size={24} color="#0F1E26" />
                <View className="flex-1">
                  <Text variant="body" weight="semibold">
                    {tool.title}
                  </Text>
                  <Text variant="caption" color="secondary">
                    {tool.subtitle}
                  </Text>
                </View>
                {tool.enabled && <Icon name="navigate" size={18} color="#0F1E26" />}
              </View>
            </Pressable>
          ))}
          <Button title="Close" variant="outline" onPress={onClose} />
        </ScrollView>
      </Screen>
    </Modal>
  );
}
