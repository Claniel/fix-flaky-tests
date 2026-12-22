const shop = require("./shop.cjs");

// region timing
test("thumbnail is ready", async () => {
  const thumbnail = shop.makeThumbnail();
  await thumbnail.done; // resolves when the work is finished
  expect(thumbnail.ready).toBe(true);
}, 30000);
// endregion
