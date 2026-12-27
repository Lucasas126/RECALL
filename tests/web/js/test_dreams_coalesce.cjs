"use strict";
// Concurrent refreshDreams calls share one /api/dreams request; the newest digest is fetched once after it lands.
const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");
const vm = require("node:vm");

const source = readFileSync(path.join(__dirname, "..", "..", "..", "src", "web", "static", "app.js"), "utf8");
const code = source.match(/function parseDreams[\s\S]*?(?=\n\/\/ the address of a dream session)/)[0];

function load() {
  const calls = [];
  const rendered = [];
  const context = vm.createContext({
    state: { session: 1 }, POLL_TIMEOUT_MS: 1000, console: { error() {} },
    AbortSignal: { timeout: () => undefined },
    api: (url) => new Promise((resolve, reject) => calls.push({ url, resolve, reject })),
    renderRunningDreams: (items) => rendered.push(items),
  });
  vm.runInContext(`let dreamItems = [];\n${code}\nthis.refresh = refreshDreams; this.seen = () => dreamsRevSeen;`, context);
  return { context, calls, rendered };
}
const item = (id) => [{ agent_id: id }];
const tick = () => new Promise((resolve) => setImmediate(resolve));

test("concurrent calls with the same digest make one request", async () => {
  const { context, calls, rendered } = load();
  const all = Promise.all([context.refresh("a"), context.refresh("a"), context.refresh("a")]);
  assert.equal(calls.length, 1);
  calls[0].resolve(item("x"));
  await all;
  assert.equal(calls.length, 1);
  assert.equal(rendered.length, 1);
  assert.equal(context.seen(), "a");
});

test("a newer digest seen during the flight is fetched once afterwards", async () => {
  const { context, calls, rendered } = load();
  const all = Promise.all([context.refresh("a"), context.refresh("b"), context.refresh("c")]);
  calls[0].resolve(item("old"));
  await tick();
  assert.equal(calls.length, 2, "one follow-up for the latest digest");
  calls[1].resolve(item("new"));
  await all;
  assert.equal(calls.length, 2);
  assert.equal(rendered.length, 2);
  assert.equal(context.seen(), "c");
});

test("a failed request is not retried in a loop and the next call asks again", async () => {
  const { context, calls } = load();
  const first = context.refresh("a");
  calls[0].reject(new Error("timeout"));
  await first;
  assert.equal(calls.length, 1);
  assert.equal(context.seen(), null);
  const second = context.refresh("a");
  assert.equal(calls.length, 2);
  calls[1].resolve([]);
  await second;
});

test("a response that lands after the session changed is not drawn", async () => {
  const { context, calls, rendered } = load();
  const old = context.refresh("a");
  context.state.session = 2;
  const fresh = context.refresh("a");
  assert.equal(calls.length, 2, "another session does not share the flight");
  calls[0].resolve(item("user-a"));
  await old;
  assert.equal(rendered.length, 0);
  calls[1].resolve(item("user-b"));
  await fresh;
  assert.equal(rendered.length, 1);
  assert.deepEqual(JSON.parse(JSON.stringify(rendered[0])), item("user-b"));
});

test("a call with the digest already drawn still queues a refetch while another digest is in flight", async () => {
  const { context, calls, rendered } = load();
  const first = context.refresh("a");
  calls[0].resolve(item("a"));
  await first;
  const flight = context.refresh("b");       // the list moved on to "b"
  const back = context.refresh("a");         // and a poll saw "a" again while "b" is being fetched
  assert.equal(calls.length, 2);
  calls[1].resolve(item("b"));
  await tick();
  assert.equal(calls.length, 3, "the digest of the last call is fetched, not skipped as 'already seen'");
  calls[2].resolve(item("a"));
  await Promise.all([flight, back]);
  assert.equal(context.seen(), "a");
  assert.equal(rendered.length, 3);
});

test("a login reset clears the digest, the wanted one and the indicator", async () => {
  const { context, rendered } = load();
  const reset = source.match(/  dreamsRevSeen = null;[^\n]*\n  dreamsWanted = null;\n  renderRunningDreams\(\[\]\);/);
  assert.ok(reset, "resetStreams clears the dream indicator state");
  assert.ok(/function resetStreams\(\) \{[\s\S]*?dreamsRevSeen = null;[\s\S]*?\n\}\n/.test(source), "inside resetStreams");
  const first = context.refresh("a");
  vm.runInContext("dreamsRevSeen = 'a';", context);
  vm.runInContext(reset[0], context);
  assert.equal(context.seen(), null);
  assert.deepEqual(JSON.parse(JSON.stringify(rendered.at(-1))), []);
  void first;
});
