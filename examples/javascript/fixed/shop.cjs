// A tiny shop, just enough code to have something to test.
const fs = require("node:fs");
const http = require("node:http");
const { spawn } = require("node:child_process");

const settings = { discount: 10 };
const accounts = new Map();

const price = (amount) => (amount * (100 - settings.discount)) / 100;

function register(name) {
  accounts.set(name, { name, orders: [] });
  return accounts.get(name);
}

// Six or more pieces get ten percent off.
const total = (quantity, unitPrice = 10) => (quantity >= 6 ? quantity * unitPrice * 0.9 : quantity * unitPrice);

const randomQuantity = () => 1 + Math.floor(Math.random() * 10);

// region timezone
const receiptDate = (ms) => new Date(ms).toISOString().slice(0, 10); // always UTC
// endregion
const receiptDateUtc = (ms) => new Date(ms).toISOString().slice(0, 10);

// region date
// Same day next year. The leap day becomes the last day of February.
function renewal(day) {
  const next = new Date(day);
  next.setUTCFullYear(day.getUTCFullYear() + 1);
  if (next.getUTCMonth() !== day.getUTCMonth()) next.setUTCDate(0);
  return next.toISOString().slice(0, 10);
}
// endregion

// Makes a picture in another process, which needs about 100 ms of CPU time.
function makeThumbnail() {
  const code = "while (process.cpuUsage().user + process.cpuUsage().system < 100000) {} process.stdout.write('ready')";
  const child = spawn(process.execPath, ["-e", code]);
  const thumbnail = { ready: false };
  thumbnail.done = new Promise((resolve, reject) => {
    child.on("error", reject);
    child.stdout.on("data", () => { thumbnail.ready = true; });
    child.on("close", () => resolve(thumbnail));
  });
  return thumbnail;
}

async function exportOrders(path, orders) {
  const file = await fs.promises.open(path, "w");
  for (const order of orders) {
    await file.write(`${order}\n`);
    await new Promise((r) => setTimeout(r, 10));
  }
  await file.close();
}

function serve(port) {
  const server = http.createServer((req, res) => res.end("ok"));
  return new Promise((resolve, reject) => {
    server.on("error", reject);
    server.listen(port, "127.0.0.1", () => resolve(server));
  });
}

module.exports = {
  settings, accounts, price, register, total, randomQuantity, receiptDate, receiptDateUtc, renewal, makeThumbnail,
  exportOrders, serve,
};
