const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");
const vm = require("node:vm");

// the pure helpers of the footer's running-dream indicator (loaded without the DOM)
const source = readFileSync(path.join(__dirname, "..", "..", "..", "src", "web", "static", "app.js"), "utf8");
const code = source.match(/function parseRunningDreams[\s\S]*?\nlet runningDreamsKey/)[0].replace(/\nlet runningDreamsKey$/, "");
const context = vm.createContext({});
vm.runInContext(`${code}\nthis.api = { parseRunningDreams, dreamSessionHash };`, context);
const plain = (value) => JSON.parse(JSON.stringify(value));

test("the header is parsed and malformed items are dropped", () => {
  const item = { agent_id: "atlas", agent_name: "Atlas", avatar: null, session_id: "s1", cancelling: false };
  assert.deepEqual(plain(context.api.parseRunningDreams(JSON.stringify([item, { agent_id: 3 }, null]))), [item]);
  assert.deepEqual(plain(context.api.parseRunningDreams("[]")), []);
  assert.deepEqual(plain(context.api.parseRunningDreams("not json")), []);
  assert.deepEqual(plain(context.api.parseRunningDreams('{"a":1}')), []);
});

test("the session link addresses the agent's dream", () => {
  assert.equal(context.api.dreamSessionHash({ agent_id: "atlas", session_id: "2026-12-17_0400" }), "#agents/atlas/dreams/2026-12-17_0400");
});
