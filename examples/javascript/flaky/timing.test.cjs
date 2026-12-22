const shop = require("./shop.cjs");

// region timing
test("thumbnail is ready", async () => {
  const thumbnail = shop.makeThumbnail();
  await new Promise((resolve) => setTimeout(resolve, 250));
  expect(thumbnail.ready).toBe(true);
});
// endregion
