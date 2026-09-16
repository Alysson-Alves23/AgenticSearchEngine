# Deterministic full-stack E2E

From the repository root, run:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/e2e.ps1
```

The harness creates a dedicated Compose project with an ephemeral PostgreSQL
data directory. Capture Flyway migrations, the Analysis Alembic deployment, the
Java orchestrator, the Python worker, the Next production build, and the
browser tests all run in that stack. `fake-provider` is the only external-edge
substitute: it implements the Gemini Generate Content HTTP shape for the real
Capture adapter and the three real Analysis judges.

The E2E-only Flyway location seeds `e2e-gemini` as a fully operational
capability with the same production gate fields used by normal targets. No
test command writes SQL or inserts execution fixtures. The browser creates
users, workspaces, entities, domains, queries, targets, protocols, and
executions through the product APIs.

The Playwright suite covers the browser critical path, same-key idempotency,
tenant isolation, and one Analysis worker restart during a durable execution.
