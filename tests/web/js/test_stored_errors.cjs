const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");
const vm = require("node:vm");

const source = readFileSync(path.join(__dirname, "..", "..", "..", "src", "web", "static", "app.js"), "utf8");
function groupErrorTurns() {
  const code = source.match(/function groupErrorTurns\([\s\S]*?\r?\n\}\r?\n/)[0];
  const context = vm.createContext({});
  vm.runInContext(`${code}\nthis.groupErrorTurns = groupErrorTurns;`, context);
  return context.groupErrorTurns;
}

const turn = (code, message, id, extra = {}) => ({ role: "error", error: { code, message }, error_id: id, ...extra });

test("repeats of one code collapse into a single group with a count", () => {
  const groups = groupErrorTurns()([turn("rate_limited", "a", "1"), turn("rate_limited", "a", "2"), turn(null, "boom", "3")]);
  assert.equal(groups.length, 2);
  assert.equal(groups[0].count, 2);
  assert.deepEqual([...groups[0].ids], ["1", "2"]);
  assert.equal(groups[1].count, 1);
});

test("dismissed errors and other roles are left out", () => {
  const groups = groupErrorTurns()([turn("x", "m", "1", { dismissed: true }), { role: "user", content: "hi" }, turn("x", "m", "2")]);
  assert.equal(groups.length, 1);
  assert.deepEqual([...groups[0].ids], ["2"]);
});

test("errors with no code are grouped by their text", () => {
  const groups = groupErrorTurns()([turn(null, "a", "1"), turn(null, "b", "2"), turn(null, "a", "3")]);
  assert.deepEqual([...groups.map((g) => g.count)], [2, 1]);
});

test("only a server-authorized error ID is retriable in a grouped card", () => {
  const [group] = groupErrorTurns()([
    turn("chatgpt_quota", "wait", "1"),
    turn("chatgpt_quota", "wait", "2", { retryable: true }),
  ]);
  assert.equal(group.retryId, "2");
  assert.deepEqual([...group.ids], ["1", "2"]);
  assert.equal(groupErrorTurns()([turn("chatgpt_quota", "wait", "3")])[0].retryId, null);
});

test("Retry is primary, before the model action, and a double click calls it once", async () => {
  const code = source.match(/function errorCard\([\s\S]*?\r?\n\}\r?\n/)[0];
  const makeNode = () => ({
    children: [], events: {}, append(...nodes) { this.children.push(...nodes); }, setAttribute() {},
    addEventListener(name, callback) { this.events[name] = callback; }, remove() { this.removed = true; },
  });
  const context = vm.createContext({
    document: { createElement: makeNode }, ICONS: {}, tr: (text) => ({ Retry: "Reintentar", Dismiss: "Descartar" })[text] || text,
    normalizeError: (error) => error, errorCardDetail: () => "",
    errorInfo: () => ({ title: "Busy", action: "choose-model", label: "Choose another model" }),
  });
  vm.runInContext(code, context);
  let finish, attempts = 0, dismissed = 0;
  const retry = () => { attempts++; return new Promise((resolve) => { finish = resolve; }); };
  const actions = (card) => card.children[1].children.at(-1).children;
  const [first, model, dismiss] = actions(context.errorCard({}, () => { dismissed++; }, 1, retry));
  assert.equal(first.textContent, "Reintentar");
  assert.equal(first.className, "primary");
  assert.equal(model.className, "secondary");
  assert.equal(dismiss.textContent, "Descartar");
  const pending = first.events.click();
  await first.events.click();
  assert.equal(attempts, 1);
  finish("unavailable");
  await pending;
  assert.equal(first.removed, true);
  dismiss.events.click();
  assert.equal(dismissed, 1);
  assert.deepEqual(actions(context.errorCard({})).map((item) => item.textContent), ["Choose another model", "Descartar"]);
});

test("Retry is scoped to the current pane chat, blocked while busy and never sends input", () => {
  const code = source.match(/function retryChatError\([\s\S]*?\r?\n\}\r?\n/)[0];
  const state = { modelBusy: false };
  let busy = false;
  const calls = [];
  const context = vm.createContext({ state, isCurrent: (target) => target.session === 1,
    isGenerating: () => busy, followReply: (...args) => { calls.push(args); }, IS_PANE: true });
  vm.runInContext(code, context);
  const target = { agentId: "example-agent", chatId: "example-chat", session: 1 };
  const accepted = () => {};
  assert.equal(context.retryChatError({ ...target, session: 0 }, "error-id", accepted), "unavailable");
  busy = true;
  context.retryChatError(target, "error-id", accepted);
  busy = false;
  state.modelBusy = true;
  context.retryChatError(target, "error-id", accepted);
  state.modelBusy = false;
  context.retryChatError(target, "error-id", accepted);
  assert.equal(calls.length, 1);
  assert.deepEqual(calls[0].slice(0, 3), ["example-agent", "example-chat", 0]);
  assert.equal(calls[0][3].retry.id, "error-id");
  assert.equal(calls[0][3].retry.accepted, accepted);
});
