# Production vertical slice continuation

Initial baseline: `a79bf232454f0f172e0ec46fc11dbd7cb7a8eca0` (`master == origin/master`).

## Milestone 1: orchestration hardening

Implemented PostgreSQL atomic claims using `FOR UPDATE SKIP LOCKED`, a random
claim token and a configurable expiry (default two minutes). Every repository
mutation verifies the unexpired token while locking the execution row in a short
transaction. Network calls run outside transactions. A stale worker cannot write
or clear a replacement claim; abandoned claims become available after expiry.
Each step uses existing idempotent Capture and Analysis submission identities.
If a network request outlasts the lease, persistence is refused and the next
worker recovers through those identities; this can add latency but cannot create
additional logical samples. No heartbeat thread is needed for this one-step claim.

`EXECUTION_ORCHESTRATOR_MAX_ATTEMPTS` defaults to 8. Transient failures use
bounded exponential backoff. Invalid immutable configuration, invalid analytical
responses and permanent HTTP preconditions fail explicitly. Capture progress
polling no longer resets the Analysis submission retry counter.

The selected Capture Run must match the terminal job attempt number. Technical
retries remain one sample. Missing terminal evidence fails explicitly.

Validation on 2026-09-15:

- 13 orchestration unit tests passed, including duplicate submission identities,
  permanent errors, timeout exhaustion, unavailable readiness and claim exclusion.
- Full `mvnw.cmd verify`: 49 tests reported, 37 passed, 5 skipped, 7 setup errors.
  All seven setup errors are Testcontainers unable to find Docker.
- Five opt-in PostgreSQL tests cover competing claims, expiry recovery, stale
  writes, retry counter preservation and terminal retry selection. They were
  skipped because `APPLICATION_TEST_DATABASE_URL` is absent.
- Docker Desktop executable exists, but starting it once did not bring up the
  Linux engine. No local PostgreSQL service or listener was found.
- No paid provider calls were made.

**Gate BLOCKED:** PostgreSQL/Docker runtime validation. Milestone 1 is implemented
but is not claimed fully validated. Production remains blocked; later milestones
and the real provider/browser proof remain required.

## Milestone 2: metric snapshot command boundary

`POST /internal/v1/analysis/metric-snapshots` requires the internal Bearer token
and an explicit, nonempty, duplicate-free `consolidated_analysis_ids` list
(maximum 1000). It loads and validates each exact consolidated document through
MetricsService. Scope identity includes source IDs/hashes, calculator and version,
and schema version. Existing snapshots are integrity checked and reused before
calculation; concurrent inserts use the existing repository uniqueness constraint.
The response returns the exact snapshot ID, scope hash, version metadata and IDs.
No analytical formulas changed and no provider calls are made by this command.

Java exposes `CreateMetricSnapshotCommand` and `MetricSnapshotReference` through
the existing authenticated, correlated HTTP client. POST is not implicitly retried.

Validation: Python full suite 266 passed / 44 skipped, Ruff and mypy passed;
Java focused client/orchestrator verify and JAR packaging passed. Database and
live tests remain blocked as described above. The skipped tests are not live proof.

## Milestone 3: execution finalization

FINALIZING now computes explicit OVERALL, TARGET, PROTOCOL_VARIANT and
TARGET_PROTOCOL_VARIANT source sets from the execution items' exact consolidated
IDs. One remote metric command runs per lease. Restart resumes unpublished scopes.
The association uses the existing app table and a unique scope index, rejects
replacement snapshot IDs and finishes only after all mandatory scopes exist.
Failed internal Analysis items produce PARTIAL_FAILED or FAILED with no partial
overall publication. Capture failure observations with valid analysis remain in
normal metric coverage. Post-batch retry is not exposed; the original immutable
batch and evidence identities are preserved.

Validation: 16 orchestrator tests and the typed HTTP client tests passed. Java
verify with those focused tests packaged successfully. The PostgreSQL test now
also checks duplicate scope publication and refuses premature completion; its
runtime gate remains blocked by the unavailable database/Docker.

## Milestone 4: public execution API

Session-authenticated, CSRF-protected product routes:

- POST /api/v1/workspaces/{workspaceId}/executions (Idempotency-Key required)
- POST /api/v1/workspaces/{workspaceId}/executions/estimate
- GET /api/v1/workspaces/{workspaceId}/executions?page=0 (50 per page)
- GET /api/v1/workspaces/{workspaceId}/executions/{executionId}

Creation accepts selected workspaceQueryIds, targetIds, protocolVariantIds,
repetitions, locale and the existing complete analysisProfile. Java resolves the
organization and immutable plan. Responses expose progress counters, timestamps
and safe error codes without raw configuration or stack traces. Both reads first
verify membership/workspace access and then restrict the execution by workspace.
The estimate validates the selected configuration and provider capability gate,
returns Q/T/V/R, logical samples, initial Capture requests and a conservative
maximum of 3 semantic judge calls per sample per configured Analysis attempt.
Technical Capture retries can increase actual requests; no monetary cost is quoted.

Cancel and terminal Analysis retry are not offered. Existing in-flight provider
calls continue; there is no cancellation button or misleading cancellation state.

Validation: 7 service tests passed (including estimate without side effects and
cross-workspace UUID non-disclosure); focused verify and packaging passed. HTTP
and database end-to-end validation remain pending the PostgreSQL/Docker gate.

## Milestone 5: audited Java result facade

Added typed analytical DTOs preserving the Python read contract, including ratios,
coverage, full historical queries, evidence offsets, citations/supports and all
component provenance. Added execution-scoped overview, runs, run detail, brands,
brand detail, evidence, comparisons and published-scope routes. Selection accepts
only target/protocol dimensions; the exact snapshot ID is resolved from app
associations after tenant authorization. Results are hidden until COMPLETED.
Run detail verifies run/consolidated identity and adds the frozen target, protocol,
query revision and repetition from the app execution item. Evidence and runs
forward bounded pagination and opaque cursors without fetching additional pages.

Five result service tests passed: cross-tenant rejection for every result route,
exact snapshot/cursor forwarding, unpublished scope exclusion, unknown segment
and foreign Run rejection. Typed client tests and focused verify passed. The sources
route is the next milestone; real HTTP/database/browser audit remains unverified.

## Milestone 6: source/domain observations

Added internal and tenant-scoped Java sources endpoints over the exact published
snapshot. Python derives normalized IDNA hostnames from citation URLs without
HTTP requests, preserves complete URLs and records source index, Run and consolidated
ID for each observation. Ownership uses exact domain or dot-delimited subdomain
matching against the frozen, hash-validated AnalysisContext. Legacy observations
without context explicitly report ownership_available=false. Counts are citation
source entries, not a new share/KPI, and do not modify Citation Share or imply cause.

Validation: 274 Python tests passed / 44 skipped; Ruff and mypy passed. Tests cover
IDNA, trailing dots, malformed URLs, exact/subdomain matching and deceptive suffixes,
plus frozen ownership and full URL preservation. Java result/client tests and focused
verify passed; cross-tenant tests now include sources. Database/live/browser gates
remain unverified.

## Milestone 7: operational usage limits

Organization-scoped capacity is reserved in the existing append-only usage ledger
inside execution creation, with a PostgreSQL organization lock. Reservations cover
maximum Capture attempts rather than assuming retries are free. Defaults: 100
logical samples/execution, 2 concurrent executions, 1000 daily and 10000 monthly
Capture attempts. Environment defaults may be overridden by the organization limit
row. The existing hard ceiling of 1000 samples is not raised.

The Capture dispatch gate verifies the reservation even before the orchestrator
attaches the Capture job, using its stable request identity. Observed dispatches
append idempotent COMMITTED events with provider usage when returned. A periodic
reconciler releases only never-started attempts after terminal capture/execution;
unknown started attempts retain capacity. Legacy in-flight executions receive
conservative reservations on migration. No commercial billing or invented token
usage is introduced. Daily/monthly windows are UTC accounting completion windows;
outstanding reservations count in both, including across window boundaries.

Validation: focused Java workflow/client tests and packaging passed; a dispatch
unit test confirms missing reservation prevents provider transport. Added a real
PostgreSQL integration assertion for reservation idempotency, concurrent budget
contention and rollback. That gate is still BLOCKED by unavailable Docker/database.
Unknown-dispatch reservations require operational reconciliation from evidence;
no automatic refund is claimed for ambiguous paid work.

## Milestone 8a: frontend dependency security

npm audit reported critical Next.js advisories GHSA-p293-qw3h-jr36 and
GHSA-2xp9-vwfh-vxw4 against 16.3.2. Verified the upstream advisories and registry;
updated Next and eslint-config-next to 16.3.5. The initial npm ci exposed inconsistent
optional dependency entries; a fresh lockfile resolution fixed reproducibility.
Final npm ci, lint, build and npm audit --omit=dev passed, with zero vulnerabilities.
This validates the dependency update only; the runtime UI replacement follows.
