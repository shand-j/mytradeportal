import { useState } from "react";
import { ScrollView, View } from "react-native";
import { useRouter } from "expo-router";
import { Button } from "../../components/ui/Button";
import { Header } from "../../components/ui/Header";
import { Screen } from "../../components/ui/Screen";
import { Text } from "../../components/ui/Text";
import { ToolKitMenu } from "../../components/trade/ToolKitMenu";

export function ToolKitScreen() {
  const router = useRouter();
  const [menuOpen, setMenuOpen] = useState(false);

  return (
    <Screen>
      <Header title="Tool Kit" onBack={() => router.back()} />
      <ScrollView className="flex-1" contentContainerClassName="gap-4 pb-4">
        <Text variant="body" color="secondary">
          Job-specific tools and testing aids. The EICR tool opens directly from a completed job.
        </Text>
        <View className="rounded-2xl bg-slate-100 p-4 gap-3">
          <Button
            testID="tool-kit-open-menu"
            title="Open tool kit menu"
            variant="outline"
            onPress={() => setMenuOpen(true)}
          />
        </View>
        <ToolKitMenu visible={menuOpen} onClose={() => setMenuOpen(false)} />
      </ScrollView>
    </Screen>
  );
}
