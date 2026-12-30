import { ScrollView, View } from "react-native";
import { useRouter } from "expo-router";
import { Header } from "../../components/ui/Header";
import { Screen } from "../../components/ui/Screen";
import { Text } from "../../components/ui/Text";
import { ToolKitOptions } from "../../components/trade/ToolKitOptions";

export function ToolKitScreen() {
  const router = useRouter();

  return (
    <Screen>
      <Header title="Tool Kit" onBack={() => router.back()} />
      <ScrollView className="flex-1" contentContainerClassName="gap-4 pb-4">
        <Text variant="body" color="secondary">
          Job-specific tools and testing aids. Tools are enabled when you open them from a job.
        </Text>
        <View className="rounded-2xl bg-slate-100 p-4 gap-1">
          <ToolKitOptions />
        </View>
      </ScrollView>
    </Screen>
  );
}
