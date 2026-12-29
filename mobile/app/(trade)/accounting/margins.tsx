import { useRouter } from "expo-router";
import { MarginReportScreen } from "../../../src/screens/trade/MarginReportScreen";

export default function MarginReportRoute() {
  const router = useRouter();
  return <MarginReportScreen onClose={() => router.back()} />;
}
