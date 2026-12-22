import { test, expect } from "@playwright/test";

// region parallel
test("add a shirt", async ({ page }) => {
  await page.goto("/?user=bob");
  await page.getByRole("button", { name: "Add shirt" }).click();
  await expect(page.locator("#cart li")).toHaveText(["mug", "shirt"]);
});

test("add a hat", async ({ page }) => {
  await page.goto("/?user=bob");
  await page.getByRole("button", { name: "Add hat" }).click();
  await expect(page.locator("#cart li")).toHaveText(["mug", "hat"]);
});

test("add both", async ({ page }) => {
  await page.goto("/?user=bob");
  await page.getByRole("button", { name: "Add shirt" }).click();
  await expect(page.locator("#cart li")).toHaveCount(2);
  await page.getByRole("button", { name: "Add hat" }).click();
  await expect(page.locator("#cart li")).toHaveText(["mug", "shirt", "hat"]);
});
// endregion

// region timing
test("cart shows the mug", async ({ page }) => {
  await page.goto("/?user=ana");
  await page.waitForTimeout(400);
  expect(await page.locator("#cart li").count()).toBe(1);
});
// endregion

test("healthy: title", async ({ page }) => {
  await page.goto("/");
  await expect(page).toHaveTitle("Shop");
});

test("healthy: waits for the cart", async ({ page }) => {
  await page.goto("/?user=eva");
  await expect(page.locator("#cart li")).toHaveText(["mug"]);
});
