import { useRouter } from "expo-router";
import { AccountingSettingsScreen } from "../../src/screens/trade/AccountingSettingsScreen";

export default function AccountingRoute() {
  const router = useRouter();
  return <AccountingSettingsScreen onClose={() => router.back()} />;
}
