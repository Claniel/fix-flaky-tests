// region network
test("exchange rate service answers", async () => {
  const answer = await fetch("http://example.com");
  expect(answer.status).toBe(200);
}, 15000);
// endregion
