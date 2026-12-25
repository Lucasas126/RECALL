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
  append(...k) { this.children.push(...k); }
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

test("every file row has the same three tracks at any depth; only the name cell is indented", async () => {
  const root = await drawn([entry("a/b/c/deep.py", { staged: "added", unstaged: null }), entry("top.py")], "tree");
  const rows = root.all((n) => n.className === "fp-chrow");
  assert.equal(rows.length, 2);
  for (const row of rows) assert.deepEqual(row.children.map((c) => c.className.split(" ")[0]), ["fp-chname", "fp-chcell", "fp-chcell"]);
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
  assert.deepEqual(list.all((n) => n.tag === "h3").map((n) => n.textContent), ["Staged (1)", "Not staged (1)"]);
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
  for (const label of ["Expand all folders", "Collapse all folders", "Project sections", "Changes"]) keys.add(label);
  assert.ok(keys.size > 15);
  for (const key of keys) assert.ok(i18n.includes(`"${key}": "`), `missing Spanish for: ${key}`);
});
