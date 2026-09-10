# Analysis service boundary

This document defines the ownership boundary for the internal Analysis
service. It is an architectural contract for the Python service, the Java
Capture/public API, and the Next.js presentation layer. It does not change
analytical semantics, persistence schemas, or endpoint behavior by itself.

## Responsibilities

```text
Capture / Java
  ProbeRequest, provider execution, ProbeRun, ProbeArtifact
        |
        v
Analysis / Python
  normalization, semantic analyzers, consolidation, metric calculation,
  analytical read model, internal HTTP API
        |
        v
Java public API
  authentication, authorization, organizations, tenancy, product composition
        |
        v
Next.js
  presentation, navigation, loading/error states, formatting, charts
```

The Analysis service reads immutable Capture evidence and append-only
analytical documents. It may expose read-only analytical projections over
internal HTTP, but it does not own users, organizations, authorization,
product navigation, or provider execution.

## Layer classification

The current API package is classified into four categories. This inventory is
the refactoring guide; names in category B are implementation details to be
renamed without changing their behavior.

### A. Domain and analytical read model

These components are part of the Analysis domain and remain independent of
the product UI:

- `metrics.model`, `metrics.service`, and `metrics.repository`;
- `probe_analysis.model`, consolidated analysis, and atomic analysis models;
- snapshot/run/entity/evidence projections derived from explicit persisted
  metric snapshots;
- hash, version, provenance, scope, and literal-evidence validation;
- bounded batch loading and read-model integrity checks.

### B. Query services and repositories

These components belong to the Analysis service, but some current names are
dashboard-oriented and must be neutralized:

- `api.read_repository.DashboardReadRepository`;
- `DashboardSnapshotService`;
- `DashboardRunService`;
- `DashboardOverviewService`;
- `DashboardBrandService`;
- `DashboardEvidenceService`;
- the corresponding dependency wiring and projection types.

The services are query/application services. They may compose persisted
analytical documents and return stable analytical DTOs, but they must not
contain frontend concerns or duplicate semantic metric rules.

### C. HTTP transport

FastAPI routers, request validation, error envelopes, health checks, request
correlation, OpenAPI generation, and the server entry point are transport
concerns. The internal API contract is:

```text
/internal/v1/analysis
```

Routers validate parameters, call a query service, and map its result to the
HTTP response. They do not issue SQL or perform semantic interpretation.

The transport preserves `X-Request-ID` for correlation. Authentication,
authorization, organization, and tenant headers are intentionally not
invented here; those concerns belong to the Java public boundary.

### D. Product/UI-specific concerns

The following concepts are not Analysis service ownership and must not be
part of its internal domain contract:

- dashboard-specific service names;
- a `brand` or `comparison` resource as a semantic owner;
- user/session/organization/tenant state;
- frontend routing, layout, loading state, or chart formatting;
- automatic snapshot selection, “latest” selection, scheduling, or provider
  calls during a read request.

The analytical API can still expose entity- and relation-oriented projections
needed by the product. The projection must be named and documented in
analytical terms and must retain explicit snapshot identity and traceability.

## Ownership rules

1. Python owns the analytical read model and the internal API.
2. Java owns the public/product API and calls Python through a future internal
   client. Java must not depend on Python JSONB or Pydantic implementation
   details.
3. Next.js calls the Java public API only. It must not call Python directly.
4. Read requests use an explicit `metric_snapshot_id`; list order never means
   “latest” or canonical.
5. A consolidated view references explicit atomic analysis IDs. No service may
   silently select the latest analysis by type.
6. The Analysis API is read-only with respect to analytical persistence. It
   does not migrate schemas, execute probes, run judges, or mutate Capture.
7. Existing analytical formulas, evidence spans, hashes, version identities,
   and persistence constraints are preserved during the boundary refactor.

## Internal API direction

The internal service will expose only analytical read operations under
`/internal/v1/analysis`, including:

- liveness and readiness;
- explicit metric snapshot history and detail;
- snapshot-scoped run projections;
- snapshot-scoped entity projections and detailed evidence;
- bounded analytical evidence queries.

The service will not expose public product resources, authentication flows,
mutation endpoints, snapshot generation, or semantic-analysis execution.
The Java layer is the future composition point for a public route such as
`/api/engine/*`.

## Deployment boundary

The Analysis container receives runtime database credentials with `SELECT`
and `INSERT` only where required by the existing analytical workflow. Capture
tables remain read-only to Analysis. Alembic and migration-owner credentials
are separate from the API runtime credentials. The API does not run
migrations at startup.

The container port is internal deployment plumbing, not a public API contract.
Production ingress must keep the Analysis service on a private network and
place authentication and authorization at the Java/application boundary.

## Refactoring acceptance criteria

- no analytical behavior or persistence schema changes;
- no direct Next.js-to-Python dependency;
- no dashboard-specific names in the final Analysis service contract;
- no `/api/v1` public/product routes in the final internal API surface;
- no CORS requirement in the internal service;
- `X-Request-ID` remains available on every response;
- query services remain unit-testable without FastAPI;
- repository reads are batched and bounded, with no avoidable N+1 loop;
- contract and PostgreSQL tests prove explicit snapshot selection,
  traceability, integrity validation, and Capture isolation.
