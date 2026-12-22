const shop = require("./shop.cjs");

// region random
test("total of an order", () => {
  const quantity = shop.randomQuantity();
  expect(shop.total(quantity)).toBe(quantity * 10);
});
// endregion

// region timezone
test("receipt date", () => {
  const lateEvening = Date.parse("2026-06-01T23:30:00Z");
  expect(shop.receiptDate(lateEvening)).toBe("2026-06-01");
});
// endregion

// region date
test("renewal keeps the month", () => {
  const today = new Date();
  expect(shop.renewal(today).slice(5, 7)).toBe(today.toISOString().slice(5, 7));
});
// endregion
