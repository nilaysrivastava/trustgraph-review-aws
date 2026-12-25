import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

test("a visitor opens a private workspace, scans, decides, and overturns as the second reviewer", async ({ page, browser }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Try the live demo" }).click();
  await expect(page).toHaveURL(/\/scan$/);
  const workspace = page.getByRole("complementary", { name: "Guest workspace" });
  await expect(workspace).toContainText("guest-reviewer-1");

  await page.getByRole("button", { name: /bundled synthetic batch/i }).click();
  await page.getByRole("button", { name: /start backend scan/i }).click();
  await expect(page.getByRole("group", { name: /account network/i })).toBeVisible({ timeout: 15_000 });

  await page.evaluate(() => window.scrollTo({ top: 60, behavior: "instant" }));
  await page.getByRole("link", { name: "Cases" }).click();
  await page.locator(".case-card").first().waitFor();
  expect(await page.evaluate(() => window.scrollY), "a new page starts at its top, not under the sticky header").toBe(0);
  await page.locator(".case-card").first().click();
  await expect(page).toHaveURL(/\/case\?id=/);
  const caseUrl = page.url();
  await page.getByLabel("Decision reason").fill("The same device pays from every account.");
  await page.getByRole("button", { name: /review and confirm/i }).click();
  await page.getByRole("button", { name: "Confirm decision" }).click();
  await expect(page.getByText("Only a different reviewer can overturn your decision.")).toBeVisible();

  await workspace.getByRole("button", { name: /switch to the other reviewer/i }).click();
  await expect(workspace).toContainText("guest-reviewer-2");
  await page.getByRole("button", { name: "Overturn this decision" }).click();
  await page.getByLabel("Decision reason").fill("This family shares one tablet.");
  await page.getByRole("button", { name: /review and confirm/i }).click();
  await page.getByRole("button", { name: "Confirm decision" }).click();
  await expect(page.getByText(/Clear by guest-reviewer-2/)).toBeVisible();
  await page.reload();
  await expect(workspace).toContainText("guest-reviewer-2");

  // Another visitor cannot open the first one's case, even with its address.
  const stranger = await (await browser.newContext()).newPage();
  await stranger.goto(`http://127.0.0.1:3100/login?next=${encodeURIComponent(new URL(caseUrl).pathname + new URL(caseUrl).search)}`);
  await stranger.getByRole("button", { name: "Try the live demo" }).click();
  await expect(stranger.locator(".notice[role=alert]")).toContainText("Case not found");
  await stranger.goto("http://127.0.0.1:3100/dashboard");
  await expect(stranger.getByText("No scans yet")).toBeVisible();

  await page.getByRole("button", { name: "End demo" }).click();
  await expect(page).toHaveURL(/\/login/);
});

test("an expired guest session is not reused", async ({ page }) => {
  await page.addInitScript(() => {
    const reviewer = { id: "guest-reviewer-1", token: "guest.old" };
    window.localStorage.setItem("trustgraph-guest-session", JSON.stringify({ expiresAt: 1, reviewers: [reviewer, reviewer], active: 0 }));
  });
  await page.goto("/dashboard");
  await expect(page).toHaveURL(/\/login\?next=%2Fdashboard/);
});

test("the sign-in page also opens the demo, and the guest pages are accessible", async ({ page }) => {
  await page.goto("/login");
  await page.getByRole("button", { name: "Try the live demo" }).click();
  await expect(page).toHaveURL(/\/scan$/);
  await expect(page.getByRole("complementary", { name: "Guest workspace" })).toBeVisible();
  expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
});

test("the guest daily limit is explained", async ({ page }) => {
  await page.route("http://127.0.0.1:3001/v1/guest/scans", (route) => route.fulfill({
    status: 429,
    contentType: "application/json",
    body: JSON.stringify({ code: "GUEST_LIMIT", message: "All guest scans for today are used. Please try again tomorrow.", requestId: "r" }),
  }));
  await page.goto("/");
  await page.getByRole("button", { name: "Try the live demo" }).click();
  await page.getByRole("button", { name: /bundled synthetic batch/i }).click();
  await page.getByRole("button", { name: /start backend scan/i }).click();
  await expect(page.locator(".notice[role=alert]")).toContainText("try again tomorrow");
});
