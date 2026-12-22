// Preload for Node.js test runners (Jest, Vitest, Playwright), used by the
// fix-flaky-tests scripts.
//   FLAKY_PROBE_RANDOM   seed: Math.random() gives the same numbers in every run
//   FLAKY_PROBE_ONLY_IF  name of a variable that only the processes with tests have.
//                        Vite itself needs real random names for its temporary files.
//   FLAKY_PROBE_OFFLINE  refuse every connection that leaves this machine
"use strict";

const only = process.env.FLAKY_PROBE_ONLY_IF;
if (process.env.FLAKY_PROBE_RANDOM && (!only || process.env[only])) {
  let state = (Number(process.env.FLAKY_PROBE_RANDOM) * 2654435769) >>> 0;
  Math.random = () => {                       // mulberry32
    state = (state + 0x6d2b79f5) >>> 0;
    let t = state;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

if (process.env.FLAKY_PROBE_OFFLINE && !globalThis.__flakyProbeOffline) {
  globalThis.__flakyProbeOffline = true;
  const net = process.getBuiltinModule ? process.getBuiltinModule("node:net") : require("node:net");
  const connect = net.Socket.prototype.connect;
  const isLocal = (host) => !host || host === "localhost" || host === "::1" || /^127\./.test(host);
  net.Socket.prototype.connect = function (...args) {
    const first = Array.isArray(args[0]) ? args[0][0] : args[0];
    const host = first && typeof first === "object" ? (first.path ? "" : first.host) : typeof args[1] === "string" ? args[1] : "";
    if (isLocal(host)) return connect.apply(this, args);
    const error = Object.assign(new Error(`connect ENETUNREACH ${host} (cut by flaky_probe)`), { code: "ENETUNREACH" });
    process.nextTick(() => this.destroy(error));
    return this;
  };
}
