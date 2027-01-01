import { defineConfig, devices } from "@playwright/test";

/**
 * Browser tests for the main user journeys and the guided demo.
 * They run against an app that is already running (scripts/start_app.ps1, or `npm run start`),
 * with the API and database up: `npm run test:e2e`. BASE_URL changes the target.
 *
 * Sign-in: set E2E_EMAIL and E2E_PASSWORD to use an existing account. Otherwise the setup step
 * creates a throwaway local account (e2e-<time>@local.test) through the sign-up page.
 */
export default defineConfig({
  testDir: "./e2e",
  timeout: 180_000,
  expect: { timeout: 30_000 },
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: [["list"]],
  use: {
    baseURL: process.env.BASE_URL ?? "http://localhost:3100",
    viewport: { width: 1440, height: 900 },
    navigationTimeout: 120_000,
    actionTimeout: 30_000,
    trace: "retain-on-failure",
  },
  projects: [
    { name: "setup", testMatch: /auth\.setup\.ts/ },
    { name: "signed-out", testMatch: /auth\.spec\.ts/, use: { ...devices["Desktop Chrome"], viewport: { width: 1440, height: 900 } } },
    {
      name: "signed-in",
      testIgnore: [/auth\.setup\.ts/, /auth\.spec\.ts/, /mobile-ar\.spec\.ts/],
      dependencies: ["setup"],
      use: { ...devices["Desktop Chrome"], viewport: { width: 1440, height: 900 }, storageState: "e2e/.auth/user.json" },
    },
  ],
});
