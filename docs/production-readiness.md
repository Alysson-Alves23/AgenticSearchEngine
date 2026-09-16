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
| Gemini Capture | `PARTIAL` — `GeminiGenerateContentAdapter` supports the Developer API and preserves request/response evidence; `OFF` and `AUTO` search modes are supported. | Java Capture | A current live end-to-end execution has not yet been recorded in the application capability table. | Execute a real Gemini probe through the complete application pipeline before enabling that model for production. |
| Gemini Normalization | `READY` in code and PostgreSQL integration — `gemini/generate-content` is registered with versioned provenance and deterministic tests. | Python analysis | The current real-provider product E2E is still pending. | A matching live validation must reach the normalized contract before a Gemini model is selectable. |
| Gemini semantic analysis | `PARTIAL` — recommendation, perception, ranking, citation attribution, consolidation, and metric calculation exist; the complete pipeline now composes exact persisted source IDs and Gemini structured-output judges remain isolated behind contracts. | Python analysis | Durable command jobs and the mandatory live product E2E. | Execute the complete real-Gemini path from captured response to persisted metric snapshot. |
| OpenAI Capture | `PARTIAL` — `OpenAiResponsesAdapter` exists and preserves provider metadata/evidence. | Java Capture | Current live execution proof and product-level capability gate. | Pass a live OpenAI Capture test when credentials/model are configured. |
| OpenAI Normalization | `READY` in code — `openai/responses-api` deterministically preserves text, reported model, observed search, literal URL citations, and citation supports without promoting uncited search sources. | Python analysis | No current live OpenAI credential/model validation is recorded. | A captured live OpenAI response must pass the same normalized contract before production enablement. |
| OpenAI semantic analysis | `PARTIAL` — OpenAI Capture can traverse the provider-neutral normalization contract and the complete semantic pipeline does not depend on the capture provider. | Python analysis | A live OpenAI product execution remains absent. | Complete an OpenAI probe through normalization, semantic analyses, consolidation, and metrics. |
| Historical evidence | `READY` in code and PostgreSQL checks — query revisions, artifacts, attempts, and runs are append-only; run records retain the historical target snapshot. | Java Capture | Backup/restore proof remains part of the operational milestone. | Restore historical evidence into a clean environment and verify hashes and immutability. |
| Authentication and sessions | `READY` in code and local PostgreSQL HTTP smoke — Spring Security, password hashing, persistent JDBC sessions, register/login/logout/me, CSRF, and secure defaults are implemented. | Java application | Production cookie/TLS deployment validation remains. | Validate session expiry, restart, and secure-cookie behavior through the deployed HTTPS topology. |
| Authorization and roles | `READY` for current workspace APIs — `OWNER`, `ADMIN`, and `MEMBER` checks are enforced, and legacy Capture APIs require `ROLE_CAPTURE_OPERATOR` unless explicitly enabled. | Java application | Future execution/results endpoints must retain the same matrix. | Cross-role allow/deny tests must accompany every new public mutation. |
| Tenant isolation | `READY` for the current application schema and workspace API — tenant-qualified keys and 404 non-disclosure checks are present. | Java application | Execution/result APIs are not implemented yet. | The final public API suite must prove isolation across configuration, execution, metrics, runs, and evidence. |
| Workspace configuration | `READY` in code and local PostgreSQL HTTP smoke — organizations, workspaces, entities, aliases, domains, queries, gated targets, and protocol variants are configurable through Java. | Java application | Frontend onboarding is not connected. | A browser user must complete the same configuration without IDs, JSON, or internal endpoints. |
| Product Execution | `PARTIAL` — immutable execution configuration, canonical SHA-256, Q x T x V x R planning, idempotency, frozen item snapshots, and a restart-safe Java orchestrator now exist. Every logical item submits one stable Capture request and projects real Capture/Analysis counters. | Java application | Public command/query endpoints, quota reservation, cancellation, and metric finalization are still missing. | Replaying the command is idempotent and every item reaches a terminal Capture/analysis state before exact metric snapshots are published. |
| Provider capability gate | `READY` in code — Flyway V7 stores model/credential production and live-validation state; Java checks adapter, exact normalizer/schema version, analysis support, catalog state, credential, production enablement, and live validation from one service. Only passing targets are returned by the workspace selection endpoint or accepted for configuration/execution. | Java application/Capture | A real Gemini pipeline smoke must create the first legitimate production validation record; OpenAI remains unavailable without its own live proof. | A stale normalizer validation is hidden and rejected, while a matching live validation is selectable before any provider quota is consumed. |
| Automatic analysis pipeline | `PARTIAL` — `AnalysisPipeline` advances one Run through normalization, entity mention, recommendation, perception, ranking, citation attribution, and exact-ID consolidation. Java now derives an immutable context from the frozen Execution, submits exact selected Run IDs, and reconciles item-level batch results without repeat judge calls. | Python analysis / Java application | Metric snapshot command/finalization and a deployed restart smoke. | A completed eligible run reaches a consolidated analysis and metric snapshot without manual IDs or scripts, including after worker restart. |
| Durable analysis jobs | `READY` in code and PostgreSQL integration — operational batch/item tables, `FOR UPDATE SKIP LOCKED` claims, expiring leases, heartbeat renewal, bounded exponential retry with jitter, terminal failure, exact consolidated result binding, restart recovery, and an executable graceful-shutdown worker are implemented. Java submission uses a stable external execution identity. | Python analysis | Deployed restart smoke remains a separate operational milestone. | Concurrent repository workers claim distinct items; an expired lease is recovered with a new token and a stale worker is rejected. |
| Analysis context versioning | `READY` in the Python domain and PostgreSQL persistence — append-only context documents carry canonical SHA-256 and participate in analysis identity/provenance; the Java orchestrator derives and submits the context from the frozen Execution snapshot through the authenticated, content-addressed command. | Python analysis / Java application | Production deployment and restart smoke remain part of the final environment gate. | Repeating the exact context document returns the same ID/hash, while changed entity evidence creates a distinct immutable context. |
| Unicode entity mention | `READY` for the deterministic analyzer — NFC/NFD/NFKC, combining-mark clusters, fullwidth forms, case-fold expansion, and original response offsets are covered. | Python analysis | Broader multilingual production corpora remain an ongoing quality gate. | Literal evidence continues to satisfy original-text slicing for every supported script. |
| Semantic analysis persistence | `READY` in code and PostgreSQL integration — generic `analysis.probe_analyses` stores versioned documents by type with canonical SHA-256 and historical coexistence; exact execution lookup supports deterministic paid-call reuse. | Python analysis | Production database deployment remains part of the final environment gate. | Migrations `0001` through `0005`, idempotency, coexistence, context binding, restricted grants, and the complete pipeline pass against PostgreSQL. |
| Metrics core | `READY` in code — mention, recommendation, Top-1, Top-3, citation share, and competitive win rate are computed into immutable metric snapshots. | Python analysis | Product-owned exact scope IDs and required segmentation (`overall`, target, protocol, target x protocol). | Every published metric references an explicit immutable execution scope; no implicit `latest` selection exists. |
| Domain/source tracking | `PARTIAL` — citation sources and evidence traceability exist. | Python analysis | Workspace-owned domain mappings, source rollups, deterministic attribution rules, and public product projections. | Source/domain metrics remain traceable to exact citation/support evidence and workspace configuration. |
| Internal Python command API | `PARTIAL` — token-authenticated create/status/retry endpoints expose durable analysis batches; retry preserves the source and creates a new idempotent batch for terminally failed Runs only, and the typed Java client consumes this contract. | Python analysis | Metric snapshot command and execution-orchestrator integration. | Java can submit/poll commands using `ANALYSIS_INTERNAL_TOKEN`; unauthenticated calls fail. |
| Java Analysis client | `READY` in code — typed create/status/retry/readiness DTOs preserve the Python snake-case contract, propagate `X-Request-ID`, authenticate with a redacted internal token, retry only transient GET failures, and reject malformed or unsuccessful responses visibly. | Java application | Wiring the client into the persistent execution orchestrator and deployed unavailable-service smoke. | Contract tests cover success, transient GET retry, POST without implicit retry, timeout, malformed responses, disabled configuration, request correlation, and secret redaction. |
| Public result API | `BLOCKED` — only Capture-oriented Java endpoints exist; analytical APIs are private Python endpoints. | Java application | Tenant-scoped execution, metric, entity, run, and evidence projections composed by Java. | Browser-visible data is available exclusively through authorized Java endpoints. |
| Quotas and usage ledger | `BLOCKED` — Capture records provider usage metadata and has a credential start-window limiter, but no tenant/product quota or immutable cost ledger exists. | Java application | Plan limits, reservation/commit/release semantics, usage entries, estimates, and enforcement. | Concurrency cannot overspend a workspace limit; usage is reconcilable to runs and provider metadata. |
| Frontend real data | `BLOCKED` — the ALLEAD-branded Next.js dashboard builds 22 static pages, but brands, runs, comparisons, and evidence still import `lib/mock-data.ts`. | Next.js web / Java API | Real same-origin client, auth/onboarding/configuration/execution/progress/results states, error/empty/loading handling, and removal of runtime mocks. | A clean browser session can register, configure, execute, refresh, and inspect evidence against the local production topology. |
| Frontend dependency security | `BLOCKED` — production audit reports a critical vulnerability in Next.js 16.3.2. | Next.js web | Upgrade `next` and `eslint-config-next` to a patched compatible release (at least 16.3.4) and revalidate. | `npm audit --omit=dev` has no high/critical finding and lint/build pass. |
| Deployment topology | `PARTIAL` — PostgreSQL, Capture, analysis migration, analysis API, and analysis worker have Docker definitions; Capture reaches Analysis only by private Compose DNS with the shared internal token. | Infrastructure | Next.js container/runtime, Java execution orchestrator, production secret injection, and restart tests. | One documented command starts the complete stack and a second clean run proves idempotency. |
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

## Milestone verification — 2026-09-16

The following release gates were executed against the current repository and
local production-like Docker topology. This addendum supersedes the historical
baseline status above for the gates listed here; the earlier audit remains as
the record of the state before this milestone.

| GATE | RESULT | EVIDENCE |
| --- | --- | --- |
| Gemini live smoke | `PASS` | Real Gemini `gemini-3.1-flash-lite` Capture smoke returned `RESPONSE`; the complete product execution completed with one logical sample, one Capture success, one Analysis success, and a persisted metric snapshot. |
| Security and production topology | `PASS` locally | `docker compose config --quiet` passed; one-command `up -d --build --wait` brought up healthy PostgreSQL, Capture, analysis migration, analysis API, worker, and web services. Security integration tests cover CSRF, authentication, roles, tenant isolation, secure headers, and persistent sessions. Public HTTPS, WAF, and external secret injection remain unverified. |
| CI | `PASS` locally / `READY` in repository | `.github/workflows/ci.yml` tracks Python, Java, web, and full-stack E2E jobs. Local equivalents passed: Python suite/lint/type check, Java Maven verification, web `npm ci`/lint/build, and deterministic browser E2E. A hosted GitHub Actions run was not executed in this environment. |
| Observability | `PASS` locally | Java emits structured `request_completed` logs with a validated `X-Request-ID`, HTTP method/path/status, and duration; invalid IDs are replaced safely and secrets/bodies are excluded. Runtime verification returned the correlation header and matching JSON log. |
| Performance 100/500/1000 | `PASS` | Fake-provider production-like benchmark completed all sizes with exact request/correctness counts: 100 in 6.173s, 500 in 20.302s, and 1000 in 34.547s; every execution reached `COMPLETED`. These are local Docker measurements, not an SLO or public-capacity claim. |
| Backup/restore | `PASS` for database integrity | `infra/scripts/backup-restore.ps1 -Mode verify` created and restored a custom-format PostgreSQL dump, matched 37 table counts and the public run/execution fingerprints, and passed the append-only immutability check. The dump is retained locally under `.tmp/backups`. Application cutover on the restored database and encrypted off-host retention remain unverified. |
| OpenAI live smoke | `BLOCKED` | `OPENAI_API_KEY` is present locally, but `OPENAI_MODEL` is empty. No model was invented and no provider capability was enabled without a real validation. |
| Release | `BLOCKED` | The repository and local gates are committed/pushed after deterministic validation, but final release is held by the OpenAI model configuration and the unverified hosted CI/public HTTPS deployment evidence above. |

### Reproducible operational commands

```powershell
# Production-like local topology
docker compose --env-file .env -f infra/docker-compose.yml --profile app up -d --build --wait

# Database backup and restore verification
pwsh ./infra/scripts/backup-restore.ps1 -Mode verify

# Deterministic capacity matrix (100, 500, 1000)
pwsh ./infra/scripts/benchmark-performance.ps1
```

The live smoke script accepts `-Provider gemini` or `-Provider openai` and
requires the corresponding configured model and capability validation; it does
not bypass the provider gate or print credentials.
