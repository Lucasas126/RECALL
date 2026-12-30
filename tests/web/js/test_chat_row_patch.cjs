"use strict";
// patchChatRows: dot patches from the event stream (and optimistic local clears) redraw the sidebar rows with no request.
const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");
const vm = require("node:vm");

const source = readFileSync(path.join(__dirname, "..", "..", "..", "src", "web", "static", "app.js"), "utf8");
const start = source.indexOf("function patchChatRows");
const block = source.slice(start, source.indexOf("// The side panel is collapsed on a phone", start));

function run(chats) {
  const drawn = [];
  const context = vm.createContext({ state: { navChats: chats }, renderChatList: (list) => { drawn.push(list); context.state.navChats = list; } });
  vm.runInContext(`${block}\nthis.patchChatRows = patchChatRows;`, context);
  return { patch: context.patchChatRows, drawn };
}
const chats = () => [
  { agent_id: "atlas", id: "c1", unread: true, pending_approvals: 1, active: false },
  { agent_id: "nova", id: "c1", unread: false, pending_approvals: 0, active: false },
];

test("a patch changes only its own chat and only the dot fields", () => {
  const { patch, drawn } = run(chats());
  patch([{ agent_id: "atlas", chat_id: "c1", unread: false, pending_approvals: 0, active: true, title: "x" }]);
  assert.equal(drawn.length, 1);
  assert.deepEqual(JSON.parse(JSON.stringify(drawn[0][0])), { agent_id: "atlas", id: "c1", unread: false, pending_approvals: 0, active: true });
  assert.equal(drawn[0][1].unread, false);
});

test("nothing is drawn for an unknown chat, an unchanged value or a malformed patch", () => {
  const { patch, drawn } = run(chats());
  patch([{ agent_id: "atlas", chat_id: "other", unread: true }]);
  patch([{ agent_id: "atlas", chat_id: "c1", unread: true }]);
  patch([{ agent_id: "atlas", chat_id: "c1", unread: "yes", pending_approvals: -2, active: 1 }]);
  patch([]);
  patch(null);
  assert.equal(drawn.length, 0);
});
