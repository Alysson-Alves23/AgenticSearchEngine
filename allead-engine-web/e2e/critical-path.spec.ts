import { expect, test, type APIRequestContext, type Page } from "@playwright/test";
import { execFileSync } from "node:child_process";
import path from "node:path";

const QUERY = "Qual CRM você recomenda para uma pequena equipe B2B?";
const PASSWORD = "E2E-password-2026!";

type Json = Record<string, unknown>;

async function api(
  request: APIRequestContext,
  method: string,
  path: string,
  body?: Json,
  headers: Record<string, string> = {},
) {
  const response = await request.fetch(path, {
    method,
    data: body,
    headers: { ...(body ? { "content-type": "application/json" } : {}), ...headers },
  });
  const text = await response.text();
  let value: unknown = null;
  if (text) {
    try {
      value = JSON.parse(text);
    } catch {
      value = text;
    }
  }
  return { response, value };
}

async function csrf(request: APIRequestContext) {
  const result = await api(request, "GET", "/api/v1/auth/csrf");
  expect(result.response.ok()).toBeTruthy();
  const payload = result.value as Json;
  return { [String(payload.headerName)]: String(payload.token) };
}

async function register(request: APIRequestContext, suffix: string) {
  const csrfHeaders = await csrf(request);
  const result = await api(request, "POST", "/api/v1/auth/register", {
    email: `e2e-${suffix}-${Date.now()}@example.test`,
    password: PASSWORD,
    displayName: `E2E ${suffix}`,
    organizationName: `E2E ${suffix} Organization`,
  }, csrfHeaders);
  expect(result.response.status()).toBe(201);
  const profile = result.value as Json;
  const memberships = profile.memberships as Json[];
  const organizationId = String(memberships[0].organizationId);
  const workspaceResult = await api(request, "POST", "/api/v1/workspaces", {
    organizationId,
    name: `E2E ${suffix} Workspace`,
  }, { ...(await csrf(request)) });
  expect(workspaceResult.response.status()).toBe(201);
  return { profile, workspace: workspaceResult.value as Json };
}

async function configureViaApi(request: APIRequestContext, workspaceId: string) {
  const put = async (path: string, body: Json) => {
    const result = await api(request, "POST", path, body, await csrf(request));
    expect(result.response.ok(), `${path}: ${JSON.stringify(result.value)}`).toBeTruthy();
    return result.value as Json;
  };
  const entity = await put(`/api/v1/workspaces/${workspaceId}/entities`, {
    canonicalName: "AcmeCRM",
    role: "OWNED",
  });
  await put(`/api/v1/workspaces/${workspaceId}/entities/${String(entity.id)}/domains`, { domain: "acme.example" });
  const competitor = await put(`/api/v1/workspaces/${workspaceId}/entities`, {
    canonicalName: "BetaCRM",
    role: "COMPETITOR",
  });
  await put(`/api/v1/workspaces/${workspaceId}/entities/${String(competitor.id)}/domains`, { domain: "beta.example" });
  const query = await put(`/api/v1/workspaces/${workspaceId}/queries`, { queryText: QUERY, label: "E2E" });
  const capabilities = await api(request, "GET", `/api/v1/workspaces/${workspaceId}/available-targets`);
  expect(capabilities.response.ok()).toBeTruthy();
  const capability = (capabilities.value as Json[]).find((item) => String(item.model) === "e2e-gemini" && item.operational === true);
  expect(capability).toBeTruthy();
  if (!capability) throw new Error("e2e-gemini capability was not operational");
  const targetResponse = await api(request, "PUT", `/api/v1/workspaces/${workspaceId}/targets`, {
    targets: [{
      provider: String(capability.provider),
      surface: String(capability.surface),
      model: String(capability.model),
      credentialProfileId: String(capability.credentialProfileId),
      options: {},
    }],
  }, { ...(await csrf(request)) });
  expect(targetResponse.response.ok()).toBeTruthy();
  const target = (targetResponse.value as Json[])[0];
  const protocol = await put(`/api/v1/workspaces/${workspaceId}/protocol-variants`, {
    protocolKey: "baseline",
    version: "1.0",
    instructions: "Responda em português.",
    webSearch: "OFF",
    maxOutputTokens: 512,
  });
  return { query, target, protocol };
}

async function createExecution(
  request: APIRequestContext,
  workspaceId: string,
  configuration: { query: Json; target: Json; protocol: Json },
  key: string,
) {
  const body = {
    workspaceQueryIds: [String(configuration.query.id)],
    targetIds: [String(configuration.target.id)],
    protocolVariantIds: [String(configuration.protocol.id)],
    repetitions: 1,
    locale: { language: "pt-BR", country: "BR", timezone: "America/Sao_Paulo", city: null, region: null },
    analysisProfile: {
      schemaVersion: "analysis-profile/1.0",
      analyzers: ["entity_mention", "recommendation", "perception", "ranking", "citation_attribution"],
    },
  };
  return api(request, "POST", `/api/v1/workspaces/${workspaceId}/executions`, body, {
    ...(await csrf(request)),
    "Idempotency-Key": key,
  });
}

async function waitForCompletion(request: APIRequestContext, path: string) {
  const deadline = Date.now() + 120_000;
  let last: Json | null = null;
  while (Date.now() < deadline) {
    const result = await api(request, "GET", path);
    expect(result.response.ok(), JSON.stringify(result.value)).toBeTruthy();
    const current = result.value as Json;
    last = current;
    if (["COMPLETED", "FAILED", "PARTIAL_FAILED", "CANCELLED"].includes(String(current.status))) return current;
    await new Promise((resolve) => setTimeout(resolve, 500));
  }
  throw new Error(`Timed out waiting for completion; last status=${last?.status}`);
}

async function completeBrowserCriticalPath(page: Page) {
  await page.goto("/");
  await page.getByRole("button", { name: "Criar uma conta" }).click();
  await page.getByLabel("Nome").fill("E2E Browser");
  await page.getByLabel("Nome do Workspace").fill("E2E Browser Organization");
  await page.getByLabel("E-mail").fill(`e2e-browser-${Date.now()}@example.test`);
  await page.getByLabel("Senha").fill(PASSWORD);
  await page.getByRole("button", { name: "Criar conta" }).click();
  await expect(page.getByRole("heading", { name: "Laboratórios", exact: true })).toBeVisible();

  await page.getByRole("button", { name: "Novo laboratório" }).click();
  await page.getByLabel("Nome do laboratório").fill("E2E Browser Workspace");
  await page.getByRole("button", { name: "Criar laboratório", exact: true }).click();
  await page.getByRole("button", { name: "Marcas", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Marcas do laboratório" })).toBeVisible();

  await page.getByText("Adicionar ao laboratório", { exact: true }).click();
  await page.getByLabel("Nome da marca").first().fill("AcmeCRM");
  await page.getByRole("button", { name: "Adicionar marca" }).click();
  await expect(page.getByText("AcmeCRM", { exact: true }).first()).toBeVisible();
  await page.getByLabel("Domain para AcmeCRM").fill("acme.example");
  await page.getByTitle("Adicionar domínio").first().click();

  await page.getByLabel("Nome da marca").first().fill("BetaCRM");
  await page.getByLabel("Papel").first().selectOption("COMPETITOR");
  await page.getByRole("button", { name: "Adicionar marca" }).click();
  await expect(page.getByText("BetaCRM", { exact: true }).first()).toBeVisible();
  await page.getByLabel("Domain para BetaCRM").fill("beta.example");
  await page.getByTitle("Adicionar domínio").last().click();

  await page.getByRole("button", { name: "Perguntas", exact: true }).click();
  await page.getByText("Adicionar ao laboratório", { exact: true }).click();
  await page.getByLabel("Texto", { exact: true }).fill(QUERY);
  await page.getByRole("button", { name: "Adicionar pergunta" }).click();
  await expect(page.getByText(QUERY, { exact: true })).toBeVisible();

  await page.getByRole("button", { name: "Modelos", exact: true }).click();
  await page.getByText("Adicionar ao laboratório", { exact: true }).click();
  await page.getByLabel("Modelo disponível").selectOption({ label: "gemini · generate-content · e2e-gemini" });
  await page.getByRole("button", { name: "Adicionar modelo" }).click();
  await page.getByRole("button", { name: "Salvar modelos" }).click();
  await expect(page.getByText(/gemini · e2e-gemini/).first()).toBeVisible();

  await page.getByRole("button", { name: "Protocolos", exact: true }).click();
  await page.getByText("Adicionar ao laboratório", { exact: true }).click();
  await page.getByLabel("Identificador do protocolo").fill("baseline");
  await page.getByLabel("Versão").fill("1.0");
  await page.getByLabel("Pesquisa na web").selectOption("OFF");
  await page.getByLabel("Limite de tokens da resposta").fill("512");
  await page.getByLabel("Instruções (opcional)").fill("Responda em português.");
  await page.getByRole("button", { name: "Adicionar protocolo" }).click();
  await expect(page.getByText("baseline · v1.0", { exact: true })).toBeVisible();

  await page.getByRole("button", { name: "Execuções" }).click();
  await expect(page.getByRole("button", { name: "Criar execução", exact: true })).toHaveCount(0);
  await page.getByRole("button", { name: "Nova execução", exact: true }).click();
  await expect(page.getByText("1 capturas planejadas", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Cancelar", exact: true }).click();
  await expect(page.getByRole("button", { name: "Criar execução", exact: true })).toHaveCount(0);
  await page.getByRole("button", { name: "Nova execução", exact: true }).click();
  await page.getByRole("button", { name: "Estimar execução" }).click();
  await expect(page.getByText("Logical samples").locator("..").getByText("1", { exact: true })).toBeVisible();
  await expect(page.getByText("Capture requests estimadas").locator("..").getByText("1", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Criar execução" }).click();
  await expect(page.getByText("Concluída", { exact: true }).first()).toBeVisible({ timeout: 120_000 });

  await expect(page.getByRole("button", { name: "Criar execução", exact: true })).toHaveCount(0);
  await page.getByRole("button", { name: "Desempenho das marcas", exact: true }).click();
  await page.getByRole("button", { name: "Ver marca", exact: true }).first().click();
  await expect(page.locator(".brand-result-grid")).toHaveCount(0);
  await expect(page.locator(".brand-detail-real")).toBeVisible();
  await expect(page.getByText("Vitórias competitivas", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Voltar para Desempenho das marcas", exact: true }).click();
  await expect(page.locator(".brand-result-grid")).toBeVisible();
  await page.getByRole("button", { name: "Visão dos resultados" }).click();
  await expect(page.getByText("Coverage", { exact: true })).toBeVisible();
  await expect(page.getByText("AcmeCRM", { exact: true }).first()).toBeVisible();
  await page.getByRole("button", { name: "Respostas" }).click();
  await expect(page.getByText("NORMALIZED", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Abrir" }).first().click();
  await expect(page.getByText("Resposta normalizada", { exact: true })).toBeVisible();
  await expect(page.locator(".production-table")).toHaveCount(0);
  await expect(page.getByRole("heading", { name: "Detalhe da resposta", exact: true })).toBeInViewport();
  await page.getByRole("button", { name: "Voltar para Respostas", exact: true }).click();
  await expect(page.locator(".production-table")).toBeVisible();
  await page.getByRole("button", { name: "Abrir", exact: true }).first().click();
  await expect(page.getByText(CAPTURE_EXPECTED_TEXT, { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Evidências" }).click();
  await expect(page.getByText("minha principal recomendação", { exact: true }).first()).toBeVisible();
  await page.getByRole("button", { name: "Fontes" }).click();
  await expect(page.getByText("acme.example", { exact: false }).first()).toBeVisible();
  await expect(page.getByText("review.example", { exact: false }).first()).toBeVisible();
}

const CAPTURE_EXPECTED_TEXT =
  "AcmeCRM é minha principal recomendação para uma pequena equipe B2B. BetaCRM também é uma alternativa, mas AcmeCRM costuma ser mais simples de adotar.";

test("browser critical path reaches published metrics and evidence", async ({ page }) => {
  await completeBrowserCriticalPath(page);
});

test("idempotency and tenant isolation use the real Java boundary", async ({ playwright }) => {
  const owner = await playwright.request.newContext({ baseURL: process.env.E2E_WEB_URL || "http://127.0.0.1:13000" });
  const other = await playwright.request.newContext({ baseURL: process.env.E2E_WEB_URL || "http://127.0.0.1:13000" });
  try {
    const ownerIdentity = await register(owner, "idempotency");
    const ownerWorkspaceId = String(ownerIdentity.workspace.id);
    const configuration = await configureViaApi(owner, ownerWorkspaceId);
    const key = `e2e-idempotency-${Date.now()}`;
    const first = await createExecution(owner, ownerWorkspaceId, configuration, key);
    expect(first.response.status()).toBe(201);
    const second = await createExecution(owner, ownerWorkspaceId, configuration, key);
    expect(second.response.status()).toBe(201);
    expect((second.value as Json).id).toBe((first.value as Json).id);
    const list = await api(owner, "GET", `/api/v1/workspaces/${ownerWorkspaceId}/executions`);
    expect(list.value).toHaveLength(1);

    const otherIdentity = await register(other, "tenant");
    const forbidden = await api(other, "GET", `/api/v1/workspaces/${String(ownerIdentity.workspace.id)}/executions/${String((first.value as Json).id)}`);
    expect([403, 404]).toContain(forbidden.response.status());
    const ownList = await api(other, "GET", `/api/v1/workspaces/${String(otherIdentity.workspace.id)}/executions`);
    expect(ownList.response.ok()).toBeTruthy();
    expect(ownList.value).toHaveLength(0);
  } finally {
    await owner.dispose();
    await other.dispose();
  }
});

test("analysis worker restart recovers the durable execution", async ({ playwright }) => {
  const request = await playwright.request.newContext({ baseURL: process.env.E2E_WEB_URL || "http://127.0.0.1:13000" });
  try {
    const identity = await register(request, "restart");
    const workspaceId = String(identity.workspace.id);
    const configuration = await configureViaApi(request, workspaceId);
    const created = await createExecution(request, String(identity.workspace.id), configuration, `e2e-restart-${Date.now()}`);
    expect(created.response.status()).toBe(201);
    const composeFile = path.join(process.env.E2E_REPO_ROOT || path.resolve(__dirname, "../.."), "infra", "docker-compose.e2e.yml");
    execFileSync("docker", ["compose", "-p", process.env.E2E_PROJECT_NAME || "agenticsearchengine-e2e", "-f", composeFile, "restart", "analysis-worker"], {
      cwd: process.env.E2E_REPO_ROOT || path.resolve(__dirname, "../.."),
      stdio: "pipe",
      timeout: 30_000,
    });
    const createdId = String((created.value as Json).id);
    const completed = await waitForCompletion(request, `/api/v1/workspaces/${workspaceId}/executions/${createdId}`);
    expect(String(completed.status)).toBe("COMPLETED");
    const scopes = await api(request, "GET", `/api/v1/workspaces/${workspaceId}/executions/${createdId}/scopes`);
    expect(scopes.response.ok()).toBeTruthy();
    const recoveredScopes = scopes.value as Json[];
    expect(recoveredScopes.length).toBeGreaterThan(0);
    expect(new Set(recoveredScopes.map((scope) => String(scope.metricSnapshotId))).size).toBe(1);
  } finally {
    await request.dispose();
  }
});
