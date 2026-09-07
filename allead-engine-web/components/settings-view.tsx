"use client";

import { Bell, Boxes, Building2, Check, ChevronRight, Database, KeyRound, Palette, ShieldCheck, Users } from "lucide-react";
import { useState } from "react";

const tabs = [
  { id: "workspace", label: "Workspace", icon: Building2 },
  { id: "providers", label: "Providers & models", icon: Boxes },
  { id: "team", label: "Team", icon: Users },
  { id: "retention", label: "Data retention", icon: Database },
  { id: "integrations", label: "API & integrations", icon: KeyRound },
  { id: "notifications", label: "Notifications", icon: Bell },
];

function Toggle({ initial = false }: { initial?: boolean }) { const [on, setOn] = useState(initial); return <button type="button" aria-pressed={on} className={`toggle ${on ? "on" : ""}`} onClick={() => setOn(!on)}><i/></button>; }

export function SettingsView() {
  const [tab, setTab] = useState("providers");
  const [saved, setSaved] = useState(false);
  return <div className="settings-layout"><nav className="settings-nav panel">{tabs.map((item) => <button key={item.id} className={tab === item.id ? "active" : ""} onClick={() => setTab(item.id)}><item.icon size={17}/><span>{item.label}</span><ChevronRight size={14}/></button>)}</nav><section className="settings-content panel">
    {tab === "providers" ? <><header><span><Boxes size={18}/></span><div><h2>Providers & models</h2><p>Models used for capture and semantic analysis.</p></div></header><div className="settings-section"><div className="setting-title"><div><h3>Capture providers</h3><p>Choose which agent surfaces participate in scheduled probe runs.</p></div></div>{[
      ["Gemini", "Generate Content", "gemini-3.5-flash", true, "Connected"],
      ["OpenAI", "Responses API", "gpt-5.2", true, "Connected"],
      ["Anthropic", "Messages API", "claude-4.5-sonnet", true, "Connected"],
    ].map(([name, surface, model, initial, status]) => <article className="provider-setting" key={String(name)}><span className={`provider-logo ${String(name).toLowerCase()}`}>{String(name).slice(0,1)}</span><div><strong>{name}</strong><small>{surface}</small></div><code>{model}</code><span className="connection-status"><i/>{status}</span><Toggle initial={Boolean(initial)}/></article>)}</div><div className="settings-section"><div className="setting-title"><div><h3>Semantic judges</h3><p>Structured-output models classify recommendation, perception, and ranking.</p></div><span className="secure-badge"><ShieldCheck size={14}/> Server-side credentials</span></div><div className="judge-config"><label>Provider<select defaultValue="Gemini"><option>Gemini</option><option>Local Ollama</option></select></label><label>Requested model<select defaultValue="gemini-3.5-flash"><option>gemini-3.5-flash</option><option>gemini-3.5-flash-lite</option><option>qwen2.5:1.5b</option></select></label><label>Timeout<input defaultValue="30 seconds"/></label></div><div className="judge-flags"><span><Check size={13}/> Structured output</span><span><Check size={13}/> Literal span anchoring</span><span><Check size={13}/> Execution provenance</span></div></div><footer><button onClick={() => setSaved(false)}>Discard changes</button><button className="primary-button" onClick={() => { setSaved(true); window.setTimeout(() => setSaved(false), 1700); }}>{saved ? <><Check size={15}/> Saved</> : "Save configuration"}</button></footer></> : <div className="settings-placeholder"><span><Palette size={23}/></span><h2>{tabs.find((item) => item.id === tab)?.label}</h2><p>This prototype includes the structure and interaction state for this workspace setting.</p><div><label>Workspace preference<input defaultValue="Northwind Global"/></label><label>Default behavior<select><option>Use workspace default</option></select></label><button className="primary-button">Save changes</button></div></div>}
  </section></div>;
}
