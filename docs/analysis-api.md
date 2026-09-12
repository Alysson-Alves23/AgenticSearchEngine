# Internal Analysis Service API v1

This document defines the private HTTP contract exposed by the Python
Analysis service.

The read surface projects explicitly selected persisted documents. The
command surface creates and inspects durable batches consumed by a separate
worker, which performs normalization and semantic analysis. The service does
not authenticate users, resolve organizations, or enforce product tenancy.

## Ownership and topology

Java/Spring owns the public API and product composition. Next.js is a UI
client of Java and must not call this service directly.

```text
Browser -> Next.js -> Java public API -> Python Analysis API
                                      -> PostgreSQL
```

The Analysis service owns:

- normalization and semantic-analysis documents;
- consolidated probe analysis;
- metric snapshots;
- analytical read-model validation and projection.

Java owns:

- public routes, authentication, authorization, organizations, tenants;
- selecting which snapshot or run a caller may access;
- composing product responses from this internal contract.

There is no user authentication or tenant boundary in the Python service.
Every non-health route requires the shared `ANALYSIS_INTERNAL_TOKEN` as a
Bearer credential in addition to private networking. Only Java receives that
token; it is never exposed to the browser.

## Base URLs and headers

The internal path prefix is:

```text
/internal/v1/analysis
```

For local host smoke tests, the default base URL is:

```text
http://127.0.0.1:8090/internal/v1/analysis
```

From another Compose service, use:

```text
http://analysis-api:8090/internal/v1/analysis
```

The API does not require browser CORS. Except for health probes, requests must
include `Authorization: Bearer <ANALYSIS_INTERNAL_TOKEN>`.

Clients may send `X-Request-ID` using 1 to 128 characters from
`A-Z a-z 0-9 . _ : -`. The service returns the same valid value. If the
header is absent or invalid, it generates a UUID and returns it in the
response. Error bodies include the request ID too.

The Java client is configured independently from Capture provider settings:

```text
ANALYSIS_SERVICE_ENABLED=true
ANALYSIS_SERVICE_URL=http://analysis-api:8090
ANALYSIS_INTERNAL_TOKEN=<shared internal credential>
```

Its DTOs model the command API explicitly. It retries transient network,
timeout, `408`, `425`, `429`, and `5xx` failures only for `GET` requests.
Command `POST` requests are not retried implicitly; orchestration may safely
repeat them with the same stable `external_execution_id` because the Python
command is idempotent. Response bodies are never included in Java transport
errors, and the internal token is redacted from configuration diagnostics.

## Endpoint catalog

- `GET /health/live`: process liveness; does not require a database query.

- `GET /health/ready`: database readiness. Returns `503` when the Analysis
  database cannot be checked.

- `POST /batches`: idempotently creates a durable analysis batch. The body
  carries `external_execution_id`, exact analysis-context ID/SHA-256, one or
  more Run IDs, the complete v1 analysis profile, and bounded max attempts.
  Returns `202`.

- `POST /contexts`: validates and content-addresses an immutable semantic
  context containing the execution language and exact entity names, aliases,
  and domains. Repeating the same document returns the existing context
  reference. Returns `201`.

- `GET /batches/{analysis_batch_id}`: returns batch counters and item-level
  state, attempts, controlled error summaries, and consolidated result IDs.

- `POST /batches/{analysis_batch_id}/retry`: creates a new idempotent batch
  containing only terminally failed items from the source. The source batch is
  never reopened or mutated. Returns `202`.

- `GET /metric-snapshots?limit=25&cursor=...`: paginated history of metric
  snapshots. `limit` is from 1 to 100.

- `GET /metric-snapshots/{snapshot_id}`: one explicitly identified snapshot,
  including its consolidated-analysis references and entity metrics.

- `GET /metric-snapshots/{snapshot_id}/runs?limit=25&cursor=...&provider=...&model=...&normalization_status=...&entity_id=...&recommendation_decision=...`:
  paginated runs belonging to that exact snapshot.

- `GET /metric-snapshots/{snapshot_id}/runs/{run_id}`: one run in that exact
  snapshot, including Capture metadata, normalization, all atomic analysis
  projections, evidence, and component provenance.

- `GET /metric-snapshots/{snapshot_id}/entities`: entity metric summaries
  defined by the snapshot.

- `GET /metric-snapshots/{snapshot_id}/entities/{entity_id}`: one entity
  projection with run occurrences and its auditable recommendation,
  perception, ranking, relation, and citation-support observations.

- `GET /metric-snapshots/{snapshot_id}/evidence?limit=25&cursor=...&entity_id=...&evidence_type=...&polarity=...&provider=...&model=...&run_id=...`:
  paginated evidence projected from runs in that snapshot.

The complete paths are therefore:

```text
GET /internal/v1/analysis/health/live
GET /internal/v1/analysis/health/ready
POST /internal/v1/analysis/contexts
GET /internal/v1/analysis/metric-snapshots
GET /internal/v1/analysis/metric-snapshots/{snapshot_id}
GET /internal/v1/analysis/metric-snapshots/{snapshot_id}/runs
GET /internal/v1/analysis/metric-snapshots/{snapshot_id}/runs/{run_id}
GET /internal/v1/analysis/metric-snapshots/{snapshot_id}/entities
GET /internal/v1/analysis/metric-snapshots/{snapshot_id}/entities/{entity_id}
GET /internal/v1/analysis/metric-snapshots/{snapshot_id}/evidence
```

## Pagination

Every paginated response has the shape:

```json
{
  "items": [],
  "next_cursor": "opaque-value-or-null"
}
```

The service uses keyset pagination, not offsets:

- snapshot history is ordered by `created_at DESC, snapshot_id DESC`;
- run history is ordered by `created_at DESC, run_id DESC`;
- evidence history has a stable composite key and binds the cursor to the
  complete filter set.

Run cursors also carry the selected `snapshot_id` and a SHA-256 identity of
`provider`, `model`, `normalization_status`, `entity_id`, and
`recommendation_decision`. Reusing a run cursor with another snapshot or any
changed filter returns `400 invalid_cursor`.

Send the returned `next_cursor` unchanged to continue. Cursors are opaque and
validated by their encoded structure; invalid or filter-mismatched cursors
return `400 invalid_cursor`. Do not manufacture cursors or combine a cursor
with changed evidence filters.

The API bounds page sizes to 100. Entity endpoints are intentionally bounded
projections; an evidence scope that exceeds the v1 safety limit returns
`413 evidence_scope_too_large`.

## Snapshot response

A snapshot list item contains:

```json
{
  "id": "uuid",
  "created_at": "timestamp",
  "metric_set": "visibility",
  "schema_version": "1.0",
  "calculator": "visibility-metrics",
  "calculator_version": "1.0.0",
  "scope_sha256": "sha256",
  "document_sha256": "sha256",
  "coverage": {}
}
```

The detail endpoint adds:

- `consolidated_analyses`: explicit references with `analysis_id`,
  `analysis_type`, and `document_sha256`. The referenced consolidated document
  provides the `run_id` and its other schema metadata;
- `entities`: metric values and coverage for the snapshot's entity set.

The service validates the stored snapshot hash, metadata, and every referenced
consolidated document before returning it. A missing or inconsistent document
is a `500 read_model_integrity_error`, not an implicit fallback.

## Run response

A run list item exposes the identity needed to trace a result:

```json
{
  "run_id": "uuid",
  "consolidated_analysis_id": "uuid",
  "normalization_id": "uuid-or-null",
  "created_at": "timestamp",
  "normalization_status": "NORMALIZED",
  "provider": "gemini",
  "surface": "generate-content",
  "requested_model": "model-id",
  "reported_model": "provider-reported-or-null",
  "query": "full historical query",
  "entity_count": 2,
  "mention_count": 2,
  "recommended_count": 1,
  "ranking_observation_count": 1,
  "citation_support_count": 1
}
```

The run detail preserves:

- historical Capture outcome and timing metadata;
- the exact query and target identity;
- normalized response, search, citations, citation supports, and hashes when
  a normalization exists;
- consolidated entity observations;
- entity mentions and recommendation/perception/ranking observations;
- explicit ranking relations;
- citation sources and attribution spans;
- provenance for the consolidated document and every atomic analysis.

The response is a projection. It does not reinterpret persisted semantic facts.

## Entity and evidence response

Entity list items contain the canonical name and the metric fields calculated
for the explicit snapshot scope.

An entity detail contains:

- occurrences by run, including mention, recommendation, rank, and citation
  support counts;
- literal recommendation evidence and decision/strength;
- literal perception evidence and polarity;
- ranking positions and relation evidence;
- citation-support observations, source indices, source metadata, and
  localization status;
- references and hashes for both consolidated and source analysis documents.

Evidence items expose a common envelope:

```json
{
  "run_id": "uuid",
  "entity_id": "uuid-or-null",
  "entity_ids": ["uuid"],
  "evidence_type": "recommendation",
  "start": 12,
  "end": 48,
  "text": "literal response text",
  "language": "pt-BR",
  "provider": "gemini",
  "surface": "generate-content",
  "requested_model": "model-id",
  "reported_model": "provider-reported-or-null",
  "consolidated_analysis": {},
  "source_provenance": {},
  "recommendation_decision": "RECOMMENDED",
  "recommendation_strength": "PRIMARY",
  "polarity": null,
  "position": null,
  "ahead_entity_id": null,
  "behind_entity_id": null,
  "support_index": null,
  "source_indices": [],
  "sources": [],
  "localization_status": null
}
```

Fields not applicable to an evidence type are `null` or empty collections.
Spans are offsets into the persisted normalized response text. The service
validates literal span integrity before returning run and entity projections.

## Explicit selection and auditability

A metric snapshot contains an explicit set of consolidated analysis
references. Each reference carries the source analysis ID and its document
SHA-256. The service loads exactly those IDs.

It never selects an analysis by “latest”, timestamp alone, or a hidden
provider/model preference. If a snapshot references multiple versions, those
versions remain the versions selected by the snapshot.

The same rule applies inside a consolidated analysis: atomic analysis IDs,
normalization ID, analyzer versions, judge versions, prompt version, provider,
requested model, and reported model remain traceable in the stored documents.

Hashes are checked at every boundary:

- metric snapshot row versus its canonical document;
- snapshot reference versus consolidated analysis row;
- consolidated document versus its canonical hash;
- consolidated component references versus atomic documents;
- normalization and Capture metadata versus their historical rows;
- evidence spans versus normalized response text.

## Errors

Errors use this stable shape:

```json
{
  "error": {
    "code": "metric_snapshot_not_found",
    "message": "Metric snapshot was not found",
    "request_id": "request-id"
  }
}
```

Current codes include:

- `400 invalid_cursor`;
- `401 invalid_internal_token`;
- `404 analysis_batch_not_found`;
- `404 metric_snapshot_not_found`;
- `404 snapshot_run_not_found`;
- `404 snapshot_entity_not_found`;
- `413 evidence_scope_too_large`;
- `422 request_validation_error`;
- `409 analysis_batch_conflict`;
- `422 analysis_batch_input_invalid`;
- `500 read_model_integrity_error`;
- `500 internal_error`;
- `503 database_unavailable` from readiness.
- `503 internal_auth_unconfigured`;
- `503 analysis_runtime_unavailable`.

The Java boundary should translate or compose these failures according to its
public API policy while preserving the internal request ID for diagnostics.

## Deployment configuration

The supported Compose bootstrap is:

```powershell
Copy-Item .env.example .env
docker compose --env-file .env -f infra/docker-compose.yml `
  --profile app up -d --build --wait
Invoke-RestMethod http://127.0.0.1:8090/internal/v1/analysis/health/live
Invoke-RestMethod http://127.0.0.1:8090/internal/v1/analysis/health/ready
```

Use an Authorization header for all non-health calls:

```powershell
$headers = @{ Authorization = "Bearer $env:ANALYSIS_INTERNAL_TOKEN" }
Invoke-RestMethod `
  http://127.0.0.1:8090/internal/v1/analysis/metric-snapshots `
  -Headers $headers
```

The Analysis image is built from `analysis/Dockerfile` and runs as a
non-root user. Schema changes run once in `analysis-migrate`; the API process
does not run Alembic on startup.

The API process reads:

- `ANALYSIS_DATABASE_URL`: restricted runtime DSN;
- `ALLEAD_ENGINE_API_HOST`: bind address;
- `ALLEAD_ENGINE_API_PORT`: HTTP port, default 8090;
- `ANALYSIS_DATABASE_POOL_MIN_SIZE`;
- `ANALYSIS_DATABASE_POOL_MAX_SIZE`;
- `ANALYSIS_DATABASE_POOL_TIMEOUT_SECONDS`.
- `ANALYSIS_INTERNAL_TOKEN`;
- `ANALYSIS_JUDGE_PROVIDER` (`gemini` or `ollama`);
- `ANALYSIS_JUDGE_MODEL`;
- `ANALYSIS_JUDGE_TIMEOUT_SECONDS`;
- provider endpoint overrides and worker lease/poll settings documented in
  `docs/analysis-api-deployment.md`.

The migration process separately reads:

- `ANALYSIS_MIGRATION_DATABASE_URL`;
- `ANALYSIS_RUNTIME_USER`;
- `ANALYSIS_RUNTIME_PASSWORD`;
- `ANALYSIS_CAPTURE_SCHEMA_WAIT_SECONDS`.

There is intentionally no browser-origin allowlist. Java-to-Analysis traffic
is private service traffic.

## Database boundary

The Analysis runtime role has:

- `SELECT` on the Capture evidence tables;
- `SELECT, INSERT` on Analysis persistence tables;
- no `UPDATE`, `DELETE`, `TRUNCATE`, `REFERENCES`, or `TRIGGER`
  privilege on those Analysis tables;
- no migration ownership.

The migration owner applies only the Analysis migrations and grants. Capture
tables remain owned and migrated by Capture/Flyway. The Python read repository
does not mutate Capture.

## Validation

Unit and contract tests run with the repository virtual environment:

```powershell
& .\analysis\.venv\Scripts\python.exe -m pytest -q .\analysis\tests
& .\analysis\.venv\Scripts\python.exe -m ruff check .\analysis\src .\analysis\tests
& .\analysis\.venv\Scripts\python.exe -m mypy .\analysis\src
& .\analysis\.venv\Scripts\alembic.exe -c .\analysis\alembic.ini heads
```

PostgreSQL tests are opt-in through `ANALYSIS_TEST_DATABASE_URL`. The
disposable local validation flow provisions the schemas and role:

```powershell
& .\infra\scripts\validate-analysis-postgres.ps1
```

A unit run with skipped PostgreSQL tests proves only the in-memory and fake
repository contracts; it is not evidence that grants, migrations, or SQL
queries worked against PostgreSQL.

## Java integration guidance

Java should introduce an internal `AnalysisClient` adapter whose base URL is
configuration, not a hard-coded product route. It should:

- call the internal paths above over the private network;
- send `ANALYSIS_INTERNAL_TOKEN` as a Bearer credential without logging it;
- pass the selected snapshot ID explicitly;
- propagate or correlate `X-Request-ID`;
- map internal error codes to public API errors;
- keep authentication and tenant checks in Java;
- compose product views from snapshot, run, entity, and evidence responses.

Next.js should receive the composed result from Java. It must not know the
Analysis service hostname, credentials, database schema, or internal endpoint
prefix.
