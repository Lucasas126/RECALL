const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");
const vm = require("node:vm");

// injectQueuedTurn of app.js, loaded without the page: a queued message injected into a stream whose chat is not the
// displayed one must be drawn in that chat's own view and must not touch the displayed chat's queue.
const source = readFileSync(path.join(__dirname, "..", "..", "..", "src", "web", "static", "app.js"), "utf8");
const code = source.match(/function injectQueuedTurn\([\s\S]*?\r?\n\}\r?\n/)[0];

function load(state, calls) {
  const context = vm.createContext({
    state,
    calls,
    chatKey: (agentId, chatId) => `${agentId}/${chatId}`,
    isCurrent: (r) => r.agentId === state.agentId && r.chatId === state.chatId,
    mergedQueueTurn: (items) => ({ text: items.map((i) => i.text).join("\n\n"), attachments: [] }),
    visibleUserText: (text) => text,
    uploadsFromText: () => [],
    userAuthor: () => null,
    addMessage: (role, view) => {
      const bubble = { role, view, text() {}, attachments(list) { this.shown = list; } };
      calls.bubbles.push(bubble);
      return bubble;
    },
    hideSentQueueItems: (items) => calls.hidden.push(items.map((i) => i.id)),
    refreshMessageQueue: () => { calls.refreshed += 1; },
  });
  vm.runInContext(`${code}\nthis.injectQueuedTurn = injectQueuedTurn;`, context);
  return context;
}

const fresh = () => ({ bubbles: [], hidden: [], refreshed: 0 });
const payload = { ids: ["q1"], text: "queued text" };

test("an injection into a chat that is not displayed draws in that chat's view and leaves the open queue alone", () => {
  const viewA = { name: "A" };
  const viewB = { name: "B" };
  const calls = fresh();
  const state = {
    agentId: "atlas", chatId: "chat-b", view: viewB, user: { agents: [] },
    messageQueue: { agentId: "atlas", chatId: "chat-b", items: [{ id: "q1", text: "other chat item" }] },
    views: new Map([["atlas/chat-a", viewA]]),
  };
  const request = { agentId: "atlas", chatId: "chat-a", reply: { el: { parentNode: viewA }, settleMemory() {} } };
  const context = load(state, calls);
  context.injectQueuedTurn(request, payload);
  assert.deepEqual(calls.bubbles.map((b) => [b.role, b.view.name]), [["user", "A"], ["assistant", "A"]]);
  assert.equal(request.reply, calls.bubbles[1]);
  assert.deepEqual(calls.hidden, []);  // the displayed chat's queue is not hidden
  assert.equal(state.messageQueue.items.length, 1);
  assert.equal(calls.refreshed, 0);
});

test("an injection into the displayed chat draws there and hides the injected queue items", () => {
  const viewA = { name: "A" };
  const calls = fresh();
  const state = {
    agentId: "atlas", chatId: "chat-a", view: viewA, user: { agents: [] },
    messageQueue: { agentId: "atlas", chatId: "chat-a", items: [{ id: "q1", text: "queued text" }] },
    views: new Map(),
  };
  const request = { agentId: "atlas", chatId: "chat-a", reply: { el: { parentNode: viewA }, settleMemory() {} } };
  load(state, calls).injectQueuedTurn(request, payload);
  assert.deepEqual(calls.bubbles.map((b) => b.view.name), ["A", "A"]);
  assert.deepEqual(calls.hidden, [["q1"]]);
});

test("a detached reply falls back to the chat's registered view, and without one nothing is drawn", () => {
  const viewA = { name: "A" };
  const calls = fresh();
  const state = { agentId: "atlas", chatId: "chat-b", view: { name: "B" }, user: { agents: [] }, messageQueue: null, views: new Map([["atlas/chat-a", viewA]]) };
  const request = () => ({ agentId: "atlas", chatId: "chat-a", reply: { el: { parentNode: null }, settleMemory() {} } });
  load(state, calls).injectQueuedTurn(request(), payload);
  assert.deepEqual(calls.bubbles.map((b) => b.view.name), ["A", "A"]);
  state.views.clear();
  load(state, calls).injectQueuedTurn(request(), payload);
  assert.equal(calls.bubbles.length, 2);
});

const voice = { name: "voice-5s.webm", modality: "audio", mime_type: "audio/webm", ref: "abc.webm" };

test("an injected recording draws the stored media (the player), not the bare queue chip", () => {
  const view = { name: "A" };
  const calls = fresh();
  const state = {
    agentId: "atlas", chatId: "chat-a", view, user: { agents: [] }, views: new Map(),
    messageQueue: { agentId: "atlas", chatId: "chat-a", items: [{ id: "q1", text: "", attachments: [{ name: "voice-5s.webm", modality: "audio", size: 0 }] }] },
  };
  const context = load(state, calls);
  context.mergedQueueTurn = (items) => ({ text: "", attachments: items.flatMap((i) => i.attachments) });
  const request = { agentId: "atlas", chatId: "chat-a", reply: { el: { parentNode: view }, settleMemory() {} } };
  context.injectQueuedTurn(request, { ids: ["q1"], text: "heard", index: 4, media: [voice] });
  assert.deepEqual(JSON.parse(JSON.stringify(calls.bubbles[0].shown)), [voice]);  // parsed: the context has its own Array
});

test("a replayed injection whose turn the saved chat already drew adds no second user bubble", () => {
  const view = { name: "A", querySelector: (selector) => (selector.includes('data-index="4"') ? {} : null) };
  const calls = fresh();
  const state = { agentId: "atlas", chatId: "chat-a", view, user: { agents: [] }, views: new Map(), messageQueue: null };
  let removed = 0;
  const request = { agentId: "atlas", chatId: "chat-a", reply: { el: { parentNode: view, remove() { removed += 1; } }, settleMemory() {} } };
  const context = load(state, calls);
  context.injectQueuedTurn(request, { ids: ["q1"], text: "queued text", index: 4, media: [voice] });
  assert.deepEqual(calls.bubbles.map((b) => b.role), ["assistant"]);  // only the continuation of the reply
  assert.equal(request.reply, calls.bubbles[0]);
  assert.equal(removed, 1);  // the replayed copy of the segment before the turn is dropped
  request.reply.el = { parentNode: view };
  context.injectQueuedTurn(request, { ids: ["q2"], text: "later", index: 6 });  // a turn not drawn yet is drawn
  assert.deepEqual(calls.bubbles.map((b) => b.role), ["assistant", "user", "assistant"]);
});
