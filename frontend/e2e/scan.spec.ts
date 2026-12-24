import { expect, test } from "@playwright/test";

import sample from "../public/synthetic-payments.json";
import { authenticate, json, scan } from "./fixtures";

test.beforeEach(async ({ page }) => authenticate(page));

test("valid upload creates a scan, polls real states, and renders server graph with table", async ({ page }) => {
  let poll = 0;
  await page.route("http://127.0.0.1:3001/v1/scans", (route) => json(route, { ...scan, status: "queued", stage: "queued", nodes: [], edges: [], caseIds: [] }, 202));
  await page.route(`http://127.0.0.1:3001/v1/scans/${scan.scanId}`, (route) => {
    poll += 1;
    return json(route, poll === 1 ? { ...scan, status: "running", stage: "score graph", nodes: [], edges: [], caseIds: [] } : scan);
  });
  await page.goto("/scan");
  await page.getByRole("button", { name: /bundled synthetic batch/i }).click();
  await expect(page.locator(".preview-row").getByText(String(sample.events.length), { exact: true })).toBeVisible();
  await page.getByRole("button", { name: /start backend scan/i }).click();
  await expect(page.getByText("Workflow running…")).toBeVisible();
  await expect(page.getByRole("group", { name: /account network/i })).toBeVisible({ timeout: 8_000 });
  await expect(page.getByRole("button", { name: /account-01, high risk, score 84%/i })).toBeVisible();
  await page.getByRole("button", { name: /show accessible table/i }).click();
  await expect(page.getByRole("table", { name: /accessible account network alternative/i })).toContainText("account-01");
});

test("invalid upload is rejected before submission", async ({ page }) => {
  await page.goto("/scan");
  await page.locator('input[type="file"]').setInputFiles({ name: "invalid.json", mimeType: "application/json", buffer: Buffer.from('{"events":[]}') });
  await expect(page.locator(".field-error[role=alert]")).toContainText("documented scan contract");
  await expect(page.getByRole("button", { name: /start backend scan/i })).toBeDisabled();
});

test("workflow failure is presented as the backend safe error", async ({ page }) => {
  await page.route("http://127.0.0.1:3001/v1/scans", (route) => json(route, { ...scan, status: "failed", stage: "score graph", safeError: "The scan could not be completed.", nodes: [], edges: [], caseIds: [] }, 202));
  await page.goto("/scan");
  await page.getByRole("button", { name: /bundled synthetic batch/i }).click();
  await page.getByRole("button", { name: /start backend scan/i }).click();
  await expect(page.locator(".notice[role=alert]")).toContainText("The scan could not be completed.");
});
