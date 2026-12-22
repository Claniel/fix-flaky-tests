import { defineConfig } from "@playwright/test";

// A free port for every start, so that two copies of this suite never meet.
// The workers read the config again and get the value of the main process.
process.env.SHOP_PORT ??= String(20000 + Math.floor(Math.random() * 12000));
const url = `http://127.0.0.1:${process.env.SHOP_PORT}/`;

export default defineConfig({
  fullyParallel: true,
  workers: 3,
  use: { baseURL: url },
  webServer: { command: `node ../shop-server.cjs ${process.env.SHOP_PORT}`, url, reuseExistingServer: false },
});
