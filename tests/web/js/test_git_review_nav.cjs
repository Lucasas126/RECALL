const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");

// Keyboard return from a diff tab: Esc and Back go to the Files tab and show the originating row again, only while the
// explorer context is the same. Pure helpers plus the row keys of the lists; no browser.
const STATIC = path.join(__dirname, "..", "..", "..", "src", "web", "static");
const fp = require(path.join(STATIC, "filepanel.js"));
const gc = require(path.join(STATIC, "gitchanges.js"));
const gv = require(path.join(STATIC, "gitchangesview.js"));

const key = (extra = {}) => ({ key: "Escape", ctrlKey: false, metaKey: false, altKey: false, shiftKey: false, isComposing: false, defaultPrevented: false, target: { tagName: "DIV" }, ...extra });

test("Esc: only a plain Escape outside fields, editable targets, composition and handled events", () => {
  assert.equal(fp.isPlainEscape(key()), true);
  for (const bad of [{ key: "Enter" }, { ctrlKey: true }, { metaKey: true }, { altKey: true }, { shiftKey: true }, { isComposing: true }, { defaultPrevented: true },
    { target: { tagName: "INPUT" } }, { target: { tagName: "TEXTAREA" } }, { target: { tagName: "SELECT" } }, { target: { tagName: "DIV", isContentEditable: true } }]) {
    assert.equal(fp.isPlainEscape(key(bad)), false, JSON.stringify(bad));
  }
});

const ctxOf = (extra = {}) => ({ agent: "example_agent", root: "backend:orion", repo: "app", view: "changes", mode: "work", ref: "main", commit: "", parent: null, ...extra });
test("origin: restored only in the same agent, project, view, mode, ref and commit / parent", () => {
  const o = { ...ctxOf(), key: "row:unstaged:a.py", scroll: 120 };
  assert.equal(fp.originMatches(o, ctxOf()), true);
  for (const change of [{ agent: "nova" }, { root: "backend:other" }, { repo: "lib" }, { view: "history" }, { mode: "compare" }]) assert.equal(fp.originMatches(o, ctxOf(change)), false, JSON.stringify(change));
  const cmp = { ...ctxOf({ mode: "compare", ref: "main" }), key: "row:diff:a.py", scroll: 0 };
  assert.equal(fp.originMatches(cmp, ctxOf({ mode: "compare", ref: "dev" })), false);
  const c1 = { ...ctxOf({ view: "history", commit: "a".repeat(40), parent: 1 }), key: "row:diff:a.py", scroll: 5 };
  assert.equal(fp.originMatches(c1, ctxOf({ view: "history", commit: "a".repeat(40), parent: 1 })), true);
  assert.equal(fp.originMatches(c1, ctxOf({ view: "history", commit: "a".repeat(40), parent: 2 })), false);
  assert.equal(fp.originMatches(c1, ctxOf({ view: "history", commit: "b".repeat(40), parent: 1 })), false);
  assert.equal(fp.originMatches(c1, ctxOf({ view: "history", commit: "" })), false, "history list, not the detail, is on screen");
  assert.equal(fp.originMatches(null, ctxOf()), false);
  assert.equal(fp.originMatches({ key: "" }, ctxOf()), false);
});

test("origin is never stored: a diff tab persists only its descriptor", () => {
  const data = {};
  const storage = { getItem: (k) => (k in data ? data[k] : null), setItem: (k, v) => { data[k] = String(v); } };
  const store = fp.createTabStore(storage);
  const { tab } = store.open({ agent: "example_agent", root: "backend:orion", path: "app", name: "a.py", kind: "diff", diff: { file: "a.py", kind: "unstaged", mixed: false } }, { focus: true });
  tab.origin = { ...ctxOf(), key: "row:unstaged:a.py", scroll: 9 };
  store.save();
  assert.ok(!/origin|row:|scroll/.test(JSON.stringify(data)));
});

test("Up / Down: only among the openable rows; none at the ends; other keys and modifiers are left alone", () => {
  const rows = ["a", "b", "c"].map((id) => ({ id }));
  assert.equal(fp.nextOpenRow(rows, rows[0], "ArrowDown"), rows[1]);
  assert.equal(fp.nextOpenRow(rows, rows[1], "ArrowUp"), rows[0]);
  assert.equal(fp.nextOpenRow(rows, rows[0], "ArrowUp"), null);
  assert.equal(fp.nextOpenRow(rows, rows[2], "ArrowDown"), null);
  assert.equal(fp.nextOpenRow(rows, rows[1], "Home"), null);
  assert.equal(fp.nextOpenRow(rows, { id: "gone" }, "ArrowDown"), null);
  assert.equal(fp.nextOpenRow(rows, rows[0], "ArrowDown", { altKey: true }), null);
  assert.equal(fp.nextOpenRow(rows, rows[0], "ArrowDown", { shiftKey: true }), null);
});

// ---- the rows of the lists carry the key that Esc / Back focus again
class Node {
  constructor(tag, cls) { this.tag = tag; this.className = cls || ""; this.children = []; this.attrs = {}; this.dataset = {}; this.style = {}; this.text = ""; this.handlers = {}; }
  set textContent(v) { this.text = String(v); }
  get textContent() { return this.text + this.children.map((c) => c.textContent).join(""); }
  append(...k) { this.children.push(...k.map((c) => { if (typeof c === "string") { const n = new Node("#text"); n.textContent = c; return n; } return c; })); }
  setAttribute(k, v) { this.attrs[k] = String(v); }
  addEventListener(n, f) { this.handlers[n] = f; }
  walk(fn) { fn(this); this.children.forEach((c) => c.walk(fn)); }
  all(test) { const out = []; this.walk((n) => test(n) && out.push(n)); return out; }
}
const helpers = { el: (tag, cls, text) => { const n = new Node(tag, cls); if (text != null) n.textContent = text; return n; }, icon: () => new Node("span", "fp-icon"), t: (s, v) => String(s).replace(/\{(\w+)\}/g, (_, k) => v?.[k] ?? "") };
const entry = (p, extra = {}) => ({ path: p, kind: "changed", staged: null, unstaged: "modified", orig_path: null, is_dir: false, conflict: null, ...extra });
const status = (entries) => ({ head: { state: "branch", branch: "main", commit: "a".repeat(40) }, upstream: null, ahead: null, behind: null, entries, partial: false });
const opens = (n) => n.tag === "button" && n.className.includes("fp-chopen");

test("local rows: the key names the section, so a staged and a not-staged row of one file differ; the opener gets it", async () => {
  const seen = [];
  const ctl = gc.createGitChanges({ client: { gitStatus: async () => status([entry("a.py", { staged: "modified", unstaged: null }), entry("b.py")]) } });
  ctl.reset("example_agent");
  await ctl.load("backend:orion", "app");
  const on = { setView() {}, toggleFolder() {}, foldAll() {}, canOpen: () => true, openChange: (e, ev, k) => seen.push(k), keepChange() {} };
  const list = gv.draw(helpers, gc.view(ctl.state), on);
  const rows = list.all(opens);
  assert.deepEqual(rows.map((r) => r.dataset.gp), ["row:staged:a.py", "row:unstaged:b.py"]);
  rows.forEach((r) => r.handlers.click({ detail: 1 }));
  assert.deepEqual(seen, ["row:staged:a.py", "row:unstaged:b.py"]);
  ctl.setView("tree");
  const tree = gv.draw(helpers, gc.view(ctl.state), on);
  assert.deepEqual(tree.all(opens).map((r) => r.dataset.gp), ["row:tree:a.py", "row:tree:b.py"]);
});

test("comparison and commit rows carry a key too; plain rows have none", async () => {
  const seen = [];
  const f = (p, status = "modified") => ({ entry: { path: p, status, old_path: null, submodule: false }, label: p, add: 1, del: 0, mark: { tone: "mod", letter: "M", label: "Modified" } });
  const view = { mode: "list", files: [f("a.py"), f("b.py")], rows: [] };
  const list = gv.diffFiles(helpers, view, { canOpenCompare: (e) => e.path === "a.py", openCompare: (e, ev, k) => seen.push(k), keepCompare() {} });
  const all = list.all((n) => n.tag === "button" || n.attrs.role === "group");
  assert.equal(all[0].dataset.gp, "row:diff:a.py");
  assert.equal(all[1].dataset.gp, undefined);
  all[0].handlers.click({ detail: 1 });
  assert.deepEqual(seen, ["row:diff:a.py"]);
});

test("glue: Esc on the diff panel, Back to a Files stop, and no global key", () => {
  const src = fs.readFileSync(path.join(STATIC, "filepanel.js"), "utf8");
  assert.match(src, /isPlainEscape\(event\)[\s\S]{0,200}leaveDiff/);
  assert.match(src, /restoreOrigin/);
  assert.match(src, /nextOpenRow/);
  const escapes = [...src.matchAll(/document\.addEventListener\("keydown"/g)];
  assert.equal(escapes.length, 0, "no document keydown for Esc or arrows");
  assert.ok(!/\.origin\b[^;\n]*(setItem|JSON\.stringify)/.test(src));
});


test("returning from a scoped commit diff checks both the branch name and pinned tip", () => {
  const context = ctxOf({ view: "history", commit: "a".repeat(40), parent: 1, history_branch: "topic", history_tip: "b".repeat(40) });
  const origin = { ...context, key: "row:diff:a.py", scroll: 5 };
  assert.ok(fp.originMatches(origin, context));
  assert.equal(fp.originMatches(origin, { ...context, history_branch: "other" }), false);
  assert.equal(fp.originMatches(origin, { ...context, history_tip: "c".repeat(40) }), false);
  assert.equal(fp.originMatches(origin, { ...context, history_branch: undefined, history_tip: undefined }), false);
});
