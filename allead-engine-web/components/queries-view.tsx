"use client";

import { CalendarClock, Check, ChevronDown, CirclePlay, Layers3, Plus, Search, Sparkles, X } from "lucide-react";
import { useMemo, useState } from "react";

const initialQueries = [
  { group: "CRM discovery", query: "What is the best CRM for a 50-person SaaS team?", locale: "en-US", providers: 3, runs: 84, coverage: 100, lastRun: "4 min ago", status: "Active" },
  { group: "Competitive comparison", query: "Compare HubSpot and Salesforce for fast-growing startups", locale: "en-US", providers: 3, runs: 76, coverage: 96, lastRun: "11 min ago", status: "Active" },
  { group: "Onboarding", query: "Which CRM has the easiest onboarding experience?", locale: "en-US", providers: 3, runs: 61, coverage: 100, lastRun: "18 min ago", status: "Active" },
  { group: "Pricing perception", query: "Is HubSpot still worth the price for mid-market companies?", locale: "en-US", providers: 2, runs: 48, coverage: 88, lastRun: "58 min ago", status: "Active" },
  { group: "Brazil market", query: "Qual CRM oferece o melhor custo-benefício para PMEs brasileiras?", locale: "pt-BR", providers: 3, runs: 42, coverage: 93, lastRun: "2 hr ago", status: "Active" },
  { group: "DACH market", query: "Welches CRM eignet sich am besten für wachsende B2B-Teams?", locale: "de-DE", providers: 2, runs: 34, coverage: 91, lastRun: "5 hr ago", status: "Paused" },
];

export function QueriesView() {
  const [queries, setQueries] = useState(initialQueries);
  const [search, setSearch] = useState("");
  const [dialogOpen, setDialogOpen] = useState(false);
  const [draft, setDraft] = useState("");
  const visible = useMemo(() => queries.filter((item) => `${item.group} ${item.query} ${item.locale}`.toLowerCase().includes(search.toLowerCase())), [queries, search]);

  function addQuery(event: React.FormEvent) {
    event.preventDefault();
    if (!draft.trim()) return;
    setQueries((items) => [{ group: "New monitoring query", query: draft.trim(), locale: "en-US", providers: 3, runs: 0, coverage: 0, lastRun: "Not run", status: "Active" }, ...items]);
    setDraft("");
    setDialogOpen(false);
  }

  return (
    <>
      <div className="query-overview-grid"><article><span><Layers3 size={18}/></span><div><strong>14</strong><small>Query groups</small></div></article><article><span><Sparkles size={18}/></span><div><strong>62</strong><small>Tracked prompts</small></div></article><article><span><CirclePlay size={18}/></span><div><strong>186</strong><small>Runs scheduled today</small></div></article><article><span><CalendarClock size={18}/></span><div><strong>96.2%</strong><small>30-day provider coverage</small></div></article></div>
      <section className="panel queries-panel">
        <div className="table-toolbar"><div className="table-search"><Search size={16}/><input placeholder="Search monitored queries…" value={search} onChange={(event) => setSearch(event.target.value)}/></div><label className="filter-select"><select><option>All languages</option><option>English</option><option>Portuguese</option><option>German</option></select><ChevronDown size={14}/></label><button className="primary-button" onClick={() => setDialogOpen(true)}><Plus size={15}/> Add query</button></div>
        <div className="query-list-head"><span>Query & group</span><span>Language</span><span>Providers</span><span>Coverage</span><span>Last run</span><span>Status</span><span/></div>
        <div className="query-list">{visible.map((item) => <article key={item.query}><div><span>{item.group}</span><strong>{item.query}</strong><small>{item.runs} historical runs</small></div><span className="locale-pill">{item.locale}</span><div className="provider-dots"><i/><i/><i className={item.providers < 3 ? "off" : ""}/><small>{item.providers}</small></div><div className="coverage-cell"><span><i style={{ width: `${item.coverage}%` }}/></span><strong>{item.coverage}%</strong></div><span>{item.lastRun}</span><button className={`query-status ${item.status.toLowerCase()}`}>{item.status}</button><button className="row-action"><CirclePlay size={15}/></button></article>)}</div>
      </section>

      {dialogOpen && <div className="modal-backdrop" role="presentation" onMouseDown={() => setDialogOpen(false)}><section className="modal-card" role="dialog" aria-modal="true" aria-labelledby="new-query-title" onMouseDown={(event) => event.stopPropagation()}><header><div><span>NEW MONITORING QUERY</span><h2 id="new-query-title">Add a probe query</h2><p>This prompt will be evaluated across the selected AI providers.</p></div><button onClick={() => setDialogOpen(false)} aria-label="Close"><X size={19}/></button></header><form onSubmit={addQuery}><label>Original query<textarea autoFocus value={draft} onChange={(event) => setDraft(event.target.value)} placeholder="e.g. What is the best CRM for a growing SaaS team?"/></label><div className="form-grid"><label>Language<select defaultValue="en-US"><option>English (United States)</option><option>Portuguese (Brazil)</option><option>German (Germany)</option></select></label><label>Query group<input defaultValue="CRM discovery"/></label></div><fieldset><legend>Providers</legend><label><input type="checkbox" defaultChecked/> Gemini</label><label><input type="checkbox" defaultChecked/> OpenAI</label><label><input type="checkbox" defaultChecked/> Anthropic</label></fieldset><footer><button type="button" onClick={() => setDialogOpen(false)}>Cancel</button><button className="primary-button" type="submit"><Check size={15}/> Add query</button></footer></form></section></div>}
    </>
  );
}
