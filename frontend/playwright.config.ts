import { defineConfig, devices } from "@playwright/test";

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  workers: 1,
  retries: process.env.CI ? 1 : 0,
  timeout: 45_000,
  expect: {
    timeout: 10_000,
  },
  reporter: [["list"]],
  use: {
    baseURL: process.env.FRONTEND_URL || "http://127.0.0.1:3000",
    trace: "on-first-retry",
  },
  projects: [
    {
      name: "chromium",
      use: { ...devices["Desktop Chrome"] },
    },
  ],
  webServer: [
    {
      command: "uv run uvicorn app.main:app --host 127.0.0.1 --port 8000",
      cwd: "../backend",
      url: "http://127.0.0.1:8000/health",
      reuseExistingServer: !process.env.CI,
      timeout: 60_000,
      env: {
        AUTH_RATE_LIMIT_PER_MINUTE: "200",
        API_RATE_LIMIT_PER_MINUTE: "600",
      },
    },
    {
      command: "npm run start -- -p 3000",
      cwd: ".",
      url: "http://127.0.0.1:3000/login",
      reuseExistingServer: !process.env.CI,
      timeout: 60_000,
      env: {
        COOKIE_SECURE: "false",
        BACKEND_INTERNAL_URL: "http://127.0.0.1:8000",
      },
    },
  ],
});
