import { defineConfig, devices } from "@playwright/test";

export default defineConfig({
  testDir: "tests",
  // Every test uses the same app and database, so they run one at a time, in order
  workers: 1,
  fullyParallel: false,
  reporter: "list",
  timeout: 30_000,
  expect: { timeout: 10_000 },
  use: {
    ...devices["Desktop Chrome"],
    baseURL: process.env.BASE_URL ?? "http://localhost:8080",
    viewport: { width: 1440, height: 900 },
  },
});
