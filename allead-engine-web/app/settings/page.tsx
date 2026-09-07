import { PageHeader } from "@/components/page-header";
import { SettingsView } from "@/components/settings-view";

export default function SettingsPage() {
  return <div className="page-wrap settings-page"><PageHeader title="Settings" description="Configure your visibility workspace, providers, models, and retention policies."/><SettingsView/></div>;
}
