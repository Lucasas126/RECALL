const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");
const vm = require("node:vm");

// refreshChats / pollProcesses of app.js, cut out of the file and run with stubs: no poll may stack on a slow server
const source = readFileSync(path.join(__dirname, "..", "..", "..", "src", "web", "static", "app.js"), "utf8");
const chatsBlock = source.match(/let chatListFlight = null;[\s\S]*?\nasync function refreshChatsNow\(\)/)[0].replace(/\nasync function refreshChatsNow\(\)$/, "");
const procBlock = source.match(/const PROCESS_IDLE_POLL_MS[\s\S]*?\n  } finally \{ processPanel\.busy = false; \}\n\}/)[0];

function load(extra = {}) {
  const calls = { list: 0, api: 0 };
  const gates = [];
  const context = vm.createContext({
    state: { user: { id: "u" }, session: 1, agentId: "a", chatId: "c" },
    document: { hidden: false },
    processPanel: { ids: [], busy: false, last: 0 }, chatPruned: () => false,
    api: () => { calls.api += 1; return new Promise((resolve) => gates.push(() => resolve({ processes: [] }))); },
    isGenerating: () => false,
    renderProcesses() {}, finishedProcessIds: () => [], ensureTaskPolling() {}, chatGone() {},
    WAKE_GRACE_MS: 1, expectWakeUntil: 0,
    refreshChatsNow: () => { calls.list += 1; return new Promise((resolve) => gates.push(resolve)); },
    AbortSignal, POLL_TIMEOUT_MS: 15000, browserOffline: () => false, userEventsHealthy: () => false, idleLookDelay: (healthy, original) => original,
    ...extra,
  });
  vm.runInContext(`${chatsBlock.replace("async function refreshChatsNow", "")}\n${procBlock}\nthis.refreshChats = refreshChats; this.pollProcesses = pollProcesses;`, context);
  return { context, calls, gates };
}

test("a chat list poll that finds one in flight shares it, and asks for one follow-up only", async () => {
  const { context, calls, gates } = load();
  const first = context.refreshChats();
  context.refreshChats();
  context.refreshChats();
  assert.equal(calls.list, 1);
  gates.shift()();
  await first;
  await Promise.resolve();
  assert.equal(calls.list, 2);  // the follow-up
  gates.shift()();
  await new Promise((r) => setImmediate(r));
  assert.equal(calls.list, 2);
});

test("a process poll is dropped while one is in flight and idle chats are looked at slowly", async () => {
  const { context, calls, gates } = load();
  const first = context.pollProcesses(true);
  context.pollProcesses(true);
  assert.equal(calls.api, 1);
  gates.shift()();
  await first;
  await context.pollProcesses();  // just looked: an idle chat waits
  assert.equal(calls.api, 1);
  context.processPanel.ids = ["p1"];  // something runs: the normal rhythm
  const running = context.pollProcesses();
  assert.equal(calls.api, 2);
  gates.shift()();
  await running;
});

test("the background polls carry a request timeout", () => {
  assert.match(source, /const POLL_TIMEOUT_MS = 15000;/);
  const calls = source.match(/signal: AbortSignal\.timeout\(POLL_TIMEOUT_MS\)/g) || [];
  assert.equal(calls.length, 4);  // chat list, invitations, process panel, dreams overview
  for (const anchor of ["const chats = await api(`/api/chats", 'await api("/api/invitations"', "/processes`"]) {
    const at = source.indexOf(anchor);
    assert.ok(at > 0, anchor);
    assert.match(source.slice(at, at + 400), /AbortSignal\.timeout\(POLL_TIMEOUT_MS\)/, anchor);
  }
});

test("a process poll that times out frees the flight and the next poll goes out", async () => {
  const seen = [];
  const { context, calls } = load({
    api: (url, options) => { seen.push(options?.signal); calls.api += 1; return Promise.reject(new DOMException("timed out", "TimeoutError")); },
  });
  await context.pollProcesses(true);
  assert.equal(context.processPanel.busy, false);
  await context.pollProcesses(true);
  assert.equal(calls.api, 2);
  assert.ok(seen.every((signal) => signal instanceof AbortSignal));
});

test("a chat list request that times out frees the flight", async () => {
  let attempts = 0;
  const { context } = load({ refreshChatsNow: () => { attempts += 1; return Promise.reject(new DOMException("timed out", "TimeoutError")); } });
  await assert.rejects(context.refreshChats());
  await assert.rejects(context.refreshChats());
  assert.equal(attempts, 2);
});

test("an invitations request that times out frees the flight", async () => {
  const block = source.match(/let invitationsFlight = false;[\s\S]*?\n\}\n/)[0];
  let attempts = 0;
  const context = vm.createContext({ state: { user: { id: "u" } }, refreshInvitationsNow: () => { attempts += 1; return Promise.reject(new Error("timed out")); } });
  vm.runInContext(`${block}\nthis.refreshInvitations = refreshInvitations;`, context);
  await context.refreshInvitations().catch(() => {});
  await context.refreshInvitations().catch(() => {});
  assert.equal(attempts, 2);
});
