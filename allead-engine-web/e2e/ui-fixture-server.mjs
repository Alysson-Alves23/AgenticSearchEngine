// Isolated UI regression fixture. No provider calls, credentials, or production database.
// Run: node e2e/ui-fixture-server.mjs
// Open http://127.0.0.1:18086 with the app's dev server running on port 3000.
// Only public page/assets are read from the app; API requests stay in this fixture.
import { createServer } from "node:http";
import { connect } from "node:net";
const now = new Date().toISOString();
const count = { queued: 0, running: 0, succeeded: 8, failed: 0 };
const execution = { id: "qa-execution", workspaceId: "qa-workspace", status: "COMPLETED", logicalSamples: 8, repetitions: 1, capture: count, analysis: { ...count, pending: 0 }, createdAt: now };
const targets = [{ id: "qa-model", provider: "fixture", surface: "responses", model: "Modelo de teste", credentialProfileId: "fixture" }];
const protocols = [{ id: "qa-protocol", protocolKey: "baseline", version: "1", webSearch: "OFF", maxOutputTokens: 512 }];
const queries = [{ id: "qa-query", queryText: "Que plataforma você recomenda?", revision: 1 }];
const metric = (numerator, denominator = 8) => ({ numerator, denominator, value: denominator ? numerator / denominator : null });
const entity = (id, name, n) => ({ entity_id: id, canonical_name: name, eligible_probe_count: 8, mention_share: metric(n), recommendation_share: metric(Math.max(0, n - 2)), top_1_share: metric(2), top_3_share: metric(4), citation_share: metric(1), competitive_win_rate: { value: null, comparisons: 0, wins: 0, losses: 0 } });
const brands = [entity("qa-brand", "Marca de teste", 6), entity("qa-other", "Concorrente de teste", 3), entity("qa-zero", "Marca sem menções", 0)];
const text = "Marca de teste é uma opção recomendada neste exemplo fictício. Concorrente de teste também é uma alternativa.";
const runs = [{ run_id: "qa-run", query: queries[0].queryText, provider: "fixture", surface: "responses", requested_model: "Modelo de teste", reported_model: null, normalization_status: "NORMALIZED", entity_count: 2, mention_count: 2, recommended_count: 1, citation_support_count: 0, created_at: now }];
const runDetail = { sample: { queryRevision: 1, repetitionIndex: 1, target: targets[0], protocol: protocols[0] }, analysis: { ...runs[0], text_available: true, normalization: { response: { text }, document_sha256: "fixture" }, consolidated_analysis_id: "qa-analysis", capture: { outcome: "RESPONSE", http_status: 200, record_sha256: "fixture" }, mentions: [], recommendations: [], perceptions: [], rankings: [], citations: [], citation_supports: [] } };
const scope = { scopeType: "OVERALL", targetId: null, protocolVariantId: null, metricSnapshotId: "qa-snapshot" };
const overview = { id: "qa-snapshot", created_at: now, entities: brands, coverage: { selected_probe_count: 8, eligible_probe_count: 8, excluded_probe_count: 0, exclusions: {} } };
const server = createServer(async (req, res) => {
  const url = new URL(req.url, "http://127.0.0.1");
  if (!url.pathname.startsWith("/api/")) {
    if (req.method !== "GET" || !(url.pathname === "/" || url.pathname.startsWith("/_next/") || ["/allead-mark.svg", "/icon.svg", "/favicon.ico"].includes(url.pathname))) {
      res.writeHead(404);
      res.end();
      return;
    }
    try {
      const upstream = await fetch(new URL(req.url, "http://127.0.0.1:3000"));
      res.writeHead(upstream.status, { "Content-Type": upstream.headers.get("content-type") || "text/plain" });
      res.end(Buffer.from(await upstream.arrayBuffer()));
    } catch {
      res.writeHead(503);
      res.end("Start the local UI dev server on port 3000.");
    }
    return;
  }
  const path = url.pathname.replace("/api/v1", "");
  let body = "";
  for await (const chunk of req) body += chunk;
  let data;
  if (path === "/auth/me") data = { userId: "qa-user", displayName: "Validação visual", email: "fixture@example.test", memberships: [{ organizationId: "qa-organization", organizationName: "Workspace de pesquisa QA", organizationSlug: "qa", role: "OWNER" }] };
  else if (path === "/auth/csrf") data = { token: "fixture", headerName: "X-CSRF-TOKEN" };
  else if (path === "/workspaces") data = [{ id: "qa-workspace", organizationId: "qa-organization", name: "QA visual • dados fictícios", state: "ACTIVE" }];
  else if (path.endsWith("/entities")) data = brands.map((b, i) => ({ id: b.entity_id, canonicalName: b.canonical_name, role: i ? "COMPETITOR" : "OWNED", aliases: [], domains: [] }));
  else if (path.endsWith("/queries")) data = queries;
  else if (path.endsWith("/available-targets")) data = targets.map((t) => ({ ...t, operational: true, webSearchSupported: true }));
  else if (path.endsWith("/targets")) data = targets;
  else if (path.endsWith("/protocol-variants")) data = protocols;
  else if (path.endsWith("/executions/estimate")) {
    const p = JSON.parse(body);
    data = { queries: p.workspaceQueryIds.length, targets: p.targetIds.length, protocolVariants: p.protocolVariantIds.length, repetitions: p.repetitions, logicalSamples: p.repetitions, estimatedCaptureRequests: p.repetitions, maximumPossibleJudgeCalls: 3 * p.repetitions };
  } else if (path.endsWith("/executions")) data = req.method === "POST" ? { ...execution, id: "qa-created", logicalSamples: JSON.parse(body).repetitions } : [execution];
  else if (/\/executions\/[^/]+$/.test(path)) data = execution;
  else if (path.endsWith("/scopes")) data = [scope];
  else if (path.endsWith("/overview")) data = overview;
  else if (path.endsWith("/brands")) data = { snapshot_id: "qa-snapshot", items: brands };
  else if (/\/brands\/[^/]+$/.test(path)) data = { snapshot_id: "qa-snapshot", entity: brands.find((b) => path.endsWith(b.entity_id)), recommendation_examples: [{ run_id: "qa-run", decision: "RECOMMENDED", strength: "STRONG", evidence: { start: 0, end: 55, text: text.slice(0, 55) } }], perception_observations: [], ranking_observations: [], citation_support_observations: [] };
  else if (path.endsWith("/runs")) data = { items: runs, next_cursor: null };
  else if (path.endsWith("/runs/qa-run")) data = runDetail;
  else if (path.endsWith("/evidence")) data = { snapshot_id: "qa-snapshot", items: [{ run_id: "qa-run", evidence_type: "recommendation", entity_ids: ["qa-brand"], text, provider: "fixture", requested_model: "Modelo de teste", start: 0, end: 55 }], next_cursor: null };
  else if (path.endsWith("/sources")) data = { domains: [], unparseable_url_count: 0 };
  else if (path.endsWith("/comparisons")) data = [{ scope, metrics: overview }];
  res.writeHead(data === undefined ? 404 : 200, { "Content-Type": "application/json" });
  res.end(JSON.stringify(data ?? { detail: "Fixture route missing" }));
});
// Next dev waits for its HMR connection before hydrating.
server.on("upgrade", (req, socket, head) => {
  if (!req.url.startsWith("/_next/")) { socket.destroy(); return; }
  const upstream = connect(3000, "127.0.0.1", () => {
    upstream.write(req.method + " " + req.url + " HTTP/1.1\r\n" +
      Object.entries(req.headers).map(([key, value]) => key + ": " + value).join("\r\n") + "\r\n\r\n");
    upstream.write(head);
    socket.pipe(upstream).pipe(socket);
  });
  upstream.on("error", () => socket.destroy());
  socket.on("error", () => upstream.destroy());
  socket.on("close", () => upstream.destroy());
});
server.listen(18086, "127.0.0.1", () => console.log("UI fixtures on 127.0.0.1:18086 (synthetic data only)"));
