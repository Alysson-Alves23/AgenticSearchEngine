import { PageHeader } from "@/components/page-header";
import { QueriesView } from "@/components/queries-view";
import { ChevronDown } from "lucide-react";

export default function QueriesPage() {
  return <div className="page-wrap queries-page"><PageHeader title="Queries" description="Manage the prompts used to audit brand visibility across AI agents."><button className="select-button">All query groups <ChevronDown size={15}/></button></PageHeader><QueriesView/></div>;
}
