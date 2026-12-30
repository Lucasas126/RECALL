// Routing of src/web/sw.js: versioned shell assets cache-first, the page network-first, everything else untouched.
const test = require("node:test");
const assert = require("node:assert");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const source = fs.readFileSync(path.join(__dirname, "../../../src/web/sw.js"), "utf8").replace("__RECALL_VERSION__", "1.2.3-abc");
const listeners = {};
const sandbox = {
  self: { location: { origin: "http://x" }, addEventListener: (name, fn) => { listeners[name] = fn; } },
  caches: {}, URL, Request: class { constructor(u, o) { this.url = u; this.opts = o; } }, Response, fetch: () => {},
};
vm.createContext(sandbox);
vm.runInContext(source + "\nthis.routeFor = routeFor; this.versioned = versioned; this.SHELL = SHELL;", sandbox);

const req = (p, extra = {}) => ({ method: "GET", mode: "no-cors", headers: new Map(), ...extra });
const route = (p, extra) => sandbox.routeFor(req(p, extra), new URL(p, "http://x"));

test("current versioned shell asset is cache-first", () => {
  assert.equal(route("/static/app.js?v=1.2.3-abc"), "asset");
  assert.equal(route("/static/fonts/inter.woff2?v=1.2.3-abc"), "asset");
});
test("old or missing version goes to the network (an older page keeps working)", () => {
  assert.equal(route("/static/app.js?v=0.9"), "network");
  assert.equal(route("/static/app.js"), "network");
});
test("navigation to / is network-first", () => {
  assert.equal(route("/", { mode: "navigate" }), "page");
});
test("API, uploads, media, writes and Range are never handled", () => {
  assert.equal(route("/api/me?v=1.2.3-abc"), "network");
  assert.equal(route("/static/uploads/a.png?v=1.2.3-abc"), "network");
  assert.equal(route("/static/media/a.mp3?v=1.2.3-abc"), "network");
  assert.equal(route("/static/app.js?v=1.2.3-abc", { method: "POST" }), "network");
  assert.equal(route("/static/app.js?v=1.2.3-abc", { headers: { get: () => null, has: (h) => h === "range" } }), "network");
});
test("precache lists only versioned static paths", () => {
  for (const p of sandbox.SHELL) assert.ok(p === "/" || p.startsWith("/static/"), p);
  assert.equal(sandbox.versioned("/static/app.js"), "/static/app.js?v=1.2.3-abc");
});

test("every script and stylesheet the page loads is in the precache list", () => {
  const html = fs.readFileSync(path.join(__dirname, "../../../src/web/static/index.html"), "utf8");
  const used = [...html.matchAll(/<script[^>]*\ssrc="(\/static\/[^"?]+)/g)].map((m) => m[1]);
  used.push(...[...html.matchAll(/<link[^>]*rel="stylesheet"[^>]*href="(\/static\/[^"?]+)/g)].map((m) => m[1]));
  assert.ok(used.includes("/static/dashboard.js"));
  for (const p of used) assert.ok(sandbox.SHELL.includes(p), `${p} is missing from SHELL`);
});
