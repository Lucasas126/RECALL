"use strict";
// Dropping a "New chat" button on the split view: the blank pane shell is warmed during the drag and bound to the chat after
// the drop created it; the create request carries the page lease (no list request); warm frames survive the async creation and
// never leak. Pure helpers run for real; the page wiring is checked on the sources.
const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");
const vm = require("node:vm");
const sv = require("../../../src/web/static/splitview.js");

const dir = path.join(__dirname, "..", "..", "..", "src", "web", "static");
const app = readFileSync(path.join(dir, "app.js"), "utf8");
const split = readFileSync(path.join(dir, "splitview.js"), "utf8");
const grab = (source, start, end) => source.slice(source.indexOf(start), source.indexOf(end, source.indexOf(start)));

const store = () => { const gone = []; const s = sv.createWarmStore((entry) => gone.push(entry.name)); return { s, gone }; };

test("a cancelled drag removes every warm frame", () => {
  const { s, gone } = store();
  s.set("shell", { name: "shell" }); s.set("a/1", { name: "anchor" });
  s.cool();
  assert.deepEqual(gone.sort(), ["anchor", "shell"]);
  assert.equal(s.size(), 0);
});

test("held frames survive the drag ending while the chat is created, and are adopted", () => {
  const { s, gone } = store();
  s.set("shell", { name: "shell" }); s.set("a/1", { name: "anchor" }); s.set("other", { name: "other" });
  const hold = s.hold(["shell", "a/1"]);
  s.cool();                                   // hideDrop runs at the drop
  assert.deepEqual(gone, ["other"], "only what is not held goes");
  assert.equal(hold.give("shell", "a/2"), true);   // the chat exists: the shell becomes its pane
  hold.give("a/1", "a/1");
  hold.release();
  assert.deepEqual(gone, ["other"], "adopted frames are not removed by the release");
  assert.equal(s.take("a/2").name, "shell");
  assert.equal(s.take("a/1").name, "anchor");
});

test("a failed, refused or session-changed drop releases everything held (no leak)", () => {
  const { s, gone } = store();
  s.set("shell", { name: "shell" }); s.set("a/1", { name: "anchor" });
  const hold = s.hold(["shell", "a/1"]);
  s.cool();
  hold.release();
  hold.release();   // twice is harmless
  assert.deepEqual(gone.sort(), ["anchor", "shell"]);
  assert.equal(s.size(), 0);
});

test("concurrent holds are independent and clear() drops them all", () => {
  const { s, gone } = store();
  s.set("shell", { name: "one" });
  const first = s.hold(["shell"]);
  s.set("shell", { name: "two" });
  const second = s.hold(["shell"]);
  first.release();
  assert.deepEqual(gone, ["one"]);
  assert.equal(s.size(), 1);
  s.clear();
  assert.deepEqual(gone, ["one", "two"]);
  second.release();
  assert.deepEqual(gone, ["one", "two"], "already gone, not removed twice");
});

const origin = "https://example.test";
const parent = {};
const msg = (extra = {}, over = {}) => ({ origin, source: parent, data: { type: sv.MESSAGE_TYPE, ...sv.bindMessage("agent-a", "chat-1"), ...extra }, ...over });

test("only the owner window, same origin, with ids can bind a shell pane", () => {
  const ctx = { origin, parent };
  assert.deepEqual(sv.bindRequest(msg(), ctx), { agentId: "agent-a", chatId: "chat-1" });
  assert.equal(sv.bindRequest(msg({}, { origin: "https://other.test" }), ctx), null);
  assert.equal(sv.bindRequest(msg({}, { source: {} }), ctx), null, "another window");
  assert.equal(sv.bindRequest(msg({ type: "x" }), ctx), null);
  assert.equal(sv.bindRequest(msg({ action: "layout" }), ctx), null);
  assert.equal(sv.bindRequest(msg({ chatId: "" }), ctx), null);
  assert.equal(sv.bindRequest(msg({ agentId: 5 }), ctx), null);
  assert.equal(sv.bindRequest(null, ctx), null);
});

test("the shell address names no chat and no agent", () => {
  assert.equal(sv.paneShellUrl(), "/?pane=1#shell");
  assert.ok(!/chat\//.test(sv.paneShellUrl()));
});

test("the drag warms the shell only for a New chat button, and not while a creation is running", () => {
  const dragstart = grab(split, "function startDrag(", "list.addEventListener(\"dragstart\"");
  assert.match(dragstart, /payload\.kind === "new"\) \{ if \(here\) warmUp\(here\.agentId, here\.chatId\); if \(!creatingNew\) warmShell\(\);/);
});

test("dropNew holds the frames before awaiting, binds only after creation, and always releases", () => {
  const body = grab(split, "async function dropNew(", "function openSingle");
  assert.ok(body.indexOf("warm.hold(") < body.indexOf("await createChatForPane"), "held before the async creation");
  assert.ok(body.indexOf("await createChatForPane") < body.indexOf("hold.give(SHELL_KEY"), "nothing is bound before the chat exists");
  assert.match(body, /finally \{[\s\S]*hold\.release\(\)[\s\S]*creatingNew = false/);
  assert.match(body, /session !== state\.session\) return;/, "a session change gives the drop up");
  assert.match(body, /if \(zone && zone\.mode === "focus"\) return;/);
});

test("the owner sends the bind on ready and on drop; a pane that loaded its chat is left alone", () => {
  assert.match(split, /if \(action === "ready"\) \{ pushLayout\(entry\[1\]\); sendBind\(entry\[0\]\);/);
  assert.match(split, /bindings\.delete\(entry\[0\]\)/);
  assert.match(grab(split, "function sendBind", "function relabel"), /postMessage\([\s\S]*root\.location\.origin\)/, "same-origin target only");
});

test("a shell pane waits for the bind after loading its session and never writes preferences", () => {
  const pane = grab(app, "if (IS_PANE) {", "requestModelProfiles();\n      return;");
  assert.ok(pane.indexOf("refreshPreferences({ models: false, preloaded })") < pane.indexOf("waitBind()"));
  assert.ok(pane.indexOf("waitBind()") < pane.indexOf("restoreChat(route)"));
  assert.ok(!/savePreferences/.test(pane));
});

// createChatForPane / createNewChat on a fake server
function harness({ createFails = false } = {}) {
  const calls = [];
  const state = { session: 1, agentId: "agent-a", modelBusy: false, settingsBusy: false, user: { id: "u" }, navChats: [] };
  const errors = [];
  const src = [
    app.match(/async function createNewChat\([\s\S]*?\r?\n\}\r?\n/)[0],
    app.match(/async function createChatForPane\([\s\S]*?\r?\n\}\r?\n/)[0],
    "this.createChatForPane = createChatForPane;",
  ].join("\n");
  const ctx = vm.createContext({
    state, PAGE_ID: "p1", errors,
    api: async (url, opts = {}) => { calls.push({ url, method: opts.method ?? "GET", body: opts.body ? JSON.parse(opts.body) : null }); if (createFails) throw new Error("boom"); return { id: "chat-9" }; },
    refreshPreferences: async () => ({ agent_id: "agent-a" }),
    selectAgent: async () => {}, renderNoAgents: () => {}, addChatRow: () => {},
    beginLoading: () => () => {}, addMessage: () => ({ error: (e) => errors.push(e.message) }),
  });
  vm.runInContext(src, ctx);
  return { ctx, calls, errors, state };
}

test("creating a chat for a pane is one POST that carries the page lease, with no list request", async () => {
  const { ctx, calls } = harness();
  const made = await ctx.createChatForPane({ disposable: false });
  assert.deepEqual({ ...made }, { agentId: "agent-a", chatId: "chat-9" });
  assert.equal(calls.length, 1);
  assert.equal(calls[0].method, "POST");
  assert.deepEqual({ ...calls[0].body }, { page: "p1-new" });
});

test("a disposable chat keeps its flag next to the lease; a failure shows its error and leases nothing", async () => {
  const ok = harness();
  await ok.ctx.createChatForPane({ disposable: true });
  assert.deepEqual({ ...ok.calls[0].body }, { disposable: true, page: "p1-new" });
  const bad = harness({ createFails: true });
  assert.equal(await bad.ctx.createChatForPane({}), null);
  assert.deepEqual(bad.errors, ["boom"]);
});

test("the normal new chat still posts without a body", () => {
  assert.match(app, /Object\.keys\(body\)\.length \? \{ body: JSON\.stringify\(body\) \} : \{\}/);
});
