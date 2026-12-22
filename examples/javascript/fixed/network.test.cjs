const http = require("node:http");

// region network
let service;
beforeEach(async () => {
  service = http.createServer((request, response) => response.end("{}")); // local stand in
  await new Promise((resolve) => service.listen(0, "127.0.0.1", resolve));
});
afterEach(() => {
  service.closeAllConnections();
  service.close();
});

test("exchange rate service answers", async () => {
  const answer = await fetch(`http://127.0.0.1:${service.address().port}`);
  expect(answer.status).toBe(200);
});
// endregion
