// Tests that look suspicious but are fine. The scripts must leave them alone.
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const shop = require("./shop.cjs");

test("uses random data but any value is fine", () => {
  const quantity = 1 + Math.floor(Math.random() * 5);
  expect(shop.total(quantity)).toBe(quantity * 10);
});

test("uses UTC", () => {
  expect(shop.receiptDateUtc(Date.parse("2026-06-01T23:30:00Z"))).toBe("2026-06-01");
});

test("fixed date", () => {
  expect(shop.renewal(new Date("2026-03-01T00:00:00Z"))).toBe("2027-03-01");
});

test("waits for the process", async () => {
  const thumbnail = await shop.makeThumbnail().done;
  expect(thumbnail.ready).toBe(true);
}, 20000);

test("free port and loopback", async () => {
  const server = await shop.serve(0);
  const answer = await fetch(`http://127.0.0.1:${server.address().port}`);
  expect(await answer.text()).toBe("ok");
  server.closeAllConnections();
  server.close();
});

test("temporary folder", async () => {
  const folder = fs.mkdtempSync(path.join(os.tmpdir(), "orders-"));
  await shop.exportOrders(path.join(folder, "orders.csv"), [1, 2, 3]);
  expect(fs.readFileSync(path.join(folder, "orders.csv"), "utf8")).toBe("1\n2\n3\n");
  fs.rmSync(folder, { recursive: true });
});

test("random file name", async () => {
  const file = path.join(os.tmpdir(), `orders-${Math.random().toString(36).slice(2)}.csv`);
  await shop.exportOrders(file, Array(40).keys());
  expect(fs.readFileSync(file, "utf8").trim().split("\n")).toHaveLength(40);
  fs.rmSync(file);
});
