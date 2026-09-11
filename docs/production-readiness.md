# ALLEAD Engine production-readiness audit

Audit date: 2026-09-11
Repository baseline: `master` at `864f241e43a56519c566b0cc1953a0b87a78618a`

## Executive assessment

The repository contains a strong evidence and analytical core, but it is not a
production product yet. Capture is already append-only and provider-adapted;
normalization and per-probe semantic analysis are versioned and auditable; and
metric snapshots expose a read-only internal API. The missing production slice
is the application boundary around those capabilities: identity, tenant
isolation, workspace configuration, immutable product executions, automatic
orchestration, quotas, a Java-owned public API, and a frontend that consumes
real data.

The required runtime topology remains:

```text
Browser
  -> Next.js
  -> Java/Spring (public API, auth, tenant, orchestration, Capture)
  -> Python (private analysis API and workers)
  -> PostgreSQL
```

The browser and Next.js application must never call Python directly. Python is
an internal analytical engine; Java owns authentication, authorization,
tenancy, product use cases, and public response composition.

## Capability audit

Status meanings:

- `READY`: implementation and current automated evidence are sufficient for
  the capability itself; integration into the production slice may still be a
  separate row.
- `PARTIAL`: useful implementation exists, but a required production behavior
  or operational proof is missing.
- `BLOCKED`: a required production capability is absent or cannot currently be
  validated.

| CAPABILITY | CURRENT STATE | OWNER | MISSING | PRODUCTION GATE |
| --- | --- | --- | --- | --- |
| Gemini Capture | `PARTIAL` — `GeminiGenerateContentAdapter` supports the Developer API and preserves request/response evidence; `OFF` and `AUTO` search modes are supported. | Java Capture | Provider-capability selection at the product boundary and a current live end-to-end execution. | Execute a real Gemini probe from an application Execution and trace it through metrics and the Java API. |
| Gemini Normalization | `READY` in code — `gemini/generate-content` is the default registered normalizer with versioned provenance and deterministic tests. | Python analysis | Current PostgreSQL execution proof is unavailable while Docker/database are down. | Run migrations and the non-skipped PostgreSQL normalization suite. |
| Gemini semantic analysis | `PARTIAL` — recommendation, perception, ranking, citation attribution, consolidation, and metric calculation exist; Gemini structured-output judges are isolated behind contracts. | Python analysis | Automatic pipeline, historical analysis context, durable command jobs, and mandatory live product E2E. | Execute the complete real-Gemini path from captured response to persisted metric snapshot. |
| OpenAI Capture | `PARTIAL` — `OpenAiResponsesAdapter` exists and preserves provider metadata/evidence. | Java Capture | Current live execution proof and product-level capability gate. | Pass a live OpenAI Capture test when credentials/model are configured. |
| OpenAI Normalization | `BLOCKED` — no `openai/responses-api` normalizer is registered; the registry currently contains only Gemini. | Python analysis | Provider-specific parser, fixtures, contract tests, and registration. | A captured OpenAI response must produce the same provider-neutral `NormalizedProbe` contract. |
| OpenAI semantic analysis | `BLOCKED` end to end — provider-neutral analyzer contracts exist, but OpenAI Capture cannot traverse normalization. | Python analysis | OpenAI normalization and either a supported judge implementation or an explicit provider-routing policy. | Complete an OpenAI probe through normalization, semantic analyses, consolidation, and metrics. |
| Historical evidence | `READY` in design/code — query revisions, artifacts, attempts, and runs are append-only; run records retain the historical target snapshot. | Java Capture | Operational database validation in the current environment. | Test immutable evidence constraints and restore behavior against PostgreSQL. |
| Authentication and sessions | `BLOCKED` — no Spring Security, user account, password credential, persistent session, login/logout/register/me, or CSRF boundary exists. | Java application | Complete same-origin authentication flow, secure password storage, session lifecycle, CSRF, and security tests. | Anonymous/expired/cross-site requests are rejected and authenticated browser sessions survive restart as designed. |
| Authorization and roles | `BLOCKED` — no `OWNER`, `ADMIN`, or `MEMBER` application roles exist. | Java application | Role model and endpoint/use-case authorization. | Cross-role allow/deny tests for every mutating application operation. |
| Tenant isolation | `BLOCKED` — Capture records have no application workspace ownership and public endpoints are not tenant-scoped. | Java application | `app.*` tenant model, membership checks, tenant-qualified repositories, and cross-tenant tests. | A user from workspace A cannot read, infer, mutate, or execute any workspace B resource. |
| Workspace configuration | `BLOCKED` — no application workspace, entity, alias, domain, query-set, target, or protocol-variant API exists. | Java application | Immutable/versioned configuration snapshots and CRUD/use cases scoped to a workspace. | A new user can configure a workspace using only the Java public API. |
| Product Execution | `PARTIAL` — Capture has `ProbeRequest`, `ProbeJob`, attempts, and runs, but no immutable product Execution or Q x T x V x R logical item model. | Java application | Execution aggregate, immutable snapshot/hash, item planning, status projection, retry semantics, and cancellation policy. | Replaying the same application command is idempotent and every logical item is traceable to its Capture run and analysis. |
| Provider capability gate | `BLOCKED` — adapters reject unsupported combinations locally, but the product does not preflight configured target/protocol capabilities. | Java application/Capture | Capability matrix exposed to planning and workspace validation. | Invalid combinations are rejected before creating execution items or consuming provider quota. |
| Automatic analysis pipeline | `BLOCKED` — normalization/analysis services and repositories exist, but no single production pipeline advances a captured run through all required stages. | Python analysis | Version-selected orchestration, stage isolation, retry classification, context binding, and persisted progress. | A completed eligible run reaches a consolidated analysis and metric snapshot without manual IDs or scripts. |
| Durable analysis jobs | `BLOCKED` — pending normalization exists, but there is no durable multi-stage batch/job model with leases for the complete semantic pipeline. | Python analysis | Batch/job tables, leases, `SKIP LOCKED`, bounded retries, dead-letter/error state, restart recovery, and no open DB transaction during provider calls. | Concurrent workers process each stage safely and resume after process/database restart. |
| Analysis context versioning | `BLOCKED` — entity definitions can be supplied to analyzers, but there is no persisted append-only context snapshot/hash tied to semantic identity. | Python analysis / Java application | Historical context document, canonical hash, identity integration, and selection policy. | The same normalization analyzed with two contexts coexists and remains reproducible. |
| Unicode entity mention | `PARTIAL` — deterministic span-based mention analysis exists. | Python analysis | Production hardening across normalization forms, case-folding, punctuation, scripts, and alias-boundary regressions. | Multilingual/Unicode corpus passes without changing literal response offsets. |
| Semantic analysis persistence | `READY` in code — generic `analysis.probe_analyses` stores versioned documents by type with canonical SHA-256 and historical coexistence. | Python analysis | Current PostgreSQL/permission proof. | Migrations `0001` through `0004`, idempotency, coexistence, and grants pass without skips. |
| Metrics core | `READY` in code — mention, recommendation, Top-1, Top-3, citation share, and competitive win rate are computed into immutable metric snapshots. | Python analysis | Product-owned exact scope IDs and required segmentation (`overall`, target, protocol, target x protocol). | Every published metric references an explicit immutable execution scope; no implicit `latest` selection exists. |
| Domain/source tracking | `PARTIAL` — citation sources and evidence traceability exist. | Python analysis | Workspace-owned domain mappings, source rollups, deterministic attribution rules, and public product projections. | Source/domain metrics remain traceable to exact citation/support evidence and workspace configuration. |
| Internal Python command API | `BLOCKED` — current FastAPI surface is read-only under `/internal/v1/analysis/...`. | Python analysis | Token-authenticated idempotent commands for pipeline/batch execution and metric snapshot creation. | Java can submit/poll commands using `ANALYSIS_INTERNAL_TOKEN`; unauthenticated calls fail. |
| Java Analysis client | `BLOCKED` — Java does not consume the internal Python API. | Java application | Typed client, timeout/retry/error mapping, request correlation, and internal-token handling. | Java integration tests cover success, timeout, unavailable Python, malformed responses, and idempotent retry. |
| Public result API | `BLOCKED` — only Capture-oriented Java endpoints exist; analytical APIs are private Python endpoints. | Java application | Tenant-scoped execution, metric, entity, run, and evidence projections composed by Java. | Browser-visible data is available exclusively through authorized Java endpoints. |
| Quotas and usage ledger | `BLOCKED` — Capture records provider usage metadata and has a credential start-window limiter, but no tenant/product quota or immutable cost ledger exists. | Java application | Plan limits, reservation/commit/release semantics, usage entries, estimates, and enforcement. | Concurrency cannot overspend a workspace limit; usage is reconcilable to runs and provider metadata. |
| Frontend real data | `BLOCKED` — the ALLEAD-branded Next.js dashboard builds 22 static pages, but brands, runs, comparisons, and evidence still import `lib/mock-data.ts`. | Next.js web / Java API | Real same-origin client, auth/onboarding/configuration/execution/progress/results states, error/empty/loading handling, and removal of runtime mocks. | A clean browser session can register, configure, execute, refresh, and inspect evidence against the local production topology. |
| Frontend dependency security | `BLOCKED` — production audit reports a critical vulnerability in Next.js 16.3.2. | Next.js web | Upgrade `next` and `eslint-config-next` to a patched compatible release (at least 16.3.4) and revalidate. | `npm audit --omit=dev` has no high/critical finding and lint/build pass. |
| Deployment topology | `PARTIAL` — PostgreSQL, Capture, analysis migration, and analysis API have Docker definitions; no web service or full worker/orchestrator topology is defined. | Infrastructure | Next.js container/runtime, analysis workers, secrets, private networking, startup ordering, health/readiness, and restart tests. | One documented command starts the complete stack and a second clean run proves idempotency. |
| Observability | `PARTIAL` — Spring Actuator health, Python liveness/readiness, and request ID support exist. | Java/Python/Infrastructure | Structured correlated logs, execution/stage counters, latency/error metrics, queue/lease visibility, and secret redaction tests. | One execution is traceable across Java, Capture, Python jobs, provider calls, and persisted analysis by stable IDs. |
| Security hardening | `BLOCKED` — there is no production auth/tenant boundary, CSRF policy, application rate limiting, or complete least-privilege proof. | Java/Infrastructure | Threat-oriented tests, secure headers/cookies, CSRF, tenant filters, internal-token rotation, provider-secret isolation, and database grants per runtime. | Security suite proves cross-tenant denial, browser boundary, internal API isolation, append-only permissions, and no secret leakage. |
| CI | `BLOCKED` — no `.github/workflows` pipeline is tracked. | Infrastructure | Java, Python, frontend, migration, PostgreSQL, contract, and E2E jobs with explicit opt-in/live-provider separation. | A clean CI run executes all deterministic gates and reports skipped live-provider tests explicitly. |
| Performance and capacity | `BLOCKED` — no recorded 100/500/1000 item execution benchmark exists. | Whole system | Workload generator, latency/throughput/resource measurements, worker sizing, rate-limit behavior, and acceptance thresholds. | Repeatable benchmark report covers 100, 500, and 1000 logical items without correctness loss. |
| Backup, restore, and runbook | `BLOCKED` — no production backup/restore proof or complete operational runbook was found. | Infrastructure/Operations | Backup policy, encrypted retention, tested restore, migration/rollback guidance, incident/provider/degraded-mode procedures. | Restore into a clean environment and execute a traced read plus a new execution successfully. |

## Baseline validation evidence

The audit intentionally records skipped or blocked checks instead of treating
them as success.

| CHECK | RESULT | NOTES |
| --- | --- | --- |
| Repository state | `PASS` | `master` and `origin/master` both resolved to the baseline SHA; only the pre-existing `.idea/misc.xml`, `.idea/modules.xml`, and `.idea/workspace.xml` modifications were present. |
| Next.js install/lint/build | `PASS` | `npm ci`, `npm run lint`, and `npm run build` completed; the static export generated 22 pages. |
| Next.js production dependency audit | `FAIL` | `next@16.3.2` is affected by critical advisories; npm offers a non-major fix at 16.3.4. |
| Python unit/contract suite | `PARTIAL` | `217 passed, 33 skipped`; all skips require PostgreSQL or explicit live Gemini variables. |
| Python type check | `PASS` | `mypy src` reported no issues in 60 source files. |
| Python lint | `FAIL` | Ruff reported 28 `I001` import-order violations, all mechanically fixable but still a real clean-build gate. |
| Java Maven verification | `BLOCKED` | Testcontainers could not find a valid Docker environment; two integration test classes errored before obtaining PostgreSQL. |
| PostgreSQL migrations/integration | `BLOCKED` | Neither the Compose PostgreSQL port nor the prior embedded-test port is listening. |
| Docker runtime | `BLOCKED` locally | Docker Desktop backend crashes while removing the stale `userAnalyticsOtlpHttp.sock`; no project containers or volumes were changed. |

## Release-critical implementation order

1. Add the additive `app.*` multitenant schema and strict database ownership.
2. Implement Spring authentication, sessions, CSRF, roles, and tenant-scoped
   repositories/use cases.
3. Implement workspace configuration and immutable product Execution planning.
4. Persist versioned analysis context and bind its hash to semantic identity.
5. Close provider capability gaps, including OpenAI normalization.
6. Implement the durable Python pipeline plus internal token-authenticated
   command API.
7. Orchestrate Capture and analysis from Java and expose tenant-scoped public
   result APIs.
8. Add quotas/usage, connect Next.js only to Java, and remove runtime mock data.
9. Harden security/observability, complete deployment/CI, and execute mandatory
   PostgreSQL/provider/restart/tenant E2E gates.
10. Record performance, backup/restore, and final production runbook evidence.

Until those gates are proven, the product status is `PARTIAL`, not production
ready.
