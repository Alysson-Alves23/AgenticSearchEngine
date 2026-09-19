"use client";

import Image from "next/image";
import { LaboratoryDirectory, LaboratoryHome, LaboratoryShell, preparation, resultLabels } from "./laboratory-layout";
import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent, type ReactNode } from "react";
import ReactMarkdown from "react-markdown";
import rehypeSanitize from "rehype-sanitize";
import remarkGfm from "remark-gfm";
import {
  ArrowLeft,
  ArrowRight,
  BarChart3,
  Check,
  CircleAlert,
  CircleHelp,
  Globe2,
  LoaderCircle,
  Plus,
  RefreshCw,
  ShieldCheck,
  Target,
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

type ExecutionSelection = {
  queryIds: string[];
  targetIds: string[];
  protocolIds: string[];
  repetitions: number;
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
  "Laboratório",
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

function LoadingState({ label = "Carregando…" }: { label?: string }) {
  return <div className="production-loading"><LoaderCircle size={19} className="spin" /><span>{label}</span></div>;
}

function MetricCards({ metrics, compact = false }: { metrics: EntityVisibilityMetrics | EntityMetricSummary; compact?: boolean }) {
  const items = [
    { label: "Menções", metric: metrics.mention_share, description: "Presença da marca nas respostas elegíveis." },
    { label: "Recomendações", metric: metrics.recommendation_share, description: "Respostas em que a marca é recomendada." },
    { label: "Primeira posição", metric: metrics.top_1_share, description: "Marca em primeiro lugar nos rankings observados." },
    { label: "Entre as 3 primeiras", metric: metrics.top_3_share, description: "Marca nas três primeiras posições observadas." },
    { label: "Citações", metric: metrics.citation_share, description: "Participação nas citações elegíveis." },
    { label: "Vitórias competitivas", metric: { value: metrics.competitive_win_rate.value, numerator: metrics.competitive_win_rate.wins, denominator: metrics.competitive_win_rate.comparisons }, description: "Vitórias nas comparações diretas entre marcas." },
  ];
  return <div className={`metric-visuals ${compact ? "compact" : ""}`}>
    {(compact ? items.slice(0, 2) : items).map(({ label, metric, description }) => {
      const percent = metric.value === null ? null : metric.value * 100;
      return <div className={`metric-visual ${percent === null ? "unavailable" : ""}`} key={label}>
        <div className="metric-label">{label}<span title={description} aria-label={description}><CircleHelp size={14} /></span></div>
        <strong>{percent === null ? "—" : `${percent.toFixed(1)}%`}</strong>
        <div className="metric-track" aria-hidden="true"><i style={{ width: `${Math.max(0, Math.min(100, percent ?? 0))}%` }} /></div>
        <small>{percent === null ? "Sem base elegível" : `${metric.numerator} de ${metric.denominator} ${label === "Vitórias competitivas" ? "comparações" : "observações elegíveis"}`}</small>
        {!compact && <p>{description}</p>}
      </div>;
    })}
  </div>;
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

function executionSelectionKey(workspaceId: string) {
  return `execution-selection:${workspaceId}`;
}

function readExecutionSelection(workspaceId: string): ExecutionSelection | null {
  try {
    const value = JSON.parse(localStorage.getItem(executionSelectionKey(workspaceId)) || "null") as Partial<ExecutionSelection> | null;
    if (!value || !Array.isArray(value.queryIds) || !Array.isArray(value.targetIds) || !Array.isArray(value.protocolIds)) return null;
    return {
      queryIds: value.queryIds.filter((item): item is string => typeof item === "string"),
      targetIds: value.targetIds.filter((item): item is string => typeof item === "string"),
      protocolIds: value.protocolIds.filter((item): item is string => typeof item === "string"),
      repetitions: typeof value.repetitions === "number" && Number.isFinite(value.repetitions)
        ? Math.min(100, Math.max(1, Math.trunc(value.repetitions)))
        : 1,
    };
  } catch {
    return null;
  }
}

function writeExecutionSelection(workspaceId: string, selection: ExecutionSelection) {
  try {
    localStorage.setItem(executionSelectionKey(workspaceId), JSON.stringify(selection));
  } catch {
    // Storage can be unavailable in privacy-restricted browser contexts.
  }
}

type MarkdownPosition = { start: { offset?: number }; end: { offset?: number } };
type MarkdownNode = {
  type: string;
  value?: string;
  position?: MarkdownPosition;
  children?: MarkdownNode[];
  data?: { hName?: string };
};

function markMarkdownText(node: MarkdownNode, highlight: Highlight) {
  if (!node.children) return;
  const children: MarkdownNode[] = [];
  for (const child of node.children) {
    if (child.type === "text" && child.value && child.position?.start.offset !== undefined && child.position.end.offset !== undefined) {
      const sourceStart = child.position.start.offset;
      const sourceEnd = child.position.end.offset;
      const overlapStart = Math.max(highlight.start, sourceStart);
      const overlapEnd = Math.min(highlight.end, sourceEnd);
      if (overlapStart < overlapEnd) {
        const start = Math.max(0, Math.min(child.value.length, overlapStart - sourceStart));
        const end = Math.max(start, Math.min(child.value.length, overlapEnd - sourceStart));
        if (start > 0) children.push({ type: "text", value: child.value.slice(0, start) });
        children.push({ type: "mark", data: { hName: "mark" }, children: [{ type: "text", value: child.value.slice(start, end) }] });
        if (end < child.value.length) children.push({ type: "text", value: child.value.slice(end) });
        continue;
      }
    }
    markMarkdownText(child, highlight);
    children.push(child);
  }
  node.children = children;
}

function createMarkdownHighlightPlugin(highlight: Highlight | null) {
  return function markdownHighlightPlugin() {
    return (tree: MarkdownNode) => {
      if (highlight && highlight.start >= 0 && highlight.end >= highlight.start) markMarkdownText(tree, highlight);
    };
  };
}

function MarkdownResponse({ text, highlight }: { text: string; highlight: Highlight | null }) {
  return <div className="response-markdown"><ReactMarkdown
    remarkPlugins={[remarkGfm, createMarkdownHighlightPlugin(highlight)]}
    rehypePlugins={[rehypeSanitize]}
    components={{
      a: ({ href, children, ...props }) => {
        const safeHref = href ? externalUrl(href) : undefined;
        return safeHref ? <a {...props} href={safeHref} target="_blank" rel="noopener noreferrer">{children}</a> : <span>{children}</span>;
      },
    }}
  >
    {text}
  </ReactMarkdown></div>;
}

function FormField({ label, children }: { label: string; children: ReactNode }) {
  return <label className="production-field"><span>{label}</span>{children}</label>;
}

function SectionHeader({ title, copy, action }: { title: string; copy?: string; action?: ReactNode }) {
  return <header className="panel-head"><div><h2>{title}</h2>{copy && <p>{copy}</p>}</div>{action}</header>;
}

  function writeLocation(lab: string, parent: string, view: Tab = "Laboratório", section = 0) {
    const params = new URLSearchParams({ workspace: parent });
    if (lab) { params.set("lab", lab); params.set("view", view); if (view === "Configuração") params.set("section", String(section)); }
    window.history.pushState(null, "", `/?${params}`);
  }

export function ProductionApp({ initialTab = "Laboratório", initialConfigurationSection = 0 }: { initialTab?: Tab; initialConfigurationSection?: number }) {
  const [profile, setProfile] = useState<Profile | null>(null);
  const [booting, setBooting] = useState(true);
  const [register, setRegister] = useState(false);
  const [error, setError] = useState<ApiProblem | null>(null);
  const [busy, setBusy] = useState(false);
  const [tab, setTab] = useState<Tab>(initialTab);
  const [workspaces, setWorkspaces] = useState<Workspace[]>([]);
  const [workspace, setWorkspace] = useState("");
  // API organizations are the product Workspace; API workspaces are isolated laboratories.
  const [organizationId, setOrganizationId] = useState("");
  const [creatingLaboratory, setCreatingLaboratory] = useState(false);
  const configurationRequest = useRef(0);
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
  const [planning, setPlanning] = useState(false);
  const [configurationSection, setConfigurationSection] = useState(initialConfigurationSection);
  const [detailView, setDetailView] = useState<"brand" | "run" | null>(null);
  const [runPanel, setRunPanel] = useState("Resposta");
  const [runOrigin, setRunOrigin] = useState<"brand" | null>(null);
  const listScroll = useRef(0);
  const detailHeading = useRef<HTMLHeadingElement>(null);
  const [notice, setNotice] = useState("");

  useEffect(() => {
    if (detailView || planning) {
      window.scrollTo(0, 0);
      detailHeading.current?.focus();
    }
  }, [detailView, planning]);

  function closeDetail() {
    if (detailView === "run" && runOrigin === "brand") {
      setDetailView("brand");
    } else {
      setDetailView(null);
      requestAnimationFrame(() => window.scrollTo(0, listScroll.current));
    }
  }

  function navigateTab(next: Tab) {
    setDetailView(null);
    setPlanning(false);
    setTab(next);
    setMobileOpen(false);
    writeLocation(workspace, organizationId, next, configurationSection);
    window.scrollTo(0, 0);
  }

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
    const params = new URLSearchParams(window.location.search);
    const remembered = sessionStorage.getItem(`workspace:${user.userId}`);
    const requested = params.get("lab") || (window.location.pathname !== "/" ? remembered || items[0]?.id : "");
    const lab = items.find((item) => item.id === requested && item.state === "ACTIVE" && user.memberships.some((m) => m.organizationId === item.organizationId));
    setOrganizationId(lab?.organizationId || user.memberships.find((m) => m.organizationId === params.get("workspace"))?.organizationId || user.memberships[0]?.organizationId || "");
    setWorkspace(lab?.id || "");
    const view = params.get("view");
    if (tabs.includes(view as Tab)) setTab(view as Tab);
    const section = Number(params.get("section"));
    if (params.has("section") && Number.isInteger(section) && section >= 0 && section < preparation.length) setConfigurationSection(section);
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
    const requestId = ++configurationRequest.current;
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
      if (requestId !== configurationRequest.current) return;
      setDetailView(null);
      setEntities(entityItems);
      setQueries(queryItems);
      setTargets(targetItems);
      setTargetDrafts(targetItems.map(({ provider, surface, model, credentialProfileId }) => ({ provider, surface, model, credentialProfileId, options: {} })));
      setProtocols(protocolItems);
      setAvailable(capabilities);
      setExecutions(executionItems);
      const savedSelection = readExecutionSelection(workspace);
      const queryIds = queryItems.map((item) => item.id);
      const targetIds = targetItems.map((item) => item.id);
      const restoredQueryIds = savedSelection
        ? queryIds.filter((id) => savedSelection.queryIds.includes(id))
        : queryIds;
      const restoredTargetIds = savedSelection
        ? targetIds.filter((id) => savedSelection.targetIds.includes(id))
        : targetIds;
      const supportedProtocolIds = protocolItems
        .filter((item) => protocolSupportsTargets(item, restoredTargetIds, targetItems, capabilities))
        .map((item) => item.id);
      const restoredProtocolIds = savedSelection
        ? supportedProtocolIds.filter((id) => savedSelection.protocolIds.includes(id))
        : supportedProtocolIds;
      const restoredSelection = {
        queryIds: restoredQueryIds,
        targetIds: restoredTargetIds,
        protocolIds: restoredProtocolIds,
        repetitions: savedSelection?.repetitions ?? 1,
      };
      setSelectedQueries(restoredSelection.queryIds);
      setSelectedTargets(restoredSelection.targetIds);
      setSelectedProtocols(restoredSelection.protocolIds);
      setRepetitions(restoredSelection.repetitions);
      writeExecutionSelection(workspace, restoredSelection);
      setExecutionId(executionItems[0]?.id || "");
      setExecution(null);
      setEstimate(null);
      setScopeIndex("0");
      setScopes([]);
      setRun(null);
      setBrand(null);
    } catch (reason: unknown) {
      if (requestId === configurationRequest.current) setError(problem(reason));
    } finally {
      if (requestId === configurationRequest.current) setConfigLoading(false);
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

  function persistCurrentSelection(overrides: Partial<ExecutionSelection> = {}) {
    if (!workspace) return;
    setEstimate(null);
    writeExecutionSelection(workspace, {
      queryIds: overrides.queryIds ?? selectedQueries,
      targetIds: overrides.targetIds ?? selectedTargets,
      protocolIds: overrides.protocolIds ?? selectedProtocols,
      repetitions: overrides.repetitions ?? repetitions,
    });
  }

  async function act(action: () => Promise<void>) {
    if (busy) return;
    setBusy(true);
    setError(null);
    try { await action(); } catch (reason: unknown) { setError(problem(reason)); } finally { setBusy(false); }
  }

  function field(data: FormData, name: string) { return String(data.get(name) || "").trim(); }

  function openConfiguration(section: number) {
    setConfigurationSection(section);
    navigateTab("Configuração");
    window.history.replaceState(null, "", `/?${new URLSearchParams({ workspace: organizationId, lab: workspace, view: "Configuração", section: String(section) })}`);
  }

  const changeWorkspace = useCallback((value: string, updateLocation = true) => {
    configurationRequest.current++;
    setDetailView(null);
    setPlanning(false);
    setWorkspace(value);
    setConfigLoading(Boolean(value));
    setTab("Laboratório");
    setConfigurationSection(0);
    setCreatingLaboratory(false);
    setMobileOpen(false);
    setEntities([]); setQueries([]); setTargets([]); setProtocols([]); setTargetDrafts([]); setAvailable([]);
    setExecutions([]); setSelectedQueries([]); setSelectedTargets([]); setSelectedProtocols([]);
    setEstimate(null); setNotice(""); setBrands(null); setBrand(null); setRuns(null); setRun(null);
    setEvidence(null); setSources(null); setComparisons(null); setHighlight(null);
    setExecutionId("");
    setExecution(null);
    setScopes([]);
    setOverview(null);
    setError(null);
    if (updateLocation) writeLocation(value, organizationId);
    if (profile) sessionStorage.setItem(`workspace:${profile.userId}`, value);
  }, [organizationId, profile]);

  // Back/forward restores both levels of context, including preparation screens.
  useEffect(() => {
    const restore = () => {
      if (!profile) return;
      changeWorkspace("", false);
      setTab(initialTab);
      setConfigurationSection(initialConfigurationSection);
      void loadWorkspaces(profile).catch((reason: unknown) => setError(problem(reason)));
    };
    window.addEventListener("popstate", restore);
    return () => window.removeEventListener("popstate", restore);
  }, [profile, loadWorkspaces, initialTab, initialConfigurationSection, changeWorkspace]);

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
      if (!organizationId) throw new Error("Selecione um Workspace para criar o laboratório.");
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
      const nextQueries = [...selectedQueries, created.id];
      setSelectedQueries(nextQueries);
      persistCurrentSelection({ queryIds: nextQueries });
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
      const nextTargets = saved.map((item) => item.id);
      setSelectedTargets(nextTargets);
      persistCurrentSelection({ targetIds: nextTargets });
    });
  }

  async function createProtocol(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    await act(async () => {
      const created = await api<Protocol>(`${base}/protocol-variants`, "POST", { protocolKey: field(data, "protocolKey"), version: field(data, "version"), instructions: field(data, "instructions") || null, webSearch: field(data, "webSearch"), maxOutputTokens: Number(data.get("maxOutputTokens") || 0) });
      setProtocols((items) => [...items, created]);
      const nextProtocols = [...selectedProtocols, created.id];
      setSelectedProtocols(nextProtocols);
      persistCurrentSelection({ protocolIds: nextProtocols });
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
      setPlanning(false);
      setNotice(`Execução criada com ${created.logicalSamples} capturas planejadas.`);
      window.scrollTo(0, 0);
    });
  }

  async function openRun(id: string, offset?: Highlight) {
    await act(async () => {
      const result = await api<RunResult>(`${resultsBase}/runs/${id}`);
      if (!detailView) listScroll.current = window.scrollY;
      setRunOrigin(detailView === "brand" ? "brand" : null);
      setRunPanel("Resposta");
      setRun(result);
      setHighlight(offset || null);
      setDetailView("run");
    });
  }

  async function openBrand(id: string) {
    await act(async () => {
      const result = await api<EntityDetailResponse>(`${resultsBase}/brands/${id}`);
      listScroll.current = window.scrollY;
      setBrand(result);
      setDetailView("brand");
    });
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
    return <main className="production-auth"><div className="production-auth-card panel"><div className="production-auth-brand"><Image src="/allead-mark.svg" alt="Allead" width={44} height={44} /><div><strong>ALLEAD</strong><span>ENGINE</span></div></div><p className="eyebrow">AI AGENT VISIBILITY</p><h1>{register ? "Crie seu Workspace de inteligência" : "Entre no Allead Engine"}</h1><p className="production-auth-copy">Monitore menções, recomendações, rankings e citações observadas em respostas de agentes.</p><form className="production-form" onSubmit={(event) => { void authenticate(event); }}>{register && <><FormField label="Nome"><input name="displayName" required maxLength={100} /></FormField><FormField label="Nome do Workspace"><input name="organizationName" required maxLength={200} /></FormField></>}<FormField label="E-mail"><input type="email" name="email" required autoComplete="email" /></FormField><FormField label="Senha"><input type="password" name="password" required minLength={12} maxLength={72} autoComplete={register ? "new-password" : "current-password"} /></FormField>{error && <ErrorBanner error={error} />}<button className="primary-button" disabled={busy} type="submit">{busy ? "Aguarde…" : register ? "Criar conta" : "Entrar"}<ArrowRight size={15} /></button></form><button className="text-button" type="button" onClick={() => { setRegister((value) => !value); setError(null); }}>{register ? "Já tenho uma conta" : "Criar uma conta"}</button></div></main>;
  }

  function renderConfiguration() {
    if (configLoading) return <LoadingState label="Carregando configurações do laboratório…" />;
    return <div className="production-stack">{configurationSection === 0 && <section className="panel"><SectionHeader title="Marcas observadas" copy="Marca principal, concorrentes, nomes alternativos e domínios usados neste laboratório." action={<button className="icon-button" type="button" onClick={() => { void loadConfiguration(); }} title="Atualizar configuração"><RefreshCw size={16} /></button>} /><div className="production-config-grid"><details className="config-disclosure"><summary>Adicionar ao laboratório</summary><form className="production-form" onSubmit={(event) => { void createEntity(event); }}><h3>Adicionar marca</h3><FormField label="Nome da marca"><input name="canonicalName" required maxLength={200} /></FormField><FormField label="Papel"><select name="role" defaultValue="OWNED"><option value="OWNED">Marca principal</option><option value="COMPETITOR">Concorrente</option></select></FormField><button className="secondary-button" disabled={busy} type="submit"><Plus size={15} />Adicionar marca</button></form></details><div className="production-list">{entities.length === 0 ? <EmptyState title="Nenhuma marca neste laboratório" copy="Adicione a marca principal e os concorrentes que este estudo observará." /> : entities.map((entity) => <article className="production-list-row" key={entity.id}><div className="entity-title"><span className={`entity-avatar ${entity.role === "OWNED" ? "owned" : "competitor"}`}>{initials(entity.canonicalName)}</span><div><strong>{entity.canonicalName}</strong><small>{entity.role === "OWNED" ? "Marca principal" : "Concorrente"}</small></div></div><div className="entity-subitems"><span>Nomes alternativos: {entity.aliases.length ? entity.aliases.join(", ") : "nenhum"}</span><form onSubmit={(event) => { void addAlias(event, entity.id); }}><input aria-label={`Alias para ${entity.canonicalName}`} name="alias" placeholder="Nome alternativo" required maxLength={200} /><button type="submit" title="Adicionar alias"><Plus size={14} /></button></form><span>Domínios: {entity.domains.length ? entity.domains.join(", ") : "nenhum"}</span><form onSubmit={(event) => { void addDomain(event, entity.id); }}><input aria-label={`Domain para ${entity.canonicalName}`} name="domain" placeholder="novo domínio" required maxLength={253} /><button type="submit" title="Adicionar domínio"><Plus size={14} /></button></form></div></article>)}</div></div></section>}{configurationSection === 1 && <section className="panel"><SectionHeader title="Perguntas do estudo" copy="Perguntas utilizadas para investigar o contexto deste laboratório." /><div className="production-config-grid"><details className="config-disclosure"><summary>Adicionar ao laboratório</summary><form className="production-form" onSubmit={(event) => { void createQuery(event); }}><h3>Adicionar pergunta</h3><FormField label="Texto"><textarea name="queryText" required maxLength={32000} rows={4} /></FormField><FormField label="Rótulo (opcional)"><input name="label" maxLength={200} /></FormField><button className="secondary-button" disabled={busy} type="submit"><Plus size={15} />Adicionar pergunta</button></form></details><div className="production-list">{queries.length === 0 ? <EmptyState title="Nenhuma pergunta neste laboratório" copy="Adicione a primeira pergunta para habilitar uma execução." /> : queries.map((query) => <div className="production-list-row compact" key={query.id}><div><strong>{query.label || "Sem rótulo"}</strong><p>{query.queryText}</p></div><small>revisão {query.revision}</small></div>)}</div></div></section>}{configurationSection === 2 && <section className="panel"><SectionHeader title="Modelos do estudo" copy="Escolha os modelos disponíveis para suas próximas execuções." /><div className="production-config-grid"><details className="config-disclosure"><summary>Adicionar ao laboratório</summary><form className="production-form" onSubmit={addTarget}><h3>Escolher modelo disponível</h3>{available.length === 0 ? <p className="muted-copy">Nenhum modelo está disponível neste Workspace.</p> : <FormField label="Modelo disponível"><select name="capability" defaultValue="0">{available.map((item, index) => <option value={index} key={`${item.provider}-${item.surface}-${item.model}-${index}`}>{item.provider} · {item.surface} · {item.model}{item.operational ? "" : " · indisponível"}</option>)}</select></FormField>}<button className="secondary-button" disabled={busy || !available.length} type="submit"><Plus size={15} />Adicionar modelo</button><p className="muted-copy">Salve a seleção para usar estes modelos nas execuções do laboratório.</p></form></details><div className="production-list">{targetDrafts.length === 0 ? <EmptyState title="Nenhum modelo neste laboratório" copy="Escolha um modelo disponível para avaliar as perguntas deste estudo." /> : targetDrafts.map((target, index) => <div className="production-list-row compact" key={`${target.provider}-${target.model}-${index}`}><div><strong>{target.provider} · {target.model}</strong><p>{target.surface} · credential {target.credentialProfileId}</p></div><button className="danger-button" type="button" onClick={() => setTargetDrafts((items) => items.filter((_, itemIndex) => itemIndex !== index))}>Remover</button></div>)}<button className="primary-button config-save" disabled={busy} type="button" onClick={() => { void saveTargets(); }}><Check size={15} />Salvar modelos</button></div></div><div className="capability-note"><ShieldCheck size={15} /><span>A disponibilidade dos modelos é verificada antes de iniciar cada execução.</span></div></section>}{configurationSection === 3 && <section className="panel"><SectionHeader title="Protocolos do estudo" copy="Instruções e condições utilizadas nas avaliações deste laboratório." /><div className="production-config-grid"><details className="config-disclosure"><summary>Adicionar ao laboratório</summary><form className="production-form" onSubmit={(event) => { void createProtocol(event); }}><h3>Adicionar protocolo</h3><FormField label="Identificador do protocolo"><input name="protocolKey" required maxLength={200} pattern={String.raw`[a-zA-Z0-9][a-zA-Z0-9._:\/\-]{0,199}`} title="Use letras sem acentos, números, ponto, hífen, barra ou sublinhado, sem espaços." placeholder="pesquisa-brasil" /></FormField><FormField label="Versão"><input name="version" required maxLength={200} placeholder="1.0" /></FormField><FormField label="Pesquisa na web"><select name="webSearch" defaultValue="AUTO"><option value="OFF">Desativada</option><option value="AUTO">Automática</option><option value="REQUIRED">Obrigatória</option></select></FormField><FormField label="Limite de tokens da resposta"><input name="maxOutputTokens" type="number" min={0} defaultValue={2048} required /></FormField><FormField label="Instruções (opcional)"><textarea name="instructions" rows={3} maxLength={32000} /></FormField><button className="secondary-button" disabled={busy} type="submit"><Plus size={15} />Adicionar protocolo</button></form></details><div className="production-list">{protocols.length === 0 ? <EmptyState title="Nenhum protocolo configurado" copy="Defina um protocolo para orientar as avaliações deste laboratório." /> : protocols.map((protocol) => <div className="production-list-row compact" key={protocol.id}><div><strong>{protocol.protocolKey} · v{protocol.version}</strong><p>Pesquisa na web: {protocol.webSearch === "OFF" ? "desativada" : protocol.webSearch === "REQUIRED" ? "obrigatória" : "automática"} · {protocol.maxOutputTokens} tokens</p></div><small>{protocol.state === "ARCHIVED" ? "Arquivado" : "Ativo"}</small></div>)}</div></div></section>}</div>;
  }

  function renderEstimate() {
    if (!estimate) return null;
    return <div className="estimate-card"><div><small>Queries</small><strong>{estimate.queries}</strong></div><div><small>Models / Targets</small><strong>{estimate.targets}</strong></div><div><small>Protocolos do estudo</small><strong>{estimate.protocolVariants}</strong></div><div><small>Repetitions</small><strong>{estimate.repetitions}</strong></div><div><small>Logical samples</small><strong>{estimate.logicalSamples}</strong><span>Q × T × V × R</span></div><div><small>Capture requests estimadas</small><strong>{estimate.estimatedCaptureRequests}</strong></div><div><small>Judge calls máximas</small><strong>{estimate.maximumPossibleJudgeCalls}</strong></div></div>;
  }

  function renderExecution() {
    return <div className="production-stack">{planning ? <section className="panel"><SectionHeader title="Planejar execução" copy="Escolha as perguntas e as condições que deseja comparar." /><div className="execution-builder"><div className="builder-grid"><div><h3>Perguntas do laboratório</h3><p>{selectedQueries.length} de {queries.length} selecionadas</p><div className="selection-list">{queries.map((item) => <label key={item.id}><input type="checkbox" checked={selectedQueries.includes(item.id)} onChange={(event) => { const nextQueries = event.target.checked ? [...selectedQueries, item.id] : selectedQueries.filter((id) => id !== item.id); setSelectedQueries(nextQueries); persistCurrentSelection({ queryIds: nextQueries }); }} />{item.label || item.queryText}</label>)}</div></div><div><h3>Modelos do laboratório</h3><p>{selectedTargets.length} de {targets.length} selecionados</p><div className="selection-list">{targets.map((item) => <label key={item.id}><input type="checkbox" checked={selectedTargets.includes(item.id)} onChange={(event) => { const nextTargets = event.target.checked ? [...selectedTargets, item.id] : selectedTargets.filter((id) => id !== item.id); setSelectedTargets(nextTargets); persistCurrentSelection({ targetIds: nextTargets }); }} />{item.provider} · {item.model}</label>)}</div></div><div><h3>Protocolos do laboratório</h3><p>{selectedProtocols.length} de {protocols.length} selecionadas</p><div className="selection-list">{protocols.map((item) => { const supported = protocolSupportsTargets(item, selectedTargets, targets, available); return <label key={item.id}><input type="checkbox" checked={selectedProtocols.includes(item.id)} disabled={!supported} onChange={(event) => { const nextProtocols = event.target.checked ? [...selectedProtocols, item.id] : selectedProtocols.filter((id) => id !== item.id); setSelectedProtocols(nextProtocols); persistCurrentSelection({ protocolIds: nextProtocols }); }} />{item.protocolKey} · v{item.version}{supported ? "" : " · incompatível com o target"}</label>; })}</div></div><FormField label="Repetições"><input type="number" min={1} max={100} value={repetitions} onChange={(event) => { const nextRepetitions = Math.min(100, Math.max(1, Number(event.target.value) || 1)); setRepetitions(nextRepetitions); persistCurrentSelection({ repetitions: nextRepetitions }); }} /></FormField></div><div className="plan-total" role="status"><strong>{selectedQueries.length * selectedTargets.length * selectedProtocols.length * repetitions} capturas planejadas</strong><span>{selectedQueries.length} perguntas × {selectedTargets.length} modelos × {selectedProtocols.length} protocolos × {repetitions} repetições</span><small>Cada combinação gera uma captura. Novas tentativas e análises podem gerar chamadas adicionais.</small></div><div className="builder-actions"><button className="text-button" disabled={busy} type="button" onClick={() => setPlanning(false)}>Cancelar</button><button className="secondary-button" disabled={busy} type="button" onClick={() => { void estimateExecution(); }}><BarChart3 size={15} />{busy ? "Processando…" : "Estimar execução"}</button><button className="primary-button" disabled={busy} type="button" onClick={() => { void startExecution(); }}><ArrowRight size={15} />{busy ? "Criando…" : "Criar execução"}</button></div>{renderEstimate()}</div></section> : <section className="panel"><SectionHeader title="Histórico de execuções" copy="Selecione uma execução para acompanhar o progresso ou explorar os resultados." action={<button className="primary-button" type="button" onClick={() => { setPlanning(true); setNotice(""); }}><Plus size={16} />Nova execução</button>} /><div className="execution-master-detail">{executions.length === 0 ? <EmptyState title="Nenhuma execução" copy="Use Nova execução para escolher suas perguntas e modelos." /> : <div className="execution-list">{executions.map((item) => <button className={`execution-row ${item.id === executionId ? "selected" : ""}`} key={item.id} type="button" onClick={() => { setExecutionId(item.id); setTab("Execuções"); }}><span><strong>{shortId(item.id)}</strong><small>{formatDate(item.createdAt)}</small></span><StatusBadge status={item.status} /><span className="execution-sample-count">{item.logicalSamples} samples</span></button>)}</div>}{execution && <div className="execution-detail"><div className="execution-detail-head"><div><small>Execution selecionada</small><h3>{shortId(execution.id)}</h3></div><StatusBadge status={execution.status} /></div><div className="counter-grid">{[["Capture · queued", execution.capture.queued],["Capture · running", execution.capture.running],["Capture · succeeded", execution.capture.succeeded],["Capture · failed", execution.capture.failed],["Analysis · pending", execution.analysis.pending ?? 0],["Analysis · running", execution.analysis.running],["Analysis · succeeded", execution.analysis.succeeded],["Analysis · failed", execution.analysis.failed],].map(([label, value]) => <div key={label}><span>{label}</span><strong>{value}</strong></div>)}</div>{execution.status === "COMPLETED" && <button className="secondary-button execution-results" type="button" onClick={() => navigateTab("Overview")}>Explorar resultados <ArrowRight size={15} /></button>}{execution.errorCode && <p className="failure-copy">Código de falha: {execution.errorCode}</p>}{execution.status === "COMPLETED" && <p className="success-copy"><Check size={15} />Resultados publicados e disponíveis nas abas de análise.</p>}{execution.status === "PARTIAL_FAILED" && <p className="failure-copy"><CircleAlert size={15} />A execução terminou parcialmente; resultados publicados devem ser lidos com a cobertura retornada.</p>}</div>}</div></section>}</div>;
  }

  function renderOverview() {
    if (loading) return <LoadingState />;
    if (!overview) return <EmptyState title="Sem overview publicado" copy="Conclua uma execução para publicar os snapshots de métricas." />;
    const owned = entities.find((item) => item.role === "OWNED");
    const metrics = overview.entities.find((item) => item.entity_id === owned?.id) || overview.entities[0];
    return <div className="production-stack">{metrics ? <section className="panel"><SectionHeader title={owned ? `Visibilidade de ${owned.canonicalName}` : "Visibilidade observada"} copy={`Snapshot ${shortId(overview.id)} · ${formatDate(overview.created_at)}`} /><MetricCards metrics={metrics} /></section> : <EmptyState title="Sem observações elegíveis" copy="O snapshot não possui entidades com observações elegíveis." />}<section className="panel"><SectionHeader title="Cobertura dos resultados" copy="Respostas elegíveis sustentam as métricas. Ausência de dados é diferente de um resultado de 0%." /><Coverage coverage={overview.coverage} /></section><section className="panel"><SectionHeader title="Entidades no snapshot" copy="Métricas observadas para cada entidade publicada." />{overview.entities.length === 0 ? <EmptyState title="Sem entidades observadas" copy="Não há métricas publicadas para este scope." /> : <div className="metric-entity-list">{overview.entities.map((item) => <div key={item.entity_id}><strong>{entities.find((entity) => entity.id === item.entity_id)?.canonicalName || "Entidade histórica"}</strong><span>{item.eligible_probe_count} probes elegíveis</span><div className="metric-track" aria-hidden="true"><i style={{ width: `${Math.min(100, Math.max(0, (item.mention_share.value ?? 0) * 100))}%` }} /></div><em>{item.mention_share.value === null ? "Sem observações elegíveis" : `${(item.mention_share.value * 100).toFixed(1)}% de menções`}</em><button className="text-button" type="button" onClick={() => { void openBrand(item.entity_id); }}>Ver marca <ArrowRight size={14} /></button></div>)}</div>}</section></div>;
  }

  function renderBrands() {
    if (loading) return <LoadingState />;
    if (!brands) return <EmptyState title="Sem brands publicados" copy="Conclua uma execução para carregar as entidades observadas." />;
    return <div className="production-stack"><section className="panel"><SectionHeader title="Desempenho das marcas" copy="Compare a presença e a recomendação de cada marca. Abra uma marca para explorar todas as métricas e evidências." />{brands.items.length === 0 ? <EmptyState title="Nenhuma entidade observada" copy="Este scope não possui observações elegíveis." /> : <div className="brand-result-grid">{brands.items.map((item) => { const config = entities.find((entity) => entity.id === item.entity_id); return <article className="brand-result-card" key={item.entity_id}><div className="entity-title"><span className={`entity-avatar ${config?.role === "OWNED" ? "owned" : "competitor"}`}>{initials(item.canonical_name)}</span><div><strong>{item.canonical_name}</strong><small>{config?.role === "OWNED" ? "Marca principal" : "Concorrente"}</small></div></div><MetricCards metrics={item} compact /><button className="text-button" type="button" onClick={() => { void openBrand(item.entity_id); }}>Ver marca <ArrowRight size={14} /></button></article>; })}</div>}</section></div>;
  }

  function renderBrandDetail() {
    if (!brand) return null;
    return <section className="panel brand-detail-real"><SectionHeader title={brand.entity.canonical_name} copy="Métricas e evidências observadas para esta marca." /><MetricCards metrics={brand.entity} /><div className="detail-observation-grid"><div><h3>Evidências de recomendação</h3>{brand.recommendation_examples.length === 0 ? <p className="muted-copy">Nenhuma observação.</p> : brand.recommendation_examples.map((item) => <button className="observation-row" key={`${item.run_id}-${item.evidence.start}-${item.evidence.end}`} type="button" onClick={() => { void openRun(item.run_id, { start: item.evidence.start, end: item.evidence.end }); }}><strong>{item.decision} · {item.strength}</strong><span>{item.evidence.text}</span></button>)}</div><div><h3>Percepções</h3>{brand.perception_observations.length === 0 ? <p className="muted-copy">Nenhuma observação.</p> : brand.perception_observations.map((item) => <button className="observation-row" key={`${item.run_id}-${item.start}-${item.end}`} type="button" onClick={() => { void openRun(item.run_id, { start: item.start, end: item.end }); }}><strong>{item.polarity}</strong><span>{item.text}</span></button>)}</div><div><h3>Rankings</h3>{brand.ranking_observations.length === 0 ? <p className="muted-copy">Nenhuma observação.</p> : brand.ranking_observations.map((item) => <button className="observation-row" key={`${item.run_id}-${item.position}`} type="button" onClick={() => { void openRun(item.run_id); }}><strong>Posição {item.position}</strong><span>{item.evidence.map((evidenceItem) => evidenceItem.text).join(" · ")}</span></button>)}</div><div><h3>Citações</h3>{brand.citation_support_observations.length === 0 ? <p className="muted-copy">Nenhuma observação.</p> : brand.citation_support_observations.map((item) => <button className="observation-row" key={`${item.run_id}-${item.support_index}`} type="button" onClick={() => { void openRun(item.run_id, item.start !== null && item.end !== null ? { start: item.start, end: item.end } : undefined); }}><strong>Support {item.support_index}</strong><span>{item.text || "Texto não disponível"}</span></button>)}</div></div></section>;
  }

  function renderRuns() {
    if (loading) return <LoadingState />;
    if (!runs) return <EmptyState title="Sem runs publicados" copy="Conclua uma execução para carregar os runs normalizados." />;
    return <div className="production-stack"><section className="panel"><SectionHeader title="Respostas" copy="Explore cada resposta e as evidências extraídas. Abra uma linha para ver a análise completa." />{runs.items.length === 0 ? <EmptyState title="Nenhum run neste scope" copy="Não há respostas publicadas para os filtros selecionados." /> : <div className="production-table-wrap"><table className="production-table"><thead><tr><th>Query</th><th>Modelo</th><th>Observações</th><th>Capturada em</th><th /></tr></thead><tbody>{runs.items.map((item) => <tr key={item.run_id}><td><strong>{item.query}</strong><small>{shortId(item.run_id)}</small></td><td>{item.requested_model}<small>{item.provider}</small><span className="table-pill">{item.normalization_status}</span></td><td>{item.mention_count} menções<small>{item.recommended_count} recomendações · {item.citation_support_count} citações</small></td><td>{formatDate(item.created_at)}</td><td><button className="text-button" type="button" onClick={() => { void openRun(item.run_id); }}>Abrir <ArrowRight size={14} /></button></td></tr>)}</tbody></table></div>}{runs.next_cursor && <div className="table-footer"><span>Há mais runs publicados.</span><button className="secondary-button" type="button" disabled={busy} onClick={() => { void loadMoreRuns(); }}>Carregar próxima página</button></div>}</section></div>;
  }

  function renderRunDetail() {
    const analysis = run?.analysis;
    if (!analysis) return null;
    const text = analysis.normalization?.response?.text || "";
    return <section className="panel run-detail-real"><SectionHeader title="Resposta e análise" copy={`${shortId(analysis.run_id)} · query revision ${run?.sample.queryRevision} · repetition ${run?.sample.repetitionIndex}`} /><div className="detail-toolbar"><div className="section-tabs" aria-label="Conteúdo da resposta">{["Resposta", "Análise"].map((label) => <button key={label} type="button" aria-pressed={runPanel === label} onClick={() => setRunPanel(label)}>{label}</button>)}</div></div><details className="run-context"><summary>Contexto da captura · {analysis.provider} · {analysis.requested_model}</summary><div className="run-meta-grid"><div><small>Query</small><strong>{analysis.query}</strong></div><div><small>Provider / surface</small><strong>{analysis.provider} · {analysis.surface}</strong></div><div><small>Requested model</small><strong>{analysis.requested_model}</strong></div><div><small>Reported model</small><strong>{analysis.reported_model || "—"}</strong></div><div><small>Protocol</small><strong>{run?.sample.protocol.protocolKey} · v{run?.sample.protocol.version}</strong></div><div><small>Capture</small><strong>{analysis.capture.outcome} · {analysis.capture.http_status || "—"}</strong></div></div></details>{runPanel === "Resposta" && <div className="response-panel"><h3>Resposta normalizada</h3>{analysis.text_available && text ? <div className="response-copy"><MarkdownResponse text={text} highlight={highlight} /></div> : <p className="muted-copy">Texto não disponível para este run.</p>}</div>}{runPanel === "Análise" && <div className="detail-observation-grid"><div><h3>Menções</h3>{analysis.mentions.length === 0 ? <p className="muted-copy">Nenhuma observação.</p> : analysis.mentions.map((item) => <div className="observation-row static" key={item.entity_id}><strong>{item.canonical_name}</strong><span>{item.mentions.map((mention) => `${mention.start}-${mention.end}: ${mention.text}`).join(" · ") || "Mencionada sem span"}</span></div>)}</div><div><h3>Recomendações</h3>{analysis.recommendations.length === 0 ? <p className="muted-copy">Nenhuma observação.</p> : analysis.recommendations.map((item) => <div className="observation-row static" key={item.entity_id}><strong>{item.decision} · {item.strength}</strong><span>{item.evidence.map((evidenceItem) => `${evidenceItem.start}-${evidenceItem.end}: ${evidenceItem.text}`).join(" · ") || "Sem evidência textual"}</span></div>)}</div><div><h3>Percepções</h3>{analysis.perceptions.flatMap((item) => item.perceptions).length === 0 ? <p className="muted-copy">Nenhuma observação.</p> : analysis.perceptions.flatMap((item) => item.perceptions).map((item, index) => <div className="observation-row static" key={`${item.start}-${item.end}-${index}`}><strong>{item.polarity}</strong><span>{item.start}-{item.end}: {item.text}</span></div>)}</div><div><h3>Rankings</h3>{analysis.rankings.flatMap((item) => item.evidence).length === 0 ? <p className="muted-copy">Nenhuma observação.</p> : analysis.rankings.flatMap((item) => item.evidence).map((item, index) => <div className="observation-row static" key={`${item.start}-${item.end}-${index}`}><strong>Evidence</strong><span>{item.start}-{item.end}: {item.text}</span></div>)}</div><div><h3>Citações</h3>{analysis.citations.length === 0 ? <p className="muted-copy">Nenhuma citação observada.</p> : analysis.citations.map((citation) => { const safe = externalUrl(citation.url); return <div className="observation-row static" key={`${citation.source_index}-${citation.url}`}><strong>Source {citation.source_index}</strong><span>{citation.title || citation.url}</span>{safe && <a href={safe} target="_blank" rel="noopener noreferrer">Abrir fonte</a>}</div>; })}</div><div><h3>Supports</h3>{analysis.citation_supports.length === 0 ? <p className="muted-copy">Nenhum support de citação observado.</p> : analysis.citation_supports.map((support) => <div className="observation-row static" key={`${support.support_index}-${support.start}-${support.end}`}><strong>Support {support.support_index}</strong><span>{support.start !== null && support.end !== null ? `${support.start}-${support.end}: ` : ""}{support.text || "Texto não disponível"}</span></div>)}</div><div><h3>Provenance</h3><dl className="production-provenance"><div><dt>Normalization</dt><dd>{analysis.normalization_status}</dd></div><div><dt>Document SHA</dt><dd>{analysis.normalization?.document_sha256 || "—"}</dd></div><div><dt>Consolidated analysis</dt><dd>{shortId(analysis.consolidated_analysis_id)}</dd></div><div><dt>Capture artifact</dt><dd>{shortId(analysis.capture.record_sha256)}</dd></div></dl></div></div>}</section>;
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
    if (!profile) return null;
    const laboratory = workspaces.find((item) => item.id === workspace);
    const laboratories = workspaces.filter((item) => item.organizationId === organizationId && item.state === "ACTIVE");
    const workspaceName = profile.memberships.find((item) => item.organizationId === organizationId)?.organizationName || "Workspace";
    const active = tab === "Configuração" ? preparation[configurationSection].name : tab;
    const heading = detailView === "brand" ? brand?.entity.canonical_name : detailView === "run" ? "Detalhe da resposta" : planning && tab === "Execuções" ? "Nova execução" : tab === "Laboratório" ? laboratory?.name : tab === "Configuração" ? `${active} do laboratório` : resultLabels[tab] || tab;
    return <LaboratoryShell memberships={profile.memberships} organizationId={organizationId} laboratory={laboratory} laboratories={laboratories} active={active} busy={busy} mobileOpen={mobileOpen} setMobileOpen={setMobileOpen} profile={profile}
      onWorkspace={(id) => { changeWorkspace("", false); setOrganizationId(id); writeLocation("", id); }}
      onLaboratory={(id) => changeWorkspace(id)} onDirectory={() => changeWorkspace("")}
      onNavigate={(section) => { const index = preparation.findIndex((item) => item.name === section); if (index >= 0) openConfiguration(index); else navigateTab(section as Tab); }}>
      <main className="page-wrap production-page">
        <ErrorBanner error={error} />
        {!laboratory ? <LaboratoryDirectory workspaceName={workspaceName} laboratories={laboratories} creating={creatingLaboratory} busy={busy} onCreate={() => setCreatingLaboratory(true)} onCancel={() => setCreatingLaboratory(false)} onSubmit={(event) => { void createWorkspace(event); }} onOpen={(id) => changeWorkspace(id)} /> : <>
          <div className="page-heading"><div>
            {(detailView || planning) && <button type="button" className="text-button back-navigation" onClick={() => detailView ? closeDetail() : setPlanning(false)}><ArrowLeft size={16} />{detailView === "run" && runOrigin === "brand" ? `Voltar para ${brand?.entity.canonical_name}` : `Voltar para ${resultLabels[tab] || tab}`}</button>}
            <p className="eyebrow">LABORATÓRIO <span>·</span> {laboratory.name}</p><h1 ref={detailHeading} tabIndex={-1}>{heading}</h1>
            <p>{detailView === "brand" ? "Presença, recomendação e evidências desta marca." : detailView === "run" ? "Leia a resposta e explore as observações da análise." : tab === "Laboratório" ? "Prepare seu estudo e acompanhe o que os agentes dizem sobre as marcas." : tab === "Configuração" ? preparation[configurationSection].copy : tab === "Execuções" ? "Planeje avaliações e acompanhe as execuções deste laboratório." : "Resultados das avaliações realizadas neste laboratório."}</p>
          </div>{tab === "Configuração" && <button className="text-button" onClick={() => navigateTab("Laboratório")}><ArrowLeft size={16} />Visão do laboratório</button>}</div>
          {!detailView && !planning && resultLabels[tab] && execution?.status === "COMPLETED" && <div className="scope-picker lab-result-scope"><span>RECORTE DOS RESULTADOS</span>{scopes.map((scope, index) => <button className={String(index) === scopeIndex ? "active" : ""} type="button" key={`${scope.metricSnapshotId}-${index}`} onClick={() => setScopeIndex(String(index))}>{scopeText(scope, targets, protocols)}</button>)}</div>}
          {notice && tab === "Execuções" && !planning && <div className="action-notice" role="status"><Check size={16} />{notice}<button type="button" aria-label="Dispensar confirmação" onClick={() => setNotice("")}>×</button></div>}
          {configLoading ? <LoadingState label="Carregando laboratório…" /> : detailView === "brand" ? renderBrandDetail() : detailView === "run" ? renderRunDetail() : tab === "Laboratório" ? <LaboratoryHome counts={[entities.length, queries.length, targets.length, protocols.length]} executions={executions.length} onConfigure={openConfiguration} onExecute={() => navigateTab("Execuções")} /> : tab === "Configuração" ? renderConfiguration() : tab === "Execuções" ? renderExecution() : renderResultTab()}
        </>}
      </main>
    </LaboratoryShell>;
  }

  if (booting) return <main className="production-auth"><div className="production-auth-card panel"><LoadingState label="Verificando sessão…" /></div></main>;
  if (!profile) return renderAuth();
  return renderProduct();
}
