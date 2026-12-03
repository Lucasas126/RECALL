"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const sv = require("../../../src/web/static/splitview.js");

const mem = () => { const m = new Map(); return { getItem: (k) => (m.has(k) ? m.get(k) : null), setItem: (k, v) => m.set(k, String(v)), removeItem: (k) => m.delete(k) }; };
const two = () => {
  let s = sv.emptyState();
  s = { panes: [{ agentId: "a", chatId: "1", size: 1 }], focus: "a/1" };
  return sv.addPane(s, { agentId: "a", chatId: "2" }, "right").split;
};

test("pane url encodes ids", () => {
  assert.equal(sv.paneUrl("example_agent", "c 1"), "/?pane=1#chat/example_agent/c%201");
});

test("eligibility: width, pointer, pane", () => {
  assert.equal(sv.splitEligible({ width: 1200, finePointer: true, pane: false }), true);
  assert.equal(sv.splitEligible({ width: 1099, finePointer: true, pane: false }), false);
  assert.equal(sv.splitEligible({ width: 1600, finePointer: false, pane: false }), false);
  assert.equal(sv.splitEligible({ width: 1600, finePointer: true, pane: true }), false);
});

test("drop side from position", () => {
  const rect = { left: 100, width: 400 };
  assert.equal(sv.dropSide(200, rect), "left");
  assert.equal(sv.dropSide(300, rect), "right");
  assert.equal(sv.dropSide(450, rect), "right");
});

test("addPane left/right keeps sizes summing to 1 and focuses the new one", () => {
  const s = two();
  assert.deepEqual(s.panes.map((p) => p.chatId), ["1", "2"]);
  const l = sv.addPane(s, { agentId: "b", chatId: "9" }, "left");
  assert.equal(l.index, 0);
  assert.equal(l.split.focus, "b/9");
  assert.ok(Math.abs(l.split.panes.reduce((a, p) => a + p.size, 0) - 1) < 1e-9);
});

test("an open chat is focused, not duplicated", () => {
  const r = sv.addPane(two(), { agentId: "a", chatId: "1" }, "right");
  assert.equal(r.added, false);
  assert.equal(r.split.panes.length, 2);
  assert.equal(r.split.focus, "a/1");
});

test("removePane renormalizes and moves focus", () => {
  const s = sv.addPane(two(), { agentId: "a", chatId: "3" }, "right").split;
  const r = sv.removePane(s, 2);
  assert.equal(r.panes.length, 2);
  assert.ok(Math.abs(r.panes.reduce((a, p) => a + p.size, 0) - 1) < 1e-9);
  assert.equal(r.focus, "a/2");
  assert.equal(sv.removePane(s, 9), s);
});

test("replaceFocused swaps the focused pane or focuses an open chat", () => {
  const s = { ...two(), focus: "a/1" };
  const r = sv.replaceFocused(s, "a", "7");
  assert.equal(r.replaced, true);
  assert.deepEqual(r.split.panes.map((p) => p.chatId), ["7", "2"]);
  const f = sv.replaceFocused(s, "a", "2");
  assert.equal(f.replaced, false);
  assert.equal(f.index, 1);
  assert.equal(sv.replaceFocused(sv.emptyState(), "a", "1").index, -1);
});

test("paneChatChanged follows the pane and its focus", () => {
  const s = { ...two(), focus: "a/1" };
  const r = sv.paneChatChanged(s, 0, "a", "5");
  assert.equal(r.panes[0].chatId, "5");
  assert.equal(r.focus, "a/5");
  assert.equal(sv.paneChatChanged(s, 0, "a", "1"), s);
});

test("resizeSizes respects the minimum", () => {
  assert.deepEqual(sv.resizeSizes([0.5, 0.5], 0, 0.1, 0.2).map((x) => +x.toFixed(2)), [0.6, 0.4]);
  assert.deepEqual(sv.resizeSizes([0.5, 0.5], 0, 0.45, 0.2).map((x) => +x.toFixed(2)), [0.8, 0.2]);
  assert.deepEqual(sv.resizeSizes([0.5, 0.5], 0, -0.9, 0.2).map((x) => +x.toFixed(2)), [0.2, 0.8]);
  assert.deepEqual(sv.resizeSizes([0.5, 0.5], 1, 0.1, 0.2), [0.5, 0.5]);
});

test("persistence round trip, per user, under two panes removes the entry", () => {
  const st = mem();
  sv.saveSplit(st, "user-a", two());
  assert.equal(sv.loadSplit(st, "user-a").panes.length, 2);
  assert.equal(sv.loadSplit(st, "user-b").panes.length, 0);
  sv.saveSplit(st, "user-a", sv.emptyState());
  assert.equal(st.getItem("splitView:user-a"), null);
});

test("loadSplit survives garbage, duplicates and bad sizes", () => {
  const st = mem();
  st.setItem("splitView:u", "{nope");
  assert.deepEqual(sv.loadSplit(st, "u"), sv.emptyState());
  st.setItem("splitView:u", JSON.stringify({ panes: [{ agentId: "a", chatId: "1", size: -1 }, { agentId: "a", chatId: "1", size: 1 }, { agentId: "a" }, { agentId: "a", chatId: "2", size: 1 }], focus: "zz" }));
  const r = sv.loadSplit(st, "u");
  assert.equal(r.panes.length, 2);
  assert.equal(r.focus, null);
  assert.ok(Math.abs(r.panes[0].size - 0.5) < 1e-9);
});
