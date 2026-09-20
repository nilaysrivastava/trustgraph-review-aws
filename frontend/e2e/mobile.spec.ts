import { expect, test } from "@playwright/test";

test("mobile navigation opens and reaches public routes", async ({ page }) => {
  await page.goto("/");
  const menu = page.getByRole("button", { name: /toggle navigation/i });
  await expect(menu).toBeVisible();
  await menu.click();
  await expect(page.getByRole("navigation").getByRole("link", { name: "Architecture" })).toBeVisible();
});
