const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");
const vm = require("node:vm");

const source = readFileSync(path.join(__dirname, "..", "..", "..", "src", "web", "static", "app.js"), "utf8");
function groupErrorTurns() {
  const code = source.match(/function groupErrorTurns\([\s\S]*?\r?\n\}\r?\n/)[0];
  const context = vm.createContext({});
  vm.runInContext(`${code}\nthis.groupErrorTurns = groupErrorTurns;`, context);
  return context.groupErrorTurns;
}

const turn = (code, message, id, extra = {}) => ({ role: "error", error: { code, message }, error_id: id, ...extra });

test("repeats of one code collapse into a single group with a count", () => {
  const groups = groupErrorTurns()([turn("rate_limited", "a", "1"), turn("rate_limited", "a", "2"), turn(null, "boom", "3")]);
  assert.equal(groups.length, 2);
  assert.equal(groups[0].count, 2);
  assert.deepEqual([...groups[0].ids], ["1", "2"]);
  assert.equal(groups[1].count, 1);
});

test("dismissed errors and other roles are left out", () => {
  const groups = groupErrorTurns()([turn("x", "m", "1", { dismissed: true }), { role: "user", content: "hi" }, turn("x", "m", "2")]);
  assert.equal(groups.length, 1);
  assert.deepEqual([...groups[0].ids], ["2"]);
});

test("errors with no code are grouped by their text", () => {
  const groups = groupErrorTurns()([turn(null, "a", "1"), turn(null, "b", "2"), turn(null, "a", "3")]);
  assert.deepEqual([...groups.map((g) => g.count)], [2, 1]);
});
