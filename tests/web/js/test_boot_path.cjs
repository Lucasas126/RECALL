"use strict";
// The page load: /api/me and /api/preferences go out together, and the open chat is requested as soon as both are back;
// usage, model profiles and the chat list start after it and are never awaited before it. Run on the real showApp,
// takeBootPreferences, refreshPreferences and restoreChat with a fake api and a log of every request.
const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");
const vm = require("node:vm");

const app = readFileSync(path.join(__dirname, "..", "..", "..", "src", "web", "static", "app.js"), "utf8");
const grab = (start, end) => app.slice(app.indexOf(start), app.indexOf(end, app.indexOf(start)));
const code = [
  grab("let bootPreferences = null;", "$(\"login-form\")"),
  grab("async function refreshPreferences(", "async function savePreferences("),
  grab("async function restoreChat(route)", "// Keep the address bar"),
].join("\n");

function harness({ pane = false, hash = "#chat/nova/c1", me = { id: "user-a", name: "A", agents: [{ id: "nova" }] } } = {}) {
  const log = [];
  const pending = new Map();
  const state = { session: 1, preferences: null, preferencesRequest: 0, settingsBusy: false, agentId: null, chatId: null, user: null };
  const stage = (name) => { log.push(name); };
  const defer = (name) => new Promise((resolve, reject) => { pending.set(name, { resolve, reject }); log.push(`> ${name}`); });
  const context = vm.createContext({
    state, log, IS_PANE: pane, pendingRoute: "", location: { hash },
    localStorage: { getItem: () => null }, SplitView: { restore: () => stage("split restore"), toParent: (m) => stage(`parent ${m.action}`) },
    $: () => ({ hidden: false, textContent: "" }),
    resetStreams: () => { state.session++; state.preferences = null; state.preferencesRequest++; },
    renderUserAvatar() {}, renderThemeToggle() {}, renderAgentOptions() {}, renderShowHiddenButton() {},
    readShowHidden: () => false, showTab() {}, addMessage: () => ({ error: (e) => stage(`error ${e.message}`) }),
    refreshSubscriptionUsage: () => stage("usage"), requestModelProfiles: () => stage("profiles"),
    refreshChats: () => { stage("chats"); return Promise.resolve(); },
    applyServerPreferences: async (prefs, session, request) => {
      if (session === state.session && request === state.preferencesRequest) state.preferences = prefs;
    },
    selectAgent: async (id) => { state.agentId = id; stage(`select ${id}`); },
    openChat: (id) => { state.chatId = id; return defer(`chat ${id}`).then(() => stage("drawn")); },
    parseChatHash: (h) => { const m = /^#chat\/([^/]+)\/(.+)$/.exec(h || ""); return m ? { agentId: m[1], chatId: m[2] } : null; },
    readLastChat: () => null, clearLastChat() {}, savePreferences: async () => stage("save prefs"),
    defaultAgentId: () => "nova", newChat: async () => stage("new chat"), routeFromHash: async () => {},
    api: (url) => defer(url),
    me,
  });
  vm.runInContext(`${code}\nthis.showApp = showApp; this.takeBootPreferences = takeBootPreferences;
    this.start = () => { bootPreferences = { session: state.session, request: api("/api/preferences") }; bootPreferences.request.catch(() => {}); return api("/api/me"); };
    this.clearBoot = () => { bootPreferences = null; };`, context);
  const tick = () => new Promise((r) => setImmediate(r));
  return { context, state, log, pending, tick };
}

test("preferences and /api/me are in flight together, the chat request follows both", async () => {
  const h = harness();
  const meRequest = h.context.start();
  assert.deepEqual(h.log, ["> /api/preferences", "> /api/me"], "no round trip between the two");
  h.pending.get("/api/me").resolve(h.context.me);
  const user = await meRequest;
  const shown = h.context.showApp(user);
  await h.tick();
  assert.ok(!h.log.includes("> chat c1"), "the chat waits for the preferences");
  h.pending.get("/api/preferences").resolve({ agent_id: "nova" });
  await h.tick();
  const order = h.log.slice(2);
  assert.deepEqual(order.slice(0, 3), ["select nova", "> chat c1", "chats"], "the chat request goes out before the list");
  assert.ok(order.includes("usage") && order.includes("profiles"));
  assert.ok(order.indexOf("> chat c1") < order.indexOf("usage") && order.indexOf("> chat c1") < order.indexOf("profiles"));
  assert.equal(h.log.filter((l) => l === "> /api/preferences").length, 1, "one preferences request");
  assert.ok(!order.includes("drawn"), "the list, usage and profiles never waited for the chat");
  h.pending.get("chat c1").resolve();
  await shown;
  assert.ok(h.log.includes("drawn"));
});

test("a preferences answer that arrives before /api/me waits for it and is used once", async () => {
  const h = harness();
  const meRequest = h.context.start();
  h.pending.get("/api/preferences").resolve({ agent_id: "nova" });
  await h.tick();
  h.pending.get("/api/me").resolve(h.context.me);
  const shown = h.context.showApp(await meRequest);
  await h.tick();
  assert.ok(h.log.includes("> chat c1"));
  assert.equal(h.log.filter((l) => l === "> /api/preferences").length, 1);
  h.pending.get("chat c1").resolve();
  await shown;
});

test("a login after the page load reads the preferences itself (the boot request is not reused)", async () => {
  const h = harness();
  h.context.start();
  h.state.session++;   // showLogin ran: the boot request belongs to a session that is gone
  const shown = h.context.showApp(h.context.me);
  await h.tick();
  assert.equal(h.log.filter((l) => l === "> /api/preferences").length, 2, "a fresh request for the new session");
  h.pending.get("/api/preferences").resolve({ agent_id: "nova" });
  await h.tick();
  h.pending.get("chat c1").resolve();
  await shown;
});

test("the boot request is taken once: a second login reads the preferences again", async () => {
  const h = harness();
  h.context.start();
  assert.ok(h.context.takeBootPreferences());
  assert.equal(h.context.takeBootPreferences(), null);
});

test("a failed /api/me or preferences request leaves no unhandled rejection and starts nothing else", async () => {
  const h = harness();
  const meRequest = h.context.start().catch((e) => e.message);
  h.pending.get("/api/preferences").reject(new Error("not logged in"));
  h.pending.get("/api/me").reject(new Error("not logged in"));
  assert.equal(await meRequest, "not logged in");
  await h.tick();
  assert.deepEqual(h.log, ["> /api/preferences", "> /api/me"]);
});

test("preferences that fail after /api/me succeeded are reported where the page used to report them", async () => {
  const h = harness();
  const meRequest = h.context.start();
  h.pending.get("/api/me").resolve(h.context.me);
  const shown = h.context.showApp(await meRequest);
  h.pending.get("/api/preferences").reject(new Error("offline"));
  await shown;
  assert.ok(h.log.includes("error offline"));
  assert.ok(!h.log.some((l) => l.startsWith("> chat")));
});

test("a session change while the preferences are in flight opens nothing", async () => {
  const h = harness();
  const meRequest = h.context.start();
  h.pending.get("/api/me").resolve(h.context.me);
  const shown = h.context.showApp(await meRequest);
  h.state.session++;   // logout or a new login
  h.pending.get("/api/preferences").resolve({ agent_id: "nova" });
  await shown;
  assert.ok(!h.log.some((l) => l.startsWith("> chat") || l === "chats" || l === "usage" || l === "profiles"));
});

test("a pane starts its chat request as soon as the preferences are back, and asks for no list, usage or profiles before it", async () => {
  const h = harness({ pane: true });
  const meRequest = h.context.start();
  assert.deepEqual(h.log, ["> /api/preferences", "> /api/me"]);
  h.pending.get("/api/me").resolve(h.context.me);
  const shown = h.context.showApp(await meRequest);
  h.pending.get("/api/preferences").resolve({ agent_id: "nova" });
  await h.tick();
  assert.deepEqual(h.log.slice(2), ["select nova", "> chat c1"]);
  assert.ok(!h.log.includes("chats"));
  assert.ok(!h.log.includes("profiles"), "the models are asked after the chat is drawn");
  h.pending.get("chat c1").resolve();
  await shown;
  assert.equal(h.log.at(-1), "profiles");
});
