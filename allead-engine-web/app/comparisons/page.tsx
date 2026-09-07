import { ComparisonsView } from "@/components/comparisons-view";
import { PageHeader } from "@/components/page-header";
import { GitCompareArrows } from "lucide-react";

export default function ComparisonsPage() {
  return <div className="page-wrap comparisons-page"><PageHeader title="Compare Brands" description="Understand relative visibility without collapsing evidence into a single opaque score."><button className="primary-button"><GitCompareArrows size={15}/> Save comparison</button></PageHeader><ComparisonsView/></div>;
}
