const shop = require("./shop.cjs");

// region random
test("total of an order", () => {
  expect(shop.total(1)).toBe(10);
  expect(shop.total(5)).toBe(50);
  expect(shop.total(6)).toBe(54); // the discount starts here
  expect(shop.total(10)).toBe(90);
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
  expect(shop.renewal(new Date("2026-06-01T12:00:00Z"))).toBe("2027-06-01");
  expect(shop.renewal(new Date("2028-02-29T12:00:00Z"))).toBe("2029-02-28"); // leap day
});
// endregion
