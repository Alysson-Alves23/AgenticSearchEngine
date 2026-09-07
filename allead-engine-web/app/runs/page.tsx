import { PageHeader } from "@/components/page-header";
import { RunsView } from "@/components/runs-view";
import { ChevronDown, Plus } from "lucide-react";
import Link from "next/link";

export default function RunsPage() {
  return (
    <div className="page-wrap runs-page">
      <PageHeader title="Probe Runs" description="Trace every model response from captured evidence to semantic analysis.">
        <button className="select-button" type="button">Last 30 days <ChevronDown size={15}/></button>
        <Link className="primary-button" href="/queries"><Plus size={15}/> New probe</Link>
      </PageHeader>
      <RunsView />
    </div>
  );
}
