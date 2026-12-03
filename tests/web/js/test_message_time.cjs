const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");
const vm = require("node:vm");

const source = readFileSync(path.join(__dirname, "..", "..", "..", "src", "web", "static", "app.js"), "utf8");
const grab = (name) => source.match(new RegExp(`function ${name}\\([\\s\\S]*?\\n}\\n`))[0];
const api = vm.runInNewContext(`${grab("pad")}${grab("formatDate")}${grab("formatMessageTime")}({ formatMessageTime })`);

test("same day shows HH:MM", () => {
  const now = new Date(2026, 11, 3, 18, 0);
  assert.equal(api.formatMessageTime(new Date(2026, 11, 3, 9, 5).toISOString(), now), "09:05");
});

test("another day shows date and time", () => {
  const now = new Date(2026, 11, 3, 18, 0);
  assert.equal(api.formatMessageTime(new Date(2026, 11, 2, 23, 59).toISOString(), now), "2026-12-02 23:59");
});

test("missing or invalid time shows nothing", () => {
  assert.equal(api.formatMessageTime(undefined), "");
  assert.equal(api.formatMessageTime("nope"), "");
});
