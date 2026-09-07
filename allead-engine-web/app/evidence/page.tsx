import { EvidenceLibrary } from "@/components/evidence-library";
import { PageHeader } from "@/components/page-header";
import { ArrowDownToLine } from "lucide-react";

export default function EvidencePage() {
  return <div className="page-wrap evidence-library-page"><PageHeader title="Evidence Library" description="Browse the literal response spans behind every semantic observation."><button className="select-button"><ArrowDownToLine size={15}/> Export evidence</button></PageHeader><EvidenceLibrary/></div>;
}
