import { useRouter } from "expo-router";
import { PaymentMarginReportScreen } from "../../src/screens/trade/PaymentMarginReportScreen";

export default function PaymentMarginRoute() {
  const router = useRouter();
  return <PaymentMarginReportScreen onClose={() => router.back()} />;
}
