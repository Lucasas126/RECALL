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

test("distinct agents: one entry per agent, in pane order", () => {
  const split = { panes: [{ agentId: "a", chatId: "1" }, { agentId: "b", chatId: "1" }, { agentId: "a", chatId: "2" }], focus: null };
  assert.deepEqual(sv.distinctAgents(split), ["a", "b"]);
  assert.deepEqual(sv.distinctAgents(sv.emptyState()), []);
});

test("rightmost pane follows the order of the panes", () => {
  let split = { panes: [{ agentId: "a", chatId: "1", size: 1 }], focus: "a/1" };
  assert.equal(sv.layoutMessage(split, 0, false).rightmost, true);
  split = sv.addPane(split, { agentId: "b", chatId: "1" }, "right").split;
  assert.equal(sv.layoutMessage(split, 0, false).rightmost, false);
  assert.equal(sv.layoutMessage(split, 1, true).rightmost, true);
  assert.equal(sv.layoutMessage(split, 1, true).filesOpen, true);
  split = sv.addPane(split, { agentId: "c", chatId: "1" }, "left").split;   // a new left pane changes nothing at the right
  assert.equal(sv.layoutMessage(split, 2, false).rightmost, true);
  split = sv.removePane(split, 2);
  assert.equal(sv.layoutMessage(split, 1, false).rightmost, true);
  assert.equal(sv.layoutMessage(split, 0, false).rightmost, false);
  assert.equal(sv.layoutMessage(split, -1, false).rightmost, false);
});

test("files requests from a pane are validated", () => {
  const T = sv.MESSAGE_TYPE;
  assert.deepEqual(sv.filesRequest({ type: T, action: "files-toggle" }), { action: "toggle" });
  assert.equal(sv.filesRequest({ type: "other", action: "files-toggle" }), null);
  assert.equal(sv.filesRequest({ type: T, action: "focus" }), null);
  assert.deepEqual(sv.filesRequest({ type: T, action: "files-card", card: { root: "mind_palace", path: "a.md", agent: "nova", name: "a.md", extra: 1 } }),
    { action: "open", card: { root: "mind_palace", path: "a.md", agent: "nova", name: "a.md" } });
  assert.equal(sv.filesRequest({ type: T, action: "files-card", live: true, card: { root: "r", path: "p", agent: "x" } }).action, "receive");
  assert.equal(sv.filesRequest({ type: T, action: "files-card", card: { root: "r", path: "p" } }), null);
  assert.equal(sv.filesRequest({ type: T, action: "files-card", card: { root: 1, path: "p", agent: "x" } }), null);
});

test("movePane reorders panes and keeps their sizes", () => {
  const split = { panes: [{ agentId: "a", chatId: "1", size: 0.5 }, { agentId: "b", chatId: "1", size: 0.3 }, { agentId: "c", chatId: "1", size: 0.2 }], focus: "a/1" };
  const moved = sv.movePane(split, 0, 2);
  assert.deepEqual(moved.panes.map((p) => p.agentId), ["b", "c", "a"]);
  assert.deepEqual(moved.panes.map((p) => p.size), [0.3, 0.2, 0.5]);
  assert.equal(moved.focus, "a/1");
  assert.equal(sv.movePane(split, 1, 1), split);
  assert.equal(sv.movePane(split, 0, 3), split);
  assert.equal(sv.movePane(split, -1, 0), split);
});

const reorderRects = [{ left: 0, right: 200 }, { left: 200, right: 400 }, { left: 400, right: 600 }];

test("reorderTarget passes a neighbour once the pointer is 35% into it, and goes back only near its far edge", () => {
  assert.equal(sv.reorderTarget(reorderRects, 0, 50), 0);
  assert.equal(sv.reorderTarget(reorderRects, 0, 265), 0);   // 32% into pane 1
  assert.equal(sv.reorderTarget(reorderRects, 0, 275), 1);   // 37% into pane 1
  assert.equal(sv.reorderTarget(reorderRects, 0, 460), 1);   // 30% into pane 2: not passed
  assert.equal(sv.reorderTarget(reorderRects, 0, 475), 2);   // 37% into pane 2: passed
  assert.equal(sv.reorderTarget(reorderRects, 0, 590), 2);
  assert.equal(sv.reorderTarget(reorderRects, 2, 590), 2);
  assert.equal(sv.reorderTarget(reorderRects, 2, 450), 2);   // 25% into the pane on the left: not passed to its left yet
  assert.equal(sv.reorderTarget(reorderRects, 2, 320), 1);   // more than 35% into pane 1 from its right edge: passed
  assert.equal(sv.reorderTarget(reorderRects, 1, 100), 0);
  assert.equal(sv.reorderTarget(reorderRects, 1, 300), 1);
});

test("reorderTarget does not flicker: after a swap the pointer is far from the swap-back point", () => {
  // two panes of 200px; the pointer is 40% into the right one, so the left one moves to slot 1
  assert.equal(sv.reorderTarget([{ left: 0, right: 200 }, { left: 200, right: 400 }], 0, 280), 1);
  // after the swap the dragged pane sits in the right slot and the neighbour in the left one
  assert.equal(sv.reorderTarget([{ left: 0, right: 200 }, { left: 200, right: 400 }], 1, 280), 1);   // stays
  assert.equal(sv.reorderTarget([{ left: 0, right: 200 }, { left: 200, right: 400 }], 1, 135), 1);   // 32% in from the right: still stays
  assert.equal(sv.reorderTarget([{ left: 0, right: 200 }, { left: 200, right: 400 }], 1, 120), 0);   // 40% in: back
});

test("only the leftmost pane gets the side list button", () => {
  const split = { panes: [{ agentId: "a", chatId: "1", size: 0.5 }, { agentId: "b", chatId: "1", size: 0.5 }], focus: "a/1" };
  assert.equal(sv.layoutMessage(split, 0, false, true).leftmost, true);
  assert.equal(sv.layoutMessage(split, 0, false, true).panelCollapsed, true);
  assert.equal(sv.layoutMessage(split, 1, false, false).leftmost, false);
});

test("reorderTarget is the slot the dragged pane lands in, and movePane puts it there", () => {
  const rects = [0, 1, 2, 3].map((i) => ({ left: i * 200, right: i * 200 + 200 }));
  for (let from = 0; from < 4; from++) {
    for (const x of [0, 250, 450, 650, 2000]) {
      const to = sv.reorderTarget(rects, from, x);
      assert.ok(to >= 0 && to <= 3);
      const split = { panes: [0, 1, 2, 3].map((i) => ({ agentId: "a", chatId: String(i), size: 1 })), focus: null };
      assert.equal(sv.movePane(split, from, to).panes[to].chatId, String(from));
    }
  }
});

// ---- chat dragged over open panes: replace or insert
const rects3 = [{ left: 0, right: 300 }, { left: 308, right: 608 }, { left: 616, right: 916 }];

test("dropZone: the body of a pane replaces it", () => {
  assert.deepEqual(sv.dropZone(150, rects3), { mode: "replace", index: 0 });
  assert.deepEqual(sv.dropZone(450, rects3), { mode: "replace", index: 1 });
  assert.deepEqual(sv.dropZone(760, rects3), { mode: "replace", index: 2 });
});

test("dropZone: a pane splits about 35% insert / 30% replace / 35% insert", () => {
  const one = [{ left: 0, right: 300 }, { left: 308, right: 608 }];
  assert.deepEqual(sv.dropZone(100, one), { mode: "insert", index: 0 });    // 33% in
  assert.deepEqual(sv.dropZone(110, one), { mode: "replace", index: 0 });
  assert.deepEqual(sv.dropZone(190, one), { mode: "replace", index: 0 });
  assert.deepEqual(sv.dropZone(200, one), { mode: "insert", index: 1 });    // 33% from the right edge
  assert.deepEqual(sv.dropZone(400, one), { mode: "insert", index: 1 });    // the left side of pane 1 is the same slot
});

test("dropZone: insert zones are at least 48px and at most 240px; a narrow pane keeps a replace middle", () => {
  const wide = [{ left: 0, right: 1200 }, { left: 1208, right: 2408 }];
  assert.deepEqual(sv.dropZone(235, wide), { mode: "insert", index: 0 });
  assert.deepEqual(sv.dropZone(245, wide), { mode: "replace", index: 0 });
  const narrow = [{ left: 0, right: 200 }, { left: 208, right: 408 }];
  assert.deepEqual(sv.dropZone(50, narrow), { mode: "insert", index: 0 });  // band 55: 35% of 200 is 70, capped by the 90px middle
  assert.deepEqual(sv.dropZone(60, narrow), { mode: "replace", index: 0 });
});

test("dropZone: gaps, pane sides and the row's ends insert at the exact place", () => {
  assert.deepEqual(sv.dropZone(304, rects3), { mode: "insert", index: 1 });
  assert.deepEqual(sv.dropZone(612, rects3), { mode: "insert", index: 2 });
  assert.deepEqual(sv.dropZone(310, rects3), { mode: "insert", index: 1 });    // right inside the left side of pane 1
  assert.deepEqual(sv.dropZone(595, rects3), { mode: "insert", index: 2 });    // right side of pane 1
  assert.deepEqual(sv.dropZone(5, rects3), { mode: "insert", index: 0 });
  assert.deepEqual(sv.dropZone(912, rects3), { mode: "insert", index: 3 });
  assert.deepEqual(sv.dropZone(-20, rects3), { mode: "insert", index: 0 });
  assert.deepEqual(sv.dropZone(990, rects3), { mode: "insert", index: 3 });
});

test("dropZone: without room only replace zones are offered", () => {
  const o = { canInsert: false };
  assert.deepEqual(sv.dropZone(302, rects3, o), { mode: "replace", index: 0 });
  assert.deepEqual(sv.dropZone(311, rects3, o), { mode: "replace", index: 1 });
  assert.deepEqual(sv.dropZone(990, rects3, o), { mode: "replace", index: 2 });
  assert.deepEqual(sv.dropZone(-5, rects3, o), { mode: "replace", index: 0 });
});

test("dropZone: a chat already open only focuses its pane; narrow panes keep a replace middle", () => {
  assert.deepEqual(sv.dropZone(450, rects3, { openIndex: 2 }), { mode: "focus", index: 2 });
  assert.deepEqual(sv.dropZone(30, [{ left: 0, right: 60 }]), { mode: "replace", index: 0 });
  assert.deepEqual(sv.dropZone(5, [], {}), { mode: "insert", index: 0 });
});

test("clampBarX keeps the insert bar inside the drop layer", () => {
  assert.equal(sv.clampBarX(0, 1200, 8), 8);
  assert.equal(sv.clampBarX(1200, 1200, 8), 1192);
  assert.equal(sv.clampBarX(600, 1200, 8), 600);
  assert.equal(sv.clampBarX(5, 10, 8), 5);
});

test("insertX and maxPanes", () => {
  assert.equal(sv.insertX(rects3, 0), 0);
  assert.equal(sv.insertX(rects3, 1), 304);
  assert.equal(sv.insertX(rects3, 3), 916);
  assert.equal(sv.maxPanes(1000), 3);
  assert.equal(sv.maxPanes(100), 2);
});

test("insertPane places the new pane in the middle; sizes keep summing to 1", () => {
  const r = sv.insertPane(two(), { agentId: "a", chatId: "9" }, 1);
  assert.deepEqual(r.split.panes.map((p) => p.chatId), ["1", "9", "2"]);
  assert.ok(Math.abs(r.split.panes.reduce((t, p) => t + p.size, 0) - 1) < 1e-9);
  assert.equal(r.index, 1);
  assert.equal(r.split.focus, "a/9");
  assert.equal(sv.insertPane(two(), { agentId: "a", chatId: "2" }, 0).added, false);
});

test("replacePane keeps place and width; an open chat only takes the focus", () => {
  const s = sv.resizeSizes ? { ...two(), panes: two().panes.map((p, i) => ({ ...p, size: i ? 0.7 : 0.3 })) } : two();
  const r = sv.replacePane(s, 1, "b", "7");
  assert.equal(r.replaced, true);
  assert.deepEqual(r.split.panes.map((p) => [p.agentId, p.chatId, p.size]), [["a", "1", 0.3], ["b", "7", 0.7]]);
  assert.equal(r.split.focus, "b/7");
  const same = sv.replacePane(s, 0, "a", "2");
  assert.equal(same.replaced, false);
  assert.equal(same.index, 1);
  assert.deepEqual(same.split.panes, s.panes);
  assert.equal(sv.replacePane(s, 5, "b", "7").index, -1);
});

test("sidebar marks: the hidden single chat loses 'active' while columns show and gets it back when they close", () => {
  const s = two();   // panes a/1 and a/2
  const base = { mounted: true, showing: true, wasShowing: false, current: "a/1" };
  assert.deepEqual(sv.rowMarks(s, "a/1", base), { inPane: true, focus: false, active: false });
  assert.deepEqual(sv.rowMarks(s, "a/3", base), { inPane: false, focus: false, active: false });
  // closed: nothing is in a pane, the page's chat is marked active again
  const closed = { mounted: false, showing: false, wasShowing: true, current: "a/1" };
  assert.deepEqual(sv.rowMarks(sv.emptyState(), "a/1", closed), { inPane: false, focus: false, active: true });
  assert.equal(sv.rowMarks(sv.emptyState(), "a/2", closed).active, false);
  // a normal single-chat redraw is left to the list
  assert.equal(sv.rowMarks(sv.emptyState(), "a/1", { ...closed, wasShowing: false }).active, null);
});

test("drag payloads: an existing chat or a chat to create, nothing else", () => {
  assert.deepEqual(sv.parsePayload(JSON.stringify(sv.chatPayload("a", "1"))), { kind: "chat", agentId: "a", chatId: "1" });
  assert.deepEqual(sv.parsePayload(JSON.stringify(sv.newChatPayload(true))), { kind: "new", disposable: true });
  assert.deepEqual(sv.parsePayload(JSON.stringify(sv.newChatPayload(false))), { kind: "new", disposable: false });
  assert.deepEqual(sv.parsePayload('{"kind":"new","disposable":"yes"}'), { kind: "new", disposable: false });
  for (const bad of ["", "nope", "null", "[]", '{"agentId":"a"}', '{"kind":"other","agentId":"a","chatId":"1"}', '{"agentId":1,"chatId":"1"}']) {
    assert.equal(sv.parsePayload(bad), null, bad);
  }
});

test("a chat to create is never open in a pane, so it has no focus zone", () => {
  const s = two();
  assert.equal(sv.openIndexOf(s, sv.parsePayload(JSON.stringify(sv.chatPayload("a", "2")))), 1);
  assert.equal(sv.openIndexOf(s, sv.parsePayload(JSON.stringify(sv.chatPayload("a", "9")))), -1);
  assert.equal(sv.openIndexOf(s, sv.newChatPayload(false)), -1);
  assert.equal(sv.openIndexOf(s, null), -1);
  const rects = [{ left: 0, right: 300 }, { left: 300, right: 600 }];
  const zone = sv.dropZone(450, rects, { openIndex: sv.openIndexOf(s, sv.newChatPayload(true)) });
  assert.equal(zone.mode, "replace");
  assert.equal(zone.index, 1);
});

test("a created chat lands where the drop was: replace, insert, or beside the chat on screen", () => {
  const s = two();
  const replaced = sv.replacePane(s, 0, "a", "new1");
  assert.equal(replaced.replaced, true);
  assert.deepEqual(replaced.split.panes.map((p) => p.chatId), ["new1", "2"]);
  const inserted = sv.insertPane(s, { agentId: "a", chatId: "new2" }, 1);
  assert.deepEqual(inserted.split.panes.map((p) => p.chatId), ["1", "new2", "2"]);
  const first = sv.addPane({ panes: [{ agentId: "a", chatId: "1", size: 1 }], focus: "a/1" }, { agentId: "a", chatId: "new3" }, "left");
  assert.deepEqual(first.split.panes.map((p) => p.chatId), ["new3", "1"]);
});

test("viewerRequest: only plain, same-origin, bounded pictures and PDFs from a pane pass", () => {
  const T = sv.MESSAGE_TYPE, O = "http://localhost:8000";
  const ok = (d) => sv.viewerRequest({ type: T, action: "viewer", ...d }, O);
  const img = (src, name = "n") => ({ src, name });
  assert.deepEqual(ok({ kind: "image", images: [img("data:image/png;base64,AAAA"), img(O + "/api/x.png")], index: 1 }),
    { kind: "image", images: [img("data:image/png;base64,AAAA"), img(O + "/api/x.png")], index: 1 });
  assert.deepEqual(ok({ kind: "pdf", src: "data:application/pdf;base64,AAAA", name: "a.pdf" }), { kind: "pdf", src: "data:application/pdf;base64,AAAA", name: "a.pdf" });
  assert.equal(sv.viewerRequest({ type: "other", action: "viewer", kind: "pdf", src: "/a.pdf" }, O), null);
  assert.equal(sv.viewerRequest({ type: T, action: "focus" }, O), null);
  assert.equal(ok({ kind: "image", images: [img("https://example.org/x.png")], index: 0 }), null);   // another origin
  assert.equal(ok({ kind: "image", images: [img("javascript:alert(1)")], index: 0 }), null);
  assert.equal(ok({ kind: "image", images: [img("data:text/html;base64,AAAA")], index: 0 }), null);
  assert.equal(ok({ kind: "pdf", src: "//example.org/a.pdf", name: "a" }), null);
  assert.equal(ok({ kind: "video", src: "/a" }), null);
  assert.equal(ok({ kind: "image", images: [], index: 0 }), null);
  assert.equal(ok({ kind: "image", images: Array.from({ length: 101 }, () => img("/a.png")), index: 0 }), null);
  assert.equal(ok({ kind: "image", images: [img(1)], index: 0 }), null);
  assert.equal(ok({ kind: "image", images: [img("/a.png")], index: 5 }).index, 0);   // an index out of range is clamped
  assert.equal(ok({ kind: "image", images: [img("/a.png", 7)], index: 0 }).images[0].name, "");
});

// ---- a pane asks the layout owner to show a Git project (task Git button inside a split pane)
test("git-open requests from a pane are validated", () => {
  const T = sv.MESSAGE_TYPE;
  const good = { type: T, action: "git-open", id: "r1", agent: "nova", root: "backend:atlas", path: "proj", section: "changes" };
  assert.deepEqual(sv.gitRequest(good), { id: "r1", agent: "nova", root: "backend:atlas", path: "proj", section: "changes" });
  assert.deepEqual(sv.gitRequest({ ...good, path: "", section: "bogus", extra: 1 }), { id: "r1", agent: "nova", root: "backend:atlas", path: "", section: "files" });
  for (const bad of [{ type: "x" }, { action: "files-card" }, { id: "" }, { id: 5 }, { agent: "" }, { root: "mind_palace" }, { root: "backend:" }, { path: 3 }, { path: "a".repeat(5000) }]) {
    assert.equal(sv.gitRequest({ ...good, ...bad }), null, JSON.stringify(bad));
  }
});

test("the owner answers a git-open: pane identity, visible split, then the panel's outcome", async () => {
  const request = { id: "r1", agent: "nova", root: "backend:atlas", path: "proj", section: "changes" };
  const calls = [];
  const panel = { openGitProjectOutcome: async (...args) => { calls.push(args); return { ok: true }; } };
  assert.deepEqual(await sv.answerGit(request, { agentId: "nova" }, true, panel), { ok: true });
  assert.deepEqual(calls, [["nova", "backend:atlas", "proj", { section: "changes" }]]);
  assert.deepEqual(await sv.answerGit(request, { agentId: "other" }, true, panel), { ok: false, reason: "agent" });
  assert.deepEqual(await sv.answerGit(request, { agentId: "nova" }, false, panel), { ok: false, reason: "hidden" });
  assert.deepEqual(await sv.answerGit(request, { agentId: "nova" }, true, null), { ok: false, reason: "panel" });
  const refused = { openGitProjectOutcome: async () => ({ ok: false, reason: "root" }) };
  assert.deepEqual(await sv.answerGit(request, { agentId: "nova" }, true, refused), { ok: false, reason: "root" });
  const broken = { openGitProjectOutcome: async () => { throw new Error("secret detail"); } };
  assert.deepEqual(await sv.answerGit(request, { agentId: "nova" }, true, broken), { ok: false, reason: "failed" });
  assert.equal(calls.length, 1);
});

test("the pane's git calls: result by id, unknown or late answers ignored, timeout", async () => {
  const sent = [];
  const timers = [];
  const calls = sv.gitCalls((m) => sent.push(m), { timeoutMs: 1000, setTimer: (fn, ms) => { timers.push({ fn, ms }); return timers.length; }, clearTimer() {} });
  const first = calls.open({ agent: "nova", root: "backend:atlas", path: "proj", section: "changes" });
  assert.equal(sent.length, 1);
  assert.equal(sent[0].action, "git-open");
  assert.equal(timers[0].ms, 1000);
  calls.receive({ type: sv.MESSAGE_TYPE, action: "git-result", id: "nope", ok: true });
  calls.receive({ type: sv.MESSAGE_TYPE, action: "git-result", id: sent[0].id, ok: false, reason: "root" });
  assert.deepEqual(await first, { ok: false, reason: "root" });
  calls.receive({ type: sv.MESSAGE_TYPE, action: "git-result", id: sent[0].id, ok: true });   // late duplicate: nothing pending
  const second = calls.open({ agent: "nova", root: "backend:atlas", path: "p", section: "changes" });
  assert.notEqual(sent[1].id, sent[0].id);
  timers[1].fn();
  assert.deepEqual(await second, { ok: false, reason: "timeout" });
  calls.receive({ type: sv.MESSAGE_TYPE, action: "git-result", id: sent[1].id, ok: true });   // answer after the timeout is dropped
  assert.deepEqual(calls.open({ agent: "", root: "x", path: "", section: "changes" }) instanceof Promise, true);
  assert.deepEqual(await calls.open({ agent: "", root: "x", path: "", section: "changes" }), { ok: false, reason: "invalid" });
});

// ---- a pane asks the layout owner to open an address written in its chat (explorer link)
test("address-open requests from a pane are validated", () => {
  const good = { type: sv.MESSAGE_TYPE, action: "address-open", id: "a1", agent: "nova", root: "notes", path: "~/x/y.py", folder: false, line: 7 };
  assert.deepEqual(sv.addressRequest(good), { id: "a1", agent: "nova", root: "notes", path: "~/x/y.py", folder: false, line: 7 });
  assert.deepEqual(sv.addressRequest({ ...good, folder: "yes", line: 0, extra: 1 }), { id: "a1", agent: "nova", root: "notes", path: "~/x/y.py", folder: false, line: null });
  for (const bad of [{ type: "x" }, { action: "git-open" }, { id: "" }, { agent: "" }, { root: "" }, { root: "r".repeat(300) }, { path: 3 }, { path: "a".repeat(5000) }]) {
    assert.equal(sv.addressRequest({ ...good, ...bad }), null, JSON.stringify(bad));
  }
});

test("the owner answers an address-open: pane identity, visible split, then the panel's outcome with its message", async () => {
  const request = { id: "a1", agent: "nova", root: "notes", path: "x", folder: true, line: null };
  const calls = [];
  const panel = { openAddress: async (want) => { calls.push(want); return { ok: true }; } };
  assert.deepEqual(await sv.answerAddress(request, { agentId: "nova" }, true, panel), { ok: true });
  assert.deepEqual(calls, [{ agent: "nova", root: "notes", path: "x", folder: true, line: null }]);
  assert.equal((await sv.answerAddress(request, { agentId: "other" }, true, panel)).reason, "agent");
  assert.equal((await sv.answerAddress(request, { agentId: "nova" }, false, panel)).reason, "panel");
  const refused = { openAddress: async () => ({ ok: false, reason: "missing", message: "x no longer exists" }) };
  assert.deepEqual(await sv.answerAddress(request, { agentId: "nova" }, true, refused), { ok: false, reason: "missing", message: "x no longer exists" });
  const broken = { openAddress: async () => { throw new Error("secret detail"); } };
  assert.deepEqual(await sv.answerAddress(request, { agentId: "nova" }, true, broken), { ok: false, reason: "failed", message: "" });
});

test("the pane side matches an address-result to its call and times out", async () => {
  const posted = [];
  const timers = [];
  const calls = sv.addressCalls((m) => posted.push(m), { setTimer: (fn) => { timers.push(fn); return timers.length; }, clearTimer() {} });
  const first = calls.open({ agent: "nova", root: "notes", path: "x", folder: false, line: 3 });
  assert.equal(posted[0].action, "address-open");
  calls.receive({ type: sv.MESSAGE_TYPE, action: "address-result", id: posted[0].id, ok: false, reason: "missing", message: "m" });
  assert.deepEqual(await first, { ok: false, reason: "missing", message: "m" });
  const second = calls.open({ agent: "nova", root: "notes", path: "y" });
  timers[1]();
  assert.equal((await second).reason, "failed");
  assert.equal((await calls.open({ agent: "", root: "r", path: "p" })).reason, "invalid");
});


test("a split pane forwards a validated branch address and the owner preserves typed errors", async () => {
  const want = { agent: "nova", root: "atlas", path: ".", branch: "topic@one#two" };
  let posted;
  const calls = sv.addressCalls((m) => { posted = m; });
  const pending = calls.open(want);
  const message = { type: sv.MESSAGE_TYPE, ...posted };
  const request = sv.addressRequest(message);
  assert.deepEqual(request, { id: posted.id, ...want });
  for (const bad of ["", "refs/heads/topic", "../topic", "topic\n"]) assert.equal(sv.addressRequest({ ...message, branch: bad }), null);
  const error = { ok: false, reason: "reference_not_found", message: "That branch no longer exists. Choose another." };
  const result = await sv.answerAddress(request, { agentId: "nova" }, true, { openAddress: async (address) => {
    assert.deepEqual(address, want);
    return error;
  } });
  calls.receive({ type: sv.MESSAGE_TYPE, action: "address-result", id: posted.id, ...result });
  assert.deepEqual(await pending, error);
});
