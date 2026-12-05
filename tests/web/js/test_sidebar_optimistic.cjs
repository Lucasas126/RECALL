const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");
const vm = require("node:vm");

// The sidebar follows the user's actions before the server answers: addChatRow, finishChatRow and the delete path.
const source = readFileSync(path.join(__dirname, "..", "..", "..", "src", "web", "static", "app.js"), "utf8");
const fn = (name) => source.match(new RegExp(`function ${name}\\([\\s\\S]*?\\r?\\n\\}\\r?\\n`))[0];
const deleteBody = source.match(/async function deleteChat\(chat\) \{[\s\S]*?\r?\n\}\r?\n/)[0];

function harness(navChats) {
  const drawn = [];
  const state = { navChats, user: { agents: [{ id: "a", name: "Agent A" }] } };
  const context = vm.createContext({
    state, drawn,
    renderChatList: (chats) => { state.navChats = chats; drawn.push(chats); },  // the real one remembers the list in paintNavAttention
  });
  vm.runInContext(`${fn("addChatRow")}\n${fn("finishChatRow")}\nthis.addChatRow = addChatRow; this.finishChatRow = finishChatRow;`, context);
  return { context, drawn };
}

const chat = (id, extra = {}) => ({ id, agent_id: "a", turns: 1, ...extra });

test("a new chat is drawn first at once and the unused empty ones leave the list", () => {
  const { context, drawn } = harness([chat("old"), chat("empty", { turns: 0 }), chat("unread", { turns: 0, unread: true })]);
  context.addChatRow({ id: "new", title: "" }, "a");
  assert.equal(drawn.length, 1);
  assert.equal(drawn[0].map((c) => c.id).join(), "new,old,unread");
  assert.equal(drawn[0][0].agent_name, "Agent A");
  assert.equal(drawn[0][0].turns, 0);
});

test("a reply that ends stops working at once and the unread dot shows only when asked", () => {
  const { context, drawn } = harness([chat("c1", { active: true }), chat("c2", { active: true })]);
  context.finishChatRow("a", "c1", true);
  assert.equal(JSON.stringify(drawn[0].map((c) => [c.active, Boolean(c.unread)])), "[[false,true],[true,false]]");
  context.finishChatRow("a", "c2", false);
  assert.equal(JSON.stringify(drawn[1].map((c) => [c.active, Boolean(c.unread)])), "[[false,true],[false,false]]");
});

test("a chat the list does not show is left alone", () => {
  const { context, drawn } = harness([chat("c1")]);
  context.finishChatRow("a", "other", true);
  assert.equal(drawn.length, 0);
});

test("delete removes the row before the request and does not wait for the list afterwards", () => {
  const before = deleteBody.indexOf("renderChatList(");
  const request = deleteBody.indexOf('method: "DELETE"');
  assert.ok(before > 0 && before < request, "the row must leave the list before the DELETE request");
  assert.match(deleteBody.trimEnd(), /\n  refreshChats\(\)\.catch\(\(\) => \{\}\);\n\}$/, "the closing refresh is not awaited");
  assert.match(deleteBody, /catch \(err\) \{\s*if \(session === state.session\) refreshChats/, "a failed delete brings the row back");
});
