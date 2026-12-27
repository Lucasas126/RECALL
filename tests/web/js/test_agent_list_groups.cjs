const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");
const vm = require("node:vm");

// the remembered folded groups of the agents list (small helpers next to renderAgentList), loaded without the DOM
const source = readFileSync(path.join(__dirname, "..", "..", "..", "src", "web", "static", "app.js"), "utf8");
const code = source.match(/const AGENT_GROUPS_KEY[\s\S]*?function renderAgentList/)[0].replace(/function renderAgentList$/, "");
const context = vm.createContext({});
vm.runInContext(`${code}\nthis.api = { AGENT_GROUPS_KEY, readCollapsedGroups, writeCollapsedGroups };`, context);
const api = context.api;
const plain = (value) => JSON.parse(JSON.stringify(value));
const store = (initial) => { const data = new Map(initial === undefined ? [] : [["collapsedAgentGroups", initial]]); return { getItem: (k) => data.get(k) ?? null, setItem: (k, v) => data.set(k, v), data }; };

test("nothing stored means every group is open", () => {
  assert.deepEqual(plain(api.readCollapsedGroups(store())), []);
});

test("a stored list comes back; junk and non-string entries are ignored", () => {
  assert.deepEqual(plain(api.readCollapsedGroups(store('["shared","hidden"]'))), ["shared", "hidden"]);
  assert.deepEqual(plain(api.readCollapsedGroups(store('["shared",3,null]'))), ["shared"]);
  assert.deepEqual(plain(api.readCollapsedGroups(store("not json"))), []);
  assert.deepEqual(plain(api.readCollapsedGroups(store('{"a":1}'))), []);
});

test("writing keeps the list and a storage that refuses is tolerated", () => {
  const s = store();
  api.writeCollapsedGroups(s, ["agents"]);
  assert.equal(s.data.get("collapsedAgentGroups"), '["agents"]');
  assert.doesNotThrow(() => api.writeCollapsedGroups({ setItem() { throw new Error("denied"); } }, ["x"]));
});
