const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");

// Drawing of the Changes section on a tiny fake DOM: safe text nodes, accessible toggle, fixed right-hand cells.
const STATIC = path.join(__dirname, "..", "..", "..", "src", "web", "static");
const gc = require(path.join(STATIC, "gitchanges.js"));
const gv = require(path.join(STATIC, "gitchangesview.js"));

class Node {
  constructor(tag, cls) { this.tag = tag; this.className = cls || ""; this.children = []; this.attrs = {}; this.dataset = {}; this.style = {}; this.text = ""; this.handlers = {}; }
  set textContent(v) { this.text = String(v); }
  get textContent() { return this.text + this.children.map((c) => c.textContent).join(""); }
  append(...k) { this.children.push(...k.map((c) => { if (typeof c === "string") { const n = new Node("#text"); n.textContent = c; return n; } return c; })); }
  setAttribute(k, v) { this.attrs[k] = String(v); }
  addEventListener(n, f) { this.handlers[n] = f; }
  walk(fn) { fn(this); this.children.forEach((c) => c.walk(fn)); }
  all(test) { const out = []; this.walk((n) => test(n) && out.push(n)); return out; }
  set innerHTML(_) { throw new Error("innerHTML must not be used"); }
}
const helpers = { el: (tag, cls, text) => { const n = new Node(tag, cls); if (text != null) n.textContent = text; return n; }, icon: (name) => { const n = new Node("span", "fp-icon"); n.dataset.icon = name; return n; }, t: (s, v) => String(s).replace(/\{(\w+)\}/g, (_, k) => v?.[k] ?? "") };
const entry = (p, extra = {}) => ({ path: p, kind: "changed", staged: null, unstaged: "modified", orig_path: null, is_dir: false, conflict: null, ...extra });
const data = (entries, extra = {}) => ({ head: { state: "branch", branch: "main", commit: "a".repeat(40) }, upstream: null, ahead: null, behind: null, entries, partial: false, ...extra });

async function drawn(entries, mode, extra, on = {}) {
  const ctl = gc.createGitChanges({ client: { gitStatus: async () => data(entries, extra) } });
  ctl.reset("example_agent");
  await ctl.load("backend:orion", "app");
  ctl.setView(mode);
  return gv.draw(helpers, gc.view(ctl.state), { setView() {}, toggleFolder() {}, foldAll() {}, ...on });
}

test("the list/tree toggle is a labelled group of pressed buttons and calls back", async () => {
  const calls = [];
  const root = await drawn([entry("a/b.py")], "list", {}, { setView: (id) => calls.push(id) });
  const group = root.all((n) => n.attrs.role === "group" && n.attrs["aria-label"] === "List shape")[0];
  assert.ok(group);
  assert.deepEqual(group.children.map((b) => [b.attrs["aria-label"], b.attrs["aria-pressed"]]), [["View as list", "true"], ["View as tree", "false"]]);
  group.children[1].handlers.click();
  assert.deepEqual(calls, ["tree"]);
});

test("every file row has the same two tracks at any depth; only the name cell is indented", async () => {
  const root = await drawn([entry("a/b/c/deep.py", { staged: "added", unstaged: null }), entry("top.py")], "tree");
  const rows = root.all((n) => n.className === "fp-chrow");
  assert.equal(rows.length, 2);
  for (const row of rows) assert.deepEqual(row.children.map((c) => c.className.split(" ")[0]), ["fp-chname", "fp-chcell"]);
  const deep = rows.find((r) => r.attrs["aria-label"].startsWith("a/b/c/deep.py"));
  assert.equal(deep.children[0].style.paddingLeft, `${gv.INDENT_PX * 2}px`);
  assert.equal(deep.children[1].style.paddingLeft, undefined);
  assert.match(deep.attrs["aria-label"], /Staged: Added/);
});

test("folders are buttons with expanded state and a count; list mode groups with counts", async () => {
  const tree = await drawn([entry("src/a.py"), entry("src/b.py")], "tree");
  const fold = tree.all((n) => n.className.includes("fp-chfold"))[0];
  assert.equal(fold.attrs["aria-expanded"], "true");
  assert.equal(fold.children[1].textContent, "2");
  const list = await drawn([entry("src/a.py", { staged: "modified" })], "list");
  assert.deepEqual(list.all((n) => n.tag === "h3").map((n) => n.attrs["aria-label"] || n.children[0].attrs["aria-label"]), ["Staged (1)", "Not staged (1)"]);
});

test("hostile names stay text: nothing is parsed as markup", async () => {
  const name = "<img src=x onerror=alert(1)>.py";
  const root = await drawn([entry(name)], "list");
  assert.ok(root.all((n) => n.textContent === name).length > 0);
  assert.equal(root.all((n) => n.tag === "img").length, 0);
});

test("loading, error, partial, empty and the footer say only what is known", async () => {
  const loading = gc.createGitChanges({ client: { gitStatus: () => new Promise(() => {}) } });
  loading.reset("example_agent");
  loading.load("backend:orion", "app");
  assert.equal(gv.draw(helpers, gc.view(loading.state), {}).all((n) => n.attrs.role === "status").length, 1);
  const failing = gc.createGitChanges({ client: { gitStatus: async () => { throw Object.assign(new Error("x"), { status: 502 }); } } });
  failing.reset("example_agent");
  await failing.load("backend:orion", "app");
  assert.equal(gv.draw(helpers, gc.view(failing.state), {}).all((n) => n.attrs.role === "alert").length, 1);
  const partial = await drawn([], "list", { partial: true });
  const text = partial.textContent;
  assert.match(text, /Partial list/);
  assert.match(text, /No changes outside the exclusions/);
  assert.doesNotMatch(text, /clean/i);
});

test("every new interface string has a Spanish translation", () => {
  const i18n = fs.readFileSync(path.join(__dirname, "..", "..", "..", "src", "utils", "i18n.py"), "utf8");
  const sources = ["gitchanges.js", "gitchangesview.js"].map((f) => fs.readFileSync(path.join(STATIC, f), "utf8")).join("\n");
  const keys = new Set([...sources.matchAll(/\bt\("((?:[^"\\]|\\.)*)"/g)].map((m) => m[1]));
  for (const label of ["Expand all folders", "Collapse all folders", "Project sections", "Changes", "{label}, {n} changed paths", "{label}, at least {n} changed paths"]) keys.add(label);
  assert.ok(keys.size > 15);
  for (const key of keys) assert.ok(i18n.includes(`"${key}": "`), `missing Spanish for: ${key}`);
});

test("an untracked or conflicting row draws one glyph with one label in the single badge cell", async () => {
  const root = await drawn([entry("n.txt", { kind: "untracked", unstaged: null }), entry("c.py", { kind: "conflict", unstaged: null, conflict: "UU" })], "tree");
  for (const row of root.all((n) => n.className === "fp-chrow")) {
    assert.equal(row.children.length, 2);
    assert.equal(row.children[1].children.length, 1, "one glyph in the badge cell");
    assert.equal((row.attrs["aria-label"].match(/Untracked|In conflict/g) || []).length, 1, row.attrs["aria-label"]);
  }
});

test("the tab label is built from the count and says when the list is partial", () => {
  assert.equal(gv.tabLabel(helpers, "Changes", null), "Changes");
  assert.equal(gv.tabLabel(helpers, "Changes", { n: 5, partial: false, label: "5" }), "Changes 5");
  assert.match(gv.tabAria(helpers, "Changes", { n: 5, partial: true, label: "5+" }), /at least 5/);
  assert.equal(gv.tabAria(helpers, "Changes", { n: 5, partial: false, label: "5" }), "Changes, 5 changed paths");
});

test("staged and plain glyphs share one box model, so a boxed mark and a plain one of the same letter sit at the same height", () => {
  const css = fs.readFileSync(path.join(STATIC, "filepanel.css"), "utf8");
  const rule = (sel) => (css.match(new RegExp(`(?:^|\\n)${sel.replace(/[.\[\]"-]/g, "\\$&")}\\s*\\{([^}]*)\\}`)) || [])[1] || "";
  const base = rule(".fp-glyph");
  assert.match(base, /border:\s*1px solid transparent/, "the plain glyph reserves the border");
  assert.match(base, /line-height:\s*1\b/, "no inherited line height pushes the letter down");
  const staged = rule(".fp-glyph-staged");
  assert.match(staged, /border-color:\s*currentColor/);
  assert.doesNotMatch(staged, /(^|[;\s])(padding|height|width|line-height)\s*:/, "the boxed glyph changes only the border colour");
  assert.match(base, /box-sizing:\s*border-box/);
});

// ---------------------------------------------------------------- G03.4c view
const file = (p, extra = {}) => ({ path: p, status: "modified", old_path: null, old_mode: "100644", new_mode: "100644", additions: 3, deletions: 1, binary: false, submodule: false, mode_only: false, ...extra });
const cmpData = (files, extra = {}) => ({ reference: { name: "main", commit: "b".repeat(40) }, head: { commit: "a".repeat(40), detached: false }, merge_base: "c".repeat(40), files, totals: { files: files.length, additions: files.reduce((s, f) => s + (f.additions || 0), 0), deletions: files.reduce((s, f) => s + (f.deletions || 0), 0), binary: 0 }, partial: false, ...extra });
const BR = [{ name: "main", current: false }, { name: "feature", current: true }, { name: "topic", current: false }];
async function drawnCompare(files, mode, { fail, extra, on = {}, branches = BR } = {}) {
  const ctl = gc.createGitChanges({ client: { gitStatus: async () => data([entry("a.py")]), gitCompare: async () => { if (fail) throw fail; return cmpData(files, extra); } } });
  ctl.reset("example_agent");
  await ctl.load("backend:orion", "app");
  await ctl.setMode("compare");
  ctl.setView(mode);
  return gv.draw(helpers, gc.view(ctl.state, undefined, { branches, headerLabel: "feature" }), { setView() {}, setMode() {}, pickRef() {}, toggleFolder() {}, foldAll() {}, ...on });
}

test("Locales / Rama is a labelled group of pressed buttons that call back with the mode", async () => {
  const calls = [];
  const root = await drawnCompare([file("a.py")], "list", { on: { setMode: (m) => calls.push(m) } });
  const group = root.all((n) => n.attrs.role === "group" && n.attrs["aria-label"] === "Which changes")[0];
  assert.ok(group);
  assert.deepEqual(group.children.map((b) => [b.textContent, b.attrs["aria-pressed"], b.dataset.gp]), [["Local", "false", "mode:work"], ["Branch", "true", "mode:compare"]]);
  group.children[0].handlers.click();
  assert.deepEqual(calls, ["work"]);
});

test("the reference button names the selected branch, opens the choices and is disabled with none", async () => {
  const picked = [];
  const root = await drawnCompare([file("a.py")], "list", { on: { pickRef: (anchor, choices) => picked.push(choices.map((c) => c.name)) } });
  const btn = root.all((n) => n.dataset.gp === "ref")[0];
  assert.match(btn.attrs["aria-label"], /main/);
  assert.equal(btn.attrs["aria-haspopup"], "menu");
  assert.equal(btn.textContent, "main");
  btn.handlers.click();
  assert.deepEqual(picked, [["main", "topic"]]);
  const none = await drawnCompare([file("a.py")], "list", { branches: [] });
  assert.equal(none.all((n) => n.dataset.gp === "ref")[0].attrs.disabled, "true");
});

test("compare rows: name, + , \u2212 and status in the fixed tracks; words replace counts and sit in the same grid area", async () => {
  const root = await drawnCompare([file("a.py", { additions: 27, deletions: 0, status: "added" }), file("i.png", { binary: true, additions: null, deletions: null }), file("run.sh", { mode_only: true, additions: 0, deletions: 0, new_mode: "100755" })], "list");
  const rows = root.all((n) => n.className.split(" ").includes("fp-chrow-dif"));
  assert.equal(rows.length, 3);
  assert.deepEqual(rows[0].children.map((c) => c.className.split(" ")[1]), ["fp-chname-x", "fp-chcell-add", "fp-chcell-del", "fp-chcell-st"].map((s, i) => (i === 0 ? undefined : s)));
  assert.deepEqual(rows[0].children.slice(1).map((c) => c.textContent), ["+27", "", "A"]);
  assert.equal(rows[0].children.length, 4, "the empty slot is kept");
  for (const r of rows.slice(1)) assert.ok(r.children.some((c) => c.className.includes("fp-chcell-meta")), r.attrs["aria-label"]);
  assert.match(rows[1].children[1].textContent, /binary/);
  assert.equal(rows[2].children[1].textContent, "644\u2192755");
  assert.ok(rows[0].children[3].children[0].attrs["aria-label"]);
});

test("compare totals line, partial note, empty state, errors and footer are drawn from the model", async () => {
  const full = await drawnCompare([file("a.py"), file("b.py")], "list", { extra: { partial: true } });
  const text = full.textContent;
  assert.match(text, /2 files/);
  assert.match(text, /\+6/);
  assert.match(text, /ccccccc/);
  assert.match(text, /Partial list/);
  assert.match(text, /feature/);
  const empty = await drawnCompare([], "list");
  assert.match(empty.textContent, /No committed changes since the common base with main/);
  assert.equal(empty.all((n) => n.className.includes("fp-chrow")).length, 0);
  const failed = await drawnCompare([], "list", { fail: Object.assign(new Error("x"), { status: 404, reason: "reference_not_found" }) });
  assert.equal(failed.all((n) => n.attrs.role === "alert").length, 1);
  assert.ok(failed.all((n) => n.dataset.gp === "ref").length === 1, "the reference choice stays");
});

test("compare tree: folders count, hostile names stay text, deep rows keep the same four cells", async () => {
  const name = "<img src=x onerror=alert(1)>.py";
  const root = await drawnCompare([file("a/b/c/deep.py"), file(name), file("top.py")], "tree");
  assert.equal(root.all((n) => n.tag === "img").length, 0);
  const rows = root.all((n) => n.className.split(" ").includes("fp-chrow-dif") && !n.className.includes("fp-chfold"));
  assert.equal(rows.length, 3);
  for (const row of rows) assert.equal(row.children.length, 4);
  const deep = rows.find((r) => r.attrs["aria-label"].startsWith("a/b/c/deep.py"));
  assert.equal(deep.children[0].style.paddingLeft, `${gv.INDENT_PX * 2}px`);
  assert.equal(deep.children[1].style.paddingLeft, undefined);
});

test("the comparison CSS keeps four fixed tracks in mono at the row font so numbers never move with nesting", () => {
  const css = fs.readFileSync(path.join(STATIC, "filepanel.css"), "utf8");
  const rule = (sel) => (css.match(new RegExp(`(?:^|\\n)${sel.replace(/[.\[\]"-]/g, "\\$&")}\\s*\\{([^}]*)\\}`)) || [])[1] || "";
  assert.match(rule(".fp-chrow-dif"), /grid-template-columns:\s*minmax\(0,\s*1fr\)\s+var\(--ch-n\)\s+var\(--ch-n\)\s+var\(--ch-g\)/);
  assert.match(rule(".fp-chrow-dif"), /font-family:\s*var\(--mono\)/);
  assert.match(css, /\.fp-chcell-meta\s*\{[^}]*grid-column:\s*2\s*\/\s*4/);
  assert.match(css, /\.fp-chcell-st\s*\{[^}]*grid-column:\s*-2\s*\/\s*-1/);
  assert.match(css, /--ch-n:\s*6\.5ch/);
});

test("number tracks fit a five-digit count and the + / \u2212 gap is narrow", () => {
  const css = fs.readFileSync(path.join(STATIC, "filepanel.css"), "utf8");
  const width = Number((css.match(/--ch-n:\s*([0-9.]+)ch/g) || []).pop().match(/([0-9.]+)ch/)[1]);
  assert.ok(width >= 6.5, "+12034 is six characters wide");
  const gap = (css.match(/\.fp-chrow-dif\s*\{[^}]*column-gap:\s*(\d+)px/) || [])[1];
  assert.ok(gap && Number(gap) <= 4, "narrow column gap for comparison rows");
});

// Local rows that can open as a diff tab: a real button named like the row, keyboard-native, text only.
const gd = require(path.join(STATIC, "gitdifftab.js"));
const opener = (calls) => ({ canOpen: (e) => Boolean(gd.plan(e)), openChange: (e, ev) => calls.push(["open", e.path, ev?.detail]), keepChange: (e) => calls.push(["keep", e.path]) });

test("openable local rows are buttons with the row's name; others stay plain groups", async () => {
  const calls = [];
  const root = await drawn([
    entry("a.py", { staged: "modified", unstaged: null }),
    entry("new.py", { kind: "renamed", orig_path: "old.py", staged: "renamed", unstaged: null }),
    { path: "u.txt", kind: "untracked", staged: null, unstaged: null, orig_path: null, is_dir: false, conflict: null },
    entry("c.py", { kind: "conflict", conflict: "UU", staged: null, unstaged: null }),
    entry("t.py", { unstaged: "typechange" }),
  ], "list", {}, opener(calls));
  const rows = root.all((n) => n.className.split(" ").includes("fp-chrow"));
  const byPath = (p) => rows.find((r) => r.attrs["aria-label"].startsWith(p));
  assert.equal(byPath("a.py").tag, "button");
  assert.equal(byPath("a.py").type, "button");
  assert.match(byPath("a.py").attrs["aria-label"], /^a\.py\. Staged: Modified/);
  assert.equal(byPath("new.py").tag, "button");
  for (const p of ["u.txt", "c.py", "t.py"]) { assert.notEqual(byPath(p).tag, "button", p); assert.equal(byPath(p).attrs.role, "group"); assert.equal(byPath(p).handlers.click, undefined); }
});

test("a click previews the entry, a native double click keeps it", async () => {
  const calls = [];
  const root = await drawn([entry("a.py", { staged: "modified", unstaged: "modified" })], "list", {}, opener(calls));
  const rows = root.all((n) => n.tag === "button" && n.className.includes("fp-chrow"));
  assert.equal(rows.length, 2);   // an entry changed on both sides is in both groups; both open the same net tab
  rows[0].handlers.click({ detail: 1 });
  rows[1].handlers.dblclick({});
  assert.deepEqual(calls, [["open", "a.py", 1], ["keep", "a.py"]]);
});

test("without handlers, rows stay plain (the Branch comparison and history never open)", async () => {
  const root = await drawn([entry("a.py")], "list");
  assert.equal(root.all((n) => n.tag === "button" && n.className.includes("fp-chrow")).length, 0);
  const file = gc.diffFields({ path: "a.py", status: "modified", additions: 1, deletions: 0 });
  assert.equal(gv.diffFiles(helpers, { mode: "list", files: [{ ...file, entry: { path: "a.py" } }] }, {}).all((n) => n.tag === "button").length, 0);
});

test("tree rows open too and the row text is never markup", async () => {
  const calls = [];
  const root = await drawn([entry("src/<b>x.py", { staged: "added", unstaged: null })], "tree", {}, opener(calls));
  const btn = root.all((n) => n.tag === "button" && n.className.includes("fp-chrow") && !n.className.includes("fp-chfold"))[0];
  assert.ok(btn);
  btn.handlers.click({ detail: 1 });
  assert.deepEqual(calls, [["open", "src/<b>x.py", 1]]);
  assert.ok(btn.all((n) => n.className === "fp-chbase")[0].textContent.includes("<b>x"));
});

test("the openable row has a button reset and a hover in the CSS", () => {
  const css = fs.readFileSync(path.join(STATIC, "filepanel.css"), "utf8");
  assert.match(css, /button\.fp-chopen[^{]*\{[^}]*background:\s*none/);
  assert.match(css, /button\.fp-chopen:hover/);
});

// ---- Branch comparison rows
const cmpFile = (p, status = "modified", extra = {}) => ({ path: p, status, old_path: null, old_mode: "100644", new_mode: "100644", additions: 2, deletions: 1, binary: false, submodule: false, mode_only: false, ...extra });
async function compared(files, mode, on) {
  const ctl = gc.createGitChanges({ client: { gitStatus: async () => data([]), gitCompare: async () => ({ root: "r", path: "p", reference: { name: "main", commit: "c".repeat(40) }, head: { commit: "a".repeat(40), detached: false }, merge_base: "b".repeat(40), files, totals: { files: files.length, additions: 2, deletions: 1, binary: 0 }, partial: false, exclusions: [] }) } });
  ctl.reset("example_agent");
  await ctl.load("backend:orion", "app");
  await ctl.setMode("compare");
  ctl.setView(mode);
  return gv.draw(helpers, gc.view(ctl.state), { setView() {}, toggleFolder() {}, foldAll() {}, ...on });
}
const cmpOpener = (calls) => ({ canOpenCompare: (f) => Boolean(gd.branchPlan(f, "main")), openCompare: (f, ev) => calls.push(["open", f.path, ev?.detail]), keepCompare: (f) => calls.push(["keep", f.path]) });

test("branch rows: supported files are buttons named like the row, others stay plain; click previews, double click keeps", async () => {
  const calls = [];
  const root = await compared([cmpFile("a.py"), cmpFile("new.py", "renamed", { old_path: "old.py" }), cmpFile("t.py", "typechange"), cmpFile("sub", "modified", { submodule: true })], "list", cmpOpener(calls));
  const rows = root.all((n) => n.className.split(" ").includes("fp-chrow"));
  const by = (p) => rows.find((r) => r.attrs["aria-label"].startsWith(p));
  assert.equal(by("a.py").tag, "button");
  assert.equal(by("a.py").type, "button");
  assert.match(by("a.py").attrs["aria-label"], /^a\.py, Modified/);
  assert.equal(by("new.py").tag, "button");
  for (const p of ["t.py", "sub"]) { assert.notEqual(by(p).tag, "button", p); assert.equal(by(p).handlers.click, undefined); }
  by("a.py").handlers.click({ detail: 1 });
  by("a.py").handlers.dblclick({});
  assert.deepEqual(calls, [["open", "a.py", 1], ["keep", "a.py"]]);
});

test("branch rows in the tree open too, with the fixed tracks; without handlers nothing opens (commit detail)", async () => {
  const calls = [];
  const tree = await compared([cmpFile("src/a.py")], "tree", cmpOpener(calls));
  const btn = tree.all((n) => n.tag === "button" && n.className.includes("fp-chopen"))[0];
  assert.ok(btn);
  assert.deepEqual(btn.children.map((c) => c.className.split(" ")[0]), ["fp-chname", "fp-chcell", "fp-chcell", "fp-chcell"]);
  btn.handlers.click({ detail: 1 });
  assert.deepEqual(calls, [["open", "src/a.py", 1]]);
  const plain = await compared([cmpFile("src/a.py")], "list", {});
  assert.equal(plain.all((n) => n.tag === "button" && n.className.includes("fp-chrow")).length, 0);
});

// ---------------------------------------------------------------- polish: one badge column, collapsible groups, inline folder
const glyphs = (row) => row.children[1].children.map((g) => [g.textContent, g.className.includes("fp-glyph-staged")]);

test("a file changed on both sides keeps both marks in the one badge cell of the tree; the staged one stays outlined", async () => {
  const root = await drawn([entry("a.py", { staged: "modified", unstaged: "modified" })], "tree");
  const row = root.all((n) => n.className === "fp-chrow")[0];
  assert.equal(row.children[1].className, "fp-chcell fp-chcell-badges");
  assert.deepEqual(glyphs(row), [["M", true], ["M", false]]);
});

test("list rows draw the mark of their own group in the badge cell", async () => {
  const root = await drawn([entry("a.py", { staged: "added", unstaged: "modified" })], "list");
  const rows = root.all((n) => n.className === "fp-chrow");
  assert.deepEqual(rows.map(glyphs), [[["A", true]], [["M", false]]]);
});

test("group headers are full-width buttons: chevron, translated title, count pill, aria-expanded", async () => {
  const calls = [];
  const root = await drawn([entry("a.py", { staged: "modified" })], "list", {}, { toggleGroup: (id) => calls.push(id) });
  const heads = root.all((n) => n.tag === "h3");
  assert.equal(heads.length, 2);
  const b = heads[0].children[0];
  assert.equal(b.tag, "button");
  assert.equal(b.type, "button");
  assert.equal(b.attrs["aria-expanded"], "true");
  assert.equal(b.dataset.gp, "group:staged");
  assert.equal(b.attrs["aria-label"], "Staged (1)");
  assert.deepEqual(b.children.map((c) => c.className), ["fp-icon", "fp-chgtitle", "fp-chgcount"]);
  assert.equal(b.children[1].textContent, "Staged");
  assert.equal(b.children[2].textContent, "1");
  b.handlers.click();
  assert.deepEqual(calls, ["staged"]);
});

test("a folded group draws its header only and says so; the other groups stay open", async () => {
  const ctl = gc.createGitChanges({ client: { gitStatus: async () => data([entry("a.py", { staged: "modified" })]) } });
  ctl.reset("example_agent");
  await ctl.load("backend:orion", "app");
  ctl.toggleGroup("staged");
  const root = gv.draw(helpers, gc.view(ctl.state), { setView() {}, toggleFolder() {}, foldAll() {}, toggleGroup() {} });
  const heads = root.all((n) => n.tag === "h3").map((h) => h.children[0].attrs["aria-expanded"]);
  assert.deepEqual(heads, ["false", "true"]);
  assert.equal(root.all((n) => n.className === "fp-chrow").length, 1, "only the unstaged row is drawn");
  assert.equal(root.all((n) => n.tag === "ul" && n.attrs["aria-label"] === "Staged").length, 0);
});

test("the folder sits next to the file name in the top line; conflicts keep their own line", async () => {
  const root = await drawn([entry("src/lib/a.py"), entry("c.py", { kind: "conflict", unstaged: null, conflict: "UU" })], "list");
  const a = root.all((n) => n.className === "fp-chrow").find((r) => r.attrs["aria-label"].startsWith("src/lib/a.py"));
  const top = a.children[0].children[0];
  assert.equal(top.className, "fp-chtop");
  assert.deepEqual(top.children.map((c) => c.className), ["fp-chbase", "fp-chdir"]);
  assert.equal(top.children[1].textContent, "src/lib");
  const conflict = root.all((n) => n.className === "fp-chdir fp-chconf")[0];
  assert.ok(!conflict.textContent.includes("/") && conflict.textContent === "UU");
});

test("the badge column is one fixed track and the folder wraps to its own narrow line only when there is no room", () => {
  const css = fs.readFileSync(path.join(STATIC, "filepanel.css"), "utf8");
  assert.match(css, /\.fp-chrow\s*\{[^}]*grid-template-columns:\s*minmax\(0,\s*1fr\)\s+var\(--ch-b\)/);
  assert.match(css, /\.fp-chcell-badges\s*\{[^}]*justify-content:\s*center/);
  assert.match(css, /\.fp-chtop\s*\{[^}]*flex-wrap:\s*wrap/);
  assert.match(css, /\.fp-chgroup\s+\.fp-chghead[^{]*\{[^}]*width:\s*100%/);
  assert.match(css, /\.fp-chghead:focus-visible/);
});

test("button rows keep the padding of plain rows, so badges of buttons and divs share one x position", () => {
  const css = fs.readFileSync(path.join(STATIC, "filepanel.css"), "utf8");
  const pad = (css.match(/\.fp-chrow\s*\{[^}]*padding:\s*([^;]+);/) || [])[1];
  assert.ok(pad, "the row padding");
  for (const sel of ["fp-chopen", "fp-chfold"]) {
    const rule = css.match(new RegExp(`button\\.${sel}:not\\(\\.icon-btn\\)[^{]*\\{([^}]*)\\}`));
    assert.ok(rule, sel);
    assert.ok(rule[1].includes(`padding: ${pad}`), `${sel} sets the same padding as .fp-chrow, beating the global button rule`);
  }
});
