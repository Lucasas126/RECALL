"use strict";
// The chat subscription of the person's event stream (`POST /api/events/chats`): slots, generations, failures, relay messages.
const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");
const vm = require("node:vm");

const source = readFileSync(path.join(__dirname, "..", "..", "..", "src", "web", "static", "app.js"), "utf8");
const block = source.slice(source.indexOf("const USER_EVENTS_URL"), source.indexOf("// the chat list shows which chats are working"));
const code = `const PANE_LIST_EVERY = 5;\n${block}\nthis.api = { createChatWatch, watchedChats, chatNoticeActions, paneChatMessage, CHAT_WATCH_SLOTS, CHAT_WATCH_BLOCK_MS };`;
const { api } = (() => { const context = vm.createContext({}); vm.runInContext(code, context); return context; })();
const plain = (value) => JSON.parse(JSON.stringify(value));
const chat = (agentId, chatId) => ({ agentId, chatId });
const A = chat("nova", "c1"), B = chat("nova", "c2"), C = chat("sage", "c3"), D = chat("sage", "c4"), E = chat("sage", "c5");

function harness({ chats = [A], focus = null, respond } = {}) {
  const h = { now: 1000000, chats, focus, posts: [], log: { notice: [], confirmed: [], lost: [], broken: 0 }, respond: respond || (() => 204) };
  h.watch = api.createChatWatch({
    wanted: () => ({ chats: h.chats, focus: h.focus }),
    post: async (body) => { h.posts.push(plain(body)); const status = await h.respond(body); return { status }; },
    now: () => h.now, random: () => 0.5,
    onNotice: (c, kinds) => h.log.notice.push([c.chatId, plain(kinds)]),
    onConfirmed: (items) => h.log.confirmed.push(items.map((i) => [i.chat.chatId, i.recovered])),
    onLost: (chats) => h.log.lost.push(chats.map((c) => c.chatId)),
    onBroken: () => { h.log.broken += 1; },
  });
  h.settle = async () => { for (let i = 0; i < 20; i += 1) await Promise.resolve(); };
  return h;
}

test("nothing is posted before the stream said ready; then one post with slot per chat and generation 1", async () => {
  const h = harness({ chats: [A, B] });
  await h.watch.sync(); await h.settle();
  assert.equal(h.posts.length, 0);
  h.watch.setHandle("h1"); await h.settle();
  assert.deepEqual(h.posts, [{ handle: "h1", generation: 1, slots: [{ slot: 0, agent_id: "nova", chat_id: "c1" }, { slot: 1, agent_id: "nova", chat_id: "c2" }] }]);
  assert.equal(h.watch.confirmed("nova/c1"), true);
  assert.deepEqual(plain(h.log.confirmed), [[["c1", false], ["c2", false]]]);
  await h.watch.sync(); await h.settle();
  assert.equal(h.posts.length, 1, "an unchanged set is not posted again");
});

test("1 to 4 panes: the set follows the layout, generations only grow, an empty layout posts an empty set", async () => {
  const h = harness({ chats: [A] });
  h.watch.setHandle("h1"); await h.settle();
  for (const chats of [[A, B], [A, B, C], [A, B, C, D], [B, C], []]) { h.chats = chats; await h.watch.sync(); await h.settle(); }
  assert.deepEqual(h.posts.map((p) => p.generation), [1, 2, 3, 4, 5, 6]);
  assert.deepEqual(h.posts.map((p) => p.slots.length), [1, 2, 3, 4, 2, 0]);
  assert.equal(h.watch.confirmed("sage/c3"), false);
  assert.equal(h.watch.confirmed("nova/c1"), false);
});

test("more than four panes watch four, the focused one always among them, pane order kept", () => {
  assert.deepEqual(plain(api.watchedChats([A, B, C, D, E], "sage/c5")), [A, B, C, E]);
  assert.deepEqual(plain(api.watchedChats([A, B, C, D, E], "nova/c1")), [A, B, C, D]);
  assert.deepEqual(plain(api.watchedChats([A, A, B], null)), [A, B]);
});

test("a notice reaches only a chat still on screen, resolved by its generation (never by slot alone)", async () => {
  const h = harness({ chats: [A, B] });
  h.watch.setHandle("h1"); await h.settle();
  h.watch.notices([{ slot: 1, generation: 1, kinds: ["queue", "turn"] }]);
  assert.deepEqual(h.log.notice, [["c2", ["queue", "turn"]]]);
  h.chats = [B, C]; await h.watch.sync(); await h.settle();   // generation 2: c2 is now slot 0
  h.watch.notices([{ slot: 1, generation: 1, kinds: ["turn"] }]);   // late, from the old set: still c2, which is on screen
  h.watch.notices([{ slot: 0, generation: 1, kinds: ["turn"] }]);   // c1 left the screen
  h.watch.notices([{ slot: 1, generation: 99, kinds: ["turn"] }]);  // a generation never posted
  h.watch.notices([{ slot: 7, generation: 2, kinds: ["turn"] }]);
  h.watch.notices([{ slot: 1, generation: 2, kinds: ["nonsense"] }]);
  assert.deepEqual(h.log.notice, [["c2", ["queue", "turn"]], ["c2", ["turn"]]]);
});

test("queue and turn arrive together and are both kept", async () => {
  const h = harness({ chats: [A] });
  h.watch.setHandle("h1"); await h.settle();
  h.watch.notices([{ slot: 0, generation: 1, kinds: ["queue", "reply_started", "turn"] }]);
  assert.deepEqual(plain(api.chatNoticeActions(h.log.notice[0][1])), { queue: true, check: true });
  assert.deepEqual(plain(api.chatNoticeActions(["queue"])), { queue: true, check: false });
  assert.deepEqual(plain(api.chatNoticeActions(["turn"])), { queue: false, check: true });
  assert.deepEqual(plain(api.chatNoticeActions(["gone"])), { queue: false, check: true });
  assert.deepEqual(plain(api.chatNoticeActions(["nonsense"])), { queue: false, check: false });
});

test("a chat the server refuses does not block the others: each is tried alone, the bad one is parked", async () => {
  const h = harness({ chats: [A, B, C], respond: (body) => (body.slots.some((s) => s.chat_id === "c2") ? 404 : 204) });
  h.watch.setHandle("h1"); await h.settle();
  const last = h.posts[h.posts.length - 1];
  assert.deepEqual(last.slots.map((s) => s.chat_id), ["c1", "c3"]);
  assert.equal(h.watch.confirmed("nova/c1"), true);
  assert.equal(h.watch.confirmed("nova/c2"), false);
  assert.equal(h.watch.confirmed("sage/c3"), true);
  assert.deepEqual(plain(h.log.confirmed), [[["c1", false], ["c3", false]]]);
  const count = h.posts.length;
  await h.watch.sync(); await h.settle();
  assert.equal(h.posts.length, count, "parked: not retried at once");
  h.now += api.CHAT_WATCH_BLOCK_MS + 1; h.respond = () => 204;
  await h.watch.sync(); await h.settle();
  assert.equal(h.watch.confirmed("nova/c2"), true);
  assert.deepEqual(plain(h.log.confirmed[1]), [["c2", true]], "a chat that was parked is read once when it is watched again");
});

test("a single refused chat is parked and nothing is confirmed", async () => {
  const h = harness({ chats: [A], respond: () => 404 });
  h.watch.setHandle("h1"); await h.settle();
  assert.equal(h.watch.confirmed("nova/c1"), false);
  assert.ok(h.posts.length <= 3);
});

test("access lost: gone parks the chat, revalidates it, and posts the rest without it", async () => {
  const h = harness({ chats: [A, B] });
  h.watch.setHandle("h1"); await h.settle();
  h.watch.notices([{ slot: 0, generation: 1, gone: true }]);
  await h.settle();
  assert.deepEqual(h.log.notice, [["c1", ["gone"]]]);
  assert.deepEqual(plain(h.log.lost), [["c1"]]);
  assert.equal(h.watch.confirmed("nova/c1"), false);
  assert.equal(h.watch.confirmed("nova/c2"), true);
  const count = h.posts.length;
  await h.watch.sync(); await h.settle();
  assert.equal(h.posts.length, count, "the server already dropped it: nothing to post");
  assert.equal(h.watch.confirmed("nova/c1"), false);
  h.now += api.CHAT_WATCH_BLOCK_MS + 1;
  await h.watch.sync(); await h.settle();
  assert.deepEqual(h.posts[h.posts.length - 1].slots.map((s) => s.chat_id), ["c2", "c1"].slice(0, 0).concat(["c1", "c2"]));
});

test("a new stream clears everything: confirmations are lost, old results are ignored, the gap is read after the return", async () => {
  let release;
  const h = harness({ chats: [A], respond: () => new Promise((resolve) => { release = () => resolve(204); }) });
  h.watch.setHandle("h1"); await h.settle();
  h.watch.clear();                                  // the stream broke while the post was out
  release(); await h.settle();
  assert.equal(h.watch.confirmed("nova/c1"), false, "an answer for a stream that is gone confirms nothing");
  h.respond = () => 204;
  h.watch.setHandle("h2"); await h.settle();
  assert.equal(h.posts[h.posts.length - 1].handle, "h2");
  assert.equal(h.watch.confirmed("nova/c1"), true);
  h.watch.clear(); h.watch.setHandle("h3"); await h.settle();
  assert.deepEqual(plain(h.log.confirmed[h.log.confirmed.length - 1]), [["c1", true]], "after a gap the chat is recovered, not just opened");
  assert.ok(h.watch.epoch() > 2);
});

test("a stale-handle answer asks for a new stream; other failures back off with a bounded wait", async () => {
  const h = harness({ chats: [A], respond: () => 409 });
  h.watch.setHandle("h1"); await h.settle();
  assert.equal(h.log.broken, 1);
  const g = harness({ chats: [A], respond: () => 500 });
  g.watch.setHandle("h1"); await g.settle();
  const count = g.posts.length;
  await g.watch.sync(); await g.settle();
  assert.equal(g.posts.length, count, "waits before trying again");
  g.now += 130000; g.respond = () => 204;
  await g.watch.sync(); await g.settle();
  assert.equal(g.watch.confirmed("nova/c1"), true);
});

test("a change of layout while a post is out is posted once the first answer is in, never concurrently", async () => {
  const resolvers = [];
  const h = harness({ chats: [A], respond: () => new Promise((resolve) => resolvers.push(resolve)) });
  h.watch.setHandle("h1"); await h.settle();
  h.chats = [A, B]; await h.watch.sync(); await h.settle();
  assert.equal(h.posts.length, 1);
  resolvers[0](204); await h.settle();
  assert.equal(h.posts.length, 2);
  assert.deepEqual(h.posts[1].slots.map((s) => s.chat_id), ["c1", "c2"]);
  resolvers[1](204); await h.settle();
  assert.equal(h.watch.confirmed("nova/c2"), true);
});

test("messages from the page that owns the layout: same origin, parent window, same person, known shapes only", () => {
  const parent = {};
  const ok = (data, extra = {}) => api.paneChatMessage({ origin: "https://x", source: parent, data: { type: "recall-split", ...data }, ...extra }, { origin: "https://x", parent, user: "user-a" });
  assert.deepEqual(plain(ok({ action: "chat-notice", user: "user-a", conn: 3, agentId: "nova", chatId: "c1", kinds: ["queue", "bogus", "turn"] })),
    { action: "chat-notice", conn: 3, agentId: "nova", chatId: "c1", kinds: ["queue", "turn"] });
  assert.deepEqual(plain(ok({ action: "chat-live", user: "user-a", conn: 3, agentId: "nova", chatId: "c1", live: true })),
    { action: "chat-live", conn: 3, agentId: "nova", chatId: "c1", live: true });
  assert.equal(ok({ action: "chat-notice", user: "user-b", conn: 1, agentId: "nova", chatId: "c1", kinds: ["turn"] }), null, "another person");
  assert.equal(ok({ action: "chat-notice", user: "user-a", conn: 1, agentId: "nova", chatId: "c1", kinds: ["turn"] }, { origin: "https://evil" }), null);
  assert.equal(ok({ action: "chat-notice", user: "user-a", conn: 1, agentId: "nova", chatId: "c1", kinds: ["turn"] }, { source: {} }), null);
  assert.equal(ok({ action: "chat-notice", user: "user-a", conn: "1", agentId: "nova", chatId: "c1", kinds: ["turn"] }), null);
  assert.equal(ok({ action: "chat-notice", user: "user-a", conn: 1, agentId: "", chatId: "c1", kinds: ["turn"] }), null);
  assert.equal(ok({ action: "events", healthy: true, kinds: [] }), null);
});
