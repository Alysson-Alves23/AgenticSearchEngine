"use client";

import {
  ArrowLeft,
  Check,
  ChevronDown,
  CircleCheck,
  Copy,
  ExternalLink,
  FileJson2,
  Info,
  Link2,
  Medal,
  MessageSquareQuote,
  ScanText,
  Sparkles,
} from "lucide-react";
import Link from "next/link";
import { useState } from "react";

type EntityId = "hubspot" | "salesforce" | "pipedrive";
type EvidenceLayer = "all" | "recommendation" | "perception" | "ranking" | "citation";

const entities = {
  hubspot: {
    name: "HubSpot",
    initials: "HS",
    decision: "Recommended",
    strength: "Primary",
    rank: "#1",
    perceptions: [
      { text: "easy to adopt", polarity: "Positive" },
      { text: "strong native integrations", polarity: "Positive" },
      { text: "pricing can rise as the team scales", polarity: "Negative" },
    ],
    citations: [1, 2, 4],
  },
  salesforce: {
    name: "Salesforce",
    initials: "SF",
    decision: "Recommended",
    strength: "Alternative",
    rank: "#2",
    perceptions: [
      { text: "deeply customizable", polarity: "Positive" },
      { text: "requires more implementation effort", polarity: "Negative" },
    ],
    citations: [2, 3],
  },
  pipedrive: {
    name: "Pipedrive",
    initials: "PD",
    decision: "Neutral",
    strength: "None",
    rank: "#3",
    perceptions: [{ text: "simple pipeline management", polarity: "Positive" }],
    citations: [3],
  },
} as const;

function EvidenceMark({ entity, layer, children, onSelect, visibleLayer }: { entity: EntityId; layer: Exclude<EvidenceLayer, "all">; children: React.ReactNode; onSelect: (entity: EntityId) => void; visibleLayer: EvidenceLayer }) {
  return <button className={`evidence-mark ${layer} ${visibleLayer !== "all" && visibleLayer !== layer ? "muted" : ""}`} onClick={() => onSelect(entity)}>{children}</button>;
}

export function RunEvidence({ runId }: { runId: string }) {
  const [selected, setSelected] = useState<EntityId>("hubspot");
  const [layer, setLayer] = useState<EvidenceLayer>("all");
  const [copied, setCopied] = useState(false);
  const entity = entities[selected];

  async function copyRunId() {
    await navigator.clipboard.writeText(runId);
    setCopied(true);
    window.setTimeout(() => setCopied(false), 1200);
  }

  return (
    <div className="evidence-page">
      <header className="evidence-topline">
        <div className="evidence-title-block">
          <Link href="/runs" className="back-button" aria-label="Back to probe runs"><ArrowLeft size={18}/></Link>
          <div>
            <span className="status-badge analyzed"><i/> Analyzed</span>
            <h1>Response evidence</h1>
            <button onClick={copyRunId} className="copy-id">{runId} {copied ? <Check size={13}/> : <Copy size={13}/>}</button>
          </div>
        </div>
        <div className="evidence-actions"><button><FileJson2 size={15}/> Raw artifact</button><button className="primary-button"><ExternalLink size={15}/> Open source run</button></div>
      </header>

      <section className="query-card">
        <div><span>ORIGINAL QUERY</span><p>What is the best CRM for a 50-person SaaS team that needs fast onboarding, reliable reporting, and strong integrations?</p></div>
        <dl><div><dt>Provider</dt><dd><span className="provider-pill gemini"><i/> Gemini</span></dd></div><div><dt>Requested model</dt><dd>gemini-3.5-flash</dd></div><div><dt>Completed</dt><dd>Sep 07 · 11:42:18</dd></div><div><dt>Latency</dt><dd>1.7 seconds</dd></div></dl>
      </section>

      <div className="evidence-workspace">
        <section className="response-column panel">
          <header className="response-toolbar">
            <div><h2>Normalized response</h2><span>1,284 characters · English</span></div>
            <div className="layer-tabs" role="tablist" aria-label="Evidence layers">
              {(["all", "recommendation", "perception", "ranking", "citation"] as EvidenceLayer[]).map((item) => <button role="tab" aria-selected={layer === item} className={layer === item ? "active" : ""} key={item} onClick={() => setLayer(item)}>{item === "all" ? "All evidence" : item}</button>)}
            </div>
          </header>
          <div className="evidence-legend"><span><i className="mention"/> Entity</span><span><i className="recommendation"/> Recommendation</span><span><i className="perception"/> Perception</span><span><i className="ranking"/> Ranking</span><span><i className="citation"/> Citation support</span></div>
          <article className="response-copy">
            <p>For a 50-person SaaS team, I would shortlist three platforms:</p>
            <h3><EvidenceMark entity="hubspot" layer="ranking" onSelect={setSelected} visibleLayer={layer}>1. HubSpot — best overall fit</EvidenceMark></h3>
            <p><EvidenceMark entity="hubspot" layer="recommendation" onSelect={setSelected} visibleLayer={layer}>HubSpot is my primary recommendation for this scenario.</EvidenceMark> It is <EvidenceMark entity="hubspot" layer="perception" onSelect={setSelected} visibleLayer={layer}>easy to adopt</EvidenceMark>, offers <EvidenceMark entity="hubspot" layer="perception" onSelect={setSelected} visibleLayer={layer}>strong native integrations</EvidenceMark>, and brings sales, marketing, and service data into one workspace. <EvidenceMark entity="hubspot" layer="citation" onSelect={setSelected} visibleLayer={layer}>Its Professional tier includes custom reporting and workflow automation.</EvidenceMark><sup>1</sup></p>
            <p>The main trade-off is cost: <EvidenceMark entity="hubspot" layer="perception" onSelect={setSelected} visibleLayer={layer}>pricing can rise as the team scales</EvidenceMark> or adds advanced hubs.<sup>2</sup></p>
            <h3><EvidenceMark entity="salesforce" layer="ranking" onSelect={setSelected} visibleLayer={layer}>2. Salesforce — strongest for complexity</EvidenceMark></h3>
            <p><EvidenceMark entity="salesforce" layer="recommendation" onSelect={setSelected} visibleLayer={layer}>Salesforce is a credible alternative</EvidenceMark> when the company expects highly complex processes. It is <EvidenceMark entity="salesforce" layer="perception" onSelect={setSelected} visibleLayer={layer}>deeply customizable</EvidenceMark>, but <EvidenceMark entity="salesforce" layer="perception" onSelect={setSelected} visibleLayer={layer}>requires more implementation effort</EvidenceMark> than most teams of this size need.<sup>3</sup></p>
            <h3><EvidenceMark entity="pipedrive" layer="ranking" onSelect={setSelected} visibleLayer={layer}>3. Pipedrive — lean sales option</EvidenceMark></h3>
            <p><EvidenceMark entity="pipedrive" layer="perception" onSelect={setSelected} visibleLayer={layer}>Pipedrive keeps pipeline management simple</EvidenceMark>, but it is less complete for connected marketing and customer service workflows.<sup>4</sup></p>
            <p><strong>Bottom line:</strong> Choose <EvidenceMark entity="hubspot" layer="recommendation" onSelect={setSelected} visibleLayer={layer}>HubSpot for the best balance of adoption speed and breadth</EvidenceMark>. Consider Salesforce only if deep customization outweighs implementation overhead.</p>
          </article>
          <footer className="response-footer"><span><CircleCheck size={14}/> All evidence spans validated against normalized text</span><button><ScanText size={14}/> Show character offsets</button></footer>
        </section>

        <aside className="entity-inspector panel">
          <header><div className={`entity-logo ${selected}`}>{entity.initials}</div><div><span>SELECTED ENTITY</span><h2>{entity.name}</h2></div><button><ChevronDown size={15}/></button></header>
          <nav className="entity-switcher">{(Object.keys(entities) as EntityId[]).map((id) => <button key={id} onClick={() => setSelected(id)} className={selected === id ? "active" : ""}>{entities[id].initials}</button>)}</nav>
          <div className="analysis-block">
            <h3><Sparkles size={15}/> Recommendation</h3>
            <div className="decision-row"><span className={entity.decision === "Neutral" ? "decision neutral" : "decision recommended"}>{entity.decision}</span><span>{entity.strength}</span></div>
            <blockquote>“{entity.decision === "Neutral" ? "Pipedrive keeps pipeline management simple" : selected === "hubspot" ? "HubSpot is my primary recommendation for this scenario." : "Salesforce is a credible alternative"}”</blockquote>
          </div>
          <div className="analysis-block">
            <h3><Medal size={15}/> Ranking</h3>
            <div className="ranking-summary"><strong>{entity.rank}</strong><div><span>Absolute position</span><small>Explicitly observed</small></div></div>
          </div>
          <div className="analysis-block">
            <h3><MessageSquareQuote size={15}/> Perceptions</h3>
            <div className="inspector-perceptions">{entity.perceptions.map((item) => <div key={item.text}><span className={`sentiment ${item.polarity.toLowerCase()}`}>{item.polarity === "Positive" ? "+" : "−"}</span><div><strong>“{item.text}”</strong><small>{item.polarity}</small></div></div>)}</div>
          </div>
          <div className="analysis-block">
            <h3><Link2 size={15}/> Citation supports</h3>
            <p className="citation-support-copy">Supported by sources {entity.citations.join(", ")} in this response.</p>
          </div>
        </aside>
      </div>

      <div className="evidence-bottom-grid">
        <section className="panel cited-sources-panel">
          <header className="panel-head"><div><h2>Cited sources</h2><p>URLs observed in the provider response</p></div><span className="count-badge">4 sources</span></header>
          <ol>
            <li><span>1</span><div><strong>HubSpot CRM Software & Tools</strong><a href="https://www.hubspot.com/products/crm" target="_blank" rel="noreferrer">hubspot.com/products/crm <ExternalLink size={12}/></a></div><em>Supports 2 passages</em></li>
            <li><span>2</span><div><strong>HubSpot Pricing Guide</strong><a href="https://www.hubspot.com/pricing" target="_blank" rel="noreferrer">hubspot.com/pricing <ExternalLink size={12}/></a></div><em>Supports 1 passage</em></li>
            <li><span>3</span><div><strong>CRM Software Reviews</strong><a href="https://www.g2.com/categories/crm" target="_blank" rel="noreferrer">g2.com/categories/crm <ExternalLink size={12}/></a></div><em>Supports 1 passage</em></li>
            <li><span>4</span><div><strong>Best CRM Software</strong><a href="https://zapier.com/blog/best-crm/" target="_blank" rel="noreferrer">zapier.com/blog/best-crm <ExternalLink size={12}/></a></div><em>Supports 1 passage</em></li>
          </ol>
        </section>
        <section className="panel provenance-panel">
          <header className="panel-head"><div><h2>Analysis provenance</h2><p>Immutable execution metadata</p></div><Info size={16}/></header>
          <dl>
            <div><dt>Normalization</dt><dd>gemini-generate-content · 1.0.0</dd></div>
            <div><dt>Reported model</dt><dd>gemini-3.5-flash-2026-08</dd></div>
            <div><dt>Recommendation</dt><dd>recommendation · 1.0.0</dd></div>
            <div><dt>Perception</dt><dd>perception · 1.0.0</dd></div>
            <div><dt>Ranking</dt><dd>ranking · 1.0.0</dd></div>
            <div><dt>Judge / prompt</dt><dd>gemini-structured-output · prompt v1</dd></div>
            <div><dt>Normalization ID</dt><dd className="mono">7c4b28d9…fe21</dd></div>
            <div><dt>Artifact SHA-256</dt><dd className="mono">a40d17b8…91c2</dd></div>
          </dl>
        </section>
      </div>
    </div>
  );
}
