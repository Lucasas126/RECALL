const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");
const vm = require("node:vm");

const source = readFileSync(path.join(__dirname, "..", "..", "..", "src", "web", "static", "app.js"), "utf8");
const code = source.match(/function formatChatTime\([\s\S]*?\r?\n\}\r?\n/)[0];
const context = vm.createContext({});
vm.runInContext(code, context);
const format = (...args) => context.formatChatTime(...args);

test("today shows the clock only", () => {
  const now = new Date(2026, 11, 3, 15, 0);
  assert.equal(format(new Date(2026, 11, 3, 9, 5).toISOString(), now), "09:05");
});
test("another day shows date and clock", () => {
  const now = new Date(2026, 11, 3, 15, 0);
  assert.equal(format(new Date(2026, 10, 2, 23, 59).toISOString(), now), "2026-11-02 23:59");
});
test("invalid time is empty", () => {
  assert.equal(format("nope"), "");
  assert.equal(format(null), "");
});
