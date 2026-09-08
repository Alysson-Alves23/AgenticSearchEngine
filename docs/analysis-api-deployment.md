# Analysis API deployment

The Analysis API is an internal, read-only HTTP projection over explicit
`MetricSnapshot` documents. It does not run provider calls or semantic
analysis during a request.

For the complete endpoint contract, pagination rules, curl examples,
environment reference, rollback procedure, and troubleshooting guide, see
[analysis-api.md](analysis-api.md).

## Security boundary

The v1 API has no authentication, organization authorization, or tenant
isolation. Do not expose port 8090 directly to the public internet. Keep it on
localhost, a private container network, or behind an authenticated application
gateway.

Recommended production topology:

```text
Internet
   -> TLS reverse proxy / ingress
   -> authenticated application boundary
   -> Allead Engine Web
   -> Analysis API on a private network
   -> PostgreSQL
```

No reverse proxy is added by this repository. Route an internal path such as
`/api/engine/*` through the ingress already owned by the deployment platform.

## Docker Compose

Copy `.env.example` to `.env`, keep real credentials only in `.env`, and start
the analysis profile from the repository root:

```powershell
Copy-Item .env.example .env
docker compose --env-file .env -f infra/docker-compose.yml `
  --profile analysis up -d --build --wait
```

The deployment order is:

```text
postgres healthy
  -> analysis-migrate (one shot, migration-owner credentials)
  -> create/configure restricted runtime role and apply grants
  -> analysis-api (runtime credentials)
```

`analysis-migrate` runs `alembic upgrade head` and then applies
`analysis/sql/permissions.sql`. The API never migrates its database at startup,
so multiple API replicas cannot race to update the schema. On a new full-stack
deployment, the migration step waits up to
`ANALYSIS_CAPTURE_SCHEMA_WAIT_SECONDS` for Flyway to create the Capture tables;
it never creates or mutates those tables itself.

Inspect state and health:

```powershell
docker compose --env-file .env -f infra/docker-compose.yml `
  --profile analysis ps
Invoke-RestMethod http://127.0.0.1:8090/api/v1/health/live
Invoke-RestMethod http://127.0.0.1:8090/api/v1/health/ready
Invoke-RestMethod http://127.0.0.1:8090/api/v1/metric-snapshots
```

Logs are written to stdout/stderr:

```powershell
docker compose --env-file .env -f infra/docker-compose.yml `
  logs analysis-migrate analysis-api
```

Stop and remove only the Analysis API containers while retaining PostgreSQL
and Capture:

```powershell
docker compose --env-file .env -f infra/docker-compose.yml stop analysis-api
docker compose --env-file .env -f infra/docker-compose.yml `
  rm -f analysis-api analysis-migrate
```

## Manual Windows deployment

Use separate DSNs for schema ownership and runtime access:

```powershell
python -m venv analysis/.venv
& .\analysis\.venv\Scripts\python.exe -m pip install `
  -r .\analysis\requirements.txt

$env:ANALYSIS_MIGRATION_DATABASE_URL = `
  "postgresql://capture:owner-password@127.0.0.1:5435/agent_visibility"
$env:ANALYSIS_RUNTIME_USER = "analysis_runtime"
$env:ANALYSIS_RUNTIME_PASSWORD = "runtime-password"
& .\analysis\.venv\Scripts\python.exe -m `
  agent_visibility_analysis.deployment migrate

$env:ANALYSIS_DATABASE_URL = `
  "postgresql://analysis_runtime:runtime-password@127.0.0.1:5435/agent_visibility"
$env:ALLEAD_ENGINE_API_HOST = "127.0.0.1"
$env:ALLEAD_ENGINE_API_PORT = "8090"
$env:ALLEAD_ENGINE_CORS_ORIGINS = "http://localhost:3000"
& .\analysis\.venv\Scripts\python.exe -m agent_visibility_analysis.api
```

The API uses a bounded PostgreSQL connection pool and closes it through the
FastAPI lifespan on graceful shutdown. HTTP keep-alive and graceful shutdown
timeouts are 10 seconds; database acquisition uses
`ANALYSIS_DATABASE_POOL_TIMEOUT_SECONDS` (default 5 seconds).

## Environment

- `ANALYSIS_MIGRATION_DATABASE_URL`: owner/admin DSN, migration process only.
- `ANALYSIS_RUNTIME_USER`: restricted role created/configured by migration step.
- `ANALYSIS_RUNTIME_PASSWORD`: runtime role secret.
- `ANALYSIS_CAPTURE_SCHEMA_WAIT_SECONDS`: bounded wait for Capture/Flyway on a
  new stack, default 60 seconds.
- `ANALYSIS_DATABASE_URL`: restricted API DSN.
- `ALLEAD_ENGINE_API_HOST`: bind host; `0.0.0.0` only inside the container.
- `ALLEAD_ENGINE_API_PORT`: HTTP port, default `8090`.
- `ALLEAD_ENGINE_CORS_ORIGINS`: explicit comma-separated allowlist.
- `ANALYSIS_DATABASE_POOL_MIN_SIZE`: minimum pool size.
- `ANALYSIS_DATABASE_POOL_MAX_SIZE`: maximum pool size.
- `ANALYSIS_DATABASE_POOL_TIMEOUT_SECONDS`: connection acquisition timeout.

Percent-encode reserved characters when credentials are embedded in a URL.
