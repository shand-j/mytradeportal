import { Modal, Pressable, View } from "react-native";
import { Button } from "../ui/Button";
import { Text } from "../ui/Text";
import { ToolKitOptions } from "./ToolKitOptions";
import { JobStatus } from "../../types";

export type ToolKitMenuProps = {
  visible: boolean;
  onClose: () => void;
  jobStatus?: JobStatus;
  onEicr?: () => void;
  onCosts?: () => void;
};

export function ToolKitMenu({ visible, onClose, jobStatus, onEicr, onCosts }: ToolKitMenuProps) {
  return (
    <Modal visible={visible} transparent animationType="slide" onRequestClose={onClose}>
      <Pressable className="flex-1 justify-end bg-black/40" onPress={onClose}>
        <Pressable className="rounded-t-3xl bg-white p-4 gap-1" onPress={() => {}}>
          <Text variant="body" weight="semibold" align="center" className="pb-2">
            Tool Kit
          </Text>
          <ToolKitOptions
            jobStatus={jobStatus}
            onEicr={onEicr}
            onCosts={onCosts}
            onAfterPress={onClose}
          />
          <View className="pt-2">
            <Button testID="tool-kit-cancel" title="Cancel" variant="outline" onPress={onClose} />
          </View>
        </Pressable>
      </Pressable>
    </Modal>
  );
}
