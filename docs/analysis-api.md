# Allead Engine Analysis API v1

The Analysis API is the internal, read-only backend for `allead-engine-web`.
It exposes auditable dashboard projections from persisted analytics; it does
not execute normalization, semantic judges, metric calculation, or provider
calls while serving an HTTP request.

## Scope and architecture

```text
Java Capture
  public.probe_runs + public.probe_artifacts
        |
        v
Python Normalization
  analysis.probe_normalizations
        |
        v
Atomic analyses
  entity mention + recommendation + perception + ranking
  + citation attribution
        |
        v
ConsolidatedProbeAnalysis
        |
        v
MetricSnapshot
  analysis.metric_snapshots
        |
        v
Read-model services -> FastAPI -> allead-engine-web
```

The HTTP boundary follows `router -> query service -> read repository ->
PostgreSQL`. Routers do not contain SQL and query services do not reproduce
semantic analyzer or metric-calculator rules.

The frontend remains a separate Next.js application in `allead-engine-web`.
Frontend wiring, authentication, organizations, tenancy, scheduling, automatic
snapshot generation, clustering, and time-series analytics are outside API v1.

## Source of truth and traceability

Every dashboard request starts with an explicit `MetricSnapshot` UUID:

```text
metric snapshot ID
  -> exact ConsolidatedProbeAnalysis IDs + SHA-256 hashes
  -> exact atomic-analysis IDs + SHA-256 hashes
  -> exact normalization ID + SHA-256 hash
  -> immutable ProbeRun record and Capture hash
```

The API validates stored Pydantic documents, row metadata, hashes, analysis
types, Run membership, normalization identity, atomic references, entity
projections, and literal evidence spans before returning detailed evidence.
Corruption or a missing referenced document is reported as
`read_model_integrity_error`; it is never silently repaired.

There is deliberately no semantic `latest` selection. The history endpoint is
ordered newest-first only for browsing. A client must retain and send the exact
`snapshot_id` it intends to display; list order does not designate an active or
canonical snapshot.

## HTTP conventions

- Local base URL: `http://127.0.0.1:8090`
- API prefix: `/api/v1`
- Media type: JSON
- UUIDs: canonical string form
- Ratios: unrounded values in the range represented by their persisted
  numerator and denominator; presentation rounding belongs to the frontend.
- Request correlation: callers may send `X-Request-ID` containing 1-128
  alphanumeric, dot, underscore, colon, or hyphen characters. Invalid or absent
  values are replaced. Every response returns the effective `X-Request-ID`.
- CORS: only configured origins are accepted; allowed methods are `GET` and
  `OPTIONS`.
- Generated contract: `/openapi.json`; interactive FastAPI documentation:
  `/docs` and `/redoc`.

Errors have one stable envelope:

```json
{
  "error": {
    "code": "metric_snapshot_not_found",
    "message": "Metric snapshot was not found",
    "request_id": "example-request-1"
  }
}
```

The API currently emits these application error codes:

- `400 invalid_cursor`: malformed cursor or, for evidence, a cursor reused
  with another snapshot or filter set.
- `400 invalid_comparison_selection`: duplicate comparison entity IDs.
- `404 metric_snapshot_not_found`: the explicit snapshot does not exist.
- `404 snapshot_run_not_found`: the Run is not a member of that snapshot.
- `404 snapshot_entity_not_found`: the entity is not monitored by that
  snapshot.
- `404 route_not_found`: no route matched.
- `413 evidence_scope_too_large`: bounded v1 evidence projection limits were
  exceeded.
- `422 request_validation_error`: invalid UUID, enum, limit, or parameter
  cardinality.
- `500 read_model_integrity_error`: persisted evidence failed audit checks.
- `500 internal_error`: unexpected server failure.
- `503 database_unavailable`: readiness could not acquire or query PostgreSQL.

## Endpoint reference

### Health

#### `GET /api/v1/health/live`

Returns `{"status":"ok"}` when the HTTP process is alive. It does not query
PostgreSQL.

#### `GET /api/v1/health/ready`

Acquires a pooled connection and executes `SELECT 1`. It returns
`{"status":"ok"}` on success or `503 database_unavailable` when PostgreSQL is
unavailable or the pool cannot provide a connection before its timeout.

### Metric snapshot history

#### `GET /api/v1/metric-snapshots`

Query parameters:

- `limit`: integer from 1 through 100; default `25`.
- `cursor`: opaque continuation token returned by the preceding page.

Response fields:

- `items[]`: `id`, `created_at`, `metric_set`, `schema_version`, `calculator`,
  `calculator_version`, `scope_sha256`, `document_sha256`, and `coverage`.
- `coverage`: selected, eligible, and excluded Probe counts plus exclusion
  counts for `NO_RESPONSE`, `PARSE_ERROR`, `UNSUPPORTED`, and unavailable text.
- `next_cursor`: token for the next page or `null`.

Rows are ordered by `(created_at, id)` descending. Errors: `400 invalid_cursor`,
`422 request_validation_error`, and `500 read_model_integrity_error`.

#### `GET /api/v1/metric-snapshots/{snapshot_id}`

Returns the same metadata and coverage as the list item plus:

- `consolidated_analyses[]`: exact analysis ID/hash references in scope.
- `entities[]`: each entity UUID and the six persisted metrics: mention share,
  recommendation share, top-1 share, top-3 share, citation share, and
  competitive win rate. Ratio metrics retain numerator, denominator, and
  unrounded value.

Errors: `404 metric_snapshot_not_found` and
`500 read_model_integrity_error`.

### Overview

#### `GET /api/v1/metric-snapshots/{snapshot_id}/overview`

Returns:

- `snapshot`: explicit snapshot identity and hashes.
- `coverage`: the persisted population accounting.
- `entities[]`: persisted entity metrics enriched with the canonical name from
  the exact consolidated scope.

No score, top-source rollup, or hidden metric is calculated by this endpoint.
Errors: `404 metric_snapshot_not_found` and
`500 read_model_integrity_error`.

### Runs

#### `GET /api/v1/metric-snapshots/{snapshot_id}/runs`

Query parameters:

- `limit`: integer from 1 through 100; default `25`.
- `cursor`: opaque keyset continuation token.
- `provider`: exact provider ID, for example `gemini`.
- `model`: exact requested model ID. This filter does not use
  `reported_model`.
- `normalization_status`: `NORMALIZED`, `NO_RESPONSE`, `PARSE_ERROR`, or
  `UNSUPPORTED`.
- `entity_id`: include Runs whose consolidated entity set contains this UUID.
- `recommendation_decision`: `RECOMMENDED`, `DISCOURAGED`, `NEUTRAL`, or
  `UNCERTAIN`.

Response fields:

- `items[]`: Run and consolidated IDs, normalization ID/status, Capture
  creation time, target provider/surface/requested/reported model, a 160-code
  point query preview, and counts for entities, mentions, recommendations,
  ranking observations, and citation supports.
- `next_cursor`: token for the next page or `null`.

Rows are ordered by immutable Capture `(created_at, run_id)` descending. Reuse
the cursor only with the same snapshot and filters. Errors:
`400 invalid_cursor`, `404 metric_snapshot_not_found`,
`422 request_validation_error`, and `500 read_model_integrity_error`.

#### `GET /api/v1/metric-snapshots/{snapshot_id}/runs/{run_id}`

Returns the complete audited read model for exactly one Run in the snapshot:

- Run, normalization, language, text-availability, provider, surface, and
  model identities.
- Original query from `ProbeRun.record.snapshot`, never from mutable job state.
- Capture outcome, HTTP status, timing, and record hash.
- Normalized response/search/citations/citation supports and provenance.
- Consolidated entities plus mention, recommendation, perception, absolute
  ranking, relative ranking, citation, and citation-support observations.
- Provenance for consolidated, entity-mention, recommendation, perception,
  ranking, and citation-attribution documents, including IDs, hashes,
  analyzer/judge versions, provider models, and prompt versions.

Errors: `404 metric_snapshot_not_found`, `404 snapshot_run_not_found`, and
`500 read_model_integrity_error`.

### Brands

#### `GET /api/v1/metric-snapshots/{snapshot_id}/brands`

Returns `snapshot_id` and `items[]`. Each item contains the entity UUID,
canonical name, eligible Probe count, and the six persisted visibility metrics.
Errors: `404 metric_snapshot_not_found` and
`500 read_model_integrity_error`.

#### `GET /api/v1/metric-snapshots/{snapshot_id}/brands/{entity_id}`

Returns:

- `brand`: canonical name and persisted metrics.
- `run_occurrences[]`: per-Run membership and summary facts.
- `recommendation_examples[]`: literal evidence and decision/strength.
- `perception_observations[]`: literal span and polarity.
- `ranking_observations[]`: observed absolute position and literal evidence.
- `ranking_relations[]`: observed ahead/behind relation and evidence.
- `citation_support_observations[]`: support/source indices, URLs/titles,
  localization status, and optional literal span.
- Every evidence collection includes references to the exact consolidated and
  source analysis documents.

Errors: `404 metric_snapshot_not_found`, `404 snapshot_entity_not_found`, and
`500 read_model_integrity_error`.

### Comparisons

#### `GET /api/v1/metric-snapshots/{snapshot_id}/comparisons`

Pass `entity_id` repeatedly for two through five distinct monitored entities:

```text
?entity_id=<first>&entity_id=<second>[&entity_id=<third>...]
```

The response preserves request order in `entities[]` and includes only
`direct_ranking_observations[]` explicitly persisted between selected
entities. It does not infer transitive order or turn recommendation strength
into ranking.

Errors: `400 invalid_comparison_selection` for duplicate IDs,
`404 snapshot_entity_not_found`, `404 metric_snapshot_not_found`,
`422 request_validation_error` for fewer than two or more than five values,
and `500 read_model_integrity_error`.

### Evidence library

#### `GET /api/v1/metric-snapshots/{snapshot_id}/evidence`

Query parameters:

- `limit`: integer from 1 through 100; default `25`.
- `cursor`: opaque continuation token.
- `entity_id`: exact entity UUID. Multi-entity ranking relations match either
  side; unattributed citations have no entity ID.
- `evidence_type`: `recommendation`, `perception`, `ranking`,
  `ranking_relation`, or `citation`.
- `polarity`: `POSITIVE`, `NEGATIVE`, `MIXED`, or `NEUTRAL`; meaningful for
  perception evidence.
- `provider`: exact provider ID.
- `model`: exact requested model ID.
- `run_id`: exact Run UUID.

Each `items[]` entry contains the Run/entity identity, literal span when one is
available, language and provider/model context, exact consolidated/source
provenance, and type-specific fields. Citation entries preserve zero, one, or
multiple attributed entities and zero, one, or multiple sources; an
unattributed citation is not discarded.

Evidence cursors are bound to the snapshot ID and exact filter set. Changing a
filter while reusing a cursor returns `400 invalid_cursor`. The v1 projection
loads and validates at most 2,000 Runs per snapshot and permits at most 10,000
projected evidence items per Run. Crossing either bound returns
`413 evidence_scope_too_large` rather than returning a partial result.

Other errors: `404 metric_snapshot_not_found`,
`422 request_validation_error`, and `500 read_model_integrity_error`.

## Pagination contract

Cursors are URL-safe opaque values. Clients must not decode, construct, persist
as domain identity, or modify them. Follow `next_cursor` until it becomes
`null`. Do not reuse a cursor after changing the snapshot or filters. Snapshot
and Run pagination use descending keysets; evidence uses a stable ordering of
Capture creation time, Run UUID, and an internal item key.

## curl examples

The UUIDs below are placeholders. Replace them with IDs returned by your own
database.

```powershell
$baseUrl = 'http://127.0.0.1:8090'
$snapshotId = '11111111-1111-4111-8111-111111111111'
$runId = '22222222-2222-4222-8222-222222222222'
$entityId = '33333333-3333-4333-8333-333333333333'
$competitorId = '44444444-4444-4444-8444-444444444444'

# Health
curl.exe -sS "$baseUrl/api/v1/health/live"
curl.exe -sS "$baseUrl/api/v1/health/ready"

# Snapshot history and exact snapshot
curl.exe -sS "$baseUrl/api/v1/metric-snapshots?limit=25"
curl.exe -sS "$baseUrl/api/v1/metric-snapshots/$snapshotId"

# Dashboard overview
curl.exe -sS "$baseUrl/api/v1/metric-snapshots/$snapshotId/overview"

# Runs and exact Run detail
curl.exe -sS "$baseUrl/api/v1/metric-snapshots/$snapshotId/runs?limit=25&provider=gemini"
curl.exe -sS "$baseUrl/api/v1/metric-snapshots/$snapshotId/runs/$runId"

# Brands and exact brand detail
curl.exe -sS "$baseUrl/api/v1/metric-snapshots/$snapshotId/brands"
curl.exe -sS "$baseUrl/api/v1/metric-snapshots/$snapshotId/brands/$entityId"

# Evidence and direct comparison
curl.exe -sS "$baseUrl/api/v1/metric-snapshots/$snapshotId/evidence?entity_id=$entityId&evidence_type=recommendation&limit=25"
curl.exe -sS "$baseUrl/api/v1/metric-snapshots/$snapshotId/comparisons?entity_id=$entityId&entity_id=$competitorId"
```

To request the next page, pass the returned token without changing filters:

```powershell
$cursor = '<next_cursor returned by the API>'
$encodedCursor = [uri]::EscapeDataString($cursor)
curl.exe -sS "$baseUrl/api/v1/metric-snapshots?limit=25&cursor=$encodedCursor"
```

## Environment variables

| Variable | Required | Default | Purpose and security |
| --- | --- | --- | --- |
| `ANALYSIS_DATABASE_URL` | API: yes | none | Restricted `analysis_runtime` PostgreSQL DSN used by the HTTP process. Keep it secret. The process remains live but not ready when omitted. |
| `ANALYSIS_MIGRATION_DATABASE_URL` | migration: yes | none | Owner/admin DSN used only by the one-shot migration command. Never give it to the API process. |
| `ANALYSIS_RUNTIME_USER` | migration/Compose | `analysis_runtime` | Login role created or reconfigured by deployment. Must be a simple PostgreSQL identifier. |
| `ANALYSIS_RUNTIME_PASSWORD` | migration: yes | Compose local default | Runtime role password. Replace the development value outside local machines and keep it secret. |
| `ANALYSIS_CAPTURE_SCHEMA_WAIT_SECONDS` | no | `60` | Migration wait for Capture tables; numeric range 0-300 seconds. |
| `ALLEAD_ENGINE_API_HOST` | no | `127.0.0.1` | Bind address. Compose sets `0.0.0.0` inside the container while publishing only on host loopback. |
| `ALLEAD_ENGINE_API_PORT` | no | `8090` | HTTP listen port and host-side Compose port. |
| `ALLEAD_ENGINE_CORS_ORIGINS` | no | `http://localhost:3000` | Comma-separated explicit origin allowlist. Wildcard `*` is rejected. |
| `ANALYSIS_DATABASE_POOL_MIN_SIZE` | no | `1` | Minimum PostgreSQL pool size, 0-100. |
| `ANALYSIS_DATABASE_POOL_MAX_SIZE` | no | `10` | Maximum PostgreSQL pool size, 1-100; must be at least the minimum. |
| `ANALYSIS_DATABASE_POOL_TIMEOUT_SECONDS` | no | `5` | Pool acquisition and close timeout, greater than 0 and at most 60 seconds. |
| `ANALYSIS_DEPLOYMENT_ROOT` | no | auto-detected | Advanced override containing `alembic.ini` and `sql/permissions.sql`. |
| `DB_NAME` | Compose | `agent_visibility` | PostgreSQL database created by Compose. |
| `DB_USERNAME` | Compose | `capture` | Capture/database-owner login used by PostgreSQL and migration service. Keep it secret outside local development. |
| `DB_PASSWORD` | Compose | `capture_local` | Capture/database-owner password. Replace and protect it outside local development. |
| `DB_PORT` | no | `5435` | Loopback-only PostgreSQL host port. |
| `ANALYSIS_TEST_DB_NAME` | tests | `agent_visibility_analysis_test` | Disposable test database; the validation script requires suffix `_analysis_test`. |
| `ANALYSIS_TEST_DATABASE_URL` | PostgreSQL tests | none | Restricted runtime DSN that enables database integration tests. Keep it pointed only at an isolated test database. |

`GEMINI_API_KEY`, `OPENAI_API_KEY`, and local Ollama settings are not consumed by
the read API. They belong to Capture or opt-in semantic integration tests. Do
not inject provider credentials into `analysis-api`.

Reserved URL characters in usernames or passwords must be percent-encoded.
The application does not automatically load `.env`; Docker Compose consumes it
for variable substitution, while manual execution must set process environment
variables explicitly.

## Local Windows deployment

Run from the repository root in PowerShell.

1. Create local configuration and Python environment:

   ```powershell
   Copy-Item .env.example .env
   python -m venv analysis/.venv
   & .\analysis\.venv\Scripts\python.exe -m pip install `
     -r .\analysis\requirements.txt
   ```

2. Start PostgreSQL:

   ```powershell
   docker compose --env-file .env -f infra/docker-compose.yml `
     up -d --wait postgres
   ```

3. Export owner/runtime credentials and run the one-shot deployment command:

   ```powershell
   $env:ANALYSIS_MIGRATION_DATABASE_URL = `
     'postgresql://capture:capture_local@127.0.0.1:5435/agent_visibility'
   $env:ANALYSIS_RUNTIME_USER = 'analysis_runtime'
   $env:ANALYSIS_RUNTIME_PASSWORD = 'analysis_runtime_local'
   & .\analysis\.venv\Scripts\python.exe -m `
     agent_visibility_analysis.deployment migrate
   ```

   This creates/updates only `analysis.*`, waits for the existing Capture
   schema, creates/configures the runtime role, and reapplies least-privilege
   grants.

4. Start the API with runtime credentials:

   ```powershell
   $env:ANALYSIS_DATABASE_URL = `
     'postgresql://analysis_runtime:analysis_runtime_local@127.0.0.1:5435/agent_visibility'
   $env:ALLEAD_ENGINE_API_HOST = '127.0.0.1'
   $env:ALLEAD_ENGINE_API_PORT = '8090'
   $env:ALLEAD_ENGINE_CORS_ORIGINS = 'http://localhost:3000'
   & .\analysis\.venv\Scripts\python.exe -m agent_visibility_analysis.api
   ```

5. In another terminal, verify liveness, readiness, and available snapshots:

   ```powershell
   Invoke-RestMethod http://127.0.0.1:8090/api/v1/health/live
   Invoke-RestMethod http://127.0.0.1:8090/api/v1/health/ready
   Invoke-RestMethod http://127.0.0.1:8090/api/v1/metric-snapshots
   ```

An empty `items` list is valid when no MetricSnapshot has been generated yet;
the API does not create one automatically.

## Docker deployment

Start the complete profile (PostgreSQL, Capture, one-shot Analysis migration,
and Analysis API):

```powershell
docker compose --env-file .env -f infra/docker-compose.yml `
  --profile app up -d --build --wait
```

Or start only PostgreSQL, migration, and Analysis API:

```powershell
docker compose --env-file .env -f infra/docker-compose.yml `
  --profile analysis up -d --build --wait
```

The dependency chain is `postgres healthy -> analysis-migrate completed ->
analysis-api`. Migrations never run in API startup. Inspect containers and logs:

```powershell
docker compose --env-file .env -f infra/docker-compose.yml --profile analysis ps
docker compose --env-file .env -f infra/docker-compose.yml `
  logs analysis-migrate analysis-api
```

Rebuild only the production image:

```powershell
docker build -f analysis/Dockerfile -t agent-visibility-analysis .
```

Stop Analysis containers without deleting PostgreSQL data:

```powershell
docker compose --env-file .env -f infra/docker-compose.yml stop analysis-api
docker compose --env-file .env -f infra/docker-compose.yml `
  rm -f analysis-api analysis-migrate
```

Do not add `-v` to routine shutdown commands: it deletes named volumes.

## Database ownership and permissions

The migration identity owns schema evolution and runs Alembic through head
`0004_metric_snapshots`. It also applies `analysis/sql/permissions.sql`.

The API identity is intentionally restricted:

```text
public.probe_runs / probe_artifacts / probe_jobs  -> SELECT
analysis.probe_normalizations                     -> SELECT, INSERT
analysis.probe_analyses                            -> SELECT, INSERT
analysis.metric_snapshots                          -> SELECT, INSERT
Capture tables                                     -> no writes
historical analysis tables                         -> no UPDATE/DELETE/TRUNCATE
```

Although the shared runtime role retains `INSERT` for offline normalization,
analysis, and metrics use cases, the HTTP API itself exposes only GET/OPTIONS
routes and executes parameterized SELECT queries.

## Validation

The PostgreSQL operational test script recreates only the configured disposable
database, installs Capture/Alembic schemas and grants, and runs the entire
Python suite with `ANALYSIS_TEST_DATABASE_URL` set:

```powershell
& .\infra\scripts\validate-analysis-postgres.ps1
```

The database name must end in `_analysis_test`. Opt-in live Gemini tests can
remain skipped; API E2E fixtures use no external AI provider.

Static checks:

```powershell
Push-Location analysis
& .\.venv\Scripts\python.exe -m ruff check src tests
& .\.venv\Scripts\python.exe -m mypy src
Pop-Location
git diff --check
```

Shared Capture regression with JDK 21:

```powershell
$env:JAVA_HOME = 'C:\Users\User\.jdks\graalvm-jdk-21.0.7'
.\mvnw.cmd clean verify
```

Frontend validation remains independent:

```powershell
Push-Location allead-engine-web
npm run lint
npm run build
Pop-Location
```

## Rollback

Prefer an application-image rollback over a schema downgrade:

1. Stop or drain the failing `analysis-api` version.
2. Redeploy the previously validated immutable image/commit.
3. Keep the append-only Analysis schema and data in place.
4. Verify `/health/live`, `/health/ready`, and a known explicit snapshot ID.

Do not run `alembic downgrade` reflexively. A downgrade can drop append-only
history (for example the MetricSnapshot table), and migration `0003` explicitly
refuses to restore its old uniqueness rule when legitimate historical variants
exist. If a schema rollback is unavoidable, first take a database backup,
restore into an isolated copy, inspect the exact downgrade SQL and data loss,
and rehearse recovery before touching production.

## Troubleshooting

### `/health/live` works but `/health/ready` returns 503

- Confirm `ANALYSIS_DATABASE_URL` is present in the API process/container.
- Test network/DNS/port and credentials from the same execution environment.
- Check whether all pool slots are occupied and whether
  `ANALYSIS_DATABASE_POOL_TIMEOUT_SECONDS` is appropriate.
- Inspect PostgreSQL and `analysis-api` logs using the response
  `X-Request-ID`.

### Migration is missing or `analysis.metric_snapshots` does not exist

- Inspect `analysis-migrate` logs and confirm it exited with status 0.
- Query `analysis.alembic_version`; expected head is
  `0004_metric_snapshots`.
- Rerun the one-shot migration with owner credentials. Do not grant schema
  ownership to the runtime role.

### `permission denied` for the runtime role

- Verify the API DSN really uses `analysis_runtime` rather than the owner.
- Rerun `python -m agent_visibility_analysis.deployment migrate` with migration
  credentials to reapply `permissions.sql`.
- Confirm Capture tables already existed when grants were applied.

### `read_model_integrity_error`

- Use `X-Request-ID` to locate the server log.
- Verify `document_sha256`, `scope_sha256`, exact consolidated references,
  atomic analysis type/hash, normalization ID, and Capture Run availability.
- Never edit JSONB or hashes manually to make the request pass. Regenerate and
  persist a valid append-only analytical document/snapshot.

### CORS rejection in the browser

- Add the frontend's exact scheme, host, and port to
  `ALLEAD_ENGINE_CORS_ORIGINS`, comma-separated.
- Do not use `*`; restart the API after changing process environment.
- CORS is a browser policy, not authentication.

### Port conflict

- Find the process/container already listening on 8090.
- Stop it or choose another `ALLEAD_ENGINE_API_PORT`; keep the URL used by the
  frontend/gateway consistent.

### Container is unhealthy

- Run `docker compose ... ps` and inspect `analysis-migrate` before
  `analysis-api` logs.
- Verify PostgreSQL is healthy and migrations completed.
- Execute the readiness URL from the host and inspect container networking.

### Snapshot exists but evidence returns 413

The snapshot crossed the intentionally bounded v1 projection (2,000 Runs or
10,000 evidence items in one Run). Split the upstream explicit MetricSnapshot
scope or implement the future SQL/materialized evidence read model; do not
silently increase bounds without profiling memory and latency.

## Security boundary

> **The v1 Analysis API has no authentication, organization authorization, or
> tenant isolation. Do not expose it directly to the public internet.**

Keep it on loopback, an internal container/private network, or behind an
authenticated application gateway and TLS ingress. CORS is not an access
control mechanism. Do not place owner credentials or provider API keys in the
API container.

Recommended topology:

```text
Internet
  -> TLS reverse proxy / ingress
  -> authenticated application boundary
  -> Allead Engine Web
  -> private Analysis API
  -> PostgreSQL
```

No reverse proxy is introduced by this repository. Route an internal path such
as `/api/engine/*` through infrastructure already owned by the deployment
platform.

## Known v1 limits and deliberate debt

- Evidence is a bounded, in-process projection over explicitly referenced
  documents. A later read-optimized SQL/materialized projection may replace it
  without changing the source-of-truth chain.
- Run filtering is applied to the explicit snapshot scope after batched loads;
  cursors should be reused only with identical filters.
- The read API does not generate or choose a snapshot and exposes no semantic
  `latest` alias.
- Upstream normalization currently retains the deliberate
  `HTTP_ERROR -> PARSE_ERROR` status mapping.
- No authentication, tenancy, automatic processing, clustering, time series,
  or statistical confidence layer is part of v1.

## Batch-loading strategy

An explicit snapshot is loaded once, and referenced documents are fetched with
array-parameterized batch queries:

```text
1 snapshot row
1 batch of all referenced consolidated analyses
1 batch of historical Capture Runs
1 batch of exact normalizations
1 batch of all referenced atomic analyses (when evidence/detail requires it)
```

The number of these batch reads remains constant as Runs are added to the
snapshot. The v1 E2E suite exercises a 50-Run evidence projection and asserts
that it does not degrade into one query per Run.
