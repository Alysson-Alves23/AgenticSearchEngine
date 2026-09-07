import {
  ArrowDownRight,
  ArrowRight,
  ArrowUpRight,
  Bot,
  Braces,
  Check,
  ChevronDown,
  CircleDot,
  ExternalLink,
  Link2,
  Medal,
  MessageSquareQuote,
  MousePointer2,
  Sparkles,
} from "lucide-react";
import Link from "next/link";

const metrics = [
  { label: "Total probes", value: "2,840", trend: "+18.4%", tone: "up", detail: "vs. previous period", icon: Bot },
  { label: "Brand mentions", value: "1,924", trend: "+12.7%", tone: "up", detail: "67.7% mention rate", icon: MessageSquareQuote },
  { label: "Recommendations", value: "786", trend: "+8.2%", tone: "up", detail: "40.9% of mentions", icon: Sparkles },
  { label: "Top-3 presence", value: "63.8%", trend: "+4.1%", tone: "up", detail: "HubSpot across answers", icon: Medal },
  { label: "Answers with citations", value: "1,136", trend: "-1.4%", tone: "down", detail: "40.0% citation rate", icon: Link2 },
];

const providerRows = [
  { name: "Gemini", model: "3.5 Flash", share: 42, color: "#13B5B1" },
  { name: "OpenAI", model: "GPT-5.2", share: 34, color: "#284D70" },
  { name: "Anthropic", model: "Claude 4.5", share: 24, color: "#8CA1B4" },
];

const recent = [
  { id: "run_c82e9a", provider: "Gemini", query: "What is the best CRM for a 50-person SaaS team?", brand: "HubSpot", result: "Recommended", time: "4 min ago", color: "gemini" },
  { id: "run_0f4d21", provider: "OpenAI", query: "Compare HubSpot and Salesforce for fast-growing startups", brand: "HubSpot", result: "Ranked #2", time: "11 min ago", color: "openai" },
  { id: "run_48b771", provider: "Anthropic", query: "Which CRM has the easiest onboarding experience?", brand: "HubSpot", result: "Recommended", time: "18 min ago", color: "anthropic" },
];

export default function OverviewPage() {
  return (
    <div className="page-wrap overview-page">
      <section className="page-heading">
        <div>
          <div className="eyebrow"><CircleDot size={13} /> AI AGENT VISIBILITY</div>
          <h1>Overview</h1>
          <p>Monitor how leading AI agents describe, recommend, rank, and cite your brand.</p>
        </div>
        <div className="heading-actions">
          <button className="select-button" type="button">Last 30 days <ChevronDown size={15} /></button>
          <button className="brand-selector" type="button"><span className="mini-brand">H</span> HubSpot <ChevronDown size={15} /></button>
        </div>
      </section>

      <section className="metric-grid" aria-label="Key visibility metrics">
        {metrics.map((metric) => (
          <article className="metric-card" key={metric.label}>
            <div className="metric-card-top">
              <span className="metric-icon"><metric.icon size={18} strokeWidth={1.8} /></span>
              <span className={`metric-trend ${metric.tone}`}>
                {metric.tone === "up" ? <ArrowUpRight size={13} /> : <ArrowDownRight size={13} />}
                {metric.trend}
              </span>
            </div>
            <strong>{metric.value}</strong>
            <span>{metric.label}</span>
            <small>{metric.detail}</small>
          </article>
        ))}
      </section>

      <section className="overview-primary-grid">
        <article className="panel visibility-chart-card">
          <header className="panel-head">
            <div><h2>Visibility over time</h2><p>Observed outcomes across analyzed responses</p></div>
            <div className="chart-legend"><span><i className="teal" /> Mentioned</span><span><i className="navy" /> Recommended</span></div>
          </header>
          <div className="line-chart" aria-label="Visibility trend chart">
            <div className="chart-y-labels"><span>100%</span><span>75%</span><span>50%</span><span>25%</span><span>0%</span></div>
            <svg viewBox="0 0 720 240" preserveAspectRatio="none" role="img" aria-label="Mention and recommendation trends">
              <defs>
                <linearGradient id="mention-fill" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0" stopColor="#13B5B1" stopOpacity=".22" />
                  <stop offset="1" stopColor="#13B5B1" stopOpacity="0" />
                </linearGradient>
              </defs>
              <g className="chart-grid-lines"><path d="M0 12H720"/><path d="M0 66H720"/><path d="M0 120H720"/><path d="M0 174H720"/><path d="M0 228H720"/></g>
              <path className="chart-area" d="M0 157 C50 146 60 134 108 139 S180 128 218 121 S285 126 327 104 S396 91 436 98 S505 71 545 77 S620 55 654 60 S698 49 720 42 L720 228 L0 228 Z" />
              <path className="chart-line mention" d="M0 157 C50 146 60 134 108 139 S180 128 218 121 S285 126 327 104 S396 91 436 98 S505 71 545 77 S620 55 654 60 S698 49 720 42" />
              <path className="chart-line recommended" d="M0 196 C48 191 66 179 108 184 S176 170 218 176 S284 161 327 158 S397 146 436 151 S503 133 545 139 S612 122 654 126 S697 110 720 112" />
              <circle cx="654" cy="60" r="4" className="chart-point mention"/><circle cx="654" cy="126" r="4" className="chart-point recommended"/>
            </svg>
            <div className="chart-x-labels"><span>Aug 10</span><span>Aug 15</span><span>Aug 20</span><span>Aug 25</span><span>Aug 30</span><span>Sep 4</span><span>Sep 7</span></div>
          </div>
          <div className="chart-callout"><span>Sep 4</span><strong>72.4% mentioned</strong><small>41.8% recommended</small></div>
        </article>

        <article className="panel provider-card">
          <header className="panel-head"><div><h2>Provider mix</h2><p>2,840 probes analyzed</p></div><button className="panel-menu" aria-label="Provider chart options">•••</button></header>
          <div className="donut-wrap">
            <div className="donut"><div><strong>3</strong><span>providers</span></div></div>
            <div className="provider-list">
              {providerRows.map((provider) => (
                <div className="provider-row" key={provider.name}>
                  <i style={{ backgroundColor: provider.color }} />
                  <div><strong>{provider.name}</strong><span>{provider.model}</span></div>
                  <b>{provider.share}%</b>
                </div>
              ))}
            </div>
          </div>
          <div className="provider-insight"><Braces size={17} /><div><strong>Coverage is balanced</strong><span>No provider exceeds 50% of probe volume.</span></div></div>
        </article>
      </section>

      <section className="overview-secondary-grid">
        <article className="panel signals-card">
          <header className="panel-head"><div><h2>What agents are saying</h2><p>Literal perceptions attributed to HubSpot</p></div><Link href="/evidence">View evidence <ArrowRight size={14}/></Link></header>
          <div className="perception-cloud">
            <button><span className="sentiment positive">+</span><strong>“Easy to set up and use”</strong><em>42 responses</em></button>
            <button><span className="sentiment positive">+</span><strong>“Strong all-in-one platform”</strong><em>31 responses</em></button>
            <button><span className="sentiment positive">+</span><strong>“Excellent native integrations”</strong><em>24 responses</em></button>
            <button><span className="sentiment negative">−</span><strong>“Gets expensive as teams scale”</strong><em>19 responses</em></button>
            <button><span className="sentiment negative">−</span><strong>“Advanced reporting has a learning curve”</strong><em>11 responses</em></button>
          </div>
        </article>

        <article className="panel sources-card">
          <header className="panel-head"><div><h2>Top cited sources</h2><p>Domains supporting brand claims</p></div><Link href="/evidence">All sources <ArrowRight size={14}/></Link></header>
          <ol className="source-list">
            {[
              ["hubspot.com", "Product & knowledge base", "428", 92],
              ["g2.com", "Software reviews", "186", 68],
              ["forbes.com", "Editorial", "94", 47],
              ["zapier.com", "Comparison guides", "81", 39],
            ].map(([domain, type, count, width], index) => (
              <li key={domain}>
                <span className="rank-number">{index + 1}</span>
                <span className="source-favicon">{String(domain).charAt(0).toUpperCase()}</span>
                <div><strong>{domain}</strong><small>{type}</small><i><b style={{ width: `${width}%` }} /></i></div>
                <em>{count} cites</em>
                <ExternalLink size={14}/>
              </li>
            ))}
          </ol>
        </article>
      </section>

      <section className="panel recent-card">
        <header className="panel-head"><div><h2>Latest analyzed responses</h2><p>Recently completed probes with semantic evidence</p></div><Link href="/runs">View all runs <ArrowRight size={14}/></Link></header>
        <div className="recent-table-wrap">
          <table className="recent-table">
            <thead><tr><th>Provider</th><th>Query</th><th>Entity</th><th>Observed result</th><th>Completed</th><th><span className="sr-only">Open</span></th></tr></thead>
            <tbody>{recent.map((row) => (
              <tr key={row.id}>
                <td><span className={`provider-pill ${row.color}`}><i />{row.provider}</span></td>
                <td><Link href={`/runs/${row.id}`}><strong>{row.query}</strong><small>{row.id}</small></Link></td>
                <td><span className="entity-cell"><span className="mini-brand">H</span>{row.brand}</span></td>
                <td><span className={row.result.includes("Recommended") ? "result-badge positive" : "result-badge ranking"}>{row.result.includes("Recommended") ? <Check size={13}/> : <Medal size={13}/>} {row.result}</span></td>
                <td>{row.time}</td>
                <td><Link className="row-action" href={`/runs/${row.id}`} aria-label={`Open ${row.id}`}><MousePointer2 size={15}/></Link></td>
              </tr>
            ))}</tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
