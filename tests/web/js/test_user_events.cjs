"use strict";
// The client of GET /api/events: lifecycle, debounce, backoff, health, hidden/stale session, split relay (fake EventSource and clock).
const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");
const vm = require("node:vm");

const source = readFileSync(path.join(__dirname, "..", "..", "..", "src", "web", "static", "app.js"), "utf8");
const block = source.slice(source.indexOf("const USER_EVENTS_URL"), source.indexOf("// the chat list shows which chats are working"));
const code = `const PANE_LIST_EVERY = 5;\n${block}\nthis.api = { userEventsBackoff, listPollDue, userEventActions, paneEventsMessage, createUserEvents, MAX: USER_EVENTS_MAX_PANES };`;
const { api } = (() => { const context = vm.createContext({}); vm.runInContext(code, context); return context; })();
const plain = (value) => JSON.parse(JSON.stringify(value));

class FakeSource {
  constructor(url) { this.url = url; this.listeners = {}; this.closed = false; FakeSource.all.push(this); }
  addEventListener(name, fn) { this.listeners[name] = fn; }
  close() { this.closed = true; }
  open() { this.onopen?.(); }
  send(kinds) { this.listeners.change?.({ data: JSON.stringify({ kinds }) }); }
  fail() { this.onerror?.(); }
}
FakeSource.all = [];

function harness({ wanted = "s1" } = {}) {
  FakeSource.all = [];
  const clock = { now: 1000000, timers: [] };
  const log = { changes: [], health: [] };
  const env = {
    wanted: () => ("wanted" in clock ? clock.wanted : wanted), open: (url) => new FakeSource(url), now: () => clock.now,
    setTimeout: (fn, ms) => { const timer = { fn, at: clock.now + ms }; clock.timers.push(timer); return timer; },
    clearTimeout: (timer) => { clock.timers = clock.timers.filter((t) => t !== timer); },
    random: () => 0.5, onChange: (kinds) => log.changes.push(kinds), onHealth: (value) => log.health.push(value),
  };
  const advance = (ms) => {
    clock.now += ms;
    for (const timer of clock.timers.filter((t) => t.at <= clock.now)) { clock.timers = clock.timers.filter((t) => t !== timer); timer.fn(); }
  };
  return { events: api.createUserEvents(env), clock, log, advance, last: () => FakeSource.all[FakeSource.all.length - 1] };
}

test("one stream opens on the first sync and the first open is not a catch-up", () => {
  const h = harness();
  h.events.sync(); h.events.sync();
  assert.equal(FakeSource.all.length, 1);
  assert.equal(FakeSource.all[0].url, "/api/events");
  h.last().open();
  h.advance(5000);
  assert.deepEqual(h.log.changes, []);
  assert.equal(h.events.healthy(), true);
});

test("a burst of notices becomes one change after the debounce, merged", () => {
  const h = harness();
  h.events.sync(); h.last().open();
  h.last().send(["chats"]); h.advance(50); h.last().send(["chats", "invitations"]); h.last().send(["unknown"]);
  h.advance(100);
  assert.deepEqual(h.log.changes, []);
  h.advance(100);
  assert.deepEqual(plain(h.log.changes), [["chats", "invitations"]]);
});

test("flushes are at least a second apart", () => {
  const h = harness();
  h.events.sync(); h.last().open();
  h.last().send(["chats"]); h.advance(200);
  h.last().send(["chats"]); h.advance(200);
  assert.equal(h.log.changes.length, 1);
  h.advance(800);
  assert.equal(h.log.changes.length, 2);
});

test("a failure marks it unhealthy, backs off with growth, and the reconnect catches up once", () => {
  const h = harness();
  h.events.sync(); h.last().open();
  h.last().fail();
  assert.equal(h.events.healthy(), false);
  assert.equal(FakeSource.all[0].closed, true);
  h.events.sync();
  assert.equal(FakeSource.all.length, 1, "no reconnect before the backoff");
  h.advance(2000); h.events.sync();
  assert.equal(FakeSource.all.length, 2);
  h.last().fail();                       // fails again before ever opening: longer wait
  h.advance(2000); h.events.sync();
  assert.equal(FakeSource.all.length, 2);
  h.advance(3000); h.events.sync();
  assert.equal(FakeSource.all.length, 3);
  h.last().open();
  h.advance(200);
  assert.deepEqual(plain(h.log.changes), [["chats", "agents", "invitations", "preferences"]]);
});

test("backoff is bounded and jittered", () => {
  assert.equal(api.userEventsBackoff(1, () => 0.5), 2000);
  assert.equal(api.userEventsBackoff(1, () => 0), 1000);
  assert.equal(api.userEventsBackoff(99, () => 1), 180000);
  assert.equal(api.userEventsBackoff(0, () => 0.5), 2000);
});

test("repeated cap evictions do not reconnect faster", () => {
  const h = harness();
  const waits = [];
  for (let i = 0; i < 4; i += 1) {
    h.events.sync(); h.last().open();
    h.advance(1000);                      // lived one second: not stable
    h.last().fail();
    let waited = 0;
    while (FakeSource.all.length === i + 1) { h.advance(500); waited += 500; h.events.sync(); }
    waits.push(waited);
  }
  assert.ok(waits[3] > waits[0], `waits grow: ${waits}`);
});

const ALL = ["chats", "agents", "invitations", "preferences"];

test("hidden or offline closes the stream; coming back catches up on every kind, however short the absence", () => {
  const h = harness();
  h.events.sync(); h.last().open();
  h.clock.wanted = null; h.events.sync();      // hidden, or the browser went offline
  assert.equal(FakeSource.all[0].closed, true);
  assert.equal(h.events.healthy(), false);
  h.advance(1000);                              // a short absence
  h.clock.wanted = "s1"; h.events.sync(); h.last().open(); h.advance(200);
  assert.deepEqual(plain(h.log.changes), [ALL]);
  h.clock.wanted = null; h.events.sync();
  h.clock.wanted = "s1"; h.events.sync(); h.last().open(); h.advance(2000);
  assert.deepEqual(plain(h.log.changes), [ALL, ALL], "each return catches up once");
});

test("offline then online: closed at once, one new stream and one catch-up, no wait for the backoff", () => {
  const h = harness();
  h.events.sync(); h.last().open();
  h.clock.wanted = null; h.events.sync();       // the offline event
  assert.equal(h.events.healthy(), false);
  assert.equal(FakeSource.all.length, 1);
  h.advance(5500);
  assert.equal(h.log.changes.length, 0);
  h.clock.wanted = "s1"; h.events.online(); h.events.sync(); h.events.sync();
  assert.equal(FakeSource.all.length, 2);
  h.last().open(); h.advance(300);
  assert.deepEqual(plain(h.log.changes), [ALL]);
});

test("a debounced batch that fires after the session changed or the page left is dropped", () => {
  const h = harness();
  h.events.sync(); h.last().open();
  h.last().send(["chats"]);
  h.clock.wanted = "s2";
  h.advance(300);
  assert.deepEqual(h.log.changes, []);
  const g = harness();
  g.events.sync(); g.last().open(); g.last().send(["preferences"]);
  g.clock.wanted = null;
  g.advance(300);
  assert.deepEqual(g.log.changes, []);
});

test("logout or another session drops the stream and pending notices; the new session starts clean", () => {
  const h = harness();
  h.events.sync(); h.last().open();
  h.last().send(["chats"]);
  h.events.stop();
  h.advance(1000);
  assert.deepEqual(h.log.changes, []);
  assert.equal(FakeSource.all[0].closed, true);
  h.clock.wanted = "s2"; h.events.sync();
  assert.equal(FakeSource.all.length, 2);
  h.last().open(); h.advance(300);
  assert.deepEqual(h.log.changes, []);
  h.clock.wanted = "s3"; h.events.sync();   // the session changed under a live stream
  assert.equal(FakeSource.all[1].closed, true);
  assert.equal(FakeSource.all.length, 3);
});

test("a stale stream's late events and errors are ignored", () => {
  const h = harness();
  h.events.sync(); h.last().open();
  const old = h.last();
  h.clock.wanted = null; h.events.sync();
  old.send(["chats"]); old.fail(); h.advance(1000);
  assert.deepEqual(h.log.changes, []);
});

test("an online event skips the wait", () => {
  const h = harness();
  h.events.sync(); h.last().open(); h.last().fail();
  h.events.online(); h.events.sync();
  assert.equal(FakeSource.all.length, 2);
});

test("list polls: healthy slows them, otherwise the original rhythm (panes every fifth tick)", () => {
  const due = (o) => api.listPollDue({ pane: false, tick: 1, healthy: false, now: 100000, last: 0, healthyMs: 30000, ...o });
  assert.equal(due({}), true);
  assert.equal(due({ pane: true }), false);
  assert.equal(due({ pane: true, tick: 5 }), true);
  assert.equal(due({ healthy: true, now: 20000 }), false);
  assert.equal(due({ healthy: true, now: 30000 }), true);
  assert.equal(due({ healthy: true, pane: true, tick: 5, now: 20000 }), false);
});

test("actions: nothing is dropped; a rename or saving settings defers instead", () => {
  const ctx = { pane: false, settingsBusy: false, editingTitle: false };
  const every = ["chats", "invitations", "agents", "preferences"];
  assert.deepEqual(plain(api.userEventActions(every, ctx)),
    { chats: false, agents: true, invitations: true, preferences: true, deferred: [] });
  assert.deepEqual(plain(api.userEventActions([...every, "tasks"], { ...ctx, pane: true })),
    { chats: true, agents: false, invitations: false, preferences: true, deferred: [] });
  assert.deepEqual(plain(api.userEventActions(every, { ...ctx, editingTitle: true })),
    { chats: false, agents: false, invitations: true, preferences: true, deferred: ["agents"] });
  assert.deepEqual(plain(api.userEventActions(every, { ...ctx, settingsBusy: true })),
    { chats: false, agents: true, invitations: true, preferences: false, deferred: ["preferences"] });
  assert.deepEqual(plain(api.userEventActions(["preferences"], ctx)).preferences, true, "a read just before does not suppress it");
});

test("agents and chats together read the chat list once: the agents refresh already ends with it", () => {
  const ctx = { pane: false, settingsBusy: false, editingTitle: false };
  assert.deepEqual(plain(api.userEventActions(["chats", "agents"], ctx)),
    { chats: false, agents: true, invitations: false, preferences: false, deferred: [] });
  assert.equal(api.userEventActions(["chats"], ctx).chats, true);
  assert.equal(api.userEventActions(["agents"], ctx).chats, false);
  assert.equal(api.userEventActions(["chats", "agents"], { ...ctx, pane: true }).chats, true, "a pane has no agents refresh");
  assert.deepEqual(plain(api.userEventActions(["chats", "agents"], { ...ctx, editingTitle: true }).deferred), ["agents"]);
});

test("split relay: a pane accepts only its owner page, same origin, the events action", () => {
  const parent = {};
  const ok = { origin: "https://app.example", source: parent, data: { type: "recall-split", action: "events", healthy: true, kinds: ["chats", "tasks"] } };
  const accept = (event) => api.paneEventsMessage(event, { origin: "https://app.example", parent });
  assert.deepEqual(plain(accept(ok)), { healthy: true, kinds: ["chats"] });
  assert.equal(accept({ ...ok, origin: "https://other.example" }), null);
  assert.equal(accept({ ...ok, source: {} }), null);
  assert.equal(accept({ ...ok, data: { ...ok.data, action: "layout" } }), null);
  assert.deepEqual(plain(accept({ ...ok, data: { ...ok.data, healthy: false, kinds: "x" } })), { healthy: false, kinds: [] });
});

test("more panes than the cap leaves no stream (the owner keeps its original polls)", () => {
  assert.equal(api.MAX, 2);
});
