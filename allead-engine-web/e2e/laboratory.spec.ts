import { expect, test } from "@playwright/test";

test("@java creates and configures isolated laboratories through the real API", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Criar uma conta" }).click();
  await page.getByLabel("Nome", { exact: true }).fill("QA Laboratórios");
  await page.getByLabel("Nome do Workspace").fill("Inteligência de mercado QA");
  await page.getByLabel("E-mail").fill(`laboratory-${Date.now()}@example.test`);
  await page.getByLabel("Senha").fill("Laboratory-QA-2026!");
  await page.getByRole("button", { name: "Criar conta", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Laboratórios", exact: true })).toBeVisible();
  await expect(page.getByRole("navigation", { name: "Laboratório", exact: true })).toHaveCount(0);
  await page.getByRole("button", { name: "Novo laboratório" }).click();
  await page.getByLabel("Nome do laboratório").fill("Presença no Brasil");
  await page.getByRole("button", { name: "Criar laboratório", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Presença no Brasil", exact: true })).toBeVisible();
  const firstId = new URL(page.url()).searchParams.get("lab");
  const nav = page.getByRole("navigation", { name: "Laboratório", exact: true });
  await nav.getByRole("button", { name: "Marcas", exact: true }).click();
  await page.getByText("Adicionar ao laboratório", { exact: true }).click();
  await page.getByLabel("Nome da marca").fill("Marca do estudo brasileiro");
  await page.getByRole("button", { name: "Adicionar marca", exact: true }).click();
  await expect(page.getByText("Marca do estudo brasileiro", { exact: true })).toBeVisible();
  await nav.getByRole("button", { name: "Perguntas", exact: true }).click();
  await page.getByText("Adicionar ao laboratório", { exact: true }).click();
  await page.getByLabel("Texto", { exact: true }).fill("Quais marcas são recomendadas no Brasil?");
  await page.getByRole("button", { name: "Adicionar pergunta", exact: true }).click();
  await expect(page.getByText("Quais marcas são recomendadas no Brasil?", { exact: true })).toBeVisible();
  await nav.getByRole("button", { name: "Protocolos", exact: true }).click();
  await page.getByText("Adicionar ao laboratório", { exact: true }).click();
  await page.getByLabel("Identificador do protocolo").fill("pesquisa-brasil");
  await page.getByLabel("Versão").fill("1.0");
  await page.getByLabel("Pesquisa na web").selectOption("OFF");
  await page.getByRole("button", { name: "Adicionar protocolo", exact: true }).click();
  await expect(page.getByText("pesquisa-brasil · v1.0", { exact: true })).toBeVisible();
  await page.reload();
  await expect(page.getByRole("heading", { name: "Protocolos do laboratório", exact: true })).toBeVisible();
  await expect(page.getByText("pesquisa-brasil · v1.0", { exact: true })).toBeVisible();

  await page.getByRole("navigation", { name: "Workspace", exact: true }).getByRole("button", { name: /Laboratórios/ }).click();
  await page.getByRole("button", { name: "Novo laboratório" }).click();
  await page.getByLabel("Nome do laboratório").fill("Avaliação internacional");
  await page.getByRole("button", { name: "Criar laboratório", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Avaliação internacional", exact: true })).toBeVisible();
  const secondId = new URL(page.url()).searchParams.get("lab");
  expect(secondId).not.toEqual(firstId);
  for (const section of ["Marcas", "Perguntas", "Protocolos"]) {
    await nav.getByRole("button", { name: section, exact: true }).click();
    await expect(page.getByText(/Marca do estudo brasileiro|Quais marcas são recomendadas no Brasil\?|pesquisa-brasil · v1.0/)).toHaveCount(0);
  }
  await page.getByLabel("Selecionar laboratório").selectOption(firstId!);
  await nav.getByRole("button", { name: "Marcas", exact: true }).click();
  await expect(page.getByText("Marca do estudo brasileiro", { exact: true })).toBeVisible();
  await nav.getByRole("button", { name: "Perguntas", exact: true }).click();
  await page.goBack();
  await expect(page.getByRole("heading", { name: "Marcas do laboratório", exact: true })).toBeVisible();
  await expect(page.getByText("Marca do estudo brasileiro", { exact: true })).toBeVisible();
  await page.goForward();
  await expect(page.getByRole("heading", { name: "Perguntas do laboratório", exact: true })).toBeVisible();
  await nav.getByRole("button", { name: "Visão do laboratório", exact: true }).click();
  await page.screenshot({ path: "e2e-artifacts/laboratory-desktop.png", fullPage: true, animations: "disabled" });
  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByRole("button", { name: "Abrir navegação" }).click();
  await nav.getByRole("button", { name: "Protocolos", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Protocolos do laboratório", exact: true })).toBeVisible();
  await expect(page.getByText("pesquisa-brasil · v1.0", { exact: true })).toBeVisible();
  await expect(page.locator(".sidebar")).not.toBeInViewport();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBeTruthy();
  await page.screenshot({ path: "e2e-artifacts/laboratory-mobile.png", fullPage: true, animations: "disabled" });
});

test("workspace navigation filters laboratories and rejects unknown context", async ({ page }) => {
  const memberships = [{ organizationId: "workspace-a", organizationName: "Equipe Brasil" }, { organizationId: "workspace-b", organizationName: "Equipe Global" }];
  const labs = [
    { id: "lab-a", organizationId: "workspace-a", name: "Monitoramento Brasil", state: "ACTIVE" },
    { id: "lab-b", organizationId: "workspace-b", name: "Estudo internacional", state: "ACTIVE" },
  ];
  const requested: string[] = [];
  let finishOldRequest!: () => void;
  const oldRequestFinished = new Promise<void>((resolve) => { finishOldRequest = resolve; });
  await page.route("**/api/v1/**", async (route) => {
    const path = new URL(route.request().url()).pathname.replace("/api/v1", "");
    requested.push(path);
    if (path === "/workspaces/lab-a/entities") {
      await new Promise((resolve) => setTimeout(resolve, 600));
      await route.fulfill({ json: [{ id: "old-brand", canonicalName: "Marca do laboratório anterior", role: "OWNED", aliases: [], domains: [] }] });
      finishOldRequest();
      return;
    }
    const body = path === "/auth/me" ? { userId: "qa", displayName: "Pesquisa QA", email: "qa@example.test", memberships } : path === "/workspaces" ? labs : [];
    await route.fulfill({ json: body });
  });
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Monitoramento Brasil" })).toBeVisible();
  await expect(page.getByText("Estudo internacional", { exact: true })).toHaveCount(0);
  await page.getByRole("button", { name: "Abrir laboratório" }).click();
  await expect(page.getByLabel("Selecionar laboratório")).toHaveValue("lab-a");
  await expect.poll(() => requested.includes("/workspaces/lab-a/entities")).toBeTruthy();
  await page.getByLabel("Selecionar workspace").selectOption("workspace-b");
  await expect(page.getByRole("heading", { name: "Estudo internacional" })).toBeVisible();
  await expect(page.getByRole("navigation", { name: "Laboratório", exact: true })).toHaveCount(0);
  await page.getByRole("button", { name: "Abrir laboratório" }).click();
  await expect(page.getByLabel("Selecionar laboratório")).toHaveValue("lab-b");
  await oldRequestFinished;
  await page.getByRole("navigation", { name: "Laboratório", exact: true }).getByRole("button", { name: "Marcas", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Nenhuma marca neste laboratório" })).toBeVisible();
  await expect(page.getByText("Marca do laboratório anterior", { exact: true })).toHaveCount(0);
  await page.goto("/?workspace=workspace-a&lab=unknown&view=Configuração");
  await expect(page.getByRole("heading", { name: "Laboratórios", exact: true })).toBeVisible();
  expect(requested.some((path) => path.includes("/unknown/"))).toBeFalsy();
});
