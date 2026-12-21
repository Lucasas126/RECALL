const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");
const vm = require("node:vm");

// the save bar's change detection (a pure helper of app.js, loaded without the DOM)
const source = readFileSync(path.join(__dirname, "..", "..", "..", "src", "web", "static", "app.js"), "utf8");
const code = source.match(/\/\/ The dream schedule picker[\s\S]*?\/\/ ---- end settings helpers/)[0];
const context = vm.createContext({});
vm.runInContext(`${code}
this.api = { savebarChanges, dreamChangedFields, savebarCount };`, context);
const changes = (snapshot, current) => Array.from(context.api.savebarChanges(snapshot, current));

test("nothing is dirty without a snapshot or while the text matches", () => {
  assert.deepEqual(changes(null, { soul: "a" }), []);
  assert.deepEqual(changes({ soul: "a", memory: "b", user: "c", dream: "{}" }, { soul: "a", memory: "b", user: "c", dream: "{}" }), []);
});

test("every edited item is listed once, in a fixed order", () => {
  const snapshot = { soul: "a", memory: "b", user: "c", dream: "{}" };
  assert.deepEqual(changes(snapshot, { soul: "a2", memory: "b", user: "c2", dream: "{\"x\":1}" }), ["soul", "user", "dream"]);
});

test("an item that was never loaded is ignored, and reverting an edit clears it", () => {
  assert.deepEqual(changes({ soul: "a", memory: null, user: null, dream: null }, { soul: "a", memory: "x", user: "", dream: "{}" }), []);
  assert.deepEqual(changes({ soul: "a" }, { soul: "ab" }), ["soul"]);
  assert.deepEqual(changes({ soul: "a" }, { soul: "a" }), []);
});

const dream = (fields) => JSON.stringify({ dream: { every_hours: null, daily_at: null, cron: null, model: null, max_tokens: 0, tools: ["web"], notify_telegram: false, ...fields } });

test("dream edits are counted per field, the schedule keys as one field", () => {
  const base = dream({});
  assert.deepEqual(Array.from(context.api.dreamChangedFields(base, base)), []);
  assert.deepEqual(Array.from(context.api.dreamChangedFields(base, dream({ model: "m", max_tokens: 5, notify_telegram: true }))), ["model", "max_tokens", "notify_telegram"]);
  assert.deepEqual(Array.from(context.api.dreamChangedFields(dream({ every_hours: 6 }), dream({ cron: "0 8 * * 1" }))), ["schedule"]);
  assert.deepEqual(Array.from(context.api.dreamChangedFields(base, dream({ tools: ["web", "folders"] }))), ["tools"]);
  assert.deepEqual(Array.from(context.api.dreamChangedFields("nope", base)), []);
});

test("the total is one per changed file plus one per changed dream field", () => {
  const snapshot = { soul: "a", memory: "b", user: "c", dream: dream({}) };
  assert.equal(context.api.savebarCount(snapshot, { ...snapshot }), 0);
  assert.equal(context.api.savebarCount(snapshot, { ...snapshot, soul: "a2", user: "c2" }), 2);
  assert.equal(context.api.savebarCount(snapshot, { ...snapshot, soul: "x", dream: dream({ model: "m", max_tokens: 9, cron: "0 1 * * *" }) }), 4);
  assert.equal(context.api.savebarCount(snapshot, { ...snapshot, dream: dream({}) }), 0);
});
