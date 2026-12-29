import { useLocalSearchParams, useRouter } from "expo-router";
import { JobCostingScreen } from "../../../src/screens/trade/JobCostingScreen";

export default function JobCostingRoute() {
  const { jobId } = useLocalSearchParams<{ jobId: string }>();
  const router = useRouter();
  if (!jobId) return null;
  return <JobCostingScreen jobId={jobId} onClose={() => router.back()} />;
}
