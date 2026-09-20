import { expect, test } from "@playwright/test";

import { authenticate, caseDetail, caseRecord, json, scan } from "./fixtures";

test.beforeEach(async ({ page }) => authenticate(page));

test("case detail shows evidence, provenance, supported and unavailable chat answers", async ({ page }) => {
  await page.route(`http://127.0.0.1:3001/v1/cases/${caseRecord.caseId}`, (route) => json(route, caseDetail));
  await page.route(`http://127.0.0.1:3001/v1/scans/${scan.scanId}`, (route) => json(route, scan));
  await page.route(`http://127.0.0.1:3001/v1/cases/${caseRecord.caseId}/chat`, async (route) => {
    const body = route.request().postDataJSON() as { question: string };
    return json(route, body.question.includes("address")
      ? { answer: "The stored evidence does not support that claim.", evidenceIds: [], source: "evidence_gate" }
      : { answer: "The degree evidence supports review.", evidenceIds: ["evidence-01"], source: "bedrock" });
  });
  await page.goto(`/cases/${caseRecord.caseId}`);
  await expect(page.getByText("This account shares a tokenized device with another account.")).toBeVisible();
  await expect(page.getByText(/77% cosine similarity/)).toBeVisible();
  await expect(page.getByText(/resolved case embedding/i)).toBeVisible();

  await page.getByRole("button", { name: "Explain the degree signal" }).click();
  await page.getByRole("button", { name: "Send question" }).click();
  await expect(page.getByText("The degree evidence supports review.")).toBeVisible();
  await page.getByLabel("Question about case evidence").fill("What is the home address?");
  await page.getByRole("button", { name: "Send question" }).click();
  await expect(page.getByText("Evidence unavailable", { exact: false })).toBeVisible();
});

test("human decision validates, confirms, preserves recommendation, and refreshes", async ({ page }) => {
  let detail: Record<string, unknown> = caseDetail;
  await page.route(`http://127.0.0.1:3001/v1/cases/${caseRecord.caseId}`, (route) => json(route, detail));
  await page.route(`http://127.0.0.1:3001/v1/scans/${scan.scanId}`, (route) => json(route, scan));
  await page.route(`http://127.0.0.1:3001/v1/cases/${caseRecord.caseId}/decision`, async (route) => {
    const decision = { decisionId: "decision-01", caseId: caseRecord.caseId, createdAt: "2026-09-18T09:00:00Z", reviewerId: "reviewer-01", decision: "clear", reason: "Evidence supports an explained relationship.", version: 1 };
    detail = { ...caseDetail, status: "resolved", version: 1, decision };
    return json(route, decision, 201);
  });
  await page.goto(`/cases/${caseRecord.caseId}`);
  const confirm = page.getByRole("button", { name: /review and confirm/i });
  await expect(confirm).toBeDisabled();
  await page.getByLabel("Decision reason").fill("Evidence supports an explained relationship.");
  await page.getByRole("button", { name: "Clear" }).click();
  await confirm.click();
  await expect(page.getByRole("dialog")).toContainText("model recommendation will remain unchanged");
  await page.getByRole("button", { name: "Confirm decision" }).click();
  await expect(page.getByText(/Clear by reviewer-01/)).toBeVisible();
  await expect(page.locator("#main-content").getByText("Review", { exact: true })).toBeVisible();
  await expect(page.getByText("Model recommendation created")).toBeVisible();
  await expect(page.getByText("Human decision recorded")).toBeVisible();
});

test("decision conflict shows safe concurrency feedback", async ({ page }) => {
  await page.route(`http://127.0.0.1:3001/v1/cases/${caseRecord.caseId}`, (route) => json(route, caseDetail));
  await page.route(`http://127.0.0.1:3001/v1/scans/${scan.scanId}`, (route) => json(route, scan));
  await page.route(`http://127.0.0.1:3001/v1/cases/${caseRecord.caseId}/decision`, (route) => json(route, { code: "CONFLICT", message: "Case changed.", requestId: "req-conflict" }, 409));
  await page.goto(`/cases/${caseRecord.caseId}`);
  await page.getByLabel("Decision reason").fill("This is a complete independent review reason.");
  await page.getByRole("button", { name: /review and confirm/i }).click();
  await page.getByRole("button", { name: "Confirm decision" }).click();
  await expect(page.locator(".notice[role=alert]")).toContainText("Another reviewer changed this case");
});
