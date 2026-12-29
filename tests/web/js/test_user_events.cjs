"use strict";
// The client of GET /api/events: lifecycle, debounce, backoff, health, hidden/stale session, split relay (fake EventSource and clock).
const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");
const vm = require("node:vm");

const source = readFileSync(path.join(__dirname, "..", "..", "..", "src", "web", "static", "app.js"), "utf8");
const block = source.slice(source.indexOf("const USER_EVENTS_URL"), source.indexOf("// the chat list shows which chats are working"));
const code = `const PANE_LIST_EVERY = 5;\n${block}\nthis.api = { userEventsBackoff, listPollDue, userEventActions, paneEventsMessage, createUserEvents, idleLookDelay, readRecently };`;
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
  assert.equal(FakeSource.all[0].url, "/api/events?chats=1");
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
  assert.deepEqual(plain(h.log.changes), [ALL]);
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

const ALL = ["chats", "agents", "invitations", "preferences", "tasks", "processes"];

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
    { chats: false, agents: true, invitations: true, preferences: true, tasks: false, processes: false, deferred: [] });
  assert.deepEqual(plain(api.userEventActions([...every, "tasks", "unknown"], { ...ctx, pane: true })),
    { chats: true, agents: false, invitations: false, preferences: true, tasks: true, processes: false, deferred: [] });
  assert.deepEqual(plain(api.userEventActions(every, { ...ctx, editingTitle: true })),
    { chats: false, agents: false, invitations: true, preferences: true, tasks: false, processes: false, deferred: ["agents"] });
  assert.deepEqual(plain(api.userEventActions(every, { ...ctx, settingsBusy: true })),
    { chats: false, agents: true, invitations: true, preferences: false, tasks: false, processes: false, deferred: ["preferences"] });
  assert.deepEqual(plain(api.userEventActions(["preferences"], ctx)).preferences, true, "a read just before does not suppress it");
});

test("agents and chats together read the chat list once: the agents refresh already ends with it", () => {
  const ctx = { pane: false, settingsBusy: false, editingTitle: false };
  assert.deepEqual(plain(api.userEventActions(["chats", "agents"], ctx)),
    { chats: false, agents: true, invitations: false, preferences: false, tasks: false, processes: false, deferred: [] });
  assert.equal(api.userEventActions(["chats"], ctx).chats, true);
  assert.equal(api.userEventActions(["agents"], ctx).chats, false);
  assert.equal(api.userEventActions(["chats", "agents"], { ...ctx, pane: true }).chats, true, "a pane has no agents refresh");
  assert.deepEqual(plain(api.userEventActions(["chats", "agents"], { ...ctx, editingTitle: true }).deferred), ["agents"]);
});

test("tasks and processes notices ask for their views, in a pane too, and never defer", () => {
  const ctx = { pane: false, settingsBusy: true, editingTitle: true };
  const a = plain(api.userEventActions(["tasks", "processes"], ctx));
  assert.deepEqual([a.tasks, a.processes, a.chats, a.deferred], [true, true, false, []]);
  const pane = plain(api.userEventActions(["tasks", "processes"], { ...ctx, pane: true }));
  assert.deepEqual([pane.tasks, pane.processes], [true, true]);
  const none = plain(api.userEventActions(["chats"], { pane: false, settingsBusy: false, editingTitle: false }));
  assert.deepEqual([none.tasks, none.processes], [false, false]);
});

test("idle looks slow to 30 s only with a healthy stream; running-work cadences are not passed through it", () => {
  assert.equal(api.idleLookDelay(true, 12000), 30000);
  assert.equal(api.idleLookDelay(false, 12000), 12000);
  assert.equal(api.idleLookDelay(true, 60000), 60000, "never faster than the original");
});

test("a notice right after a read of the same view is not read again", () => {
  assert.equal(api.readRecently(1000, 1500), true);
  assert.equal(api.readRecently(1000, 3000), false);
});

test("a pane relays tasks and processes kinds", () => {
  const parent = {};
  const event = { origin: "https://app.example", source: parent, data: { type: "recall-split", action: "events", healthy: true, kinds: ["tasks", "processes", "other"] } };
  assert.deepEqual(plain(api.paneEventsMessage(event, { origin: "https://app.example", parent })), { healthy: true, kinds: ["tasks", "processes"], rows: [] });
});

test("split relay: a pane accepts only its owner page, same origin, the events action", () => {
  const parent = {};
  const ok = { origin: "https://app.example", source: parent, data: { type: "recall-split", action: "events", healthy: true, kinds: ["chats", "tasks", "unknown"] } };
  const accept = (event) => api.paneEventsMessage(event, { origin: "https://app.example", parent });
  assert.deepEqual(plain(accept(ok)), { healthy: true, kinds: ["chats", "tasks"], rows: [] });
  assert.equal(accept({ ...ok, origin: "https://other.example" }), null);
  assert.equal(accept({ ...ok, source: {} }), null);
  assert.equal(accept({ ...ok, data: { ...ok.data, action: "layout" } }), null);
  assert.deepEqual(plain(accept({ ...ok, data: { ...ok.data, healthy: false, kinds: "x" } })), { healthy: false, kinds: [], rows: [] });
});

test("the stream has no pane cap: a wanted session opens it whatever the layout", () => {
  assert.equal(source.includes("USER_EVENTS_MAX_PANES"), false);
});

function hooked() {
  const calls = [];
  const h = harness();
  h.hooks = calls;
  return { h, calls };
}

test("ready, chat notices, the end of the connection and a missing ready reach their hooks; stale sources are ignored", () => {
  FakeSource.all = [];
  const calls = [];
  const clock = { now: 1000000, timers: [] };
  const events = api.createUserEvents({
    wanted: () => "s1", open: (url) => new FakeSource(url), now: () => clock.now,
    setTimeout: (fn, ms) => { const t = { fn, at: clock.now + ms }; clock.timers.push(t); return t; },
    clearTimeout: (t) => { clock.timers = clock.timers.filter((x) => x !== t); }, random: () => 0.5,
    onChange() {}, onHealth() {},
    onReady: (handle) => calls.push(["ready", handle]), onChat: (notices) => calls.push(["chat", plain(notices)]),
    onDown: () => calls.push(["down"]), onLegacy: () => calls.push(["legacy"]),
  });
  const advance = (ms) => { clock.now += ms; for (const t of clock.timers.filter((x) => x.at <= clock.now)) { clock.timers = clock.timers.filter((x) => x !== t); t.fn(); } };
  events.sync();
  const first = FakeSource.all[0];
  first.open();
  first.listeners.ready({ data: JSON.stringify({ handle: "h1" }) });
  first.listeners.ready({ data: "not json" });
  first.listeners.chat({ data: JSON.stringify({ notices: [{ slot: 0, generation: 1, kinds: ["queue"] }] }) });
  first.listeners.chat({ data: "{}" });
  advance(10000);
  assert.deepEqual(calls, [["ready", "h1"], ["chat", [{ slot: 0, generation: 1, kinds: ["queue"] }]], ["chat", []]]);
  first.fail();
  assert.deepEqual(calls.slice(3), [["down"]]);
  first.listeners.chat({ data: JSON.stringify({ notices: [{ slot: 0, generation: 1, kinds: ["turn"] }] }) });
  assert.equal(calls.length, 4, "a closed connection's late notices are dropped");
  advance(2000); events.sync();
  FakeSource.all[1].open();
  advance(5000);
  assert.deepEqual(calls.slice(4), [["legacy"]], "an open stream that never says ready is an older server");
});

test("a stream that says ready never reports legacy, and a refused subscription recycles the connection with backoff", () => {
  FakeSource.all = [];
  const calls = [];
  const clock = { now: 1000000, timers: [] };
  const events = api.createUserEvents({
    wanted: () => "s1", open: (url) => new FakeSource(url), now: () => clock.now,
    setTimeout: (fn, ms) => { const t = { fn, at: clock.now + ms }; clock.timers.push(t); return t; },
    clearTimeout: (t) => { clock.timers = clock.timers.filter((x) => x !== t); }, random: () => 0.5,
    onChange() {}, onHealth() {}, onReady: () => {}, onLegacy: () => calls.push("legacy"), onDown: () => calls.push("down"),
  });
  const advance = (ms) => { clock.now += ms; for (const t of clock.timers.filter((x) => x.at <= clock.now)) { clock.timers = clock.timers.filter((x) => x !== t); t.fn(); } };
  events.sync(); FakeSource.all[0].open();
  FakeSource.all[0].listeners.ready({ data: JSON.stringify({ handle: "h" }) });
  advance(10000);
  assert.deepEqual(calls, []);
  events.recycle();
  assert.deepEqual(calls, ["down"]);
  assert.equal(FakeSource.all[0].closed, true);
  events.sync();
  assert.equal(FakeSource.all.length, 1, "waits out the backoff");
  advance(2000); events.sync();
  assert.equal(FakeSource.all.length, 2);
});

// runUserEvents with the page's refreshes replaced by counters
function wired(overrides = {}) {
  const calls = [];
  const start = source.indexOf("const editingChatTitle");
  const end = source.indexOf("if (IS_PANE) {\n  window.addEventListener(\"message\"");
  const context = vm.createContext({
    state: { user: { id: "u" }, session: 1, settingsOriginal: null, settingsBusy: false }, IS_PANE: false,
    document: { hidden: false, querySelector: () => null }, $: () => ({ hidden: true }),
    navigator: { onLine: true }, Date, USER_EVENT_KINDS: ["chats", "agents", "invitations", "preferences", "tasks", "processes"],
    userEventActions: api.userEventActions, readRecently: api.readRecently, deferredEvents: null,
    chatListAt: 0, invitationsAt: 0, taskPollLast: 0, processPanel: { last: 0 },
    refreshChats: () => { calls.push("chats"); return Promise.resolve(); }, refreshInvitations: () => calls.push("invitations"),
    refreshAgentsAfterTool: () => calls.push("agents"), refreshPreferences: () => { calls.push("preferences"); return Promise.resolve(); },
    ensureTaskPolling: () => calls.push("tasks"), pollProcesses: () => calls.push("processes"), ...overrides,
  });
  vm.runInContext(`${source.slice(start, end)}\nthis.run = runUserEvents;`, context);
  return { context, calls };
}

test("a tasks and processes notice runs the existing refreshes once", () => {
  const { context, calls } = wired();
  context.run(["tasks", "processes"], 1);
  assert.deepEqual(calls, ["tasks", "processes"]);
});

test("a notice right after a read of the same view is skipped; an old read is not", () => {
  const recent = wired({ taskPollLast: Date.now(), processPanel: { last: Date.now() } });
  recent.context.run(["tasks", "processes"], 1);
  assert.deepEqual(recent.calls, []);
  const old = wired({ taskPollLast: Date.now() - 60000, processPanel: { last: Date.now() - 60000 } });
  old.context.run(["tasks", "processes"], 1);
  assert.deepEqual(old.calls, ["tasks", "processes"]);
});

test("a notice for another session, a hidden page or no user does nothing", () => {
  const stale = wired();
  stale.context.run(["tasks", "chats"], 2);
  assert.deepEqual(stale.calls, []);
  const hidden = wired({ document: { hidden: true, querySelector: () => null } });
  hidden.context.run(["tasks"], 1);
  assert.deepEqual(hidden.calls, []);
  const out = wired({ state: { user: null, session: 1 } });
  out.context.run(["tasks"], 1);
  assert.deepEqual(out.calls, []);
});

test("a lost notice costs one idle look at the original cadence once the stream is unhealthy", () => {
  assert.equal(api.idleLookDelay(false, 12000), 12000);
  assert.equal(api.idleLookDelay(true, 12000), 30000);
});

function taskLoop(overrides = {}) {
  const timers = [];
  const calls = [];
  const start = source.indexOf("// The stream stopped being healthy while a slow idle look");
  const end = source.indexOf("// A wake turn is being answered");
  const context = vm.createContext({
    state: { user: { id: "u" }, session: 1, agentId: "a", chatId: "c" }, Date, TASK_IDLE_POLL_MS: 12000,
    document: { hidden: false }, navigator: { onLine: true }, browserOffline: () => false,
    taskPollIdle: true, taskPollRunning: false, taskPollTimer: 7, taskPollLast: Date.now(),
    clearTimeout: (id) => calls.push(`clear:${id}`), setTimeout: (fn, ms) => { timers.push(ms); return 99; },
    taskPoll: () => calls.push("poll"), ...overrides,
  });
  vm.runInContext(`${source.slice(start, end)}\nthis.rearm = rearmIdleTaskPoll; this.idle = idleTaskPoll;`, context);
  return { context, timers, calls };
}

test("when the stream stops being healthy a waiting slow idle look returns to the original cadence", () => {
  const { context, timers, calls } = taskLoop({ taskPollLast: Date.now() - 5000 });
  context.rearm();
  assert.deepEqual(calls, ["clear:7"]);
  assert.ok(timers[0] > 6000 && timers[0] <= 7000, `waits what is left of the original delay: ${timers}`);
});

test("rearming leaves a look that follows running work, a running poll and a logged-out page alone", () => {
  for (const override of [{ taskPollIdle: false }, { taskPollRunning: true }, { taskPollTimer: null }, { state: { user: null } }]) {
    const { context, timers, calls } = taskLoop(override);
    context.rearm();
    assert.deepEqual([calls, timers], [[], []], JSON.stringify(override));
  }
});

test("row patches reach onRows at once, apart from the debounced kinds; malformed ones are ignored; panes keep valid rows", () => {
  FakeSource.all = [];
  const calls = [];
  const clock = { now: 1000000, timers: [] };
  const events = api.createUserEvents({
    wanted: () => "s1", open: (url) => new FakeSource(url), now: () => clock.now,
    setTimeout: (fn, ms) => { const t = { fn, at: clock.now + ms }; clock.timers.push(t); return t; },
    clearTimeout: (t) => { clock.timers = clock.timers.filter((x) => x !== t); }, random: () => 0.5,
    onChange: (kinds) => calls.push(["change", kinds]), onHealth() {}, onRows: (rows) => calls.push(["rows", plain(rows)]),
  });
  events.sync();
  const source = FakeSource.all[0];
  source.open();
  const row = { agent_id: "atlas", chat_id: "c1", unread: true };
  source.listeners.change({ data: JSON.stringify({ kinds: ["chats"], rows: [row] }) });
  assert.deepEqual(calls, [["rows", [row]]], "the patch is applied before any debounce");
  clock.now += 1000; for (const t of clock.timers.splice(0)) t.fn();
  assert.deepEqual(plain(calls[1]), ["change", ["chats"]], "the refetch still follows");
  source.listeners.change({ data: JSON.stringify({ kinds: ["chats"] }) });   // an older server: no rows
  source.listeners.change({ data: JSON.stringify({ kinds: ["chats"], rows: "x" }) });
  assert.equal(calls.filter((c) => c[0] === "rows").length, 1);
  const parent = {};
  const event = { origin: "o", source: parent, data: { type: "recall-split", action: "events", healthy: true, kinds: [], rows: [row, null, { agent_id: 1 }] } };
  assert.deepEqual(plain(api.paneEventsMessage(event, { origin: "o", parent }).rows), [row]);
});
