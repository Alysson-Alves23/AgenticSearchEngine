"use client";

import Image from "next/image";
import { useCallback, useEffect, useMemo, useState, type FormEvent, type ReactNode } from "react";
import {
  ArrowRight,
  BarChart3,
  Check,
  ChevronDown,
  CircleAlert,
  CircleHelp,
  ClipboardList,
  FileText,
  Globe2,
  LayoutDashboard,
  LoaderCircle,
  Menu,
  Plus,
  RefreshCw,
  Settings2,
  ShieldCheck,
  Target,
  Users,
} from "lucide-react";
import { api, ProductApiError } from "@/lib/product-api";
import type {
  EntityDetailResponse,
  EntityListResponse,
  EntityMetricSummary,
  EntityVisibilityMetrics,
  EvidenceHistoryResponse,
  MetricSnapshotDetailResponse,
  SourcesResponse,
  SnapshotRunDetailResponse,
  SnapshotRunHistoryResponse,
} from "@/lib/analysis-types";

type Membership = {
  organizationId: string;
  organizationName: string;
  organizationSlug: string;
  role: string;
};

type Profile = {
  userId: string;
  displayName: string;
  email: string;
  memberships: Membership[];
};

type Workspace = {
  id: string;
  name: string;
  organizationId: string;
  slug: string;
  state: string;
};

type Entity = {
  id: string;
  canonicalName: string;
  role: "OWNED" | "COMPETITOR" | string;
  aliases: string[];
  domains: string[];
  state: string;
};

type Query = {
  id: string;
  queryText: string;
  label: string | null;
  revision: number;
  state: string;
};

type Target = {
  id: string;
  provider: string;
  surface: string;
  model: string;
  credentialProfileId: string;
  options?: unknown;
  state?: string;
};

type TargetDraft = Omit<Target, "id" | "options" | "state"> & { options: Record<string, never> };

type Capability = {
  provider: string;
  surface: string;
  model: string;
  credentialProfileId: string;
  operational: boolean;
  webSearchSupported: boolean;
};

type Protocol = {
  id: string;
  protocolKey: string;
  version: string;
  instructions: string;
  webSearch: string;
  maxOutputTokens: number;
  state?: string;
};

type Counts = {
  queued: number;
  pending?: number;
  running: number;
  succeeded: number;
  failed: number;
};

type Execution = {
  id: string;
  workspaceId: string;
  status: string;
  logicalSamples: number;
  repetitions: number;
  capture: Counts;
  analysis: Counts;
  createdAt: string;
  queuedAt: string | null;
  startedAt: string | null;
  finishedAt: string | null;
  errorCode: string | null;
};

type Scope = {
  scopeType: string;
  targetId: string | null;
  protocolVariantId: string | null;
  metricSnapshotId: string;
};

type Estimate = {
  queries: number;
  targets: number;
  protocolVariants: number;
  repetitions: number;
  logicalSamples: number;
  estimatedCaptureRequests: number;
  maximumPossibleJudgeCalls: number;
};

type RunResult = {
  sample: {
    queryRevision: number;
    repetitionIndex: number;
    target: Target;
    protocol: Protocol;
  };
  analysis: SnapshotRunDetailResponse;
};

type Tab = (typeof tabs)[number];
type ApiProblem = { status?: number; message: string };
type Highlight = { start: number; end: number };

const tabs = [
  "Configuração",
  "Execuções",
  "Overview",
  "Brands",
  "Runs",
  "Evidence",
  "Sources",
  "Comparações",
] as const;

const terminal = new Set(["COMPLETED", "FAILED", "PARTIAL_FAILED", "CANCELLED"]);
const statusNames: Record<string, string> = {
  CREATED: "Criada",
  QUEUED: "Na fila",
  CAPTURING: "Coletando",
  ANALYZING: "Analisando",
  FINALIZING: "Finalizando",
  COMPLETED: "Concluída",
  FAILED: "Falhou",
  PARTIAL_FAILED: "Falha parcial",
  CANCELLED: "Cancelada",
};

function problem(error: unknown): ApiProblem {
  if (error instanceof ProductApiError) return { status: error.status, message: error.message };
  if (error instanceof Error) return { message: error.message };
  return { message: "Não foi possível concluir a operação." };
}

function formatDate(value: string | null | undefined) {
  if (!value) return "—";
  try {
    return new Intl.DateTimeFormat("pt-BR", { dateStyle: "medium", timeStyle: "short" }).format(new Date(value));
  } catch {
    return value;
  }
}

function shortId(value: string) {
  return value.length > 18 ? `${value.slice(0, 8)}…${value.slice(-6)}` : value;
}

function initials(value: string) {
  return value.split(/\s+/).filter(Boolean).slice(0, 2).map((part) => part[0]).join("").toUpperCase();
}

function externalUrl(value: string) {
  try {
    const parsed = new URL(value);
    return ["http:", "https:"].includes(parsed.protocol) ? parsed.href : undefined;
  } catch {
    return undefined;
  }
}

function ErrorBanner({ error }: { error: ApiProblem | null }) {
  if (!error) return null;
  const title = error.status === 403
    ? "Acesso não autorizado"
    : error.status === 429
      ? "Limite operacional atingido"
      : error.status === 503
        ? "Serviço indisponível"
        : "Não foi possível concluir";
  return <div className="production-error" role="alert"><CircleAlert size={17} /><div><strong>{title}</strong><span>{error.message}</span></div></div>;
}

function StatusBadge({ status }: { status: string }) {
  const tone = status === "COMPLETED" ? "success" : status.includes("FAILED") || status === "CANCELLED" ? "danger" : "active";
  return <span className={`production-status ${tone}`}><i />{statusNames[status] || status}</span>;
}

function EmptyState({ title, copy, action }: { title: string; copy: string; action?: ReactNode }) {
  return <div className="empty-state"><span><CircleHelp size={21} /></span><h3>{title}</h3><p>{copy}</p>{action}</div>;
}

function LoadingState({ label = "Carregando dados reais…" }: { label?: string }) {
  return <div className="production-loading"><LoaderCircle size={19} className="spin" /><span>{label}</span></div>;
}

function MetricCards({ metrics }: { metrics: EntityVisibilityMetrics | EntityMetricSummary }) {
  const items = [
    ["Mention Share", metrics.mention_share],
    ["Recommendation Share", metrics.recommendation_share],
    ["Top-1 Share", metrics.top_1_share],
    ["Top-3 Share", metrics.top_3_share],
    ["Citation Share", metrics.citation_share],
  ] as const;
  return <div className="production-metrics">{items.map(([name, value]) => <div key={name}><small>{name}</small><strong>{value.value === null ? "Sem observações elegíveis" : `${(value.value * 100).toFixed(1)}%`}</strong><span>{value.numerator} / {value.denominator}</span></div>)}<div><small>Competitive Win Rate</small><strong>{metrics.competitive_win_rate.value === null ? "Sem comparações elegíveis" : `${(metrics.competitive_win_rate.value * 100).toFixed(1)}%`}</strong><span>{metrics.competitive_win_rate.wins} / {metrics.competitive_win_rate.comparisons}</span></div></div>;
}

function Coverage({ coverage }: { coverage: MetricSnapshotDetailResponse["coverage"] }) {
  const exclusions = Object.entries(coverage.exclusions).filter(([, count]) => count > 0);
  return <div className="production-coverage"><div><strong>{coverage.selected_probe_count}</strong><span>selecionadas</span></div><div><strong>{coverage.eligible_probe_count}</strong><span>elegíveis</span></div><div><strong>{coverage.excluded_probe_count}</strong><span>excluídas</span></div>{exclusions.length > 0 && <div className="coverage-reasons"><span>Motivos de exclusão</span>{exclusions.map(([name, count]) => <em key={name}>{name.replaceAll("_", " ")}: {count}</em>)}</div>}</div>;
}

function scopeText(scope: Scope, targets: Target[], protocols: Protocol[]) {
  if (scope.scopeType === "OVERALL") return "Overall";
  const target = targets.find((item) => item.id === scope.targetId);
  const protocol = protocols.find((item) => item.id === scope.protocolVariantId);
  return `${target?.model || "Modelo histórico"} · ${protocol?.protocolKey || "Protocolo histórico"}`;
}

function protocolSupportsTargets(
  protocol: Protocol,
  targetIds: string[],
  targets: Target[],
  available: Capability[],
) {
  if (protocol.webSearch === "OFF") return true;
  if (!targetIds.length) return false;
  return targetIds.every((targetId) => {
    const target = targets.find((item) => item.id === targetId);
    if (!target) return false;
    return available.some(
      (capability) =>
        capability.provider === target.provider &&
        capability.surface === target.surface &&
        capability.model === target.model &&
        capability.credentialProfileId === target.credentialProfileId &&
        capability.webSearchSupported,
    );
  });
}

function highlightedText(text: string, highlight: Highlight | null) {
  if (!highlight || highlight.start < 0 || highlight.end < highlight.start || highlight.end > text.length) return text;
  return <>{text.slice(0, highlight.start)}<mark>{text.slice(highlight.start, highlight.end)}</mark>{text.slice(highlight.end)}</>;
}

function FormField({ label, children }: { label: string; children: ReactNode }) {
  return <label className="production-field"><span>{label}</span>{children}</label>;
}

function SectionHeader({ title, copy, action }: { title: string; copy?: string; action?: ReactNode }) {
  return <header className="panel-head"><div><h2>{title}</h2>{copy && <p>{copy}</p>}</div>{action}</header>;
}

export function ProductionApp({ initialTab = "Overview" }: { initialTab?: Tab }) {
  const [profile, setProfile] = useState<Profile | null>(null);
  const [booting, setBooting] = useState(true);
  const [register, setRegister] = useState(false);
  const [error, setError] = useState<ApiProblem | null>(null);
  const [busy, setBusy] = useState(false);
  const [tab, setTab] = useState<Tab>(initialTab);
  const [workspaces, setWorkspaces] = useState<Workspace[]>([]);
  const [workspace, setWorkspace] = useState("");
  const [configLoading, setConfigLoading] = useState(false);
  const [entities, setEntities] = useState<Entity[]>([]);
  const [queries, setQueries] = useState<Query[]>([]);
  const [targets, setTargets] = useState<Target[]>([]);
  const [targetDrafts, setTargetDrafts] = useState<TargetDraft[]>([]);
  const [protocols, setProtocols] = useState<Protocol[]>([]);
  const [available, setAvailable] = useState<Capability[]>([]);
  const [selectedQueries, setSelectedQueries] = useState<string[]>([]);
  const [selectedTargets, setSelectedTargets] = useState<string[]>([]);
  const [selectedProtocols, setSelectedProtocols] = useState<string[]>([]);
  const [repetitions, setRepetitions] = useState(1);
  const [estimate, setEstimate] = useState<Estimate | null>(null);
  const [executions, setExecutions] = useState<Execution[]>([]);
  const [executionId, setExecutionId] = useState("");
  const [execution, setExecution] = useState<Execution | null>(null);
  const [scopes, setScopes] = useState<Scope[]>([]);
  const [scopeIndex, setScopeIndex] = useState("0");
  const [loading, setLoading] = useState(false);
  const [overview, setOverview] = useState<MetricSnapshotDetailResponse | null>(null);
  const [brands, setBrands] = useState<EntityListResponse | null>(null);
  const [brand, setBrand] = useState<EntityDetailResponse | null>(null);
  const [runs, setRuns] = useState<SnapshotRunHistoryResponse | null>(null);
  const [evidence, setEvidence] = useState<EvidenceHistoryResponse | null>(null);
  const [sources, setSources] = useState<SourcesResponse | null>(null);
  const [comparisons, setComparisons] = useState<{ scope: Scope; metrics: MetricSnapshotDetailResponse }[] | null>(null);
  const [run, setRun] = useState<RunResult | null>(null);
  const [highlight, setHighlight] = useState<Highlight | null>(null);
  const [mobileOpen, setMobileOpen] = useState(false);

  const base = `/workspaces/${workspace}`;
  const resultsBase = `${base}/executions/${executionId}`;
  const selectedScope = scopes[Number(scopeIndex)];
  const dimensionQuery = useMemo(() => {
    if (!selectedScope) return "";
    return new URLSearchParams({ ...(selectedScope.targetId ? { targetId: selectedScope.targetId } : {}), ...(selectedScope.protocolVariantId ? { protocolVariantId: selectedScope.protocolVariantId } : {}) }).toString();
  }, [selectedScope]);

  const loadWorkspaces = useCallback(async (user: Profile) => {
    const items = await api<Workspace[]>("/workspaces");
    setWorkspaces(items);
    const remembered = sessionStorage.getItem(`workspace:${user.userId}`);
    setWorkspace(items.find((item) => item.id === remembered)?.id || items[0]?.id || "");
  }, []);

  useEffect(() => {
    let live = true;
    api<Profile>("/auth/me").then(async (user) => {
      if (!live) return;
      setProfile(user);
      await loadWorkspaces(user);
    }).catch((reason: unknown) => {
      if (live && !(reason instanceof ProductApiError && reason.status === 401)) setError(problem(reason));
    }).finally(() => {
      if (live) setBooting(false);
    });
    return () => { live = false; };
  }, [loadWorkspaces]);

  const loadConfiguration = useCallback(async () => {
    if (!workspace) return;
    const workspaceBase = `/workspaces/${workspace}`;
    setConfigLoading(true);
    try {
      const [entityItems, queryItems, targetItems, protocolItems, capabilities, executionItems] = await Promise.all([
        api<Entity[]>(`${workspaceBase}/entities`),
        api<Query[]>(`${workspaceBase}/queries`),
        api<Target[]>(`${workspaceBase}/targets`),
        api<Protocol[]>(`${workspaceBase}/protocol-variants`),
        api<Capability[]>(`${workspaceBase}/available-targets`),
        api<Execution[]>(`${workspaceBase}/executions`),
      ]);
      setEntities(entityItems);
      setQueries(queryItems);
      setTargets(targetItems);
      setTargetDrafts(targetItems.map(({ provider, surface, model, credentialProfileId }) => ({ provider, surface, model, credentialProfileId, options: {} })));
      setProtocols(protocolItems);
      setAvailable(capabilities);
      setExecutions(executionItems);
      setSelectedQueries(queryItems.map((item) => item.id));
      setSelectedTargets(targetItems.map((item) => item.id));
      setSelectedProtocols(
        protocolItems
          .filter((item) =>
            protocolSupportsTargets(item, targetItems.map((target) => target.id), targetItems, capabilities),
          )
          .map((item) => item.id),
      );
      setExecutionId(executionItems[0]?.id || "");
      setExecution(null);
      setEstimate(null);
      setScopeIndex("0");
      setScopes([]);
      setRun(null);
      setBrand(null);
    } catch (reason: unknown) {
      setError(problem(reason));
    } finally {
      setConfigLoading(false);
    }
  }, [workspace]);

  useEffect(() => {
    let live = true;
    if (!workspace) return () => { live = false; };
    const refresh = async () => {
      await Promise.resolve();
      if (!live) return;
      await loadConfiguration();
    };
    void refresh().catch((reason: unknown) => { if (live) setError(problem(reason)); });
    return () => { live = false; };
  }, [loadConfiguration, workspace]);

  useEffect(() => {
    if (!executionId || !workspace) return;
    let live = true;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let failures = 0;
    const poll = async () => {
      try {
        const current = await api<Execution>(`${base}/executions/${executionId}`);
        if (!live) return;
        setExecution(current);
        setExecutions((items) => [current, ...items.filter((item) => item.id !== current.id)]);
        failures = 0;
        if (!terminal.has(current.status)) timer = setTimeout(() => { void poll(); }, 2500);
      } catch (reason: unknown) {
        if (!live) return;
        setError(problem(reason));
        if (++failures < 3) timer = setTimeout(() => { void poll(); }, 5000);
      }
    };
    void poll();
    return () => { live = false; if (timer) clearTimeout(timer); };
  }, [base, executionId, workspace]);

  useEffect(() => {
    if (execution?.status !== "COMPLETED" || execution.id !== executionId) return;
    let live = true;
    api<Scope[]>(`${resultsBase}/scopes`).then((items) => {
      if (live) { setScopes(items); setScopeIndex((current) => Number(current) < items.length ? current : "0"); }
    }).catch((reason: unknown) => { if (live) setError(problem(reason)); });
    return () => { live = false; };
  }, [execution, executionId, resultsBase]);

  useEffect(() => {
    if (execution?.status !== "COMPLETED" || execution.id !== executionId || !selectedScope) return;
    let live = true;
    const paths: Partial<Record<Tab, string>> = { Overview: "overview", Brands: "brands", Runs: "runs", Evidence: "evidence", Sources: "sources", "Comparações": "comparisons" };
    const path = paths[tab];
    if (!path) return () => { live = false; };
    const query = tab === "Runs" || tab === "Evidence"
      ? new URLSearchParams({ limit: "25", ...(dimensionQuery ? Object.fromEntries(new URLSearchParams(dimensionQuery)) : {}) }).toString()
      : dimensionQuery;
    const endpoint = `${resultsBase}/${path}${query ? `?${query}` : ""}`;
    const loadResult = async () => {
      await Promise.resolve();
      if (!live) return;
      setLoading(true);
      setError(null);
      setRun(null);
      setBrand(null);
      try {
        const value = await api<unknown>(endpoint);
        if (!live) return;
        if (tab === "Overview") setOverview(value as MetricSnapshotDetailResponse);
        if (tab === "Brands") setBrands(value as EntityListResponse);
        if (tab === "Runs") setRuns(value as SnapshotRunHistoryResponse);
        if (tab === "Evidence") setEvidence(value as EvidenceHistoryResponse);
        if (tab === "Sources") setSources(value as SourcesResponse);
        if (tab === "Comparações") setComparisons(value as { scope: Scope; metrics: MetricSnapshotDetailResponse }[]);
      } catch (reason: unknown) {
        if (live) setError(problem(reason));
      } finally {
        if (live) setLoading(false);
      }
    };
    void loadResult();
    return () => { live = false; };
  }, [dimensionQuery, execution, executionId, resultsBase, selectedScope, tab]);

  const request = useMemo(() => ({
    workspaceQueryIds: selectedQueries,
    targetIds: selectedTargets,
    protocolVariantIds: selectedProtocols,
    repetitions,
    locale: { language: "pt-BR", country: "BR", timezone: "America/Sao_Paulo", city: null, region: null },
    analysisProfile: { schemaVersion: "analysis-profile/1.0", analyzers: ["entity_mention", "recommendation", "perception", "ranking", "citation_attribution"] },
  }), [repetitions, selectedProtocols, selectedQueries, selectedTargets]);

  async function act(action: () => Promise<void>) {
    if (busy) return;
    setBusy(true);
    setError(null);
    try { await action(); } catch (reason: unknown) { setError(problem(reason)); } finally { setBusy(false); }
  }

  function field(data: FormData, name: string) { return String(data.get(name) || "").trim(); }

  function changeWorkspace(value: string) {
    setWorkspace(value);
    setExecutionId("");
    setExecution(null);
    setScopes([]);
    setOverview(null);
    setError(null);
    if (profile) sessionStorage.setItem(`workspace:${profile.userId}`, value);
  }

  async function authenticate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    await act(async () => {
      const user = await api<Profile>(register ? "/auth/register" : "/auth/login", "POST", register
        ? { email: field(data, "email"), password: field(data, "password"), displayName: field(data, "displayName"), organizationName: field(data, "organizationName") }
        : { email: field(data, "email"), password: field(data, "password") });
      setProfile(user);
      await loadWorkspaces(user);
    });
  }

  async function createWorkspace(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    await act(async () => {
      const organizationId = profile?.memberships[0]?.organizationId;
      if (!organizationId) throw new Error("Sua conta não possui uma organização disponível para criar workspaces.");
      const created = await api<Workspace>("/workspaces", "POST", { organizationId, name: field(data, "name") });
      setWorkspaces((items) => [...items, created]);
      changeWorkspace(created.id);
      form.reset();
    });
  }

  async function createEntity(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    await act(async () => {
      const created = await api<Entity>(`${base}/entities`, "POST", { canonicalName: field(data, "canonicalName"), role: field(data, "role") });
      setEntities((items) => [...items, created]);
      form.reset();
    });
  }

  async function addAlias(event: FormEvent<HTMLFormElement>, entityId: string) {
    event.preventDefault();
    const form = event.currentTarget;
    await act(async () => {
      const created = await api<{ alias: string }>(`${base}/entities/${entityId}/aliases`, "POST", { alias: field(new FormData(form), "alias") });
      setEntities((items) => items.map((item) => item.id === entityId ? { ...item, aliases: [...item.aliases, created.alias] } : item));
      form.reset();
    });
  }

  async function addDomain(event: FormEvent<HTMLFormElement>, entityId: string) {
    event.preventDefault();
    const form = event.currentTarget;
    await act(async () => {
      const created = await api<{ domain: string }>(`${base}/entities/${entityId}/domains`, "POST", { domain: field(new FormData(form), "domain") });
      setEntities((items) => items.map((item) => item.id === entityId ? { ...item, domains: [...item.domains, created.domain] } : item));
      form.reset();
    });
  }

  async function createQuery(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    await act(async () => {
      const created = await api<Query>(`${base}/queries`, "POST", { queryText: field(data, "queryText"), label: field(data, "label") || null });
      setQueries((items) => [...items, created]);
      setSelectedQueries((items) => [...items, created.id]);
      form.reset();
    });
  }

  function addTarget(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const index = Number(new FormData(form).get("capability"));
    const capability = available[index];
    if (!capability) return;
    setTargetDrafts((items) => [...items, { provider: capability.provider, surface: capability.surface, model: capability.model, credentialProfileId: capability.credentialProfileId, options: {} }]);
    form.reset();
  }

  async function saveTargets() {
    await act(async () => {
      const saved = await api<Target[]>(`${base}/targets`, "PUT", { targets: targetDrafts });
      setTargets(saved);
      setTargetDrafts(saved.map(({ provider, surface, model, credentialProfileId }) => ({ provider, surface, model, credentialProfileId, options: {} })));
      setSelectedTargets(saved.map((item) => item.id));
    });
  }

  async function createProtocol(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    await act(async () => {
      const created = await api<Protocol>(`${base}/protocol-variants`, "POST", { protocolKey: field(data, "protocolKey"), version: field(data, "version"), instructions: field(data, "instructions") || null, webSearch: field(data, "webSearch"), maxOutputTokens: Number(data.get("maxOutputTokens") || 0) });
      setProtocols((items) => [...items, created]);
      setSelectedProtocols((items) => [...items, created.id]);
      form.reset();
    });
  }

  async function estimateExecution() {
    await act(async () => {
      if (!selectedQueries.length || !selectedTargets.length || !selectedProtocols.length || repetitions < 1) throw new Error("Selecione ao menos uma query, um target, um protocolo e uma repetição.");
      const unsupported = protocols.find(
        (protocol) =>
          selectedProtocols.includes(protocol.id) &&
          !protocolSupportsTargets(protocol, selectedTargets, targets, available),
      );
      if (unsupported) throw new Error(`O protocolo ${unsupported.protocolKey} exige web search, mas algum target selecionado não oferece esse recurso. Use um protocolo OFF.`);
      setEstimate(await api<Estimate>(`${base}/executions/estimate`, "POST", request));
    });
  }

  async function startExecution() {
    await act(async () => {
      if (!selectedQueries.length || !selectedTargets.length || !selectedProtocols.length || repetitions < 1) throw new Error("Selecione ao menos uma query, um target, um protocolo e uma repetição.");
      const unsupported = protocols.find(
        (protocol) =>
          selectedProtocols.includes(protocol.id) &&
          !protocolSupportsTargets(protocol, selectedTargets, targets, available),
      );
      if (unsupported) throw new Error(`O protocolo ${unsupported.protocolKey} exige web search, mas algum target selecionado não oferece esse recurso. Use um protocolo OFF.`);
      const payload = JSON.stringify(request);
      const storageKey = `create:${workspace}`;
      let saved: { payload: string; key: string } | null = null;
      try { saved = JSON.parse(sessionStorage.getItem(storageKey) || "null") as { payload: string; key: string } | null; } catch { saved = null; }
      if (!saved || saved.payload !== payload) {
        saved = { payload, key: crypto.randomUUID() };
        sessionStorage.setItem(storageKey, JSON.stringify(saved));
      }
      const created = await api<Execution>(`${base}/executions`, "POST", request, saved.key);
      setExecutionId(created.id);
      setExecution(created);
      setExecutions((items) => [created, ...items.filter((item) => item.id !== created.id)]);
      setTab("Execuções");
    });
  }

  async function openRun(id: string, offset?: Highlight) {
    await act(async () => {
      setRun(await api<RunResult>(`${resultsBase}/runs/${id}`));
      setHighlight(offset || null);
      setTab("Runs");
    });
  }

  async function openBrand(id: string) {
    await act(async () => { setBrand(await api<EntityDetailResponse>(`${resultsBase}/brands/${id}`)); });
  }

  async function loadMoreRuns() {
    if (!runs?.next_cursor) return;
    await act(async () => {
      const query = new URLSearchParams({ limit: "25", cursor: runs.next_cursor!, ...(dimensionQuery ? Object.fromEntries(new URLSearchParams(dimensionQuery)) : {}) });
      const next = await api<SnapshotRunHistoryResponse>(`${resultsBase}/runs?${query.toString()}`);
      setRuns({ items: [...runs.items, ...next.items], next_cursor: next.next_cursor });
    });
  }

  async function loadMoreEvidence() {
    if (!evidence?.next_cursor) return;
    await act(async () => {
      const query = new URLSearchParams({ limit: "25", cursor: evidence.next_cursor!, ...(dimensionQuery ? Object.fromEntries(new URLSearchParams(dimensionQuery)) : {}) });
      const next = await api<EvidenceHistoryResponse>(`${resultsBase}/evidence?${query.toString()}`);
      setEvidence({ items: [...evidence.items, ...next.items], next_cursor: next.next_cursor, snapshot_id: next.snapshot_id });
    });
  }

  function renderAuth() {
    return <main className="production-auth"><div className="production-auth-card panel"><div className="production-auth-brand"><Image src="/allead-mark.svg" alt="Allead" width={44} height={44} /><div><strong>ALLEAD</strong><span>ENGINE</span></div></div><p className="eyebrow">AI AGENT VISIBILITY</p><h1>{register ? "Crie seu workspace de inteligência" : "Entre no Allead Engine"}</h1><p className="production-auth-copy">Monitore menções, recomendações, rankings e citações observadas em respostas de agentes.</p><form className="production-form" onSubmit={(event) => { void authenticate(event); }}>{register && <><FormField label="Nome"><input name="displayName" required maxLength={100} /></FormField><FormField label="Organização"><input name="organizationName" required maxLength={200} /></FormField></>}<FormField label="E-mail"><input type="email" name="email" required autoComplete="email" /></FormField><FormField label="Senha"><input type="password" name="password" required minLength={12} maxLength={72} autoComplete={register ? "new-password" : "current-password"} /></FormField>{error && <ErrorBanner error={error} />}<button className="primary-button" disabled={busy} type="submit">{busy ? "Aguarde…" : register ? "Criar conta" : "Entrar"}<ArrowRight size={15} /></button></form><button className="text-button" type="button" onClick={() => { setRegister((value) => !value); setError(null); }}>{register ? "Já tenho uma conta" : "Criar uma conta"}</button></div></main>;
  }

  function renderWorkspaceEmpty() {
    return <div className="page-wrap"><div className="page-heading"><div><p className="eyebrow">PRIMEIRO PASSO</p><h1>Escolha um workspace</h1><p>Todo dado do produto é isolado no workspace selecionado.</p></div></div><ErrorBanner error={error} /><section className="panel workspace-empty"><Users size={25} /><h2>Você ainda não selecionou um workspace</h2><p>Crie um workspace na sua organização para começar a configurar entidades, queries e targets.</p><form className="production-form inline-form" onSubmit={(event) => { void createWorkspace(event); }}><FormField label="Nome do workspace"><input name="name" required maxLength={200} placeholder="Ex.: Inteligência de mercado" /></FormField><button className="primary-button" disabled={busy} type="submit"><Plus size={15} />Criar workspace</button></form></section></div>;
  }

  function renderConfiguration() {
    if (configLoading) return <LoadingState label="Carregando configuração do workspace…" />;
    return <div className="production-stack"><section className="panel"><SectionHeader title="Identidade observada" copy="Primary Brand, competitors, aliases e domains configurados no Java." action={<button className="icon-button" type="button" onClick={() => { void loadConfiguration(); }} title="Atualizar configuração"><RefreshCw size={16} /></button>} /><div className="production-config-grid"><form className="production-form" onSubmit={(event) => { void createEntity(event); }}><h3>Adicionar entidade</h3><FormField label="Nome canônico"><input name="canonicalName" required maxLength={200} /></FormField><FormField label="Papel"><select name="role" defaultValue="OWNED"><option value="OWNED">Primary Brand</option><option value="COMPETITOR">Competitor</option></select></FormField><button className="secondary-button" disabled={busy} type="submit"><Plus size={15} />Adicionar entidade</button></form><div className="production-list">{entities.length === 0 ? <EmptyState title="Nenhuma entidade configurada" copy="Adicione o Primary Brand e os competidores que serão observados." /> : entities.map((entity) => <article className="production-list-row" key={entity.id}><div className="entity-title"><span className={`entity-avatar ${entity.role === "OWNED" ? "owned" : "competitor"}`}>{initials(entity.canonicalName)}</span><div><strong>{entity.canonicalName}</strong><small>{entity.role === "OWNED" ? "Primary Brand" : "Competitor"}</small></div></div><div className="entity-subitems"><span>Aliases: {entity.aliases.length ? entity.aliases.join(", ") : "nenhum"}</span><form onSubmit={(event) => { void addAlias(event, entity.id); }}><input aria-label={`Alias para ${entity.canonicalName}`} name="alias" placeholder="Novo alias" required maxLength={200} /><button type="submit" title="Adicionar alias"><Plus size={14} /></button></form><span>Domains: {entity.domains.length ? entity.domains.join(", ") : "nenhum"}</span><form onSubmit={(event) => { void addDomain(event, entity.id); }}><input aria-label={`Domain para ${entity.canonicalName}`} name="domain" placeholder="novo domínio" required maxLength={253} /><button type="submit" title="Adicionar domínio"><Plus size={14} /></button></form></div></article>)}</div></div></section><section className="panel"><SectionHeader title="Queries" copy="Perguntas reais que serão executadas no próximo lote." /><div className="production-config-grid"><form className="production-form" onSubmit={(event) => { void createQuery(event); }}><h3>Adicionar query</h3><FormField label="Texto"><textarea name="queryText" required maxLength={32000} rows={4} /></FormField><FormField label="Rótulo (opcional)"><input name="label" maxLength={200} /></FormField><button className="secondary-button" disabled={busy} type="submit"><Plus size={15} />Adicionar query</button></form><div className="production-list">{queries.length === 0 ? <EmptyState title="Nenhuma query configurada" copy="Adicione a primeira pergunta para habilitar uma execução." /> : queries.map((query) => <div className="production-list-row compact" key={query.id}><div><strong>{query.label || "Sem rótulo"}</strong><p>{query.queryText}</p></div><small>revisão {query.revision}</small></div>)}</div></div></section><section className="panel"><SectionHeader title="Targets / models" copy="O catálogo disponível vem do backend; salvar substitui a configuração do workspace." /><div className="production-config-grid"><form className="production-form" onSubmit={addTarget}><h3>Adicionar target disponível</h3>{available.length === 0 ? <p className="muted-copy">Nenhuma capability está disponível para esta organização.</p> : <FormField label="Capability"><select name="capability" defaultValue="0">{available.map((item, index) => <option value={index} key={`${item.provider}-${item.surface}-${item.model}-${index}`}>{item.provider} · {item.surface} · {item.model}{item.operational ? "" : " · indisponível"}</option>)}</select></FormField>}<button className="secondary-button" disabled={busy || !available.length} type="submit"><Plus size={15} />Adicionar target</button><p className="muted-copy">Targets adicionados localmente ficam prontos para salvar no endpoint real.</p></form><div className="production-list">{targetDrafts.length === 0 ? <EmptyState title="Nenhum target configurado" copy="Adicione uma capability disponível para executar consultas." /> : targetDrafts.map((target, index) => <div className="production-list-row compact" key={`${target.provider}-${target.model}-${index}`}><div><strong>{target.provider} · {target.model}</strong><p>{target.surface} · credential {target.credentialProfileId}</p></div><button className="danger-button" type="button" onClick={() => setTargetDrafts((items) => items.filter((_, itemIndex) => itemIndex !== index))}>Remover</button></div>)}<button className="primary-button config-save" disabled={busy} type="button" onClick={() => { void saveTargets(); }}><Check size={15} />Salvar targets</button></div></div><div className="capability-note"><ShieldCheck size={15} /><span>Operação, credencial, catálogo e suporte analítico são validados pelo Java antes da execução.</span></div></section><section className="panel"><SectionHeader title="Protocol variants" copy="Variantes de protocolo e modo de web search usados nos samples." /><div className="production-config-grid"><form className="production-form" onSubmit={(event) => { void createProtocol(event); }}><h3>Adicionar variante</h3><FormField label="Chave"><input name="protocolKey" required maxLength={200} placeholder="baseline" /></FormField><FormField label="Versão"><input name="version" required maxLength={200} placeholder="1.0" /></FormField><FormField label="Web search"><select name="webSearch" defaultValue="AUTO"><option value="OFF">OFF</option><option value="AUTO">AUTO</option><option value="REQUIRED">REQUIRED</option></select></FormField><FormField label="Max output tokens"><input name="maxOutputTokens" type="number" min={0} defaultValue={2048} required /></FormField><FormField label="Instruções (opcional)"><textarea name="instructions" rows={3} maxLength={32000} /></FormField><button className="secondary-button" disabled={busy} type="submit"><Plus size={15} />Adicionar variante</button></form><div className="production-list">{protocols.length === 0 ? <EmptyState title="Nenhum protocolo configurado" copy="Adicione uma variante para habilitar o planejamento de execução." /> : protocols.map((protocol) => <div className="production-list-row compact" key={protocol.id}><div><strong>{protocol.protocolKey} · v{protocol.version}</strong><p>Web search: {protocol.webSearch} · {protocol.maxOutputTokens} tokens</p></div><small>{protocol.state || "ATIVA"}</small></div>)}</div></div></section></div>;
  }

  function renderEstimate() {
    if (!estimate) return null;
    return <div className="estimate-card"><div><small>Queries</small><strong>{estimate.queries}</strong></div><div><small>Models / Targets</small><strong>{estimate.targets}</strong></div><div><small>Protocol variants</small><strong>{estimate.protocolVariants}</strong></div><div><small>Repetitions</small><strong>{estimate.repetitions}</strong></div><div><small>Logical samples</small><strong>{estimate.logicalSamples}</strong><span>Q × T × V × R</span></div><div><small>Capture requests estimadas</small><strong>{estimate.estimatedCaptureRequests}</strong></div><div><small>Judge calls máximas</small><strong>{estimate.maximumPossibleJudgeCalls}</strong></div></div>;
  }

  function renderExecution() {
    return <div className="production-stack"><section className="panel"><SectionHeader title="Planejar execução" copy="Estimate e criação usam a configuração selecionada deste workspace." /><div className="execution-builder"><div className="builder-grid"><div><h3>Queries</h3><p>{selectedQueries.length} de {queries.length} selecionadas</p><div className="selection-list">{queries.map((item) => <label key={item.id}><input type="checkbox" checked={selectedQueries.includes(item.id)} onChange={(event) => setSelectedQueries((items) => event.target.checked ? [...items, item.id] : items.filter((id) => id !== item.id))} />{item.label || item.queryText}</label>)}</div></div><div><h3>Models / Targets</h3><p>{selectedTargets.length} de {targets.length} selecionados</p><div className="selection-list">{targets.map((item) => <label key={item.id}><input type="checkbox" checked={selectedTargets.includes(item.id)} onChange={(event) => setSelectedTargets((items) => event.target.checked ? [...items, item.id] : items.filter((id) => id !== item.id))} />{item.provider} · {item.model}</label>)}</div></div><div><h3>Protocol variants</h3><p>{selectedProtocols.length} de {protocols.length} selecionadas</p><div className="selection-list">{protocols.map((item) => { const supported = protocolSupportsTargets(item, selectedTargets, targets, available); return <label key={item.id}><input type="checkbox" checked={selectedProtocols.includes(item.id)} disabled={!supported} onChange={(event) => setSelectedProtocols((items) => event.target.checked ? [...items, item.id] : items.filter((id) => id !== item.id))} />{item.protocolKey} · v{item.version}{supported ? "" : " · incompatível com o target"}</label>; })}</div></div><FormField label="Repetições"><input type="number" min={1} max={100} value={repetitions} onChange={(event) => setRepetitions(Math.max(1, Number(event.target.value) || 1))} /></FormField></div><div className="builder-actions"><button className="secondary-button" disabled={busy} type="button" onClick={() => { void estimateExecution(); }}><BarChart3 size={15} />{busy ? "Processando…" : "Estimar execução"}</button><button className="primary-button" disabled={busy} type="button" onClick={() => { void startExecution(); }}><ArrowRight size={15} />{busy ? "Criando…" : "Criar execução"}</button></div>{renderEstimate()}</div></section><section className="panel"><SectionHeader title="Execuções" copy="Status e contadores retornados pelo workflow Java." />{executions.length === 0 ? <EmptyState title="Nenhuma execução" copy="Faça um estimate e crie a primeira execução deste workspace." /> : <div className="execution-list">{executions.map((item) => <button className={`execution-row ${item.id === executionId ? "selected" : ""}`} key={item.id} type="button" onClick={() => { setExecutionId(item.id); setTab("Execuções"); }}><span><strong>{shortId(item.id)}</strong><small>{formatDate(item.createdAt)}</small></span><StatusBadge status={item.status} /><span className="execution-sample-count">{item.logicalSamples} samples</span></button>)}</div>}{execution && <div className="execution-detail"><div className="execution-detail-head"><div><small>Execution selecionada</small><h3>{shortId(execution.id)}</h3></div><StatusBadge status={execution.status} /></div><div className="counter-grid">{[["Capture · queued", execution.capture.queued],["Capture · running", execution.capture.running],["Capture · succeeded", execution.capture.succeeded],["Capture · failed", execution.capture.failed],["Analysis · pending", execution.analysis.pending ?? 0],["Analysis · running", execution.analysis.running],["Analysis · succeeded", execution.analysis.succeeded],["Analysis · failed", execution.analysis.failed],].map(([label, value]) => <div key={label}><span>{label}</span><strong>{value}</strong></div>)}</div>{execution.errorCode && <p className="failure-copy">Código de falha: {execution.errorCode}</p>}{execution.status === "COMPLETED" && <p className="success-copy"><Check size={15} />Resultados publicados e disponíveis nas abas de análise.</p>}{execution.status === "PARTIAL_FAILED" && <p className="failure-copy"><CircleAlert size={15} />A execução terminou parcialmente; resultados publicados devem ser lidos com a cobertura retornada.</p>}</div>}</section></div>;
  }

  function renderOverview() {
    if (loading) return <LoadingState />;
    if (!overview) return <EmptyState title="Sem overview publicado" copy="Conclua uma execução para publicar os snapshots de métricas." />;
    const owned = entities.find((item) => item.role === "OWNED");
    const metrics = overview.entities.find((item) => item.entity_id === owned?.id) || overview.entities[0];
    return <div className="production-stack">{metrics ? <section className="panel"><SectionHeader title={owned ? `Visibilidade de ${owned.canonicalName}` : "Visibilidade observada"} copy={`Snapshot ${shortId(overview.id)} · ${formatDate(overview.created_at)}`} /><MetricCards metrics={metrics} /></section> : <EmptyState title="Sem observações elegíveis" copy="O snapshot não possui entidades com observações elegíveis." />}<section className="panel"><SectionHeader title="Coverage" copy="A cobertura vem do snapshot finalizado; exclusões não são convertidas em zero." /><Coverage coverage={overview.coverage} /></section><section className="panel"><SectionHeader title="Entidades no snapshot" copy="Métricas observadas para cada entidade publicada." />{overview.entities.length === 0 ? <EmptyState title="Sem entidades observadas" copy="Não há métricas publicadas para este scope." /> : <div className="metric-entity-list">{overview.entities.map((item) => <div key={item.entity_id}><strong>{entities.find((entity) => entity.id === item.entity_id)?.canonicalName || "Entidade histórica"}</strong><span>{item.eligible_probe_count} probes elegíveis</span><em>{item.mention_share.value === null ? "Sem observações elegíveis" : `${(item.mention_share.value * 100).toFixed(1)}% mention share`}</em></div>)}</div>}</section></div>;
  }

  function renderBrands() {
    if (loading) return <LoadingState />;
    if (!brands) return <EmptyState title="Sem brands publicados" copy="Conclua uma execução para carregar as entidades observadas." />;
    return <div className="production-stack"><section className="panel"><SectionHeader title="Brands" copy="Entidades e métricas recebidas do snapshot selecionado." />{brands.items.length === 0 ? <EmptyState title="Nenhuma entidade observada" copy="Este scope não possui observações elegíveis." /> : <div className="brand-result-grid">{brands.items.map((item) => { const config = entities.find((entity) => entity.id === item.entity_id); return <article className="brand-result-card" key={item.entity_id}><div className="entity-title"><span className={`entity-avatar ${config?.role === "OWNED" ? "owned" : "competitor"}`}>{initials(item.canonical_name)}</span><div><strong>{item.canonical_name}</strong><small>{config?.role === "OWNED" ? "Primary Brand" : "Competitor"}</small></div></div><MetricCards metrics={item} /><button className="text-button" type="button" onClick={() => { void openBrand(item.entity_id); }}>Abrir brand detail <ArrowRight size={14} /></button></article>; })}</div>}</section>{brand && <section className="panel brand-detail-real"><SectionHeader title={brand.entity.canonical_name} copy={`Brand detail real · snapshot ${shortId(brand.snapshot_id)}`} action={<button className="text-button" type="button" onClick={() => setBrand(null)}>Fechar</button>} /><MetricCards metrics={brand.entity} /><div className="detail-observation-grid"><div><h3>Recommendation evidence</h3>{brand.recommendation_examples.length === 0 ? <p className="muted-copy">Nenhuma observação.</p> : brand.recommendation_examples.map((item) => <button className="observation-row" key={`${item.run_id}-${item.evidence.start}-${item.evidence.end}`} type="button" onClick={() => { void openRun(item.run_id, { start: item.evidence.start, end: item.evidence.end }); }}><strong>{item.decision} · {item.strength}</strong><span>{item.evidence.text}</span></button>)}</div><div><h3>Perceptions</h3>{brand.perception_observations.length === 0 ? <p className="muted-copy">Nenhuma observação.</p> : brand.perception_observations.map((item) => <button className="observation-row" key={`${item.run_id}-${item.start}-${item.end}`} type="button" onClick={() => { void openRun(item.run_id, { start: item.start, end: item.end }); }}><strong>{item.polarity}</strong><span>{item.text}</span></button>)}</div><div><h3>Rankings</h3>{brand.ranking_observations.length === 0 ? <p className="muted-copy">Nenhuma observação.</p> : brand.ranking_observations.map((item) => <button className="observation-row" key={`${item.run_id}-${item.position}`} type="button" onClick={() => { void openRun(item.run_id); }}><strong>Posição {item.position}</strong><span>{item.evidence.map((evidenceItem) => evidenceItem.text).join(" · ")}</span></button>)}</div><div><h3>Citations</h3>{brand.citation_support_observations.length === 0 ? <p className="muted-copy">Nenhuma observação.</p> : brand.citation_support_observations.map((item) => <button className="observation-row" key={`${item.run_id}-${item.support_index}`} type="button" onClick={() => { void openRun(item.run_id, item.start !== null && item.end !== null ? { start: item.start, end: item.end } : undefined); }}><strong>Support {item.support_index}</strong><span>{item.text || "Texto não disponível"}</span></button>)}</div></div></section>}</div>;
  }

  function renderRuns() {
    if (loading) return <LoadingState />;
    if (!runs) return <EmptyState title="Sem runs publicados" copy="Conclua uma execução para carregar os runs normalizados." />;
    return <div className="production-stack"><section className="panel"><SectionHeader title="Runs" copy="Paginação por cursor; nenhum dataset completo é fatiado no browser." />{runs.items.length === 0 ? <EmptyState title="Nenhum run neste scope" copy="Não há respostas publicadas para os filtros selecionados." /> : <div className="production-table-wrap"><table className="production-table"><thead><tr><th>Query</th><th>Provider / surface</th><th>Requested / reported model</th><th>Normalization</th><th>Indicators</th><th>Created at</th><th /></tr></thead><tbody>{runs.items.map((item) => <tr key={item.run_id}><td><strong>{item.query}</strong><small>{shortId(item.run_id)}</small></td><td>{item.provider}<small>{item.surface}</small></td><td>{item.requested_model}<small>{item.reported_model || "reported: —"}</small></td><td><span className="table-pill">{item.normalization_status}</span></td><td>{item.entity_count} entities · {item.mention_count} mentions<small>{item.recommended_count} recommendations · {item.citation_support_count} citations</small></td><td>{formatDate(item.created_at)}</td><td><button className="text-button" type="button" onClick={() => { void openRun(item.run_id); }}>Abrir <ArrowRight size={14} /></button></td></tr>)}</tbody></table></div>}{runs.next_cursor && <div className="table-footer"><span>Há mais runs publicados.</span><button className="secondary-button" type="button" disabled={busy} onClick={() => { void loadMoreRuns(); }}>Carregar próxima página</button></div>}</section>{run && renderRunDetail()}</div>;
  }

  function renderRunDetail() {
    const analysis = run?.analysis;
    if (!analysis) return null;
    const text = analysis.normalization?.response?.text || "";
    return <section className="panel run-detail-real"><SectionHeader title="Run detail" copy={`${shortId(analysis.run_id)} · query revision ${run?.sample.queryRevision} · repetition ${run?.sample.repetitionIndex}`} action={<button className="text-button" type="button" onClick={() => { setRun(null); setHighlight(null); }}>Fechar</button>} /><div className="run-meta-grid"><div><small>Query</small><strong>{analysis.query}</strong></div><div><small>Provider / surface</small><strong>{analysis.provider} · {analysis.surface}</strong></div><div><small>Requested model</small><strong>{analysis.requested_model}</strong></div><div><small>Reported model</small><strong>{analysis.reported_model || "—"}</strong></div><div><small>Protocol</small><strong>{run?.sample.protocol.protocolKey} · v{run?.sample.protocol.version}</strong></div><div><small>Capture</small><strong>{analysis.capture.outcome} · {analysis.capture.http_status || "—"}</strong></div></div><div className="response-panel"><h3>Resposta normalizada</h3>{analysis.text_available && text ? <p className="response-copy">{highlightedText(text, highlight)}</p> : <p className="muted-copy">Texto não disponível para este run.</p>}</div><div className="detail-observation-grid"><div><h3>Mentions</h3>{analysis.mentions.length === 0 ? <p className="muted-copy">Nenhuma observação.</p> : analysis.mentions.map((item) => <div className="observation-row static" key={item.entity_id}><strong>{item.canonical_name}</strong><span>{item.mentions.map((mention) => `${mention.start}-${mention.end}: ${mention.text}`).join(" · ") || "Mencionada sem span"}</span></div>)}</div><div><h3>Recommendations</h3>{analysis.recommendations.length === 0 ? <p className="muted-copy">Nenhuma observação.</p> : analysis.recommendations.map((item) => <div className="observation-row static" key={item.entity_id}><strong>{item.decision} · {item.strength}</strong><span>{item.evidence.map((evidenceItem) => `${evidenceItem.start}-${evidenceItem.end}: ${evidenceItem.text}`).join(" · ") || "Sem evidência textual"}</span></div>)}</div><div><h3>Perceptions</h3>{analysis.perceptions.flatMap((item) => item.perceptions).length === 0 ? <p className="muted-copy">Nenhuma observação.</p> : analysis.perceptions.flatMap((item) => item.perceptions).map((item, index) => <div className="observation-row static" key={`${item.start}-${item.end}-${index}`}><strong>{item.polarity}</strong><span>{item.start}-{item.end}: {item.text}</span></div>)}</div><div><h3>Rankings</h3>{analysis.rankings.flatMap((item) => item.evidence).length === 0 ? <p className="muted-copy">Nenhuma observação.</p> : analysis.rankings.flatMap((item) => item.evidence).map((item, index) => <div className="observation-row static" key={`${item.start}-${item.end}-${index}`}><strong>Evidence</strong><span>{item.start}-{item.end}: {item.text}</span></div>)}</div><div><h3>Citations</h3>{analysis.citations.length === 0 ? <p className="muted-copy">Nenhuma citação observada.</p> : analysis.citations.map((citation) => { const safe = externalUrl(citation.url); return <div className="observation-row static" key={`${citation.source_index}-${citation.url}`}><strong>Source {citation.source_index}</strong><span>{citation.title || citation.url}</span>{safe && <a href={safe} target="_blank" rel="noopener noreferrer">Abrir fonte</a>}</div>; })}</div><div><h3>Supports</h3>{analysis.citation_supports.length === 0 ? <p className="muted-copy">Nenhum support de citação observado.</p> : analysis.citation_supports.map((support) => <div className="observation-row static" key={`${support.support_index}-${support.start}-${support.end}`}><strong>Support {support.support_index}</strong><span>{support.start !== null && support.end !== null ? `${support.start}-${support.end}: ` : ""}{support.text || "Texto não disponível"}</span></div>)}</div><div><h3>Provenance</h3><dl className="production-provenance"><div><dt>Normalization</dt><dd>{analysis.normalization_status}</dd></div><div><dt>Document SHA</dt><dd>{analysis.normalization?.document_sha256 || "—"}</dd></div><div><dt>Consolidated analysis</dt><dd>{shortId(analysis.consolidated_analysis_id)}</dd></div><div><dt>Capture artifact</dt><dd>{shortId(analysis.capture.record_sha256)}</dd></div></dl></div></div></section>;
  }

  function renderEvidence() {
    if (loading) return <LoadingState />;
    if (!evidence) return <EmptyState title="Sem evidence publicada" copy="Conclua uma execução para carregar evidências observadas." />;
    return <div className="production-stack"><section className="panel"><SectionHeader title="Evidence" copy="Evidência literal, tipo, entidade e proveniência do provider/model." />{evidence.items.length === 0 ? <EmptyState title="Nenhuma evidência neste scope" copy="Não há observações de recomendação, percepção, ranking ou citação." /> : <div className="evidence-real-list">{evidence.items.map((item, index) => <article key={`${item.run_id}-${item.evidence_type}-${item.start}-${index}`}><div className="evidence-real-head"><span className="table-pill">{item.evidence_type}</span><strong>{item.entity_ids.map((id) => entities.find((entity) => entity.id === id)?.canonicalName || "Entidade histórica").join(", ") || "Sem entidade"}</strong><small>{item.provider} · {item.surface} · {item.requested_model}{item.reported_model ? ` · ${item.reported_model}` : ""}</small></div><p>{item.text || "Texto não disponível"}</p><div className="evidence-real-foot"><span>{item.start !== null && item.end !== null ? `span ${item.start}-${item.end}` : "span não informado"}</span><span>{item.recommendation_decision || item.polarity || (item.position ? `posição ${item.position}` : "")}</span><button className="text-button" type="button" onClick={() => { void openRun(item.run_id, item.start !== null && item.end !== null ? { start: item.start, end: item.end } : undefined); }}>Abrir run <ArrowRight size={14} /></button></div></article>)}</div>}{evidence.next_cursor && <div className="table-footer"><span>Há mais evidências publicadas.</span><button className="secondary-button" type="button" disabled={busy} onClick={() => { void loadMoreEvidence(); }}>Carregar próxima página</button></div>}</section></div>;
  }

  function renderSources() {
    if (loading) return <LoadingState />;
    if (!sources) return <EmptyState title="Sem sources publicados" copy="Conclua uma execução para carregar os domínios observados." />;
    return <section className="panel"><SectionHeader title="Sources" copy="Domínios, URLs citadas, owners configurados e runs associados." />{sources.domains.length === 0 ? <EmptyState title="Nenhuma fonte observada" copy="Não há URLs parseáveis neste scope." /> : <div className="source-real-list">{sources.domains.map((domain) => <article key={domain.hostname}><div><Globe2 size={18} /><div><strong>{domain.hostname}</strong><span>{domain.observation_count} observações · {domain.owned_domain_observation_count} owned-domain</span></div></div><p>Owners configurados: {domain.configured_entity_owners.length ? domain.configured_entity_owners.join(", ") : "nenhum"}</p><div className="source-url-list">{domain.citation_urls.map((citation) => { const safe = externalUrl(citation); return safe ? <a href={safe} target="_blank" rel="noopener noreferrer" key={citation}>{citation}</a> : <span key={citation}>{citation}</span>; })}</div><div className="source-run-list">Runs: {domain.run_ids.map((runId) => <button className="text-button" type="button" key={runId} onClick={() => { void openRun(runId); }}>{shortId(runId)}</button>)}</div></article>)}</div>}<p className="muted-copy source-note">{sources.unparseable_url_count} URL(s) não parseável(is). A presença de uma fonte não é tratada como causalidade de recommendation.</p></section>;
  }

  function renderComparisons() {
    if (loading) return <LoadingState />;
    if (!comparisons) return <EmptyState title="Sem comparações publicadas" copy="Conclua uma execução para carregar os scopes publicados pelo Java." />;
    return <section className="panel"><SectionHeader title="Comparações" copy="Scopes e métricas recebidos do Java; o frontend não recalcula semântica." />{comparisons.length === 0 ? <EmptyState title="Nenhuma comparação" copy="A execução não publicou comparações para este conjunto de dados." /> : <div className="comparison-real-list">{comparisons.map((comparison) => <article key={`${comparison.scope.metricSnapshotId}-${comparison.scope.scopeType}`}><div className="comparison-real-head"><strong>{scopeText(comparison.scope, targets, protocols)}</strong><span>{comparison.scope.scopeType}</span></div>{comparison.metrics.entities.length === 0 ? <p className="muted-copy">Sem observações elegíveis.</p> : comparison.metrics.entities.map((metrics) => <div className="comparison-metric" key={metrics.entity_id}><strong>{entities.find((entity) => entity.id === metrics.entity_id)?.canonicalName || "Entidade histórica"}</strong><span>{metrics.mention_share.value === null ? "Sem observações elegíveis" : `${(metrics.mention_share.value * 100).toFixed(1)}% mention`}</span><span>{metrics.recommendation_share.value === null ? "Sem observações elegíveis" : `${(metrics.recommendation_share.value * 100).toFixed(1)}% recommendation`}</span></div>)}</article>)}</div>}</section>;
  }

  function renderResultTab() {
    if (execution?.status !== "COMPLETED") return <EmptyState title="Resultados ainda não disponíveis" copy={execution ? `A execution está ${statusNames[execution.status] || execution.status}. Resultados só são carregados quando o estado for COMPLETED.` : "Selecione uma execution concluída para carregar resultados."} action={execution && <button className="text-button" type="button" onClick={() => setTab("Execuções")}>Abrir Execuções <ArrowRight size={14} /></button>} />;
    if (!selectedScope) return <EmptyState title="Nenhum scope publicado" copy="A execution concluída não retornou scopes de resultados." />;
    if (tab === "Overview") return renderOverview();
    if (tab === "Brands") return renderBrands();
    if (tab === "Runs") return renderRuns();
    if (tab === "Evidence") return renderEvidence();
    if (tab === "Sources") return renderSources();
    return renderComparisons();
  }

  function renderProduct() {
    const currentWorkspace = workspaces.find((item) => item.id === workspace);
    return <div className="app-shell production-shell"><aside className={`sidebar ${mobileOpen ? "is-open" : ""}`}><div className="brand-lockup"><Image src="/allead-mark.svg" alt="Allead" width={38} height={38} /><div><strong>ALLEAD</strong><span>ENGINE</span></div></div><label className="workspace-switcher"><span className="workspace-avatar">{initials(currentWorkspace?.name || "WS")}</span><div><small>WORKSPACE</small><select aria-label="Selecionar workspace" value={workspace} onChange={(event) => changeWorkspace(event.target.value)}>{workspaces.map((item) => <option value={item.id} key={item.id}>{item.name}</option>)}</select></div><ChevronDown size={15} /></label><nav className="primary-nav production-nav"><span className="nav-label">OPERATE</span>{tabs.map((item) => <button className={tab === item ? "active" : ""} key={item} type="button" onClick={() => { setTab(item); setMobileOpen(false); }}>{item === "Configuração" ? <Settings2 size={16} /> : item === "Execuções" ? <ClipboardList size={16} /> : item === "Overview" ? <LayoutDashboard size={16} /> : item === "Brands" ? <Users size={16} /> : item === "Runs" ? <FileText size={16} /> : item === "Evidence" ? <Target size={16} /> : item === "Sources" ? <Globe2 size={16} /> : <BarChart3 size={16} />}<span>{item}</span>{item === "Execuções" && executions.length > 0 && <em>{executions.length}</em>}</button>)}</nav><div className="sidebar-bottom"><div className="profile-row"><span className="profile-avatar">{initials(profile?.displayName || "U")}</span><div><strong>{profile?.displayName}</strong><small>{profile?.email}</small></div></div></div></aside><div className={`nav-scrim ${mobileOpen ? "is-open" : ""}`} onClick={() => setMobileOpen(false)} /><div className="main-shell"><header className="topbar"><button className="mobile-menu" type="button" aria-label="Abrir navegação" onClick={() => setMobileOpen(true)}><Menu size={18} /></button><div className="global-search"><ShieldCheck size={16} /><input aria-label="Contexto do workspace" readOnly value={currentWorkspace ? `Dados reais · ${currentWorkspace.name}` : "Selecione um workspace"} /></div><div className="topbar-actions"><span className="live-indicator"><i />Java API / sessão</span><button className="icon-button" type="button" title="Atualizar configuração" onClick={() => { void loadConfiguration(); }}><RefreshCw size={16} /></button></div></header><main className="page-wrap production-page"><div className="page-heading"><div><p className="eyebrow">ALLEAD ENGINE <span>·</span> {currentWorkspace?.name || "WORKSPACE"}</p><h1>{tab}</h1><p>{tab === "Configuração" ? "Configure o universo de observação e os parâmetros das execuções." : tab === "Execuções" ? "Planeje, acompanhe e abra resultados publicados." : "Leia somente observações e métricas retornadas pelo pipeline de produção."}</p></div>{execution?.status === "COMPLETED" && <div className="scope-picker"><span>RESULT SCOPE</span>{scopes.map((scope, index) => <button className={String(index) === scopeIndex ? "active" : ""} type="button" key={`${scope.metricSnapshotId}-${index}`} onClick={() => setScopeIndex(String(index))}>{scopeText(scope, targets, protocols)}</button>)}</div>}</div><ErrorBanner error={error} />{tab === "Configuração" ? renderConfiguration() : tab === "Execuções" ? renderExecution() : renderResultTab()}</main></div></div>;
  }

  if (booting) return <main className="production-auth"><div className="production-auth-card panel"><LoadingState label="Verificando sessão…" /></div></main>;
  if (!profile) return renderAuth();
  if (!workspace) return renderWorkspaceEmpty();
  return renderProduct();
}
