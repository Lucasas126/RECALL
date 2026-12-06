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
