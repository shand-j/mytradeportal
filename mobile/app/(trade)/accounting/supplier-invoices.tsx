import { useRouter } from "expo-router";
import { SupplierInvoicesScreen } from "../../../src/screens/trade/SupplierInvoicesScreen";

export default function SupplierInvoicesRoute() {
  const router = useRouter();
  return <SupplierInvoicesScreen onClose={() => router.back()} />;
}
