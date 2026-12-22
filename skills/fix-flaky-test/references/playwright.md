# Flaky tests in Playwright: before and after

The code comes from
[examples/playwright](https://github.com/Claniel/fix-flaky-tests/tree/main/examples/playwright).
CI runs it against a small page whose data arrives after 0 to 400 ms.

## Timing: a fixed wait and an assertion that does not wait

Before:

<!-- snippet: examples/playwright/flaky/cart.spec.ts timing -->
```ts
test("cart shows the mug", async ({ page }) => {
  await page.goto("/?user=ana");
  await page.waitForTimeout(400);
  expect(await page.locator("#cart li").count()).toBe(1);
});
```

After:

<!-- snippet: examples/playwright/fixed/cart.spec.ts timing -->
```ts
test("cart shows the mug", async ({ page }) => {
  await page.goto("/?user=ana");
  await expect(page.locator("#cart li")).toHaveCount(1); // checks again until it is true
});
```

Assertions on a locator or a page (`toHaveCount`, `toHaveText`, `toBeVisible`,
`toHaveURL`) try again until they are true, 5 seconds by default. Assertions on
a plain value (`expect(await locator.count()).toBe(1)`) look once.

| Instead of | Write |
|------------|-------|
| `await page.waitForTimeout(500)` | the assertion for what should be there after the wait |
| `expect(await row.count()).toBe(3)` | `await expect(row).toHaveCount(3)` |
| `expect(await row.textContent()).toBe("mug")` | `await expect(row).toHaveText("mug")` |
| `expect(await row.isVisible()).toBe(true)` | `await expect(row).toBeVisible()` |
| `waitForLoadState("networkidle")` | an assertion on the finished page |
| a value that is not in the page | `await expect.poll(() => api.count()).toBe(3)` |

If you need the answer of a request, start waiting before the click:

```ts
const saved = page.waitForResponse((r) => r.url().endsWith("/cart") && r.ok());
await page.getByRole("button", { name: "Add shirt" }).click();
await saved;
```

## Tests at the same time share an account

Before. Both tests use the cart of the same user:

<!-- snippet: examples/playwright/flaky/cart.spec.ts parallel -->
```ts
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
```

After:

<!-- snippet: examples/playwright/fixed/cart.spec.ts parallel -->
```ts
test("add a shirt", async ({ page }) => {
  await page.goto(`/?user=${randomUUID()}`); // every test has its own user
  await page.getByRole("button", { name: "Add shirt" }).click();
  await expect(page.locator("#cart li")).toHaveText(["mug", "shirt"]);
});

test("add a hat", async ({ page }) => {
  await page.goto(`/?user=${randomUUID()}`);
  await page.getByRole("button", { name: "Add hat" }).click();
  await expect(page.locator("#cart li")).toHaveText(["mug", "hat"]);
});

test("add both", async ({ page }) => {
  await page.goto(`/?user=${randomUUID()}`);
  await page.getByRole("button", { name: "Add shirt" }).click();
  await expect(page.locator("#cart li")).toHaveCount(2);
  await page.getByRole("button", { name: "Add hat" }).click();
  await expect(page.locator("#cart li")).toHaveText(["mug", "shirt", "hat"]);
});
```

`test.info().parallelIndex` is a number for each worker, useful to pick one of
a few prepared accounts.

## Other common causes

* **Selectors that match two things.** Use `getByRole` with a name or
  `getByTestId`. `.first()` hides the problem.
* **Date and time.** `await page.clock.setFixedTime(new Date("2028-02-29"))`,
  and set `timezoneId` and `locale` in `use`.
* **Foreign services** such as analytics, maps and fonts. Block or answer them
  with `page.route()`.
* **Animations.** `toHaveScreenshot` already stops CSS animations. For clicks,
  Playwright waits until the element stands still.

## See what happened in CI

Set `trace: "retain-on-failure"` in `use` and upload the report as an artifact.
`npx playwright show-trace trace.zip` shows the page at every step. That is
faster than any guess.

`retries` in the config is fine for reports, because Playwright then marks the
test as `flaky`. Combine it with `--fail-on-flaky-tests`, otherwise nobody looks
at it.
