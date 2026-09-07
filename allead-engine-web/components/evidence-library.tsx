"use client";

import { evidenceItems } from "@/lib/mock-data";
import { BookOpenText, ChevronDown, ExternalLink, Filter, Link2, Medal, MessageSquareQuote, Search, Sparkles, X } from "lucide-react";
import Link from "next/link";
import { useMemo, useState } from "react";

const typeIcons = { Recommendation: Sparkles, Perception: MessageSquareQuote, Ranking: Medal, Citation: Link2 };

export function EvidenceLibrary() {
  const [search, setSearch] = useState("");
  const [type, setType] = useState("All evidence");
  const [polarity, setPolarity] = useState("All polarities");
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const selected = evidenceItems.find((item) => item.id === selectedId);
  const visible = useMemo(() => evidenceItems.filter((item) => {
    const matchesSearch = `${item.text} ${item.context} ${item.brand} ${item.provider}`.toLowerCase().includes(search.toLowerCase());
    const matchesType = type === "All evidence" || item.type === type;
    const matchesPolarity = polarity === "All polarities" || item.polarity === polarity;
    return matchesSearch && matchesType && matchesPolarity;
  }), [polarity, search, type]);

  return (
    <>
      <section className="evidence-filter-bar panel">
        <div className="table-search"><Search size={16}/><input value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Search literal evidence or query context…"/></div>
        <label className="filter-select"><select value={type} onChange={(event) => setType(event.target.value)}><option>All evidence</option><option>Recommendation</option><option>Perception</option><option>Ranking</option><option>Citation</option></select><ChevronDown size={14}/></label>
        <label className="filter-select"><select value={polarity} onChange={(event) => setPolarity(event.target.value)}><option>All polarities</option><option>Positive</option><option>Negative</option><option>Neutral</option></select><ChevronDown size={14}/></label>
        <button className="filter-button"><Filter size={15}/> 30 days</button>
      </section>
      <section className="evidence-library-layout">
        <div className="evidence-results">
          <header><span><strong>{visible.length}</strong> evidence records</span><button>Newest first <ChevronDown size={14}/></button></header>
          {visible.length ? visible.map((item) => {
            const Icon = typeIcons[item.type as keyof typeof typeIcons];
            return <button className="evidence-record" key={item.id} onClick={() => setSelectedId(item.id)}><span className={`evidence-type-icon ${item.type.toLowerCase()}`}><Icon size={17}/></span><div className="evidence-record-main"><div><span className={`evidence-type-label ${item.type.toLowerCase()}`}>{item.type}</span><span className={`polarity-label ${item.polarity.toLowerCase()}`}>{item.polarity}</span><span className="brand-label">{item.brand}</span></div><blockquote>“{item.text}”</blockquote><p>{item.context}</p></div><div className="evidence-record-meta"><span className={`provider-pill ${item.provider.toLowerCase()}`}><i/>{item.provider}</span><time>{item.date}</time><code>{item.runId}</code></div><ExternalLink size={15}/></button>;
          }) : <div className="empty-state"><span><BookOpenText size={21}/></span><h3>No evidence found</h3><p>Try another evidence type, polarity, or search phrase.</p><button onClick={() => { setSearch(""); setType("All evidence"); setPolarity("All polarities"); }}>Clear filters</button></div>}
        </div>
        <aside className="evidence-facets panel"><header><h2>Evidence coverage</h2><p>Current filtered dataset</p></header><div className="facet-group"><h3>By analysis type</h3>{[["Recommendation", 786, 76], ["Perception", 1148, 100], ["Ranking", 629, 59], ["Citation", 1136, 96]].map(([name, count, width]) => <div key={name}><span>{name}</span><strong>{count}</strong><i><b style={{ width: `${width}%` }}/></i></div>)}</div><div className="facet-group"><h3>By provider</h3>{[["Gemini", "1,196", 100], ["OpenAI", "966", 80], ["Anthropic", "678", 57]].map(([name, count, width]) => <div key={name}><span>{name}</span><strong>{count}</strong><i><b style={{ width: `${width}%` }}/></i></div>)}</div><div className="audit-note"><BookOpenText size={17}/><p><strong>Literal by design</strong><span>Every item links to its exact span in the normalized response.</span></p></div></aside>
      </section>

      {selected && <><button className="drawer-scrim" aria-label="Close evidence details" onClick={() => setSelectedId(null)}/><aside className="evidence-drawer"><header><div><span>{selected.type.toUpperCase()} EVIDENCE</span><h2>Observed statement</h2></div><button onClick={() => setSelectedId(null)} aria-label="Close"><X size={19}/></button></header><div className="drawer-body"><div className="drawer-entity"><span className="brand-avatar orange">HS</span><div><small>ATTRIBUTED ENTITY</small><strong>{selected.brand}</strong></div></div><blockquote>“{selected.text}”</blockquote><dl><div><dt>Analysis type</dt><dd>{selected.type}</dd></div><div><dt>Polarity</dt><dd><span className={`polarity-label ${selected.polarity.toLowerCase()}`}>{selected.polarity}</span></dd></div><div><dt>Provider</dt><dd>{selected.provider}</dd></div><div><dt>Observed on</dt><dd>{selected.date}</dd></div><div><dt>Evidence ID</dt><dd><code>{selected.id}</code></dd></div><div><dt>Run ID</dt><dd><code>{selected.runId}</code></dd></div></dl><section><span>QUERY CONTEXT</span><p>{selected.context}</p></section><section><span>SPAN VALIDATION</span><p className="valid-span">Exact substring match confirmed</p></section></div><footer><Link href={`/runs/${selected.runId}`}>Open full evidence view <ExternalLink size={14}/></Link></footer></aside></>}
    </>
  );
}
