import { RunEvidence } from "@/components/run-evidence";
import { probeRuns } from "@/lib/mock-data";

export const dynamicParams = false;

export function generateStaticParams() {
  return probeRuns.map((run) => ({ id: run.id }));
}

export default async function RunDetailPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <RunEvidence runId={id} />;
}
