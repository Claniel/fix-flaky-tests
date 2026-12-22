const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const shop = require("./shop.cjs");

// region port
test("server starts", async () => {
  const server = await shop.serve(0); // the system picks a free port
  await new Promise((resolve) => setTimeout(resolve, 400));
  expect(server.address().port).toBeGreaterThan(0);
  server.close();
});
// endregion

// region file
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
// endregion
