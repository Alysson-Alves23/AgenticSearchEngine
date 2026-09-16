import { defineConfig, devices } from "@playwright/test";

export default defineConfig({
  testDir: "./e2e",
  timeout: 150_000,
  expect: { timeout: 15_000 },
  fullyParallel: false,
  workers: 1,
  reporter: [["list"], ["json", { outputFile: "e2e-results.json" }]],
  use: {
    baseURL: process.env.E2E_WEB_URL || "http://127.0.0.1:13000",
    trace: "retain-on-failure",
    screenshot: "off",
    video: "off",
    ...devices["Desktop Chrome"],
  },
  outputDir: "e2e-artifacts",
});
