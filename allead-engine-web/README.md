# Allead Engine Web

Next.js interface for studying how AI agents mention, recommend, rank, and cite
brands, connected to the Java product API.

## Workspace and laboratories

The Workspace is the team's general working environment. Each laboratory is an
isolated study with its own brands, questions, models, protocols, and executions.
The home page lists laboratories; opening one shows preparation steps and
contextual navigation for configuration and results.

This presentation reuses existing persistence: identity organizations are shown
as Workspaces, and API `/workspaces` records are shown as laboratories. Their
IDs, ownership, access checks, and historical executions remain unchanged. No
browser-only laboratory records or database migration are introduced.

Links retain the Workspace, laboratory, and preparation section in URL parameters.
Browser back/forward and reload restore that context. Older page routes use the
remembered laboratory when available.

## Run locally

```powershell
cd D:\AgenticSearchEngine\AgenticSearchEngine\allead-engine-web
npm install
npm run dev
```

Open `http://localhost:3000`.

## Validate and build

```powershell
npm run lint
npm run build
```

The build uses Next.js standalone output. API requests are proxied to
`JAVA_API_URL` (default `http://127.0.0.1:8085`).

With the frontend and Java API running locally, validate laboratory creation,
configuration persistence, navigation, and isolation:

```powershell
$env:E2E_WEB_URL='http://127.0.0.1:3000'
npx playwright test e2e/laboratory.spec.ts
```

The `@java` scenario creates a local QA account and two laboratories through the
real API; it does not start provider executions. The other scenario uses explicit
fixtures to test multiple Workspace memberships and delayed responses from a
previous laboratory. Desktop and mobile screenshots are saved in `e2e-artifacts/`.
