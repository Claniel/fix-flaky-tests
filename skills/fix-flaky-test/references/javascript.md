# Flaky tests in Jest and Vitest: before and after

The code comes from
[examples/javascript](https://github.com/Claniel/fix-flaky-tests/tree/main/examples/javascript).
The same files run with Jest and with Vitest in CI. In Vitest write `vi` where
Jest has `jest`.

## Another test changes the state

Before:

<!-- snippet: examples/javascript/flaky/order.test.cjs polluter -->
```js
test("admin can raise the discount", () => {
  shop.settings.discount = 50;
  expect(shop.price(100)).toBe(50);
});

test("default discount", () => {
  expect(shop.price(100)).toBe(90);
});
```

After. `afterEach` runs even when the test failed:

<!-- snippet: examples/javascript/fixed/order.test.cjs polluter -->
```js
const defaults = { ...shop.settings };
afterEach(() => {
  Object.assign(shop.settings, defaults);
  shop.accounts.clear();
});

test("admin can raise the discount", () => {
  shop.settings.discount = 50;
  expect(shop.price(100)).toBe(50);
});

test("default discount", () => {
  expect(shop.price(100)).toBe(90);
});
```

Mocks are state too. Set `restoreMocks: true` in the config (Jest and Vitest
have the same option), so `spyOn` never leaks into the next test. For
environment variables Vitest has `vi.stubEnv` with `unstubEnvs: true`. Fake
timers need `useRealTimers()` in `afterEach`.

## The test needs another test to run first

Before:

<!-- snippet: examples/javascript/flaky/order.test.cjs helper -->
```js
describe("accounts", () => {
  test("register", () => {
    expect(shop.register("ana").name).toBe("ana");
  });

  test("new account has no orders", () => {
    expect(shop.accounts.get("ana").orders).toEqual([]);
  });
});
```

After:

<!-- snippet: examples/javascript/fixed/order.test.cjs helper -->
```js
describe("accounts", () => {
  beforeEach(() => {
    shop.register("ana");
  });

  test("register", () => {
    expect(shop.accounts.get("ana").name).toBe("ana");
  });

  test("new account has no orders", () => {
    expect(shop.accounts.get("ana").orders).toEqual([]);
  });
});
```

To find such tests early, run with `jest --randomize` or
`vitest --sequence.shuffle.tests` in CI.

## Random data

Before:

<!-- snippet: examples/javascript/flaky/values.test.cjs random -->
```js
test("total of an order", () => {
  const quantity = shop.randomQuantity();
  expect(shop.total(quantity)).toBe(quantity * 10);
});
```

After:

<!-- snippet: examples/javascript/fixed/values.test.cjs random -->
```js
test("total of an order", () => {
  expect(shop.total(1)).toBe(10);
  expect(shop.total(5)).toBe(50);
  expect(shop.total(6)).toBe(54); // the discount starts here
  expect(shop.total(10)).toBe(90);
});
```

## Time zone

The test was right, the code was wrong. Before:

<!-- snippet: examples/javascript/flaky/shop.cjs timezone -->
```js
const receiptDate = (ms) => {
  const d = new Date(ms);
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
};
```

After:

<!-- snippet: examples/javascript/fixed/shop.cjs timezone -->
```js
const receiptDate = (ms) => new Date(ms).toISOString().slice(0, 10); // always UTC
```

`getDate()`, `getHours()` and `toLocaleDateString()` use the zone of the
machine. If people should see their local time, pass the zone:
`toLocaleDateString("en-GB", { timeZone: "Europe/Paris" })`.

## Calendar date

Before:

<!-- snippet: examples/javascript/flaky/shop.cjs date -->
```js
// Same day next year.
function renewal(day) {
  const next = new Date(day);
  next.setUTCFullYear(day.getUTCFullYear() + 1);
  return next.toISOString().slice(0, 10);
}
```

<!-- snippet: examples/javascript/flaky/values.test.cjs date -->
```js
test("renewal keeps the month", () => {
  const today = new Date();
  expect(shop.renewal(today).slice(5, 7)).toBe(today.toISOString().slice(5, 7));
});
```

After:

<!-- snippet: examples/javascript/fixed/shop.cjs date -->
```js
// Same day next year. The leap day becomes the last day of February.
function renewal(day) {
  const next = new Date(day);
  next.setUTCFullYear(day.getUTCFullYear() + 1);
  if (next.getUTCMonth() !== day.getUTCMonth()) next.setUTCDate(0);
  return next.toISOString().slice(0, 10);
}
```

<!-- snippet: examples/javascript/fixed/values.test.cjs date -->
```js
test("renewal keeps the month", () => {
  expect(shop.renewal(new Date("2026-06-01T12:00:00Z"))).toBe("2027-06-01");
  expect(shop.renewal(new Date("2028-02-29T12:00:00Z"))).toBe("2029-02-28"); // leap day
});
```

If the code reads the clock itself, set it: `jest.useFakeTimers({ now: new
Date("2028-02-29") })` or `vi.setSystemTime(new Date("2028-02-29"))` after
`vi.useFakeTimers()`.

## Timing and missing await

Before:

<!-- snippet: examples/javascript/flaky/timing.test.cjs timing -->
```js
test("thumbnail is ready", async () => {
  const thumbnail = shop.makeThumbnail();
  await new Promise((resolve) => setTimeout(resolve, 250));
  expect(thumbnail.ready).toBe(true);
});
```

After:

<!-- snippet: examples/javascript/fixed/timing.test.cjs timing -->
```js
test("thumbnail is ready", async () => {
  const thumbnail = shop.makeThumbnail();
  await thumbnail.done; // resolves when the work is finished
  expect(thumbnail.ready).toBe(true);
}, 30000);
```

* A promise that nobody awaits is the most common form. The lint rule
  `@typescript-eslint/no-floating-promises` finds it, also `expect(...).resolves`
  without `await`.
* If there is no promise to wait for, poll: Vitest `await expect.poll(() =>
  value).toBe(5)` or `vi.waitFor(...)`, Testing Library `await waitFor(...)` or
  `findBy...`.
* Code that waits for time to pass (debounce, retry with a pause) needs fake
  timers, not real time.

## Fixed port and shared file

Test files run at the same time in different workers, so these meet each other.

Before:

<!-- snippet: examples/javascript/flaky/shared.test.cjs port -->
```js
test("server starts", async () => {
  const server = await shop.serve(18766);
  await new Promise((resolve) => setTimeout(resolve, 400)); // stands for a few real requests
  expect(server.address().port).toBe(18766);
  server.close();
});
```

<!-- snippet: examples/javascript/flaky/shared.test.cjs file -->
```js
test("export writes every order", async () => {
  const file = path.join(os.tmpdir(), "orders-export-js.csv");
  await shop.exportOrders(file, Array(40).keys());
  expect(fs.readFileSync(file, "utf8").trim().split("\n")).toHaveLength(40);
  fs.unlinkSync(file);
});
```

After:

<!-- snippet: examples/javascript/fixed/shared.test.cjs port -->
```js
test("server starts", async () => {
  const server = await shop.serve(0); // the system picks a free port
  await new Promise((resolve) => setTimeout(resolve, 400));
  expect(server.address().port).toBeGreaterThan(0);
  server.close();
});
```

<!-- snippet: examples/javascript/fixed/shared.test.cjs file -->
```js
test("export writes every order", async () => {
  const folder = fs.mkdtempSync(path.join(os.tmpdir(), "orders-")); // new for every run
  try {
    const file = path.join(folder, "orders-export.csv");
    await shop.exportOrders(file, Array(40).keys());
    expect(fs.readFileSync(file, "utf8").trim().split("\n")).toHaveLength(40);
  } finally {
    fs.rmSync(folder, { recursive: true });
  }
});
```

For one database per worker use `process.env.JEST_WORKER_ID` or
`process.env.VITEST_POOL_ID` in its name.

## Network

Before:

<!-- snippet: examples/javascript/flaky/network.test.cjs network -->
```js
test("exchange rate service answers", async () => {
  const answer = await fetch("http://example.com");
  expect(answer.status).toBe(200);
}, 15000);
```

After:

<!-- snippet: examples/javascript/fixed/network.test.cjs network -->
```js
let service;
beforeEach(async () => {
  service = http.createServer((request, response) => response.end("{}")); // local stand in
  await new Promise((resolve) => service.listen(0, "127.0.0.1", resolve));
});
afterEach(() => {
  service.closeAllConnections();
  service.close();
});

test("exchange rate service answers", async () => {
  const answer = await fetch(`http://127.0.0.1:${service.address().port}`);
  expect(answer.status).toBe(200);
});
```

Mock Service Worker (`msw`) does the same with less code, and its option
`onUnhandledRequest: "error"` reports every call you forgot.
