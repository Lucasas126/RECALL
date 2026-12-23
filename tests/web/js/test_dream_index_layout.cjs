const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");
const vm = require("node:vm");

// the dream index shares one media query listener and one resize observer across redraws
const source = readFileSync(path.join(__dirname, "..", "..", "..", "src", "web", "static", "app.js"), "utf8");
const start = source.indexOf("const dreamIndexLayout = {");
const code = source.slice(start, source.indexOf("\n};\n", start) + 4);

function load() {
  const log = { queries: 0, listeners: [], observers: [] };
  class FakeObserver {
    constructor(callback) { this.callback = callback; this.watched = new Set(); log.observers.push(this); }
    observe(node) { this.watched.add(node); }
    disconnect() { this.watched.clear(); }
  }
  const query = { matches: true, addEventListener: (type, fn) => log.listeners.push([type, fn]) };
  const context = vm.createContext({ globalThis: { matchMedia: () => { log.queries += 1; return query; } }, ResizeObserver: FakeObserver });
  vm.runInContext(`${code}\nthis.layout = dreamIndexLayout;`, context);
  return { layout: context.layout, log };
}

test("redraws reuse one media query and one change listener, driving the latest sync", () => {
  const { layout, log } = load();
  let first = 0, second = 0;
  for (const sync of [() => { first += 1; }, () => { second += 1; }]) {
    layout.wide();
    layout.onWideChange(sync);
  }
  assert.equal(log.queries, 1);
  assert.equal(log.listeners.length, 1);
  log.listeners[0][1]();
  assert.deepEqual([first, second], [0, 1]);
});

test("redraws reuse one resize observer and watch only the latest scroller", () => {
  const { layout, log } = load();
  const calls = [];
  const a = {}, b = {};
  layout.observe(a, () => calls.push("a"));
  layout.observe(b, () => calls.push("b"));
  assert.equal(log.observers.length, 1);
  assert.deepEqual([...log.observers[0].watched], [b]);
  log.observers[0].callback();
  assert.deepEqual(calls, ["b"]);
});
