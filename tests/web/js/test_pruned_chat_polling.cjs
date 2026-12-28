const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");
const vm = require("node:vm");

// An empty chat the server pruned while a page still shows it: after the first 404 no poller asks for it again.
const source = readFileSync(path.join(__dirname, "..", "..", "..", "src", "web", "static", "app.js"), "utf8");
const grab = (name) => source.match(new RegExp(`(?:async )?function ${name}\\([\\s\\S]*?\\r?\\n\\}\\r?\\n`))[0];
const pruned = source.match(/const prunedChats = new Set\(\);\r?\nfunction chatPruned[\s\S]*?\r?\n\}\r?\n/)[0];

function harness(total) {
  const calls = [];
  const gone = Object.assign(new Error("unknown chat"), { code: "unknown_chat", status: 404 });
  const state = { user: { id: "u" }, session: 1, agentId: "bot", chatId: "c1", modelBusy: false, view: { history: { total } }, messageQueue: null };
  const queue = { agentId: "bot", chatId: "c1", revision: 0, items: [], sentIds: new Set() };
  state.messageQueue = queue;
  const context = vm.createContext({
    state, queue, calls, document: { hidden: false }, liveSync: { key: null, seen: null, busy: false, source: null, sourceKey: null, last: 0, retryAt: 0 },
    chatsUrl: (suffix) => `/chats${suffix}`, queueUrl: () => "/queue", chatKey: (a, c) => `${a}/${c}`,
    EventSource: function () { calls.push("events"); this.close = () => {}; this.addEventListener = () => {}; },
    api: async (url) => { calls.push(url); throw gone; },
    isGenerating: () => false, liveSyncDelay: () => 0, queueIsOpen: () => true, rememberLiveSummary() {}, liveSyncAction: () => "none",
    refreshMessageQueue: undefined, liveSyncClose() {}, clearTimeout() {}, taskPollTimer: 0, chatGoneBusy: false, isQueueChange: () => false,
    IS_PANE: false, chatsLegacy: true, paneChat: {}, chatWatch: { confirmed: () => false }, SplitView: undefined,
    messageQueueForOpenChat: () => state.messageQueue, vanishedEmptyChat: undefined,
  });
  vm.runInContext(`${grab("vanishedEmptyChat")}\n${pruned}\n${grab("chatGone")}\n${grab("liveSyncStream")}\n${grab("chatLive")}\n${grab("liveSyncCheck")}\n${grab("refreshMessageQueue")}\n`
    + "this.chatGone = chatGone; this.chatPruned = chatPruned; this.liveSyncStream = liveSyncStream; this.chatLive = chatLive; this.liveSyncCheck = liveSyncCheck; this.refreshMessageQueue = refreshMessageQueue;", context);
  return context;
}

test("after a 404 on an empty chat the summary, queue and event pollers stop", async () => {
  const c = harness(0);
  await c.liveSyncCheck();
  assert.ok(c.calls.includes("/chats/c1?limit=1"));
  const before = c.calls.length;
  for (let i = 0; i < 5; i += 1) { c.liveSyncStream(); await c.liveSyncCheck(); await c.refreshMessageQueue(c.queue); }
  assert.equal(c.calls.length, before);
});

test("a chat that had messages is not treated as pruned", async () => {
  const c = harness(3);
  await c.liveSyncCheck();
  assert.equal(c.state.chatId, "c1");
  assert.equal(c.chatPruned("bot", "c1"), false);
});

test("another chat is not affected by a pruned one", async () => {
  const c = harness(0);
  await c.liveSyncCheck();
  assert.equal(c.chatPruned("bot", "c2"), false);
});
