const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const shop = require("./shop.cjs");

// region port
test("server starts", async () => {
  const server = await shop.serve(18766);
  await new Promise((resolve) => setTimeout(resolve, 400)); // stands for a few real requests
  expect(server.address().port).toBe(18766);
  server.close();
});
// endregion

// region file
test("export writes every order", async () => {
  const file = path.join(os.tmpdir(), "orders-export-js.csv");
  await shop.exportOrders(file, Array(40).keys());
  expect(fs.readFileSync(file, "utf8").trim().split("\n")).toHaveLength(40);
  fs.unlinkSync(file);
});
// endregion
