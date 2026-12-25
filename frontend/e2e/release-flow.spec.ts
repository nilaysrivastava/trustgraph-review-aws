import { expect, test } from "@playwright/test";

test("real local browser-to-backend flow persists recommendation, decision, audit, and refresh state", async ({ page }) => {
  await page.goto("/login");
  await page.getByLabel("Email address").fill("analyst@example.test");
  await page.getByLabel("Password").fill("deterministic-test-password");
  await page.getByRole("button", { name: /sign in/i }).click();
  await expect(page).toHaveURL(/\/dashboard$/);

  await page.goto("/scan");
  await page.getByRole("button", { name: /bundled synthetic batch/i }).click();
  const scanRequest = page.waitForRequest((request) => request.url().endsWith("/v1/scans") && request.method() === "POST");
  const runningResponse = page.waitForResponse(async (response) => {
    if (response.request().method() !== "GET" || !/\/v1\/scans\/[^/]+$/.test(response.url())) return false;
    return ((await response.json()) as { status?: string }).status === "running";
  });
  await page.getByRole("button", { name: /start backend scan/i }).click();
  const request = await scanRequest;
  expect(request.headers()["x-idempotency-key"]).toBeTruthy();
  const created = await request.response();
  expect(((await created!.json()) as { status: string }).status).toBe("queued");
  await runningResponse;
  await expect(page.getByRole("group", { name: /account network/i })).toBeVisible();
  await expect(page.getByText(/accounts · \d+ links/).first()).toBeVisible();

  await page.getByRole("link", { name: "Cases" }).click();
  await expect(page.getByRole("heading", { name: "Review recommendations" })).toBeVisible();
  const firstCase = page.locator(".case-card").first();
  await expect(firstCase).toContainText("Model relational-sage-v2");
  await firstCase.click();

  await expect(page).toHaveURL(/\/case\?id=[\w-]+$/);
  await expect(page.locator(".recommendation-panel")).toBeVisible();
  const caseUrl = page.url();
  const recommendation = await page.locator(".recommendation-panel").textContent();
  expect(recommendation).not.toBeNull();
  await expect(page.getByText(/accounts share/).first()).toBeVisible();
  await page.getByRole("button", { name: "What do they share?" }).click();
  await page.getByRole("button", { name: "Send question" }).click();
  await expect(page.getByText(/Cites evd-/)).toBeVisible();

  await page.getByLabel("Question about case evidence").fill("Where does this customer live?");
  await page.getByRole("button", { name: "Send question" }).click();
  await expect(page.getByText(/stored evidence for this case does not support that claim/i)).toBeVisible();
  await expect(page.getByText(/Evidence unavailable/)).toBeVisible();

  await page.getByRole("button", { name: "Clear" }).click();
  await page.getByLabel("Decision reason").fill("Reviewed the cited synthetic structural evidence independently.");
  await page.getByRole("button", { name: /review and confirm/i }).click();
  await page.getByRole("button", { name: "Confirm decision" }).click();
  await expect(page.getByText(/Clear by analyst@example\.test/)).toBeVisible();
  await expect(page.locator(".recommendation-panel")).toHaveText(recommendation!);

  await page.reload();
  await expect(page.getByText(/Clear by analyst@example\.test/)).toBeVisible();
  await expect(page.locator(".recommendation-panel")).toHaveText(recommendation!);
  await expect(page.getByText("Model recommendation created")).toBeVisible();
  await expect(page.getByText("Human decision recorded")).toBeVisible();

  await page.getByRole("link", { name: "Audit" }).click();
  await expect(page.getByText("Human authority").first()).toBeVisible();
  await expect(page.getByText("System event").first()).toBeVisible();
  await page.reload();
  await expect(page.getByText("Human authority").first()).toBeVisible();

  // A second person disagrees. The first decision stays in the audit trail.
  await page.goto(caseUrl);
  await expect(page.getByText("Only a different reviewer can overturn your decision.")).toBeVisible();
  await page.evaluate(() => window.localStorage.setItem("trustgraph-test-session", "second@example.test"));
  await page.reload();
  await page.getByRole("button", { name: "Overturn this decision" }).click();
  await page.getByLabel("Decision reason").fill("The shared identifiers are not explained by a household.");
  await page.getByRole("button", { name: /review and confirm/i }).click();
  await page.getByRole("button", { name: "Confirm decision" }).click();
  await expect(page.getByText(/Flag by second@example\.test/)).toBeVisible();
  await page.goto(`/audit?caseId=${new URL(caseUrl).searchParams.get("id")}`);
  await expect(page.getByRole("heading", { name: "Human Decision Overturned" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Human Decision Recorded" })).toBeVisible();
});
