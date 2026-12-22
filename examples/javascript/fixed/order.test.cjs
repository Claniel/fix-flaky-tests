const shop = require("./shop.cjs");

// region polluter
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
// endregion

// region helper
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
// endregion
