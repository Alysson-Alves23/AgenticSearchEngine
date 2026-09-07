"use client";

import { probeRuns, type ProbeRun } from "@/lib/mock-data";
import {
  ArrowDownToLine,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  CircleCheck,
  Clock3,
  Eye,
  Filter,
  Search,
  SlidersHorizontal,
} from "lucide-react";
import Link from "next/link";
import { useMemo, useState } from "react";

function statusClass(status: ProbeRun["status"]) {
  return status.toLowerCase().replace(" ", "-");
}

export function RunsView() {
  const [query, setQuery] = useState("");
  const [provider, setProvider] = useState("All providers");
  const [status, setStatus] = useState("All statuses");

  const rows = useMemo(() => probeRuns.filter((run) => {
    const searchable = `${run.id} ${run.query} ${run.model} ${run.entities.join(" ")}`.toLowerCase();
    return searchable.includes(query.toLowerCase())
      && (provider === "All providers" || run.provider === provider)
      && (status === "All statuses" || run.status === status);
  }), [provider, query, status]);

  function exportCsv() {
    const header = ["run_id", "created_at", "provider", "model", "query", "status", "entities", "recommendation", "ranking", "citations"];
    const records = rows.map((run) => [run.id, run.createdAt, run.provider, run.model, run.query, run.status, run.entities.join(" | "), run.recommendation, run.ranking, String(run.citations)]);
    const csv = [header, ...records].map((record) => record.map((value) => `"${value.replaceAll('"', '""')}"`).join(",")).join("\n");
    const url = URL.createObjectURL(new Blob([csv], { type: "text/csv" }));
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = "allead-engine-probe-runs.csv";
    anchor.click();
    URL.revokeObjectURL(url);
  }

  return (
    <>
      <section className="run-summary-strip">
        <div><CircleCheck size={17}/><span><strong>236</strong> analyzed</span></div>
        <div><Clock3 size={17}/><span><strong>4</strong> processing</span></div>
        <div><span className="summary-dot muted"/><span><strong>6</strong> no response</span></div>
        <div><span className="summary-dot warning"/><span><strong>2</strong> unsupported</span></div>
        <button onClick={exportCsv}><ArrowDownToLine size={15}/> Export visible rows</button>
      </section>

      <section className="panel runs-panel">
        <div className="table-toolbar">
          <div className="table-search"><Search size={16}/><input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search by query, run ID, model, or entity…" aria-label="Search probe runs"/></div>
          <label className="filter-select"><span className="sr-only">Provider</span><select value={provider} onChange={(event) => setProvider(event.target.value)}><option>All providers</option><option>Gemini</option><option>OpenAI</option><option>Anthropic</option></select><ChevronDown size={14}/></label>
          <label className="filter-select"><span className="sr-only">Status</span><select value={status} onChange={(event) => setStatus(event.target.value)}><option>All statuses</option><option>Analyzed</option><option>Processing</option><option>No response</option><option>Unsupported</option></select><ChevronDown size={14}/></label>
          <button className="filter-button" type="button"><SlidersHorizontal size={15}/> More filters <span>2</span></button>
        </div>

        {rows.length ? (
          <div className="audit-table-wrap">
            <table className="audit-table">
              <thead><tr><th><input type="checkbox" aria-label="Select all runs"/></th><th>Run / created</th><th>Provider & model</th><th>Original query</th><th>Status</th><th>Entities</th><th>Recommendation</th><th>Ranking</th><th>Citations</th><th><span className="sr-only">Open</span></th></tr></thead>
              <tbody>
                {rows.map((run) => (
                  <tr key={run.id}>
                    <td><input type="checkbox" aria-label={`Select ${run.id}`}/></td>
                    <td><Link className="run-id" href={`/runs/${run.id}`}>{run.id}</Link><small>{run.createdAt}</small></td>
                    <td><span className={`provider-pill ${run.provider.toLowerCase()}`}><i/>{run.provider}</span><small>{run.model}</small></td>
                    <td><Link className="query-link" href={`/runs/${run.id}`}>{run.query}</Link><small>Duration {run.duration}</small></td>
                    <td><span className={`status-badge ${statusClass(run.status)}`}><i/>{run.status}</span></td>
                    <td><div className="avatar-stack">{run.entities.slice(0, 3).map((entity) => <span key={entity} title={entity}>{entity.slice(0, 1)}</span>)}</div>{run.entities.length ? <small>{run.entities.length} found</small> : <small>None</small>}</td>
                    <td><span className={run.recommendation.includes("Primary") ? "cell-signal positive" : "cell-signal"}>{run.recommendation}</span></td>
                    <td><span className={run.ranking.includes("#") ? "cell-signal ranking" : "cell-signal"}>{run.ranking}</span></td>
                    <td><strong className="citation-count">{run.citations}</strong></td>
                    <td><Link className="row-action" href={`/runs/${run.id}`} aria-label={`Inspect ${run.id}`}><Eye size={15}/></Link></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <div className="empty-state"><span><Filter size={21}/></span><h3>No runs match these filters</h3><p>Clear one or more filters to restore the audit trail.</p><button onClick={() => { setQuery(""); setProvider("All providers"); setStatus("All statuses"); }}>Clear filters</button></div>
        )}
        <footer className="table-footer"><span>Showing <strong>{rows.length}</strong> of 248 runs</span><div><button disabled><ChevronLeft size={15}/></button><button className="active">1</button><button>2</button><button>3</button><span>…</span><button>31</button><button><ChevronRight size={15}/></button></div></footer>
      </section>
    </>
  );
}
