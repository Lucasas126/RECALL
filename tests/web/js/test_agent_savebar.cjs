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
this.api = { savebarChanges };`, context);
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
