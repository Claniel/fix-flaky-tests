const shop = require("./shop.cjs");

// region polluter
test("admin can raise the discount", () => {
  shop.settings.discount = 50;
  expect(shop.price(100)).toBe(50);
});

test("default discount", () => {
  expect(shop.price(100)).toBe(90);
});
// endregion

// region helper
describe("accounts", () => {
  test("register", () => {
    expect(shop.register("ana").name).toBe("ana");
  });

  test("new account has no orders", () => {
    expect(shop.accounts.get("ana").orders).toEqual([]);
  });
});
// endregion
