import { expect, test } from "@playwright/test";

import { auditPage, authenticate, caseRecord, json } from "./fixtures";

test.beforeEach(async ({ page }) => authenticate(page));

test("case filters persist in the URL and cursor pagination stays server-side", async ({ page }) => {
  const requests: string[] = [];
  await page.route("http://127.0.0.1:3001/v1/cases**", (route) => { requests.push(route.request().url()); return json(route, { items: [caseRecord], nextCursor: "next-case" }); });
  await page.goto("/cases");
  await expect(page.getByText(/led by account-01/)).toBeVisible();
  await page.getByLabel("Status").selectOption("resolved");
  await page.getByLabel("Score band").selectOption("high");
  await page.getByRole("button", { name: /apply/i }).click();
  await expect(page).toHaveURL(/status=resolved.*scoreBand=high/);
  await page.getByRole("button", { name: "Next page" }).click();
  await expect(page).toHaveURL(/cursor=next-case/);
  expect(requests.some((url) => url.includes("scoreBand=high"))).toBeTruthy();
});

test("audit filtering and pagination distinguish system and human authority", async ({ page }) => {
  const human = { ...auditPage.items[0], auditId: "audit-human", eventType: "HUMAN_DECISION_RECORDED", actorId: "reviewer-01", attributes: { decision: "clear" } };
  await page.route("http://127.0.0.1:3001/v1/audit**", (route) => json(route, { items: [auditPage.items[0], human], nextCursor: "audit-next" }));
  await page.goto("/audit");
  await expect(page.getByText("System event")).toBeVisible();
  await expect(page.getByText("Human authority")).toBeVisible();
  await page.getByLabel("Actor").fill("reviewer-01");
  await page.getByRole("button", { name: /apply/i }).click();
  await expect(page).toHaveURL(/actorId=reviewer-01/);
  await page.getByRole("button", { name: "Next page" }).click();
  await expect(page).toHaveURL(/cursor=audit-next/);
});
