import { Pressable, View } from "react-native";
import { Text } from "./Text";

export type CheckboxProps = {
  label: string;
  checked: boolean;
  onChange: (checked: boolean) => void;
  testID?: string;
};

export function Checkbox({ label, checked, onChange, testID }: CheckboxProps) {
  return (
    <Pressable
      testID={testID}
      onPress={() => onChange(!checked)}
      className="flex-row items-start gap-3 py-2"
      accessibilityRole="checkbox"
      accessibilityState={{ checked }}
    >
      <View
        className={`mt-0.5 h-5 w-5 rounded border-2 ${
          checked ? "border-slate-900 bg-slate-900" : "border-slate-300 bg-white"
        } items-center justify-center`}
      >
        {checked && <View className="h-2.5 w-2.5 rounded-sm bg-white" />}
      </View>
      <Text variant="body" className="flex-1">
        {label}
      </Text>
    </Pressable>
  );
}
