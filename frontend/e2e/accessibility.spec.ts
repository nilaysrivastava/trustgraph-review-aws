import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

import { authenticate, mockDefaultApi } from "./fixtures";

test("core routes have no automatically detectable accessibility violations", async ({ page }) => {
  await authenticate(page);
  await mockDefaultApi(page);
  for (const path of ["/dashboard", "/scan", "/cases", "/case?id=case-00000001", "/audit", "/architecture"]) {
    await page.goto(path);
    await expect(page.locator("main")).toBeVisible();
    const results = await new AxeBuilder({ page }).analyze();
    expect(results.violations, `${path}: ${results.violations.map((item) => item.id).join(", ")}`).toEqual([]);
  }
});

test("keyboard navigation exposes focus and reduced-motion removes transitions", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/");
  await page.keyboard.press("Tab");
  await expect(page.getByRole("link", { name: "Skip to main content" })).toBeFocused();
  const transition = await page.getByRole("link", { name: /sign in/i }).first().evaluate((element) => getComputedStyle(element).transitionDuration);
  expect(Number.parseFloat(transition)).toBeLessThanOrEqual(0.001);
});

test("public layout fits the required responsive widths without page overflow", async ({ page }) => {
  for (const width of [360, 768, 1280, 1440]) {
    await page.setViewportSize({ width, height: 900 });
    await page.goto("/");
    await expect(page.getByRole("heading", { name: /investigate the structure/i })).toBeVisible();
    const sizes = await page.evaluate(() => ({ viewport: window.innerWidth, document: document.documentElement.scrollWidth }));
    expect(sizes.document, `${width}px layout overflowed`).toBeLessThanOrEqual(sizes.viewport);
  }
});
