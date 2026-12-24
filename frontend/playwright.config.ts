import { defineConfig, devices } from "@playwright/test";

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: true,
  timeout: 30_000,
  retries: 0,
  reporter: "line",
  use: {
    baseURL: "http://127.0.0.1:3100",
    trace: "retain-on-failure",
  },
  projects: [
    { name: "desktop", use: { ...devices["Desktop Chrome"] }, testIgnore: /mobile\.spec\.ts/ },
    { name: "mobile", use: { ...devices["iPhone 13"], browserName: "chromium" }, testMatch: /mobile\.spec\.ts/ },
  ],
  webServer: [
    {
      command: `${process.env.PYTHON ?? "python3.12"} -m scripts.local_api --port 3001`,
      cwd: "..",
      url: "http://127.0.0.1:3001/health",
      reuseExistingServer: true,
      timeout: 120_000,
    },
    {
      command: "npm run dev -- --hostname 127.0.0.1 --port 3100",
      url: "http://127.0.0.1:3100",
      reuseExistingServer: true,
      timeout: 120_000,
      env: {
        NEXT_PUBLIC_API_URL: "http://127.0.0.1:3001",
        NEXT_PUBLIC_AWS_REGION: "ap-south-1",
        NEXT_PUBLIC_COGNITO_USER_POOL_ID: "ap-south-1_testpool",
        NEXT_PUBLIC_COGNITO_USER_POOL_CLIENT_ID: "testclient",
        NEXT_PUBLIC_TEST_AUTH_MODE: "true",
      },
    },
  ],
});
