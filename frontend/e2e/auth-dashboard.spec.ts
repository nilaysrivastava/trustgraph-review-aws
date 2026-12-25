import { expect, test } from "@playwright/test";

import { authenticate, json, metrics } from "./fixtures";

test("protected routes redirect and a restored session loads API metrics", async ({ page }) => {
  await page.goto("/dashboard");
  await expect(page).toHaveURL(/\/login\?next=%2Fdashboard/);

  await authenticate(page);
  await page.route("http://127.0.0.1:3001/v1/metrics", (route) => json(route, metrics));
  await page.goto("/dashboard");
  await expect(page.getByRole("heading", { name: "Review desk" })).toBeVisible();
  await expect(page.getByText("3", { exact: true }).first()).toBeVisible();
  await expect(page.getByText("Workflow activity")).toBeVisible();
});

test("sign-in never redirects to another site", async ({ page }) => {
  await authenticate(page);
  await page.route("http://127.0.0.1:3001/v1/metrics", (route) => json(route, metrics));
  await page.goto("/login?next=//evil.example/phish");
  await expect(page).toHaveURL("http://127.0.0.1:3100/dashboard");
});

test("dashboard exposes loading, empty, error, and schema mismatch states", async ({ page }) => {
  await authenticate(page);
  let answer = () => {};
  const seen = new Promise<void>((resolve) => { answer = resolve; });
  await page.route("http://127.0.0.1:3001/v1/metrics", async (route) => {
    await seen;
    await json(route, { ...metrics, recentScans: [], recentCases: [] });
  });
  await page.goto("/dashboard");
  await expect(page.locator("[aria-busy=true]").first()).toBeVisible();
  answer();
  await expect(page.getByText("No scans yet")).toBeVisible();

  await page.unroute("http://127.0.0.1:3001/v1/metrics");
  await page.route("http://127.0.0.1:3001/v1/metrics", (route) => json(route, { code: "NOPE", message: "Fixture failure.", requestId: "req-error" }, 500));
  await page.reload();
  await expect(page.locator(".notice[role=alert]")).toContainText("Fixture failure");

  await page.unroute("http://127.0.0.1:3001/v1/metrics");
  await page.route("http://127.0.0.1:3001/v1/metrics", (route) => json(route, { scans: 3 }));
  await page.reload();
  await expect(page.locator(".notice[role=alert]")).toContainText("does not match the documented contract");
});
