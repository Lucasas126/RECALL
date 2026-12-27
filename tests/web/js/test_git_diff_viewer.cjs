const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");

// The reusable diff viewer: view model from the GET git/diff answer (real hunks, gaps only where the answer skips lines),
// unified drawing on a tiny fake DOM, progressive bounded rendering with cancellation, safe literal text, empty states.
const STATIC = path.join(__dirname, "..", "..", "..", "src", "web", "static");
const dv = require(path.join(STATIC, "diffviewer.js"));

class Node {
  constructor(tag, cls) { this.tag = tag; this.className = cls || ""; this.children = []; this.attrs = {}; this.dataset = {}; this.vars = {}; this.text = ""; this.handlers = {}; this.scrollTop = 0; this.scrollLeft = 0; this.clientHeight = 300; this.rowTop = 0; this.style = { setProperty: (k, v) => { this.vars[k] = v; } }; }
  set textContent(v) { this.text = String(v); this.children = []; }
  get textContent() { return this.text + this.children.map((c) => c.textContent).join(""); }
  append(...k) { this.children.push(...k.filter((c) => c != null).map((c) => { if (typeof c === "string") { const n = new Node("#text"); n.text = c; return n; } c.parent = this; return c; })); }
  replaceChildren(...k) { this.children = []; this.text = ""; this.append(...k); }
  setAttribute(k, v) { this.attrs[k] = String(v); }
  removeAttribute(k) { delete this.attrs[k]; }
  remove() { if (this.parent) this.parent.children = this.parent.children.filter((c) => c !== this); this.parent = null; }
  walk(fn) { fn(this); this.children.forEach((c) => c.walk(fn)); }
  all(test) { const out = []; this.walk((n) => test(n) && out.push(n)); return out; }
  has(cls) { return this.className.split(" ").includes(cls); }
  insertBefore(node, ref) { const i = this.children.indexOf(ref); node.parent = this; this.children.splice(i < 0 ? this.children.length : i, 0, node); return node; }
  addEventListener(type, fn) { (this.handlers[type] ||= []).push(fn); }
  removeEventListener(type, fn) { this.handlers[type] = (this.handlers[type] || []).filter((f) => f !== fn); }
  getBoundingClientRect() { return { top: this.rowTop }; }
  fire(type, ev) { const e = { defaultPrevented: false, preventDefault() { this.defaultPrevented = true; }, target: this, ...ev }; for (const f of this.handlers[type] || []) f(e); return e; }
  set innerHTML(_) { throw new Error("innerHTML must not be used"); }
}
const el = (tag, cls, text) => { const n = new Node(tag, cls); if (text != null) n.textContent = text; return n; };
const t = (s, v) => String(s).replace(/\{(\w+)\}/g, (_, k) => v?.[k] ?? "");
const es = () => {
  const i18n = fs.readFileSync(path.join(__dirname, "..", "..", "..", "src", "utils", "i18n.py"), "utf8");
  const map = new Map([...i18n.matchAll(/^\s+"((?:[^"\\]|\\.)*)": "((?:[^"\\]|\\.)*)",?$/gm)].map((m) => [m[1], m[2]]));
  return (text, v) => String(map.get(text) ?? text).replace(/\{(\w+)\}/g, (_, k) => v?.[k] ?? "");
};
// manual scheduler: one queued task per step() call
function sched() {
  const q = []; let id = 0;
  return { schedule: (fn) => { q.push([++id, fn]); return id; }, cancel: (i) => { const k = q.findIndex((x) => x[0] === i); if (k >= 0) q.splice(k, 1); }, step() { const x = q.shift(); if (x) x[1](); return Boolean(x); }, drain() { while (this.step()); }, get pending() { return q.length; } };
}

const ln = (kind, text, o, n, ending = "lf") => ({ kind, text, old_no: o, new_no: n, ending });
const hunk = (os, oc, ns, nc, lines, section = "") => ({ old_start: os, old_count: oc, new_start: ns, new_count: nc, section, lines });
const answer = (hunks, extra = {}, diff = {}) => ({ root: "backend:orion", path: "app", file: "src/a.txt", kind: "unstaged", changed: true, change: "M", old_path: null, old_mode: "100644", new_mode: "100644",
  diff: { hunks, additions: 1, deletions: 1, binary: false, submodule: false, ...diff }, ...extra });
const two = answer([
  hunk(3, 3, 3, 3, [ln("context", "a", 3, 3), ln("deleted", "old", 4, null), ln("added", "new", null, 4), ln("context", "z", 5, 5)], "function f()"),
  hunk(20, 2, 20, 3, [ln("context", "c", 20, 20), ln("added", "x", null, 21), ln("context", "d", 21, 22)]),
]);

test("model: lines keep kind, text and both numbers; gaps count only the lines the hunks skip", () => {
  const m = dv.prepare(two);
  assert.equal(m.state, "lines");
  const kinds = m.rows.map((r) => r.type + (r.kind ? ":" + r.kind : ""));
  assert.deepEqual(kinds, ["gap", "line:context", "line:deleted", "line:added", "line:context", "gap", "line:context", "line:added", "line:context"]);
  assert.equal(m.rows[0].hidden, 2);       // lines 1-2 before the first hunk
  assert.equal(m.rows[0].section, "function f()");
  assert.equal(m.rows[5].hidden, 14);      // lines 6..19 between the hunks
  assert.equal(m.rows[5].section, "");
  assert.equal(m.additions, 1);
  assert.equal(m.digits, 2);
});

test("model: no gap when the first hunk starts at line 1, and a pure addition to an empty file counts from 0", () => {
  const first = dv.prepare(answer([hunk(1, 1, 1, 1, [ln("context", "a", 1, 1)])]));
  assert.equal(first.rows.filter((r) => r.type === "gap").length, 0);
  const added = dv.prepare(answer([hunk(0, 0, 1, 2, [ln("added", "a", null, 1), ln("added", "b", null, 2)])], { change: "A" }));
  assert.equal(added.rows.filter((r) => r.type === "gap").length, 0);
  const mid = dv.prepare(answer([hunk(10, 0, 11, 1, [ln("added", "n", null, 11)])]));
  assert.equal(mid.rows[0].hidden, 10);    // old count 0: the hunk sits AFTER old line 10
});

test("model: states for empty, binary, submodule, pure rename, mode only and empty file", () => {
  assert.equal(dv.prepare(answer([], { changed: false }, {})).state, "unchanged");
  assert.equal(dv.prepare({ ...answer([]), changed: false, diff: null }).state, "unchanged");
  assert.equal(dv.prepare(answer([], {}, { binary: true, additions: null, deletions: null })).state, "binary");
  assert.equal(dv.prepare(answer([], {}, { submodule: true, additions: null, deletions: null })).state, "submodule");
  const ren = dv.prepare(answer([], { change: "R", old_path: "src/old.txt", file: "src/new.txt" }, { additions: 0, deletions: 0 }));
  assert.equal(ren.state, "rename");
  assert.equal(ren.oldPath, "src/old.txt");
  const mode = dv.prepare(answer([], { old_mode: "100644", new_mode: "100755" }, { additions: 0, deletions: 0 }));
  assert.equal(mode.state, "mode");
  assert.equal(dv.prepare(answer([], { change: "A", old_mode: null }, { additions: 0, deletions: 0 })).state, "empty");
  assert.equal(dv.prepare(answer([], { change: "D", new_mode: null }, { additions: 0, deletions: 0 })).state, "empty");
  // changed, no hunks, no known mode change and no proven add/delete: nothing to claim about the content
  assert.equal(dv.prepare(answer([], { change: null, old_mode: "100644", new_mode: null }, { additions: 0, deletions: 0 })).state, "nocontent");
  assert.equal(dv.prepare(answer([], { change: "M" }, { additions: 0, deletions: 0 })).state, "nocontent");
  assert.throws(() => dv.prepare({ changed: true, diff: { hunks: "x" } }), /diff/);
  assert.throws(() => dv.prepare(null), /answer/);
});

test("model: a rename that also changes lines, or a mode change with lines, keeps the lines and adds a notice", () => {
  const m = dv.prepare(answer([hunk(1, 1, 1, 1, [ln("deleted", "a", 1, null), ln("added", "b", null, 1)])], { change: "R", old_path: "o.txt", old_mode: "100644", new_mode: "100755" }));
  assert.equal(m.state, "lines");
  assert.deepEqual(m.notices.map((n) => n.kind), ["rename", "mode"]);
});

test("drawing: aligned cells (old no, new no, sign, text), signs, empty numbers on one side, literal text", async () => {
  const s = sched();
  const v = dv.createDiffViewer({ el, t, ...s });
  v.show(answer([hunk(1, 2, 1, 2, [ln("context", "<b>x</b> & \"q\"", 1, 1), ln("deleted", "  tab\tend", 2, null), ln("added", "", null, 2)])]));
  s.drain();
  const root = v.element;
  const grid = root.all((n) => n.has("dv-grid"))[0];
  assert.ok(grid);
  const cells = grid.children;
  assert.ok(root.all((n) => n.has("dv-body"))[0].children.includes(grid));
  assert.equal(cells.length, 12);
  const row = (i) => cells.slice(i * 4, i * 4 + 4).map((c) => c.textContent);
  assert.deepEqual(row(0), ["1", "1", "", "<b>x</b> & \"q\""]);
  assert.deepEqual(row(1), ["2", "", "\u2212", "  tab\tend"]);
  assert.deepEqual(row(2), ["", "2", "+", ""]);
  assert.ok(cells[4].has("dv-del") && cells[7].has("dv-del") && cells[8].has("dv-add"));
  assert.equal(root.all((n) => n.tag === "script" || n.tag === "img").length, 0);
});

test("drawing: gaps are plain text rows, never buttons, and there is no expansion beyond the supplied hunks", async () => {
  const s = sched();
  const v = dv.createDiffViewer({ el, t, ...s });
  v.show(two); s.drain();
  const gaps = v.element.all((n) => n.has("dv-gap"));
  assert.equal(gaps.length, 2);
  assert.equal(gaps[0].textContent, "2 unchanged lines \u00b7 function f()");
  assert.equal(gaps[1].textContent, "14 unchanged lines");
  assert.equal(v.element.all((n) => n.tag === "button").length, 0);
});

test("drawing: singular gap text and missing-newline marker after the line, CR made visible", async () => {
  const s = sched();
  const v = dv.createDiffViewer({ el, t, ...s });
  v.show(answer([hunk(2, 1, 2, 1, [ln("deleted", "last\r", 2, null, "none"), ln("added", "last", null, 2, "none")])]));
  s.drain();
  const gap = v.element.all((n) => n.has("dv-gap"))[0];
  assert.equal(gap.textContent, "1 unchanged line");
  const marks = v.element.all((n) => n.has("dv-eol"));
  assert.equal(marks.length, 2);
  assert.equal(marks[0].textContent, "No newline at end of file");
  const texts = v.element.all((n) => n.has("dv-code")).map((n) => n.textContent);
  assert.deepEqual(texts, ["last\u240d", "last"]);
});

test("progressive: rows are drawn in bounded chunks, one per scheduled task, with a status that goes away", () => {
  const s = sched();
  const lines = Array.from({ length: 25 }, (_, i) => ln("added", `l${i}`, null, i + 1));
  const v = dv.createDiffViewer({ el, t, chunk: 10, ...s });
  v.show(answer([hunk(0, 0, 1, 25, lines)], { change: "A" }));
  const grids = () => v.element.all((n) => n.has("dv-grid"));
  const cellCount = () => grids().reduce((a, g) => a + g.children.length, 0);
  const grid = () => ({ children: { length: cellCount() } });
  assert.equal(cellCount(), 0);                         // nothing synchronously
  s.step(); assert.equal(cellCount(), 40); assert.equal(grids().length, 1);
  const st = v.element.all((n) => n.has("dv-status"))[0];
  assert.equal(st.textContent, "Showing 10 of 25 lines\u2026");
  assert.equal(st.attrs.role, "status");
  s.step(); assert.equal(grid().children.length, 80); assert.equal(grids().length, 2);
  assert.equal(v.state.status, "drawing");
  s.step(); assert.equal(grid().children.length, 100);
  assert.equal(v.state.status, "done");
  assert.equal(v.element.all((n) => n.has("dv-status")).length, 0);
  assert.equal(s.pending, 0);
});

test("cancellation: a new show or destroy stops the pending work and nothing from the old diff is drawn", () => {
  const s = sched();
  const lines = Array.from({ length: 30 }, (_, i) => ln("added", `old${i}`, null, i + 1));
  const v = dv.createDiffViewer({ el, t, chunk: 10, ...s });
  v.show(answer([hunk(0, 0, 1, 30, lines)], { change: "A" }));
  s.step();
  v.show(answer([hunk(1, 1, 1, 1, [ln("context", "fresh", 1, 1)])]));
  s.drain();
  const text = v.element.textContent;
  assert.ok(!text.includes("old0") && text.includes("fresh"));
  v.show(answer([hunk(0, 0, 1, 30, lines)], { change: "A" }));
  v.destroy();
  assert.equal(s.pending, 0);
  assert.equal(v.state.status, "destroyed");
  assert.throws(() => v.show(two), /destroyed/);
  v.destroy(); // idempotent
});

test("cancel(): stops drawing but keeps what is drawn and says it is partial", () => {
  const s = sched();
  const lines = Array.from({ length: 30 }, (_, i) => ln("added", `l${i}`, null, i + 1));
  const v = dv.createDiffViewer({ el, t, chunk: 10, ...s });
  v.show(answer([hunk(0, 0, 1, 30, lines)], { change: "A" }));
  s.step();
  v.cancel();
  assert.equal(s.pending, 0);
  assert.equal(v.state.status, "cancelled");
  assert.equal(v.state.drawn, 10);
});

test("a stale callback of a cancelled run cannot draw (token check, not only the cancel call)", () => {
  const q = [];
  const v = dv.createDiffViewer({ el, t, chunk: 5, schedule: (fn) => { q.push(fn); return q.length; }, cancel: () => {} });
  const lines = Array.from({ length: 12 }, (_, i) => ln("added", `l${i}`, null, i + 1));
  v.show(answer([hunk(0, 0, 1, 12, lines)], { change: "A" }));
  const stale = q.shift();
  v.show(answer([hunk(1, 1, 1, 1, [ln("context", "fresh", 1, 1)])]));
  stale();
  q.forEach((f) => f());
  assert.ok(!v.element.textContent.includes("l0"));
});

test("states are drawn as one explanatory block, text only", () => {
  const s = sched();
  const v = dv.createDiffViewer({ el, t, ...s });
  const cases = [
    [answer([], { changed: false }, {}), "No changes"],
    [answer([], {}, { binary: true }), "Binary file: no text diff"],
    [answer([], {}, { submodule: true }), "Submodule: no text diff"],
    [answer([], { change: "R", old_path: "a/<old>.txt", file: "b.txt" }, {}), "Renamed from a/<old>.txt without content changes"],
    [answer([], { old_mode: "100644", new_mode: "100755" }, {}), "Mode changed from 100644 to 100755"],
    [answer([], { change: "A", old_mode: null }, {}), "The file is empty"],
    [answer([], { change: null, old_mode: "100644", new_mode: null }, {}), "No content changes"],
  ];
  for (const [a, want] of cases) {
    v.show(a); s.drain();
    const blocks = v.element.all((n) => n.has("dv-state"));
    assert.equal(blocks.length, 1, want);
    assert.equal(blocks[0].textContent, want);
    assert.equal(v.element.all((n) => n.has("dv-grid")).length, 0);
  }
});

test("notices show above the lines of a renamed or mode-changed file", () => {
  const s = sched();
  const v = dv.createDiffViewer({ el, t, ...s });
  v.show(answer([hunk(1, 1, 1, 1, [ln("context", "a", 1, 1)])], { change: "R", old_path: "o.txt", file: "n.txt", old_mode: "100644", new_mode: "100755" }));
  s.drain();
  const notes = v.element.all((n) => n.has("dv-notice")).map((n) => n.textContent);
  assert.deepEqual(notes, ["Renamed from o.txt", "Mode changed from 100644 to 100755"]);
});

test("wrap is a class on the root; the number column width follows the largest number", () => {
  const s = sched();
  const v = dv.createDiffViewer({ el, t, ...s });
  v.show(answer([hunk(998, 1, 998, 1, [ln("context", "a", 998, 998)])])); s.drain();
  assert.ok(!v.element.has("dv-wrap"));
  v.setWrap(true);
  assert.ok(v.element.has("dv-wrap"));
  v.setWrap(false);
  assert.ok(!v.element.has("dv-wrap"));
  assert.equal(v.element.vars["--dv-digits"], "3");
});

test("the root is a labelled, focusable region; Spanish text comes through t", () => {
  const s = sched();
  const t2 = es();
  const v = dv.createDiffViewer({ el, t: t2, ...s });
  assert.equal(v.element.attrs.tabindex, "0");
  assert.equal(v.element.attrs.role, "region");
  assert.equal(v.element.attrs["aria-label"], "Diferencias del archivo");
  v.show(two); s.drain();
  assert.equal(v.element.all((n) => n.has("dv-gap"))[1].textContent, "14 l\u00edneas sin cambios");
});

test("no innerHTML or app globals in the module; every interface string has a Spanish translation", () => {
  const src = fs.readFileSync(path.join(STATIC, "diffviewer.js"), "utf8");
  assert.ok(!/innerHTML|insertAdjacentHTML|outerHTML|document\.write/.test(src));
  const i18n = fs.readFileSync(path.join(__dirname, "..", "..", "..", "src", "utils", "i18n.py"), "utf8");
  const keys = new Set([...src.matchAll(/\bt\("((?:[^"\\]|\\.)*)"/g)].map((m) => m[1]));
  assert.ok(keys.size >= 10, `only ${keys.size} keys`);
  for (const key of keys) assert.ok(i18n.includes(`"${key}": "`), `missing Spanish for: ${key}`);
});

test("show(invalid) during an active render throws before touching it: the valid render keeps going and finishes", () => {
  const s = sched();
  const lines = Array.from({ length: 25 }, (_, i) => ln("added", `l${i}`, null, i + 1));
  const v = dv.createDiffViewer({ el, t, chunk: 10, ...s });
  v.show(answer([hunk(0, 0, 1, 25, lines)], { change: "A" }));
  s.step();                                              // mid-chunk: 10 of 25 drawn, a task is pending
  assert.equal(v.state.status, "drawing");
  for (const bad of [null, { changed: true, diff: { hunks: "x" } }, answer([hunk(1, 1, 1, 1, [{ kind: "context", text: 5, old_no: 1, new_no: 1 }])]), answer([hunk(1, 1, 1, 1, [ln("weird", "a", 1, 1)])])]) {
    assert.throws(() => v.show(bad), /invalid diff|answer/);
    assert.equal(v.state.status, "drawing");
    assert.equal(s.pending, 1);
    assert.equal(v.state.drawn, 10);
  }
  s.drain();
  assert.equal(v.state.status, "done");
  assert.equal(v.state.drawn, 25);
  assert.equal(v.element.all((n) => n.has("dv-code")).length, 25);
  assert.equal(v.element.all((n) => n.has("dv-status")).length, 0);
});

test("show(invalid) after a finished or cancelled render leaves that render as it was", () => {
  const s = sched();
  const v = dv.createDiffViewer({ el, t, ...s });
  v.show(two); s.drain();
  const before = v.element.textContent;
  assert.throws(() => v.show({ changed: true, diff: { hunks: [{ old_start: "x" }] } }), /invalid diff/);
  assert.equal(v.element.textContent, before);
  assert.equal(v.state.status, "done");
});

test("each chunk gets its own grid inside one shared body; columns of every grid are the same fixed tracks, gaps stay static text", () => {
  const s = sched();
  const v = dv.createDiffViewer({ el, t, chunk: 4, ...s });
  v.show(two); s.drain();                                // 7 lines: 2 chunks, the gaps ride inside their chunks
  const body = v.element.all((n) => n.has("dv-body"));
  assert.equal(body.length, 1);
  const grids = body[0].children;
  assert.deepEqual(grids.map((g) => g.className), ["dv-grid", "dv-grid"]);
  assert.equal(grids.reduce((a, g) => a + g.all((n) => n.has("dv-code")).length, 0), 7);
  assert.equal(v.element.all((n) => n.has("dv-gap")).length, 2);
  assert.equal(v.element.all((n) => n.tag === "button").length, 0);
  assert.ok(v.element.children.every((c) => c.has("dv-body") || c.has("dv-notice") || c.has("dv-status") || c.has("dv-pos")));
});

test("the progress line sits after the body and wrap does not rebuild any grid", () => {
  const s = sched();
  const lines = Array.from({ length: 12 }, (_, i) => ln("added", `l${i}`, null, i + 1));
  const v = dv.createDiffViewer({ el, t, chunk: 5, ...s });
  v.show(answer([hunk(0, 0, 1, 12, lines)], { change: "A" }));
  s.step();
  const kids = v.element.children;
  assert.ok(kids[kids.length - 1].has("dv-status") && kids[kids.length - 2].has("dv-body"));
  const first = v.element.all((n) => n.has("dv-grid"))[0];
  v.setWrap(true); s.drain();
  assert.equal(v.element.all((n) => n.has("dv-grid"))[0], first);
  assert.equal(v.element.all((n) => n.has("dv-code")).length, 12);
});

// ---- split (old / new) view ----
const mixed = answer([
  hunk(1, 6, 1, 6, [ln("context", "keep", 1, 1), ln("deleted", "a1", 2, null), ln("deleted", "a2", 3, null), ln("deleted", "a3", 4, null), ln("added", "b1", null, 2), ln("added", "b2", null, 3),
    ln("context", "mid", 5, 4), ln("added", "only-new", null, 5), ln("context", "end", 6, 6)]),
  hunk(30, 1, 31, 0, [ln("deleted", "gone\r", 30, null, "none")]),
]);

test("split rows pair a deletion run with the addition run that follows it, blanks on the shorter side, numbers kept", () => {
  const rows = dv.splitRows(dv.prepare(mixed).rows);
  const shape = rows.map((r) => (r.type === "gap" ? "gap" : `${r.left ? r.left.text : "-"}|${r.right ? r.right.text : "-"}`));
  assert.deepEqual(shape, ["keep|keep", "a1|b1", "a2|b2", "a3|-", "mid|mid", "-|only-new", "end|end", "gap", "gone\r|-"]);
  assert.deepEqual([rows[1].left.no, rows[1].right.no], [2, 2]);
  assert.deepEqual([rows[3].left.no, rows[3].right], [4, null]);
  assert.deepEqual([rows[5].left, rows[5].right.no], [null, 5]);
  assert.deepEqual([rows[0].left.no, rows[0].right.no], [1, 1]);          // context carries its own number on each side
  assert.equal(rows[8].left.noEol, true);

});

test("split rows never pair across a context line, a gap or a hunk", () => {
  const rows = dv.splitRows(dv.prepare(answer([hunk(1, 2, 1, 2, [ln("deleted", "d", 1, null), ln("context", "c", 2, 1), ln("added", "a", null, 2)])])).rows);
  assert.deepEqual(rows.map((r) => `${r.left ? r.left.text : "-"}|${r.right ? r.right.text : "-"}`), ["d|-", "c|c", "-|a"]);
});

test("layout: unified until the panel is at least 640px wide AND split was asked for; the panel width, not the viewport", () => {
  const s = sched();
  const v = dv.createDiffViewer({ el, t, ...s });
  assert.equal(dv.SPLIT_MIN_WIDTH, 640);
  assert.equal(v.state.layout, "unified");
  v.setLayout("split");
  assert.equal(v.state.layout, "unified");                 // wanted split, panel width unknown
  v.setPanelWidth(639); assert.equal(v.state.layout, "unified");
  v.setPanelWidth(640); assert.equal(v.state.layout, "split");
  v.setPanelWidth(500); assert.equal(v.state.layout, "unified");
  v.setPanelWidth(900); v.setLayout("unified"); assert.equal(v.state.layout, "unified");
  assert.equal(v.state.wanted, "unified");
  assert.throws(() => v.setLayout("diagonal"), /layout/);
  assert.throws(() => v.setPanelWidth(-1), /width/);
  assert.throws(() => v.setPanelWidth(NaN), /width/);
});

test("split drawing: two sides per row with the unified colors, signs and literal text; blank side is marked none", () => {
  const s = sched();
  const v = dv.createDiffViewer({ el, t, ...s });
  v.setLayout("split"); v.setPanelWidth(800);
  v.show(mixed); s.drain();
  assert.ok(v.element.has("dv-split"));
  const grid = v.element.all((n) => n.has("dv-grid"))[0];
  const row = (i) => grid.children.slice(i * 6, i * 6 + 6);
  assert.deepEqual(row(0).map((c) => c.textContent), ["1", "", "keep", "1", "", "keep"]);
  assert.deepEqual(row(1).map((c) => c.textContent), ["2", "\u2212", "a1", "2", "+", "b1"]);
  assert.ok(row(1)[0].has("dv-del") && row(1)[2].has("dv-del") && row(1)[3].has("dv-add") && row(1)[5].has("dv-add"));
  assert.deepEqual(row(3).map((c) => c.textContent), ["4", "\u2212", "a3", "", "", ""]);
  assert.ok(row(3)[3].has("dv-none") && row(3)[4].has("dv-none") && row(3)[5].has("dv-none"));
  assert.ok(row(5)[0].has("dv-none") && row(5)[2].has("dv-none"));
  assert.ok(row(0)[3].has("dv-nr"));
  assert.equal(v.element.all((n) => n.has("dv-n2")).length, 0);
});

test("split drawing: gaps span both sides, the no-newline mark goes under its own side, CR is visible", () => {
  const s = sched();
  const v = dv.createDiffViewer({ el, t, ...s });
  v.setLayout("split"); v.setPanelWidth(800);
  v.show(mixed); s.drain();
  assert.deepEqual(v.element.all((n) => n.has("dv-gap")).map((n) => n.textContent), ["23 unchanged lines"]);
  const eol = v.element.all((n) => n.has("dv-eol"));
  assert.equal(eol.length, 1);
  assert.equal(eol[0].textContent, "No newline at end of file");
  assert.ok(eol[0].has("dv-eol-l"));
  assert.ok(v.element.all((n) => n.has("dv-code")).some((n) => n.textContent === "gone\u240d"));
});

test("split drawing counts lines, not rows: the total and the progress match the unified view", () => {
  const s = sched();
  const v = dv.createDiffViewer({ el, t, chunk: 4, ...s });
  v.setLayout("split"); v.setPanelWidth(800);
  v.show(mixed);
  assert.equal(v.state.total, 10);
  s.step();
  assert.ok(v.state.drawn >= 4 && v.state.drawn < 10);
  assert.equal(v.element.all((n) => n.has("dv-status"))[0].textContent, `Showing ${v.state.drawn} of 10 lines\u2026`);
  s.drain();
  assert.equal(v.state.drawn, 10);
  assert.equal(v.state.status, "done");
  assert.equal(v.element.all((n) => n.has("dv-status")).length, 0);
});

test("changing layout or panel width redraws from the model (no new request); a render in progress restarts, cancelled stays cancelled", () => {
  const s = sched();
  const lines = Array.from({ length: 25 }, (_, i) => ln("added", `l${i}`, null, i + 1));
  const v = dv.createDiffViewer({ el, t, chunk: 10, ...s });
  v.setLayout("split");
  v.show(answer([hunk(0, 0, 1, 25, lines)], { change: "A" }));
  s.step();
  assert.equal(v.state.drawn, 10);
  v.setPanelWidth(700);                                    // wanted split becomes effective mid-render
  assert.equal(v.state.layout, "split");
  assert.equal(v.state.drawn, 0);
  assert.equal(s.pending, 1);
  s.drain();
  assert.equal(v.state.drawn, 25);
  assert.equal(v.element.all((n) => n.has("dv-code") && !n.has("dv-none")).length, 25);
  assert.ok(v.element.has("dv-split"));
  v.setPanelWidth(710);                                    // same effective layout: nothing to redraw
  assert.equal(s.pending, 0);
  v.setLayout("unified");
  s.drain();
  assert.ok(!v.element.has("dv-split"));
  assert.equal(v.element.all((n) => n.has("dv-n2")).length, 25);
  // cancelled stays cancelled across a layout change
  v.show(answer([hunk(0, 0, 1, 25, lines)], { change: "A" })); s.step(); v.cancel();
  v.setLayout("split"); v.setPanelWidth(900);
  assert.equal(s.pending, 0);
  assert.equal(v.state.status, "cancelled");
  assert.ok(!v.element.has("dv-split"));                  // what is on screen was drawn unified
});

test("layout set before any show applies to the first show; states without lines ignore it", () => {
  const s = sched();
  const v = dv.createDiffViewer({ el, t, ...s });
  v.setLayout("split"); v.setPanelWidth(900);
  v.show(answer([], { changed: false }, {}));
  assert.equal(v.element.all((n) => n.has("dv-state")).length, 1);
  v.setPanelWidth(500); v.setPanelWidth(900);
  assert.equal(v.element.all((n) => n.has("dv-state")).length, 1);
});

test("watch(): follows the panel element's width with a ResizeObserver, stops on unwatch and destroy", () => {
  const s = sched();
  const made = [];
  class RO { constructor(cb) { this.cb = cb; this.targets = []; this.off = false; made.push(this); } observe(x) { this.targets.push(x); } disconnect() { this.off = true; } }
  const v = dv.createDiffViewer({ el, t, ResizeObserver: RO, ...s });
  v.setLayout("split");
  const panel = { clientWidth: 700 };
  v.watch(panel);
  assert.equal(v.state.layout, "split");                   // reads the current width at once
  panel.clientWidth = 600; made[0].cb([{ target: panel }]);
  assert.equal(v.state.layout, "unified");
  v.unwatch(); assert.equal(made[0].off, true);
  v.watch(panel); v.destroy(); assert.equal(made[1].off, true);
  assert.throws(() => dv.createDiffViewer({ el, t }).watch(panel), /ResizeObserver/);
});

test("split wrap and selection hooks: the classes the CSS keys on are on the root only", () => {
  const s = sched();
  const v = dv.createDiffViewer({ el, t, ...s });
  v.setLayout("split"); v.setPanelWidth(800); v.setWrap(true);
  assert.ok(v.element.has("dv-wrap") && v.element.has("dv-split"));
  v.setWrap(false); assert.ok(v.element.has("dv-split") && !v.element.has("dv-wrap"));
});

test("Spanish strings of the split view (none new) and no innerHTML in the module", () => {
  const src = fs.readFileSync(path.join(STATIC, "diffviewer.js"), "utf8");
  assert.ok(!/innerHTML|insertAdjacentHTML/.test(src));
});

// ---- default wrap follows the effective layout; an explicit setWrap wins ----
test("wrap default: unified is unwrapped, split is wrapped, decided by the EFFECTIVE layout", () => {
  const s = sched();
  const v = dv.createDiffViewer({ el, t, ...s });
  assert.equal(v.state.wrap, false);
  assert.ok(!v.element.has("dv-wrap"));
  v.setLayout("split");                                    // wanted, but the panel width is unknown: still unified
  assert.ok(!v.element.has("dv-wrap"));
  v.setPanelWidth(900);
  assert.ok(v.element.has("dv-split") && v.element.has("dv-wrap"));
  assert.equal(v.state.wrap, true);
  v.setPanelWidth(500);                                    // narrow panel: unified again, unwrapped again
  assert.ok(!v.element.has("dv-split") && !v.element.has("dv-wrap"));
  v.setPanelWidth(700);
  assert.ok(v.element.has("dv-wrap"));
  v.setLayout("unified");
  assert.ok(!v.element.has("dv-wrap"));
});

test("an explicit setWrap overrides the default in both layouts and survives resize and layout changes", () => {
  const s = sched();
  const v = dv.createDiffViewer({ el, t, ...s });
  v.setLayout("split"); v.setPanelWidth(900);
  v.setWrap(false);                                        // user turned wrap off in split
  assert.ok(v.element.has("dv-split") && !v.element.has("dv-wrap"));
  v.setPanelWidth(500); v.setPanelWidth(900);
  assert.ok(!v.element.has("dv-wrap"));                    // still off after the round trip
  v.setLayout("unified"); v.setLayout("split");
  assert.ok(!v.element.has("dv-wrap"));
  v.setWrap(true); v.setPanelWidth(400);
  assert.ok(!v.element.has("dv-split") && v.element.has("dv-wrap"));   // wrapped in unified because the user asked
  v.setPanelWidth(900); assert.ok(v.element.has("dv-wrap"));
  assert.equal(v.state.wrap, true);
});

test("setWrap(null) goes back to the default of the effective layout; anything else is refused", () => {
  const s = sched();
  const v = dv.createDiffViewer({ el, t, ...s });
  v.setLayout("split"); v.setPanelWidth(900);
  v.setWrap(false); v.setWrap(null);
  assert.ok(v.element.has("dv-wrap"));
  v.setPanelWidth(300); assert.ok(!v.element.has("dv-wrap"));
  for (const bad of ["yes", 1, undefined, {}]) assert.throws(() => v.setWrap(bad), /wrap/);
});

test("wrap alone never rebuilds: same grids and cells, nothing scheduled; a layout change that flips the wrap default redraws once", () => {
  const s = sched();
  const v = dv.createDiffViewer({ el, t, ...s });
  v.show(two); s.drain();
  const grid = v.element.all((n) => n.has("dv-grid"))[0], cell = grid.children[0];
  v.setWrap(true); v.setWrap(false); v.setWrap(null);
  assert.equal(s.pending, 0);
  assert.equal(v.element.all((n) => n.has("dv-grid"))[0], grid);
  assert.equal(grid.children[0], cell);
  v.setLayout("split"); v.setPanelWidth(900);              // the layout changes: that one redraws (wrap class comes with it)
  assert.ok(v.element.has("dv-wrap"));
  s.drain();
  assert.ok(v.element.has("dv-split") && v.element.has("dv-wrap"));
  assert.equal(v.state.status, "done");
});

test("a cancelled render keeps its layout; the wrap default still follows the effective layout at once", () => {
  const s = sched();
  const lines = Array.from({ length: 25 }, (_, i) => ln("added", `l${i}`, null, i + 1));
  const v = dv.createDiffViewer({ el, t, chunk: 10, ...s });
  v.setLayout("split"); v.setPanelWidth(900);
  v.show(answer([hunk(0, 0, 1, 25, lines)], { change: "A" })); s.step(); v.cancel();
  v.setPanelWidth(400);
  assert.ok(v.element.has("dv-split"));                    // the drawn split rows stay
  assert.ok(v.element.has("dv-wrap"));                     // and keep wrapping: unwrapped split would overflow
});

// ---- intraline emphasis of paired deleted / added lines ----
const joined = (segs) => segs.map((x) => x.text).join("");
const changed = (segs) => segs.filter((x) => x.changed).map((x) => x.text);

test("intraline: word-level segments keep every character and mark only what changed, on both sides", () => {
  const r = dv.intraline("const total = price * count;", "const total = price * qty + tax;");
  assert.equal(joined(r.old), "const total = price * count;");
  assert.equal(joined(r.new), "const total = price * qty + tax;");
  assert.deepEqual(changed(r.old), ["count"]);
  assert.deepEqual(changed(r.new), ["qty + tax"]);
});

test("intraline: whitespace, tabs, CR and Unicode are preserved exactly; an indentation-only change is emphasised", () => {
  const a = "\tname = \"caf\u00e9 \ud83d\ude00\"\r", b = "\tname = \"caf\u00e9 \ud83d\ude80\"\r";
  const r = dv.intraline(a, b);
  assert.equal(joined(r.old), a); assert.equal(joined(r.new), b);
  assert.deepEqual([changed(r.old), changed(r.new)], [["\ud83d\ude00"], ["\ud83d\ude80"]]);
  const ind = dv.intraline("  return value;", "    return value;");
  assert.equal(joined(ind.new), "    return value;");
  assert.deepEqual(changed(ind.new), ["  "]);
  const comb = dv.intraline("e\u0301a one two three", "e\u0301b one two three");
  assert.equal(joined(comb.old), "e\u0301a one two three");
});

test("intraline: nothing to emphasise gives null: identical text, completely different lines, or one side empty", () => {
  assert.equal(dv.intraline("same", "same"), null);
  assert.equal(dv.intraline("alpha beta gamma", "one two three"), null);
  assert.equal(dv.intraline("", "x = 1;"), null);
  assert.equal(dv.intraline("x = 1;", ""), null);
});

test("intraline: long lines and long token runs are skipped, never computed", () => {
  const long = "word ".repeat(200) + "tail";
  assert.equal(dv.intraline(long, long + "!"), null);
  assert.ok(dv.INTRALINE_MAX_CHARS <= 1000);
  const many = Array.from({ length: dv.INTRALINE_MAX_TOKENS + 5 }, (_, i) => `a${i}`).join(" ");
  assert.equal(dv.intraline(many, many + " b"), null);
  const t0 = Date.now();
  for (let i = 0; i < 200; i++) dv.intraline("x ".repeat(100) + "a" + i, "x ".repeat(100) + "b" + i);
  assert.ok(Date.now() - t0 < 2000);
});

test("unified drawing: paired lines get spans inside the code cell; text, line numbers and counts do not change", () => {
  const s = sched();
  const v = dv.createDiffViewer({ el, t, ...s });
  v.show(answer([hunk(1, 2, 1, 2, [ln("deleted", "let n = count + 1;", 1, null), ln("deleted", "solo line", 2, null), ln("added", "let n = total + 1;", null, 1)])]));
  s.drain();
  const codes = v.element.all((n) => n.has("dv-code"));
  assert.deepEqual(codes.map((c) => c.textContent), ["let n = count + 1;", "solo line", "let n = total + 1;"]);
  assert.deepEqual(codes[0].all((n) => n.has("dv-ch")).map((n) => n.textContent), ["count"]);
  assert.deepEqual(codes[2].all((n) => n.has("dv-ch")).map((n) => n.textContent), ["total"]);
  assert.equal(codes[1].all((n) => n.has("dv-ch")).length, 0);        // unpaired: untouched
  assert.deepEqual(v.element.all((n) => n.has("dv-n1")).map((n) => n.textContent), ["1", "2", ""]);
  assert.equal(v.state.total, 3);
  assert.equal(v.element.all((n) => n.tag === "script" || n.tag === "img").length, 0);
});

test("unified drawing pairs across a chunk boundary: the mate is found even if the added run is drawn in the next chunk", () => {
  const s = sched();
  const v = dv.createDiffViewer({ el, t, chunk: 1, ...s });
  v.show(answer([hunk(1, 1, 1, 1, [ln("deleted", "let n = count;", 1, null), ln("added", "let n = total;", null, 1)])]));
  s.drain();
  assert.deepEqual(v.element.all((n) => n.has("dv-ch")).map((n) => n.textContent), ["count", "total"]);
});

test("split drawing: both sides of a pair are emphasised; context and blanks never are; markup in the text stays literal", () => {
  const s = sched();
  const v = dv.createDiffViewer({ el, t, ...s });
  v.setLayout("split"); v.setPanelWidth(900);
  v.show(answer([hunk(1, 2, 1, 2, [ln("context", "keep it", 1, 1), ln("deleted", "<b>old</b> value", 2, null), ln("added", "<b>new</b> value", null, 2)])]));
  s.drain();
  const marks = v.element.all((n) => n.has("dv-ch"));
  assert.deepEqual(marks.map((n) => n.textContent), ["old", "new"]);
  assert.ok(marks[0].tag === "span" && v.element.all((n) => n.has("dv-code") && n.has("dv-ctx"))[0].all((n) => n.has("dv-ch")).length === 0);
  assert.deepEqual(v.element.all((n) => n.has("dv-code")).map((n) => n.textContent), ["keep it", "keep it", "<b>old</b> value", "<b>new</b> value"]);
});

test("unified and split pair the same lines: the i-th deleted with the i-th added of a run", () => {
  const rows = [ln("deleted", "a = 1", 1, null), ln("deleted", "b = 2", 2, null), ln("added", "a = 10", null, 1), ln("added", "b = 20", null, 2), ln("added", "c = 3", null, 3)];
  const run = (layout) => {
    const s = sched(); const v = dv.createDiffViewer({ el, t, ...s });
    v.setLayout(layout); v.setPanelWidth(900); v.show(answer([hunk(1, 2, 1, 3, rows)])); s.drain();
    return v.element.all((n) => n.has("dv-ch")).map((n) => n.textContent).sort();
  };
  assert.deepEqual(run("unified"), run("split"));
  assert.deepEqual(run("unified"), ["1", "10", "2", "20"]);
});

test("a pair that is skipped (too long) is drawn exactly like an unpaired line, one plain text node", () => {
  const s = sched();
  const v = dv.createDiffViewer({ el, t, ...s });
  const long = "x".repeat(dv.INTRALINE_MAX_CHARS + 1);
  v.show(answer([hunk(1, 1, 1, 1, [ln("deleted", long + "a", 1, null), ln("added", long + "b", null, 1)])]));
  s.drain();
  assert.equal(v.element.all((n) => n.has("dv-ch")).length, 0);
  assert.equal(v.element.all((n) => n.has("dv-code"))[0].children.length <= 1, true);
});

test("destroy is terminal: late observer callbacks, setters, watch and pending draws cannot remount or restart anything", () => {
  const s = sched();
  let cb = null, disconnected = 0;
  class RO { constructor(fn) { cb = fn; } observe() {} disconnect() { disconnected++; } }
  const v = dv.createDiffViewer({ el, t, chunk: 5, ...s, ResizeObserver: RO });
  const lines = Array.from({ length: 30 }, (_, i) => ln("added", `row${i}`, null, i + 1));
  v.setLayout("split");
  v.watch({ clientWidth: 900 });
  v.show(answer([hunk(0, 0, 1, 30, lines)], { change: "A" }));
  s.step();
  v.destroy();
  assert.equal(disconnected, 1);
  assert.equal(v.element.children.length, 0);
  const before = JSON.stringify(v.state);
  cb([{ target: { clientWidth: 500 } }]);            // a callback that was already queued
  v.setPanelWidth(500); v.setLayout("unified"); v.setWrap(true); v.cancel();
  assert.throws(() => v.watch({ clientWidth: 700 }), /destroyed/);
  assert.throws(() => v.show(two), /destroyed/);
  assert.equal(s.pending, 0);
  s.drain();
  assert.equal(v.element.children.length, 0);
  assert.equal(JSON.stringify(v.state), before);
  assert.equal(v.state.status, "destroyed");
  v.destroy();
  assert.equal(disconnected, 1);
});

// ---- syntax highlighting: the bundled highlight.js, read back as data, never inserted as markup ----
const realHljs = () => {
  const ctx = {}; ctx.window = ctx;
  require("node:vm").runInNewContext(fs.readFileSync(path.join(STATIC, "vendor", "highlight.min.js"), "utf8"), ctx);
  return ctx.hljs;
};
const jsAnswer = (lines, file = "src/prices.js") => ({ ...answer([hunk(1, 3, 1, 3, lines)]), file });
const plain = (c) => c.children.length === 0;   // textContent only: no span, no extra text node
const classesOf = (node) => node.all((n) => n.tag === "span" && n.className && !n.has("dv-code") && !n.has("dv-ch")).map((n) => n.className);
const drawn = (a, opts = {}, setup) => {
  const s = sched();
  const v = dv.createDiffViewer({ el, t, ...s, ...opts });
  if (setup) setup(v);
  v.show(a); s.drain();
  return { v, s, codes: v.element.all((n) => n.has("dv-code")) };
};

test("highlight: known language gets token classes, the text of every cell stays exactly the line", () => {
  const lines = [ln("context", "\tconst a = \"x<y\" & 'q';", 1, 1), ln("deleted", "let n = 1; // old", 2, null), ln("added", "let n = 2; // new", null, 2)];
  const { codes } = drawn(jsAnswer(lines), { hljs: realHljs() });
  assert.deepEqual(codes.map((c) => c.textContent), [lines[0].text, lines[1].text, lines[2].text]);
  assert.ok(classesOf(codes[0]).includes("hljs-keyword") && classesOf(codes[0]).includes("hljs-string"));
  assert.ok(classesOf(codes[1]).includes("hljs-comment"));
  assert.equal(codes[0].all((n) => n.tag === "script" || n.tag === "img").length, 0);
});

test("highlight: a multi-line comment is coloured on every line of a hunk side", () => {
  const { codes } = drawn(jsAnswer([ln("context", "/* start", 1, 1), ln("context", "   middle", 2, 2), ln("context", "end */ let x;", 3, 3)]), { hljs: realHljs() });
  assert.ok(classesOf(codes[1]).includes("hljs-comment"));
  assert.ok(classesOf(codes[2]).includes("hljs-keyword"));
  assert.equal(codes[1].textContent, "   middle");
});

test("highlight: whitespace, tabs, CR and Unicode are kept; a CR still shows as its symbol", () => {
  const text = "\t\tlet  s = \"caf\u00e9 \ud83d\ude00\";\r";
  const { codes } = drawn(jsAnswer([ln("context", text, 1, 1)]), { hljs: realHljs() });
  assert.equal(codes[0].textContent, text.replace("\r", "\u240d"));
});

test("highlight: with intraline the emphasis spans keep the token classes and every character", () => {
  const a = "const total = count + 1;", b = "const total = items + 1;";
  const { codes } = drawn(jsAnswer([ln("deleted", a, 1, null), ln("added", b, null, 1)]), { hljs: realHljs() });
  assert.deepEqual(codes.map((c) => c.textContent), [a, b]);
  assert.deepEqual(codes[1].all((n) => n.has("dv-ch")).map((n) => n.textContent), ["items"]);
  assert.ok(classesOf(codes[1]).includes("hljs-keyword") && classesOf(codes[1]).includes("hljs-number"));
});

test("highlight: a changed word inside a string keeps the string class around the emphasis", () => {
  const { codes } = drawn(jsAnswer([ln("deleted", "x = \"red car\";", 1, null), ln("added", "x = \"blue car\";", null, 1)]), { hljs: realHljs() });
  const mark = codes[1].all((n) => n.has("dv-ch"))[0];
  assert.equal(mark.textContent, "blue");
  assert.deepEqual(codes.map((c) => c.textContent), ["x = \"red car\";", "x = \"blue car\";"]);
  assert.ok(codes[1].all((n) => n.has("hljs-string")).length >= 1);
});

test("highlight: split layout highlights both sides and the context on both", () => {
  const lines = [ln("context", "return 1;", 1, 1), ln("deleted", "let a = 'x';", 2, null), ln("added", "let a = 'y';", null, 2)];
  const { codes } = drawn(jsAnswer(lines), { hljs: realHljs() }, (v) => { v.setLayout("split"); v.setPanelWidth(900); });
  assert.deepEqual(codes.map((c) => c.textContent), ["return 1;", "return 1;", "let a = 'x';", "let a = 'y';"]);
  for (const c of codes) assert.ok(classesOf(c).length > 0, c.textContent);
});

test("highlight: each side of each hunk is highlighted once, in the language of the file name", () => {
  const calls = [];
  const fake = { getLanguage: (l) => ({ name: l }), highlight: (text, o) => { calls.push([o.language, text]); return { value: text.replace(/&/g, "&amp;").replace(/</g, "&lt;") }; } };
  const a = answer([hunk(1, 2, 1, 2, [ln("context", "a", 1, 1), ln("deleted", "b", 2, null), ln("added", "c", null, 2)]), hunk(10, 1, 10, 1, [ln("context", "z", 10, 10)])], {}, {});
  a.file = "pkg/mod.py";
  drawn(a, { hljs: fake });
  assert.deepEqual(calls, [["python", "a\nb"], ["python", "a\nc"], ["python", "z"], ["python", "z"]]);
});

test("highlight: unknown extension, no extension or no hljs draws plain text nodes and never calls hljs", () => {
  let calls = 0;
  const fake = { getLanguage: () => ({}), highlight: () => { calls++; return { value: "" }; } };
  for (const file of ["notes.xyz", "Makefile", "dir.js/README", ".gitignore"]) {
    const { codes } = drawn(jsAnswer([ln("context", "let a = 1;", 1, 1)], file), { hljs: fake });
    assert.ok(plain(codes[0]), file);
  }
  assert.equal(calls, 0);
  const { codes } = drawn(jsAnswer([ln("context", "let a = 1;", 1, 1)]), { hljs: null });
  assert.ok(plain(codes[0]));
});

test("highlight: Dockerfile and file names are matched case-insensitively", () => {
  assert.equal(dv.languageOf("a/Dockerfile"), "dockerfile");
  assert.equal(dv.languageOf("src/App.JS"), "javascript");
  assert.equal(dv.languageOf("x/y.tar.gz"), null);
  assert.equal(dv.languageOf("Makefile"), null);
  assert.equal(dv.languageOf(null), null);
});

test("highlight: a language the build does not have, a throw, or a side over 200000 characters falls back to plain", () => {
  const lines = [ln("context", "let a = 1;", 1, 1)];
  const missing = { getLanguage: () => undefined, highlight: () => { throw new Error("must not run"); } };
  const throws = { getLanguage: () => ({}), highlight: () => { throw new Error("boom"); } };
  for (const h of [missing, throws]) assert.ok(plain(drawn(jsAnswer(lines), { hljs: h }).codes[0]));
  let calls = 0;
  const counting = { getLanguage: () => ({}), highlight: () => { calls++; return { value: "" }; } };
  const big = ln("context", "x".repeat(dv.HIGHLIGHT_MAX_CHARS + 1), 1, 1);
  assert.ok(plain(drawn(jsAnswer([big]), { hljs: counting }).codes[0]));
  assert.equal(calls, 0);
  const edge = drawn(jsAnswer([ln("context", "x".repeat(dv.HIGHLIGHT_MAX_CHARS), 1, 1)]), { hljs: counting });
  assert.equal(calls, 2);   // old and new side
  assert.equal(edge.codes[0].textContent.length, dv.HIGHLIGHT_MAX_CHARS);
});

test("highlight: markup that is not exactly spans with plain classes, or text that differs from the input, is refused", () => {
  const lines = [ln("context", "a < b", 1, 1)];
  const evil = ['<img src=x onerror=alert(1)>', '<span class="a" onclick="x">a &lt; b</span>', '<span class="a b">a &lt; b', 'a &lt; b</span>', '<span class="a&quot;">a &lt; b</span>',
    'a &lt; c', 'a &lt; b<script>1</script>', 'a &nbsp;&lt; b', '<span class="">a &lt; b</span>', 'a &lt; b\nextra'];
  for (const value of evil) {
    const { codes } = drawn(jsAnswer(lines), { hljs: { getLanguage: () => ({}), highlight: () => ({ value }) } });
    assert.ok(plain(codes[0]), value);
    assert.equal(codes[0].textContent, "a < b");
    assert.equal(codes[0].all((n) => n.tag !== "#text" && n.tag !== "span").length, 0);
  }
  const ok = drawn(jsAnswer(lines), { hljs: { getLanguage: () => ({}), highlight: () => ({ value: '<span class="hljs-x y">a</span> &lt; b' }) } });
  assert.equal(ok.codes[0].textContent, "a < b");
  assert.ok(ok.codes[0].all((n) => n.className === "hljs-x y").length === 1);
});

test("highlight: markup-looking and entity-looking text in the file stays literal", () => {
  const text = "<b>&amp; &lt;script&gt;</b>";
  const { codes } = drawn(jsAnswer([ln("context", text, 1, 1)], "page.html"), { hljs: realHljs() });
  assert.equal(codes[0].textContent, text);
  assert.equal(codes[0].all((n) => n.tag !== "#text" && n.tag !== "span").length, 0);
});

test("highlight: progressive cancel and destroy still hold, and a side is not highlighted before its lines are drawn", () => {
  let calls = 0;
  const fake = { getLanguage: () => ({}), highlight: (text) => { calls++; return { value: text }; } };
  const s = sched();
  const v = dv.createDiffViewer({ el, t, ...s, chunk: 2, hljs: fake });
  const hunks = [hunk(1, 2, 1, 2, [ln("context", "a", 1, 1), ln("context", "b", 2, 2)]), hunk(20, 2, 20, 2, [ln("context", "c", 20, 20), ln("context", "d", 21, 21)])];
  v.show({ ...answer(hunks), file: "a.js" });
  s.step();
  assert.equal(calls, 2);             // old and new side of the first hunk; the second is not drawn yet, so not highlighted
  v.cancel(); s.drain();
  assert.equal(calls, 2);
  assert.equal(v.state.status, "cancelled");
  v.destroy();
  assert.equal(v.element.children.length, 0);
});

test("highlight: a new answer re-reads its own language and never reuses another file's runs", () => {
  const seen = [];
  const fake = { getLanguage: () => ({}), highlight: (text, o) => { seen.push(o.language); return { value: text }; } };
  const s = sched();
  const v = dv.createDiffViewer({ el, t, ...s, hljs: fake });
  v.show(jsAnswer([ln("context", "a", 1, 1)], "a.py")); s.drain();
  v.show(jsAnswer([ln("context", "a", 1, 1)], "b.css")); s.drain();
  assert.deepEqual(seen, ["python", "python", "css", "css"]);   // old and new side of each
});

// ---- navigation between changes: next/previous, position, keyboard on the focused viewer, scroll kept on redraw ----
// three blocks: [-a, +b] / [+c] / [-d]; context lines separate them
const navAnswer = () => answer([hunk(1, 8, 1, 8, [
  ln("context", "k1", 1, 1), ln("deleted", "a", 2, null), ln("added", "b", null, 2), ln("context", "k2", 3, 3),
  ln("added", "c", null, 4), ln("context", "k3", 4, 5), ln("context", "k4", 5, 6), ln("deleted", "d", 6, null), ln("context", "k5", 7, 6)])]);
const curText = (v) => v.element.all((n) => n.has("dv-cur") && n.has("dv-code")).map((n) => n.textContent);
const place = (v) => v.element.all((n) => n.has("dv-n") || n.has("dv-code") || n.has("dv-sg")).forEach((n, i) => { n.rowTop = 400 + i * 10; });

test("navigation: blocks are runs of added and deleted lines; context and gaps end a block", () => {
  const m = dv.prepare(navAnswer());
  assert.equal(m.blocks, 3);
  assert.deepEqual(m.rows.filter((r) => r.type === "line").map((r) => r.block), [undefined, 0, 0, undefined, 1, undefined, undefined, 2, undefined]);
  const apart = dv.prepare(answer([hunk(1, 1, 1, 1, [ln("added", "x", null, 1)]), hunk(9, 1, 10, 1, [ln("added", "y", null, 10)])]));
  assert.equal(apart.blocks, 2);                         // a gap between two changed lines splits them
  assert.equal(dv.prepare(answer([])).blocks, 0);
});

test("navigation: next and previous move through the drawn blocks, clamp at the ends and mark the block", () => {
  const s = sched();
  const v = dv.createDiffViewer({ el, t, ...s });
  v.show(navAnswer()); s.drain(); place(v);
  assert.deepEqual([v.state.block, v.state.blocks], [-1, 3]);
  assert.equal(v.next(), true);
  assert.deepEqual([v.state.block, curText(v)], [0, ["a", "b"]]);
  assert.equal(v.next(), true); assert.equal(v.next(), true);
  assert.deepEqual([v.state.block, curText(v)], [2, ["d"]]);
  assert.equal(v.next(), false); assert.equal(v.state.block, 2);
  assert.equal(v.previous(), true); assert.equal(v.state.block, 1);
  v.previous(); assert.equal(v.previous(), false); assert.equal(v.state.block, 0);
  assert.equal(v.element.all((n) => n.has("dv-cur") && n.has("dv-n")).length, 4);   // both number columns of the two lines, not of others
});

test("navigation: previous from no position goes to the first change, like next", () => {
  const s = sched(); const v = dv.createDiffViewer({ el, t, ...s });
  v.show(navAnswer()); s.drain();
  assert.equal(v.previous(), true); assert.equal(v.state.block, 0);
});

test("navigation: the position is announced in a polite live region and reported to the caller", () => {
  const s = sched(); const seen = [];
  const v = dv.createDiffViewer({ el, t: es(), ...s, onNavigate: (p) => seen.push(p) });
  v.show(navAnswer()); s.drain();
  const live = v.element.all((n) => n.has("dv-pos"))[0];
  assert.equal(live.attrs["aria-live"], "polite"); assert.equal(live.attrs.role, "status"); assert.equal(live.textContent, "");
  v.next(); v.next();
  assert.equal(live.textContent, "Cambio 2 de 3");
  assert.deepEqual(seen, [{ block: 0, blocks: 3 }, { block: 1, blocks: 3 }]);
  assert.equal(v.position(), "Cambio 2 de 3");
});

test("navigation: scrolls the first line of the block to a third of the viewer and shows the start of the line", () => {
  const s = sched(); const v = dv.createDiffViewer({ el, t, ...s });
  v.show(navAnswer()); s.drain(); place(v);
  v.element.scrollLeft = 80;
  v.next();
  const first = v.element.all((n) => n.has("dv-cur"))[0];
  assert.equal(v.element.scrollTop, first.rowTop - 100);
  assert.equal(v.element.scrollLeft, 0);
});

test("navigation: n and p work only on the focused viewer, without modifiers or editing targets", () => {
  const s = sched(); const v = dv.createDiffViewer({ el, t, ...s });
  v.show(navAnswer()); s.drain();
  const key = (k, o = {}) => v.element.fire("keydown", { key: k, ...o });
  assert.equal(key("n").defaultPrevented, true); assert.equal(v.state.block, 0);
  key("n"); assert.equal(v.state.block, 1);
  assert.equal(key("p").defaultPrevented, true); assert.equal(v.state.block, 0);
  for (const o of [{ ctrlKey: true }, { metaKey: true }, { altKey: true }, { shiftKey: true }, { isComposing: true }]) {
    assert.equal(key("n", o).defaultPrevented, false, JSON.stringify(o)); assert.equal(v.state.block, 0);
  }
  for (const target of [{ tagName: "INPUT" }, { tagName: "TEXTAREA" }, { tagName: "SELECT" }, { isContentEditable: true }]) {
    assert.equal(key("n", { target }).defaultPrevented, false); assert.equal(v.state.block, 0);
  }
  for (const k of ["N", "x", "Escape", "ArrowDown", "j"]) assert.equal(key(k).defaultPrevented, false, k);
  assert.equal(v.state.block, 0);
  assert.equal(typeof globalThis.document, "undefined");   // nothing global is listened to
});

test("navigation: only blocks already drawn can be reached; the rest stays out of reach until drawn", () => {
  const s = sched();
  const v = dv.createDiffViewer({ el, t, chunk: 3, ...s });
  v.show(navAnswer());
  assert.equal(v.next(), false); assert.equal(v.state.block, -1);       // nothing drawn yet
  s.step();                                                              // k1, a, b and the line that ends the chunk
  assert.equal(v.state.blocksDrawn, 1);
  assert.equal(v.next(), true); assert.equal(v.next(), false); assert.equal(v.state.block, 0);
  s.drain();
  assert.equal(v.state.blocksDrawn, 3);
  assert.equal(v.next(), true); assert.equal(v.state.block, 1);
});

test("navigation: a block drawn after it became current is marked when it is drawn; cancel keeps navigation of what is drawn", () => {
  const s = sched();
  const v = dv.createDiffViewer({ el, t, chunk: 2, ...s });
  v.show(navAnswer()); s.step();
  v.next();
  s.step();                                                              // the rest of block 0 is drawn later
  assert.deepEqual(curText(v), ["a", "b"]);
  v.cancel();
  assert.equal(v.state.status, "cancelled");
  s.drain();
  assert.equal(v.next(), v.state.blocksDrawn > 1);
  assert.ok(v.state.blocksDrawn < 3);
  assert.equal(v.next(), false);
});

test("navigation: a new answer clears the position; a state without lines has no blocks", () => {
  const s = sched(); const v = dv.createDiffViewer({ el, t, ...s });
  v.show(navAnswer()); s.drain(); v.next();
  v.show(answer([hunk(1, 1, 1, 1, [ln("added", "x", null, 1)])])); s.drain();
  assert.deepEqual([v.state.block, v.state.blocks, curText(v)], [-1, 1, []]);
  assert.equal(v.element.all((n) => n.has("dv-pos"))[0].textContent, "");
  v.show({ ...navAnswer(), changed: false, diff: null });
  assert.deepEqual([v.state.block, v.state.blocks], [-1, 0]);
  assert.equal(v.next(), false); assert.equal(v.previous(), false);
  assert.equal(key_ok(v), false);
});
const key_ok = (v) => v.element.fire("keydown", { key: "n" }).defaultPrevented && v.state.block !== -1;

test("navigation: a layout change redraws with the same block current and restores the scroll without fighting the reader", () => {
  const s = sched();
  const v = dv.createDiffViewer({ el, t, chunk: 2, ...s });
  v.setLayout("split"); v.setPanelWidth(900);
  v.show(navAnswer()); s.drain();
  v.next(); v.next();
  v.element.scrollTop = 123; v.element.scrollLeft = 7;
  v.setPanelWidth(500);                                                  // unified now: redrawn from the model
  assert.equal(v.state.block, 1);
  assert.equal(v.element.all((n) => n.has("dv-pos"))[0].textContent, "Change 2 of 3");   // the announcement survives the redraw
  s.step();
  assert.equal(v.element.scrollTop, 123); assert.equal(v.element.scrollLeft, 7);
  s.drain();
  assert.deepEqual([v.state.status, v.state.block, curText(v)], ["done", 1, ["c"]]);
  assert.equal(v.element.scrollTop, 123);
  // the reader scrolls while a redraw is going on: the old position is not forced back
  v.setPanelWidth(900);
  s.step(); v.element.scrollTop = 40;
  s.step();
  assert.equal(v.element.scrollTop, 40);
});

test("navigation: a cancelled render keeps its block and scroll across a width change; destroy makes everything inert", () => {
  const s = sched();
  const v = dv.createDiffViewer({ el, t, chunk: 2, ...s });
  v.show(navAnswer()); s.step(); v.next(); v.cancel();
  v.element.scrollTop = 55;
  v.setPanelWidth(900); v.setLayout("split");
  assert.equal(v.element.scrollTop, 55); assert.equal(v.state.block, 0);
  v.destroy();
  const ev = v.element.fire("keydown", { key: "n" });
  assert.equal(ev.defaultPrevented, false);
  assert.equal(v.next(), false); assert.equal(v.previous(), false);
  assert.equal((v.element.handlers.keydown || []).length, 0);
  assert.equal(v.element.scrollTop, 55);
  s.drain();
  assert.equal(v.element.children.length, 0);
});

test("navigation: split layout marks both sides of the block and numbers", () => {
  const s = sched(); const v = dv.createDiffViewer({ el, t, ...s });
  v.setLayout("split"); v.setPanelWidth(900);
  v.show(navAnswer()); s.drain(); v.next();
  assert.deepEqual(curText(v), ["a", "b"]);
  assert.equal(v.element.all((n) => n.has("dv-cur") && n.has("dv-n")).length, 2);
});

// ---- emphasis budget: at most 30000 changed-word spans per file, whole pairs in document order ----
const LIMIT_TEXT = "Resaltado parcial para mejorar el rendimiento. Se muestran todos los cambios.";
const pairsAnswer = (n, file = "pairs.txt") => ({ ...answer([hunk(1, n, 1, n, [
  ...Array.from({ length: n }, (_, i) => ln("deleted", `let n${i % 7} = count + 1;`, i + 1, null)),
  ...Array.from({ length: n }, (_, i) => ln("added", `let n${i % 7} = total + 1;`, null, i + 1))])]), file });
const spans = (v) => v.element.all((n) => n.has("dv-ch")).length;
const limitNotices = (v) => v.element.all((n) => n.has("dv-notice") && n.textContent === LIMIT_TEXT).length;
const budgetView = (opts = {}) => { const s = sched(); return { s, v: dv.createDiffViewer({ el, t: es(), chunk: 5000, ...s, ...opts }) }; };

test("emphasis budget: the cap is 30000 spans for the file, both sides counted", () => {
  assert.equal(dv.EMPHASIS_MAX_SPANS, 30000);
});

test("emphasis budget: exactly 30000 spans (15000 pairs of one span per side) is allowed and shows no notice", () => {
  const { s, v } = budgetView();
  v.show(pairsAnswer(15000)); s.drain();
  assert.equal(spans(v), 30000);
  assert.equal(limitNotices(v), 0);
  assert.equal(v.state.emphasisLimited, false);
});

test("emphasis budget: one pair more is omitted whole (neither side emphasised), all text is kept, one notice", () => {
  const { s, v } = budgetView();
  v.show(pairsAnswer(15001)); s.drain();
  assert.equal(spans(v), 30000);
  assert.equal(limitNotices(v), 1);
  assert.equal(v.state.emphasisLimited, true);
  const codes = v.element.all((n) => n.has("dv-code"));
  assert.equal(codes.length, 30002);
  assert.equal(codes[15000].textContent, "let n6 = count + 1;");      // the last deleted line (index 15000): no span
  assert.equal(codes[15000].all((n) => n.has("dv-ch")).length, 0);
  assert.equal(codes[30001].all((n) => n.has("dv-ch")).length, 0);   // its mate
  assert.equal(codes[30001].textContent, "let n" + (15000 % 7) + " = total + 1;");
  assert.ok(codes[30001].has("dv-add") && codes[15000].has("dv-del"));   // line backgrounds stay
  assert.ok(v.element.children.filter((c) => c.has("dv-notice")).length === 1);
});

test("emphasis budget: once a pair does not fit, later pairs stay omitted even if they would fit", () => {
  const { s, v } = budgetView();
  const dels = [], adds = [];
  const pair = (a, b) => { dels.push(ln("deleted", a, dels.length + 1, null)); adds.push(ln("added", b, null, adds.length + 1)); };
  for (let i = 0; i < 14999; i++) pair("let n = count + 1;", "let n = total + 1;");   // 14999 pairs x 2 spans = 29998
  pair("aa bbbbbb cc", "xx bbbbbb yy");                                                  // 4 spans: 30002, does not fit
  pair("let n = count + 1;", "let n = total + 1;");                                      // 2 spans would fit (30000) but comes after
  v.show(answer([hunk(1, dels.length, 1, adds.length, [...dels, ...adds])])); s.drain();
  assert.equal(spans(v), 29998);
  assert.equal(limitNotices(v), 1);
  const codes = v.element.all((n) => n.has("dv-code"));
  assert.equal(codes[14999].textContent, "aa bbbbbb cc");
  assert.equal(codes[14999].all((n) => n.has("dv-ch")).length, 0);
  assert.equal(codes[15000].all((n) => n.has("dv-ch")).length, 0);
  assert.equal(codes[codes.length - 1].all((n) => n.has("dv-ch")).length, 0);
  assert.equal(codes[codes.length - 1].textContent, "let n = total + 1;");
});

test("emphasis budget: the same result however it is drawn: chunk size, split layout, cancel and redraw", () => {
  // One 30k-line DOM at a time: each case is summarised, then its viewer is destroyed and released, so the
  // peak memory is a single view and not five.
  const shape = (v) => v.element.all((n) => n.has("dv-code")).map((c) => c.all((n) => n.has("dv-ch")).length).join(",");
  const summary = (v) => ({ spans: spans(v), notices: limitNotices(v), shape: shape(v),
    coded: v.element.all((n) => n.has("dv-code") && n.all((x) => x.has("dv-ch")).length).length });
  const run = (opts, setup, draw) => {
    const { s, v } = budgetView(opts);
    if (setup) setup(v);
    v.show(pairsAnswer(15001)); draw(s, v);
    const out = summary(v);
    v.destroy();
    return out;
  };
  const a = run({}, null, (s) => s.drain());
  const b = run({ chunk: 37 }, null, (s) => s.drain());
  assert.equal(b.spans, 30000); assert.equal(b.notices, 1);
  assert.equal(b.shape, a.shape);
  // split draws the lines in pairs: the same pairs are emphasised
  const split = (v) => { v.setLayout("split"); v.setPanelWidth(900); };
  const c = run({ chunk: 500 }, split, (s) => s.drain());
  assert.equal(c.spans, 30000); assert.equal(c.notices, 1);
  assert.equal(c.coded, 30000);
  // layout switch in the middle of the draw: redraw from the model gives the same budget and still one notice
  const d = run({ chunk: 500 }, split, (s, v) => { for (let i = 0; i < 20; i++) s.step(); v.setPanelWidth(500); s.drain(); });
  assert.equal(d.spans, 30000); assert.equal(d.notices, 1);
  // cancelled in the middle, then shown again: fresh budget, same result
  const { s, v } = budgetView({ chunk: 500 }); v.show(pairsAnswer(15001));
  for (let i = 0; i < 40; i++) s.step();
  v.cancel();
  v.show(pairsAnswer(15001)); s.drain();
  const e = summary(v); v.destroy();
  assert.equal(e.spans, 30000); assert.equal(e.notices, 1);
});

test("emphasis budget: the notice appears when the limit is reached, not before, and stays through a relayout", () => {
  const { s, v } = budgetView({ chunk: 1000 });
  v.setLayout("split"); v.setPanelWidth(900);
  v.show(pairsAnswer(15001));
  s.step();
  assert.equal(limitNotices(v), 0);
  s.drain();
  assert.equal(limitNotices(v), 1);
  v.setPanelWidth(500); s.drain();
  assert.equal(limitNotices(v), 1);
  v.setPanelWidth(900); s.drain();
  assert.equal(limitNotices(v), 1);
  assert.equal(spans(v), 30000);
});

test("emphasis budget: a new diff clears the limit and the notice; the rest of the page is unaffected", () => {
  const { s, v } = budgetView();
  v.show(pairsAnswer(15001)); s.drain();
  assert.equal(limitNotices(v), 1);
  v.show(answer([hunk(1, 1, 1, 1, [ln("deleted", "let n = count;", 1, null), ln("added", "let n = total;", null, 1)])])); s.drain();
  assert.equal(limitNotices(v), 0); assert.equal(v.state.emphasisLimited, false);
  assert.equal(spans(v), 2);
});

test("emphasis budget: syntax colour, navigation and literal text still work in a limited file", () => {
  const { s, v } = budgetView({ hljs: realHljs() });
  const short = (n) => ({ ...answer([hunk(1, n, 1, n, [   // short lines: each side stays under the 200000 characters of the highlighter
    ...Array.from({ length: n }, (_, i) => ln("deleted", "let a = 1;", i + 1, null)), ...Array.from({ length: n }, (_, i) => ln("added", "let a = 2;", null, i + 1))])]), file: "pairs.js" });
  v.show(short(15001)); s.drain();
  assert.equal(limitNotices(v), 1);
  const codes = v.element.all((n) => n.has("dv-code"));
  assert.equal(codes[15000].textContent, "let a = 1;");
  assert.ok(codes[15000].all((n) => n.has("hljs-keyword")).length > 0);   // no emphasis, still coloured
  assert.equal(v.state.blocks, 1);
  assert.equal(v.next(), true); assert.equal(v.element.all((n) => n.has("dv-cur") && n.has("dv-code")).length, 30002);
  assert.equal(v.element.all((n) => n.tag === "script" || n.tag === "img").length, 0);
});

test("emphasis budget: a pair skipped by the usual size rules costs nothing; the notice text is Spanish when translated", () => {
  const { s, v } = budgetView();
  v.show(answer([hunk(1, 1, 1, 1, [ln("deleted", "a".repeat(500), 1, null), ln("added", "b".repeat(500), null, 1)])])); s.drain();
  assert.equal(spans(v), 0); assert.equal(limitNotices(v), 0);
  const { s: s3, v: v3 } = budgetView();
  v3.show(pairsAnswer(15001)); s3.drain();
  assert.equal(v3.element.all((n) => n.has("dv-notice"))[0].textContent, LIMIT_TEXT);
});

test("onChange: the caller hears about wrap, layout, panel width, navigation and a new answer; splitAvailable follows the 640 px rule", () => {
  const s = sched();
  const seen = [];
  const v = dv.createDiffViewer({ el, t, ...s, onChange: (st) => seen.push([st.layout, st.wanted, st.wrap, st.splitAvailable, st.block, st.blocks]) });
  assert.equal(v.state.splitAvailable, false, "no width known: split is not on offer");
  v.setPanelWidth(700);
  assert.equal(v.state.splitAvailable, true);
  v.setPanelWidth(639);
  assert.equal(v.state.splitAvailable, false);
  v.setPanelWidth(700);
  seen.length = 0;
  v.setLayout("split");
  assert.deepEqual(seen.at(-1).slice(0, 4), ["split", "split", true, true], "split wraps by default");
  v.setWrap(false);
  assert.equal(seen.at(-1)[2], false);
  v.setWrap(null);
  assert.equal(seen.at(-1)[2], true);
  v.setPanelWidth(500);
  assert.deepEqual(seen.at(-1).slice(0, 4), ["unified", "split", false, false], "the wish stays, the layout drawn is unified");
  v.setPanelWidth(900);
  assert.deepEqual(seen.at(-1).slice(0, 4), ["split", "split", true, true], "back to the wish when it fits again");
  v.show(answer([hunk(1, 1, 1, 1, [ln("deleted", "a", 1, null), ln("added", "b", null, 1)])]));
  s.drain();
  assert.equal(seen.at(-1)[5], 1);
  v.next();
  assert.equal(seen.at(-1)[4], 0);
  v.destroy();
  const n = seen.length;
  v.setWrap(true); v.setLayout("unified"); v.setPanelWidth(100);
  assert.equal(seen.length, n, "nothing is announced after destroy");
});

// ---- activation: a hidden tab keeps its run but draws nothing; resuming continues the same run without repeats
const big = (n) => answer([hunk(1, n, 1, n, Array.from({ length: n }, (_, i) => ln("context", `line ${i}`, i + 1, i + 1)))]);
const cellsOf = (v) => v.element.all((n) => n.has("dv-code")).length;

test("setActive(false) keeps the run and the drawn cells; nothing is queued until setActive(true); then the same run goes on", () => {
  const s = sched();
  const v = dv.createDiffViewer({ el, t, chunk: 10, ...s, hljs: null });
  v.show(big(50)); s.step(); s.step();
  assert.equal(v.state.drawn, 20);
  v.setActive(false);
  assert.equal(s.pending, 0);
  assert.equal(v.state.status, "drawing"); assert.equal(v.state.active, false);
  assert.equal(s.step(), false);
  assert.equal(cellsOf(v), 20);
  v.setActive(true);
  assert.equal(s.pending, 1);
  s.drain();
  assert.equal(v.state.status, "done"); assert.equal(v.state.drawn, 50); assert.equal(cellsOf(v), 50);   // no line twice, none lost
});

test("activation is idempotent and rapid resume never queues two steps or lets an older callback draw", () => {
  const calls = []; let id = 0;
  const v = dv.createDiffViewer({ el, t, chunk: 10, hljs: null, schedule: (f) => { calls.push({ f, id: ++id, live: true }); return id; }, cancel: (i) => { const c = calls.find((x) => x.id === i); if (c) c.live = false; } });
  v.show(big(50));
  const first = calls[0];
  v.setActive(false); v.setActive(false);
  v.setActive(true); v.setActive(true);
  assert.equal(calls.filter((c) => c.live).length, 1);
  first.f();                               // the callback queued before the pause fires late anyway
  assert.equal(v.state.drawn, 0);
  v.setActive(false); v.setActive(true);   // rapid toggles
  calls.filter((c) => c !== calls.at(-1)).forEach((c) => c.f());
  assert.equal(v.state.drawn, 0);
  calls.at(-1).f();
  assert.equal(v.state.drawn, 10);
  assert.throws(() => v.setActive("yes"), /invalid active/);
});

test("show while inactive prepares the run but draws only after setActive(true); a refresh replaces it without double work", () => {
  const s = sched();
  const v = dv.createDiffViewer({ el, t, chunk: 10, ...s, hljs: null });
  v.setActive(false);
  v.show(big(30)); v.show(big(40));
  assert.equal(s.pending, 0); assert.equal(v.state.drawn, 0); assert.equal(cellsOf(v), 0);
  assert.equal(v.state.status, "drawing");
  v.setActive(true);
  s.drain();
  assert.equal(v.state.status, "done"); assert.equal(cellsOf(v), 40);
});

test("a finished, cancelled or destroyed viewer is never restarted by activation", () => {
  const s = sched();
  const v = dv.createDiffViewer({ el, t, chunk: 10, ...s, hljs: null });
  v.show(big(10)); s.drain();
  v.setActive(false); v.setActive(true);
  assert.equal(s.pending, 0); assert.equal(v.state.status, "done");
  v.show(big(50)); s.step(); v.cancel();
  assert.equal(v.state.status, "cancelled");
  v.setActive(false); v.setActive(true);
  assert.equal(s.pending, 0); assert.equal(v.state.status, "cancelled"); assert.equal(v.state.drawn, 10);
  const d = dv.createDiffViewer({ el, t, chunk: 10, ...s, hljs: null });
  d.show(big(50)); d.setActive(false); d.destroy();
  d.setActive(true);
  assert.equal(s.pending, 0); assert.equal(d.state.status, "destroyed");
});

test("resume puts back the scroll read when it was paused, even when hiding resets it", () => {
  const s = sched();
  const v = dv.createDiffViewer({ el, t, chunk: 10, ...s, hljs: null });
  v.show(big(50)); s.step();
  v.element.scrollTop = 40; v.element.scrollLeft = 7;
  v.setActive(false);
  v.element.scrollTop = 0; v.element.scrollLeft = 0;   // a hidden box forgets it
  v.setActive(true);
  assert.deepEqual([v.element.scrollTop, v.element.scrollLeft], [40, 7]);
  s.drain();
  assert.equal(v.state.status, "done");
});

test("watch ignores zero-width observations (a hidden panel) and follows real resizes", () => {
  const s = sched(); let cb; const made = [];
  class RO { constructor(fn) { cb = fn; made.push(this); } observe() {} disconnect() {} }
  const v = dv.createDiffViewer({ el, t, chunk: 10, ...s, hljs: null, ResizeObserver: RO });
  v.setLayout("split");
  const panel = { clientWidth: 900 };
  v.watch(panel);
  assert.equal(v.state.layout, "split");
  v.show(big(50)); s.step();
  cb([{ target: { clientWidth: 0 } }]);                  // hidden: not a resize, the drawn run stays
  assert.equal(v.state.layout, "split"); assert.equal(v.state.drawn, 10); assert.equal(s.pending, 1);
  cb([{ target: { clientWidth: 400 } }]);                // a real one redraws
  assert.equal(v.state.layout, "unified");
  const z = dv.createDiffViewer({ el, t, ...s, hljs: null, ResizeObserver: RO });
  z.watch({ clientWidth: 0 });
  assert.equal(z.state.splitAvailable, false);
});

test("hover tints only the text of ordinary lines, as a layer over the add / delete colours; no new nodes, nothing sticky", () => {
  const css = fs.readFileSync(path.join(STATIC, "filepanel.css"), "utf8");
  const hover = css.match(/\.dv-code:not\(\.dv-none\):hover\s*\{([^}]*)\}/);
  assert.ok(hover, "a hover rule for the code cells of real lines");
  assert.match(hover[1], /background-image:\s*linear-gradient/, "a layer, so the +/- background colours and .dv-ch stay");
  assert.doesNotMatch(hover[1], /(^|[;\s])(background|background-color|position|user-select|pointer-events)\s*:/);
  assert.doesNotMatch(css, /\.dv-(gap|eol|notice|state|status|n|sg)(?![\w-])[^{,]*:hover/, "gaps, notes, numbers and signs get no hover");
  assert.doesNotMatch(css, /\.dv[^{]*:hover[^{]*\{[^}]*(border|outline|box-shadow)/, "no separators or stripes");
});
