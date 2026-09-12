# Analysis API deployment

The Analysis API is a private, read-only HTTP service over explicit persisted
`MetricSnapshot` documents. It serves analytical read models; it does not own
public HTTP, authentication, tenant authorization, provider calls, or browser
traffic.

The public boundary is Java/Spring. In a container deployment, Java reaches
the Analysis service through the Compose DNS name `analysis-api` on port 8090.
The Next.js application must call Java, never this service directly.

```text
Browser -> Next.js -> Java public API -> http://analysis-api:8090
                                      -> PostgreSQL
```

The complete internal contract is documented in
[analysis-api.md](analysis-api.md).

## Security boundary

The v1 service has no authentication, organization authorization, or tenant
isolation. Keep it on a private network and do not expose it to the public
internet. The host port published by Compose is bound to `127.0.0.1` for local
smoke tests only; container-to-container traffic uses `analysis-api:8090`.

No CORS configuration is required. Browser access is not part of this service
boundary.

## Docker Compose bootstrap

Copy `.env.example` to `.env`, keep real credentials only in `.env`, and run
from the repository root. For a complete local stack, start the `app` profile:

```powershell
Copy-Item .env.example .env
docker compose --env-file .env -f infra/docker-compose.yml `
  --profile app up -d --build --wait
```

This starts PostgreSQL, Java Capture, the one-shot Analysis migration, and the
Analysis API. To run only the Analysis side against an already initialized
Capture schema:

```powershell
docker compose --env-file .env -f infra/docker-compose.yml `
  --profile analysis up -d --build --wait
```

The deployment order is:

```text
postgres healthy
  -> capture schema available
  -> analysis-migrate (one shot, migration-owner credentials)
  -> restricted runtime role and grants
  -> analysis-api (runtime credentials)
```

`analysis-migrate` runs `alembic upgrade head` and then applies
`analysis/sql/permissions.sql`. The API never migrates at startup, so API
replicas cannot race to update the schema. The migration step waits up to
`ANALYSIS_CAPTURE_SCHEMA_WAIT_SECONDS` for Capture tables; it never creates or
mutates them.

Inspect state and the internal contract locally:

```powershell
docker compose --env-file .env -f infra/docker-compose.yml `
  --profile app ps
Invoke-RestMethod http://127.0.0.1:8090/internal/v1/analysis/health/live
Invoke-RestMethod http://127.0.0.1:8090/internal/v1/analysis/health/ready
Invoke-RestMethod http://127.0.0.1:8090/internal/v1/analysis/metric-snapshots
```

The same paths are available to Java as:

```text
http://analysis-api:8090/internal/v1/analysis/health/ready
http://analysis-api:8090/internal/v1/analysis/metric-snapshots
```

Logs are written to stdout/stderr:

```powershell
docker compose --env-file .env -f infra/docker-compose.yml `
  logs analysis-migrate analysis-api
```

Stop and remove only the Analysis containers while retaining PostgreSQL and
Capture:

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
  -e .\analysis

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
$env:ANALYSIS_INTERNAL_TOKEN = "replace-with-a-random-service-token"
$env:ANALYSIS_JUDGE_PROVIDER = "gemini"
$env:ANALYSIS_JUDGE_MODEL = "your-enabled-gemini-model"
$env:GEMINI_API_KEY = "your-provider-key"
& .\analysis\.venv\Scripts\python.exe -m agent_visibility_analysis.api

# In a second process with the same database/judge environment:
& .\analysis\.venv\Scripts\python.exe -m agent_visibility_analysis.jobs
```

The API uses a bounded PostgreSQL connection pool and closes it through the
FastAPI lifespan on graceful shutdown. Database acquisition uses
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
- `ANALYSIS_DATABASE_POOL_MIN_SIZE`: minimum pool size.
- `ANALYSIS_DATABASE_POOL_MAX_SIZE`: maximum pool size.
- `ANALYSIS_DATABASE_POOL_TIMEOUT_SECONDS`: connection acquisition timeout.
- `ANALYSIS_INTERNAL_TOKEN`: shared service token sent only by Java as a
  `Bearer` credential; changing the process environment rotates it without a
  rebuild.
- `ANALYSIS_JUDGE_PROVIDER`: `gemini` or `ollama`.
- `ANALYSIS_JUDGE_MODEL`: one explicit model used by all v1 semantic judges.
- `ANALYSIS_JUDGE_TIMEOUT_SECONDS`: bounded provider timeout.
- `ANALYSIS_GEMINI_ENDPOINT`: optional Gemini API endpoint override.
- `ANALYSIS_OLLAMA_ENDPOINT`: optional local Ollama endpoint override.
- `ANALYSIS_WORKER_ID`: stable operational worker identity.
- `ANALYSIS_WORKER_LEASE_SECONDS`: item lease duration.
- `ANALYSIS_WORKER_HEARTBEAT_SECONDS`: lease renewal interval, strictly below
  the lease duration.
- `ANALYSIS_WORKER_POLL_SECONDS`: idle polling interval.

There is intentionally no `ALLEAD_ENGINE_CORS_ORIGINS` setting. Percent-encode
reserved characters when credentials are embedded in a URL.

## PostgreSQL validation

The repository includes a disposable local PostgreSQL validation script. It
starts the database, applies Capture and Analysis migrations, configures the
runtime role, and runs the Python suite with the resulting test DSN:

```powershell
& .\infra\scripts\validate-analysis-postgres.ps1
```

If it reports that Docker has no valid environment, start Docker Desktop and
wait for `docker info` to succeed before retrying. A passing unit suite without
`ANALYSIS_TEST_DATABASE_URL` does not replace this gate.
