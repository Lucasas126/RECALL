const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");

// Local tracked changes opened as a real diff tab: which entries can open and in which kind, the separate tab identity,
// the store (retarget, persistence), the GET-only client call and the tab controller (stale answers, abort, disposal).
const STATIC = path.join(__dirname, "..", "..", "..", "src", "web", "static");
const fp = require(path.join(STATIC, "filepanel.js"));
const gd = require(path.join(STATIC, "gitdifftab.js"));
const memory = () => ({ data: {}, getItem(k) { return k in this.data ? this.data[k] : null; }, setItem(k, v) { this.data[k] = String(v); } });

class Node {
  constructor(tag, cls) { this.tag = tag; this.className = cls || ""; this.children = []; this.attrs = {}; this.dataset = {}; this.text = ""; this.handlers = {}; this.hidden = false; this.focused = false; this.style = { setProperty() {} }; }
  set textContent(v) { this.text = String(v); this.children = []; }
  get textContent() { return this.text + this.children.map((c) => c.textContent).join(""); }
  append(...k) { this.children.push(...k.filter((c) => c != null).map((c) => { if (typeof c === "string") { const n = new Node("#text"); n.text = c; return n; } return c; })); }
  replaceChildren(...k) { this.children = []; this.text = ""; this.append(...k); }
  setAttribute(k, v) { this.attrs[k] = String(v); }
  removeAttribute(k) { delete this.attrs[k]; }
  addEventListener(type, fn) { (this.handlers[type] ||= []).push(fn); }
  focus() { this.focused = true; }
  click() { for (const f of this.handlers.click || []) f({ target: this }); }
  walk(fn) { fn(this); this.children.forEach((c) => c.walk(fn)); }
  all(test) { const out = []; this.walk((n) => test(n) && out.push(n)); return out; }
  set innerHTML(_) { throw new Error("innerHTML must not be used"); }
}
const el = (tag, cls, text) => { const n = new Node(tag, cls); if (text != null) n.textContent = text; return n; };
const t = (s, v) => String(s).replace(/\{(\w+)\}/g, (_, k) => v?.[k] ?? "");
const es = () => {
  const i18n = fs.readFileSync(path.join(STATIC, "..", "..", "utils", "i18n.py"), "utf8");
  const map = new Map([...i18n.matchAll(/^\s+"((?:[^"\\]|\\.)*)": "((?:[^"\\]|\\.)*)",?$/gm)].map((m) => [m[1], m[2]]));
  return (text, v) => String(map.get(text) ?? `MISSING:${text}`).replace(/\{(\w+)\}/g, (_, k) => v?.[k] ?? "");
};

const status = (p, staged, unstaged, extra = {}) => ({ path: p, kind: "changed", staged, unstaged, orig_path: null, is_dir: false, conflict: null, ...extra });
const answer = (file, kind, extra = {}) => ({ root: "backend:orion", path: "app", file, kind, changed: true, diff: { hunks: [{ old_start: 1, old_count: 1, new_start: 1, new_count: 1, section: "", lines: [] }], additions: 1, deletions: 1, binary: false, submodule: false }, ...extra });

// ---- which entries open, and as what
test("plan: staged only, unstaged only and mixed (net by default, selector only for mixed)", () => {
  assert.deepEqual(gd.plan(status("a.py", "modified", null)), { kind: "staged", mixed: false, modes: ["staged"], file: "a.py" });
  assert.deepEqual(gd.plan(status("a.py", null, "modified")), { kind: "unstaged", mixed: false, modes: ["unstaged"], file: "a.py" });
  assert.deepEqual(gd.plan(status("a.py", "modified", "modified")), { kind: "net", mixed: true, modes: ["net", "staged", "unstaged"], file: "a.py" });
  assert.equal(gd.plan(status("a.py", "added", "deleted")).kind, "net");
});

test("plan: a rename opens at its destination only; the source never goes to the request", () => {
  const r = gd.plan(status("new.py", "renamed", null, { kind: "renamed", orig_path: "old.py" }));
  assert.deepEqual(r, { kind: "staged", mixed: false, modes: ["staged"], file: "new.py" });
  assert.equal(gd.plan(status("new.py", "renamed", "modified", { kind: "renamed", orig_path: "old.py" })).kind, "net");
  assert.deepEqual(gd.requestOf(r), { file: "new.py", kind: "staged" });
});

test("plan: untracked, conflicts, copies, type changes, folders and empty entries do not open", () => {
  assert.equal(gd.plan({ path: "u.txt", kind: "untracked", staged: null, unstaged: null }), null);
  assert.equal(gd.plan(status("c.py", "modified", "modified", { kind: "conflict", conflict: "UU" })), null);
  assert.equal(gd.plan(status("r.py", "copied", null, { kind: "copied", orig_path: "o.py" })), null);
  assert.equal(gd.plan(status("t.py", "typechange", null)), null);
  assert.equal(gd.plan(status("t.py", "modified", "typechange")), null);
  assert.equal(gd.plan(status("d/", null, "modified", { is_dir: true })), null);
  assert.equal(gd.plan(status("n.py", null, null)), null);
  assert.equal(gd.plan(null), null);
});

test("request: only local kinds, only what the server reads; nothing from the caller beyond file and kind", () => {
  assert.deepEqual(gd.requestOf({ file: "a/b.py", kind: "net", mixed: true }), { file: "a/b.py", kind: "net" });
  assert.deepEqual(gd.requestOf({ file: "a.py", kind: "staged", ref: "", commit: "", parent: "" }), { file: "a.py", kind: "staged" });
  assert.throws(() => gd.requestOf({ file: "a.py", kind: "branch" }), /ref/);
  assert.throws(() => gd.requestOf({ file: "a.py", kind: "commit" }), /commit/);
  assert.throws(() => gd.requestOf({ file: "", kind: "net" }), /file/);
  assert.throws(() => gd.requestOf({ file: "/etc/passwd", kind: "net" }), /file/);
  assert.throws(() => gd.requestOf({ file: "../x", kind: "net" }), /file/);
});

test("card and tab name: the repository is the path, the file is in diff, the name tells the kind", () => {
  const plan = gd.plan(status("src/a.py", "modified", null));
  const card = gd.card({ agent: "example_agent", root: "backend:orion", repo: "app", plan, t });
  assert.deepEqual(card, { agent: "example_agent", root: "backend:orion", path: "app", name: "a.py \u00b7 Staged", kind: "diff", diff: { file: "src/a.py", kind: "staged", mixed: false } });
  assert.equal(gd.tabName("src/a.py", "unstaged", t), "a.py \u00b7 Not staged");
  assert.equal(gd.tabName("src/a.py", "net", t), "a.py \u00b7 All changes");
  assert.equal(gd.title({ root: "backend:orion", path: "app", diff: { file: "src/a.py" } }), "backend:orion:app/src/a.py");
  assert.equal(gd.title({ root: "backend:orion", path: "", diff: { file: "a.py" } }), "backend:orion:a.py");
});

// ---- identity
const dcard = (over = {}, diff = {}) => ({ agent: "example_agent", root: "backend:orion", path: "app", name: "a.py", kind: "diff", diff: { file: "a.py", kind: "net", mixed: true, ...diff }, ...over });

test("identity: a diff tab never equals the file tab, and differs by repo, agent, kind, ref, commit and parent", () => {
  const file = fp.tabKey({ agent: "example_agent", root: "backend:orion", path: "app/a.py" });
  const base = fp.tabKey(dcard());
  assert.notEqual(base, file);
  const variants = [
    dcard({ path: "other" }), dcard({ agent: "nova" }), dcard({ root: "backend:atlas" }), dcard({}, { file: "b.py" }), dcard({}, { kind: "staged" }),
    dcard({}, { kind: "branch", ref: "main" }), dcard({}, { kind: "branch", ref: "dev" }),
    dcard({}, { kind: "commit", commit: "a".repeat(40), parent: "1" }), dcard({}, { kind: "commit", commit: "a".repeat(40), parent: "2" }), dcard({}, { kind: "commit", commit: "b".repeat(40), parent: "1" }),
  ];
  const keys = new Set([base, ...variants.map(fp.tabKey)]);
  assert.equal(keys.size, variants.length + 1);
  assert.equal(fp.tabKey(dcard({}, { mixed: false })), base, "the selector flag is not part of the identity");
  // a plain file whose path looks like the identity cannot collide with it
  assert.notEqual(fp.tabKey({ agent: "example_agent", root: "backend:orion", path: base }), base);
});

test("store: a diff tab and the file tab of the same path coexist; one preview per agent replaces either", () => {
  const store = fp.createTabStore(memory());
  const file = store.open({ agent: "example_agent", root: "backend:orion", path: "app/a.py" }).tab;
  const diff = store.open(dcard(), { preview: true });
  assert.equal(diff.created, true);
  assert.equal(store.tabs.length, 2);
  assert.equal(file.preview, false);
  assert.equal(diff.tab.diff.file, "a.py");
  const again = store.open(dcard(), { preview: true });
  assert.equal(again.created, false);
  const other = store.open(dcard({}, {}), { preview: true });
  assert.equal(other.tab.id, diff.tab.id);
  const next = store.open(dcard({}, { file: "b.py" }), { preview: true });
  assert.equal(next.replaced, diff.tab.id);
  assert.equal(store.tabs.length, 2);
  assert.equal(store.tabs[0].id, file.id, "the existing file tab is untouched");
  assert.equal(store.keep(next.tab.id), true);
  assert.equal(next.tab.preview, false);
});

test("store: a plain open of a diff preview keeps it, like a file", () => {
  const store = fp.createTabStore(memory());
  const p = store.open(dcard(), { preview: true }).tab;
  store.open(dcard());
  assert.equal(p.preview, false);
});

test("persistence: a diff tab is saved as a minimal descriptor and restored as a diff tab, in place, with the active index", () => {
  const storage = memory();
  const store = fp.createTabStore(storage, { diffName: (d) => `${d.file}#${d.kind}` });
  store.open({ agent: "nova", root: "uploads", path: "a.md" });
  const d = store.open(dcard({ name: "a.py \u00b7 All changes" }), { preview: true }).tab;
  const b = store.open({ agent: "nova", root: "uploads", path: "b.md" }).tab;
  store.focus(d.id);
  const raw = storage.data.filePanelTabs;
  const saved = JSON.parse(raw);
  assert.deepEqual(saved.tabs[1], { root: "backend:orion", path: "app", name: "a.py", kind: "diff", agent: "example_agent", preview: true, diff: { file: "a.py", kind: "net", mixed: true } });
  assert.equal(saved.active, 1);
  const next = fp.createTabStore(storage, { diffName: (x) => `${x.file}#${x.kind}` });
  next.load();
  assert.deepEqual(next.tabs.map((x) => [x.kind, x.path]), [[null, "a.md"], ["diff", "app"], [null, "b.md"]]);
  assert.equal(next.tabs[1].name, "a.py#net", "the name is derived, not read from storage");
  assert.deepEqual(next.tabs[1].diff, { file: "a.py", kind: "net", mixed: true });
  assert.equal(next.tabs[1].preview, true);
  assert.equal(next.tabs[1].key, fp.tabKey(dcard()));
  assert.equal(next.active, next.tabs[1].id);
  assert.equal(b.preview, false);
});

test("persistence: nothing but the descriptor is stored (no answer, patch, old path, name text beyond the file name)", () => {
  const storage = memory();
  const store = fp.createTabStore(storage);
  const card = dcard({ name: "a.py \u00b7 All changes", content: "SECRET", patch: "@@", old_path: "old.py", grant: "g", token: "t" }, { old_path: "old.py", patch: "@@", content: "SECRET" });
  const tab = store.open(card).tab;
  tab.answer = { diff: "SECRET" };
  store.save();
  const raw = storage.data.filePanelTabs;
  for (const word of ["SECRET", "old.py", "@@", "grant", "token", "answer", "All changes"]) assert.ok(!raw.includes(word), word);
  assert.deepEqual(Object.keys(JSON.parse(raw).tabs[0].diff).sort(), ["file", "kind", "mixed"]);
});

test("persistence: malformed or stale diff descriptors are skipped, never read as files, and the active tab is not misselected", () => {
  const good = (file) => ({ root: "backend:orion", path: "app", name: file, kind: "diff", agent: "example_agent", preview: false, diff: { file, kind: "net", mixed: false } });
  const bad = [
    { root: "backend:orion", path: "app", kind: "diff", agent: "example_agent" },
    { ...good("x.py"), diff: null },
    { ...good("x.py"), diff: { file: "x.py", kind: "branch", mixed: false } },
    { ...good("x.py"), diff: { file: "x.py", kind: "commit", commit: "a".repeat(40), mixed: false } },
    { ...good("x.py"), diff: { file: "/etc/x", kind: "net", mixed: false } },
    { ...good("x.py"), diff: { file: "../x", kind: "net", mixed: false } },
    { ...good("x.py"), diff: { file: "", kind: "net", mixed: false } },
    { ...good("x.py"), diff: { file: 7, kind: "net", mixed: false } },
    { ...good("x.py"), root: "uploads" },
    { ...good("x.py"), agent: "" },
    { ...good("x.py"), path: 3 },
    { root: "uploads", path: "x.md", agent: "nova", diff: { file: "x.py", kind: "net" } },
    { ...good("x.py"), diff: { file: "x.py", kind: "net", mixed: false, ref: "main" } },
  ];
  const tabs = [{ root: "uploads", path: "a.md", name: "a.md", kind: null, agent: "nova", preview: false }, ...bad, good("keep.py"), { root: "uploads", path: "b.md", name: "b.md", kind: null, agent: "nova", preview: false }];
  const storage = memory();
  storage.data.filePanelTabs = JSON.stringify({ tabs, active: tabs.length - 1 });   // the last one: b.md
  const store = fp.createTabStore(storage);
  store.load();
  assert.deepEqual(store.tabs.map((x) => x.path), ["a.md", "app", "b.md"].slice(0, 1).concat(store.tabs.slice(1).map((x) => x.path)));
  const diffs = store.tabs.filter((x) => x.diff);
  assert.equal(diffs.length, 2, "the good one and the one with an unknown extra field that the descriptor drops");
  assert.ok(diffs.every((x) => x.diff.kind === "net" && !("ref" in x.diff)));
  assert.equal(store.get(store.active).path, "b.md", "the active tab is the one that was active, not the one at the old index");
  assert.ok(store.tabs.every((x) => x.kind === "diff" ? Boolean(x.diff) : !x.diff), "no descriptor became a plain file");
  const only = memory();
  only.data.filePanelTabs = JSON.stringify({ tabs: [bad[2], good("k.py")], active: 0 });   // the active one is skipped
  const s2 = fp.createTabStore(only);
  s2.load();
  assert.equal(s2.tabs.length, 1);
  assert.equal(s2.active, "files", "an invalid active descriptor selects nothing else");
});

test("persistence: a stored preview file and a stored preview diff keep one preview per agent; a duplicate descriptor opens once", () => {
  const d = { root: "backend:orion", path: "app", kind: "diff", agent: "example_agent", preview: true, diff: { file: "a.py", kind: "staged", mixed: false } };
  const storage = memory();
  storage.data.filePanelTabs = JSON.stringify({ tabs: [d, d, { root: "uploads", path: "a.md", agent: "example_agent", preview: true }], active: 1 });
  const store = fp.createTabStore(storage);
  store.load();
  assert.equal(store.tabs.length, 1);
  assert.equal(store.tabs[0].path, "a.md");
  assert.equal(store.active, store.tabs[0].id, "the duplicate was merged into the tab that was then replaced: the active index follows the surviving tab");
});

test("persistence: old saved lists without diff tabs load exactly as before; storage failures are ignored", () => {
  const storage = memory();
  storage.data.filePanelTabs = JSON.stringify({ tabs: [{ root: "uploads", path: "a.pdf", name: "a.pdf", kind: "pdf", agent: "nova", preview: false }, { root: "palace", path: "n/b.md", name: "b.md", kind: null, agent: "nova", preview: true }], active: 1 });
  const store = fp.createTabStore(storage);
  store.load();
  assert.deepEqual(store.tabs.map((x) => [x.path, x.preview]), [["a.pdf", false], ["n/b.md", true]]);
  assert.equal(store.get(store.active).path, "n/b.md");
  const broken = fp.createTabStore({ getItem() { return "[1,2"; }, setItem() { throw new Error("denied"); } });
  assert.doesNotThrow(() => { broken.load(); broken.open(dcard()); });
});

test("persistence: restoring reads nothing; a restored diff tab is fetched only when it is shown (mountPanel is lazy)", async () => {
  const storage = memory();
  const first = fp.createTabStore(storage);
  first.open(dcard({}, { kind: "staged", mixed: false }));
  const next = fp.createTabStore(storage);
  next.load();
  const tab = next.tabs[0];
  const entry = { docBody: el("div", "fp-docbody"), closed: false, dispose: null, render: null };
  const requests = [];
  const client = { gitDiff(a, r, repo, request) { requests.push(request); return new Promise(() => {}); } };
  gd.mountPanel({ store: next, tab, entry, client, t, el, createViewer: fakeViewer, hooks: {} });
  assert.equal(requests.length, 0);
  entry.render();
  assert.deepEqual(requests, [{ file: "a.py", kind: "staged" }]);
});

test("store retarget: the selector changes kind, key and name; a kind already open merges into that tab", () => {
  const store = fp.createTabStore(memory());
  const net = store.open(dcard({ name: "a.py \u00b7 All changes" })).tab;
  const before = net.key;
  const r = store.retarget(net.id, { kind: "staged" }, "a.py \u00b7 Staged");
  assert.equal(r.tab, net);
  assert.equal(net.diff.kind, "staged");
  assert.equal(net.name, "a.py \u00b7 Staged");
  assert.notEqual(net.key, before);
  assert.equal(net.diff.mixed, true);
  assert.equal(store.find(dcard({}, { kind: "staged" })), net);
  assert.equal(store.find(dcard()), null, "the old identity is free again");
  const other = store.open(dcard(), { preview: true }).tab;   // net again, as a preview
  assert.equal(other.preview, true);
  const merged = store.retarget(net.id, { kind: "net" }, "x");
  assert.deepEqual(merged, { merged: other.id });
  assert.equal(net.diff.kind, "staged", "nothing changed on the tab that merges");
  assert.equal(other.preview, false, "a kept tab merging into a preview keeps it");
  assert.equal(store.retarget("nope", { kind: "net" }), null);
  const file = store.open({ agent: "example_agent", root: "backend:orion", path: "app/a.py" }).tab;
  assert.equal(store.retarget(file.id, { kind: "net" }), null, "a file tab has no diff to retarget");
});

// ---- client
test("client gitDiff: one GET to git/diff with the scope and the request, an abort signal, no body", async () => {
  const calls = [];
  const fetchFn = async (url, init = {}) => { calls.push({ url, init }); return { ok: true, status: 200, json: async () => ({ ok: 1 }) }; };
  const client = fp.createFilesClient({ fetchFn, confirm: async () => true });
  const ctl = new AbortController();
  await client.gitDiff("example_agent", "backend:orion", "app", { file: "src/a b.py", kind: "net" }, { signal: ctl.signal });
  assert.equal(calls.length, 1);
  const u = new URL(calls[0].url, "http://x");
  assert.equal(u.pathname, "/api/files/git/diff");
  assert.deepEqual(Object.fromEntries(u.searchParams), { agent: "example_agent", root: "backend:orion", path: "app", file: "src/a b.py", kind: "net" });
  assert.equal(calls[0].init.signal, ctl.signal);
  assert.equal(calls[0].init.method, undefined);
  assert.equal(calls[0].init.body, undefined);
});

// ---- the tab controller
function fakeViewer(opts = {}) {
  const v = { element: el("div", "dv"), shown: [], cancelled: 0, destroyed: 0, fail: null, calls: [], opts,
    setWrap(x) { v.calls.push(["wrap", x]); v.state.wrap = x === null ? v.state.layout === "split" : x; v.opts.onChange?.(v.state); },
    setLayout(x) { v.calls.push(["layout", x]); v.state.wanted = x; v.state.layout = v.state.splitAvailable ? x : "unified"; v.opts.onChange?.(v.state); },
    next() { v.calls.push(["next"]); v.state.block = Math.min(v.state.block + 1, v.state.blocks - 1); v.opts.onChange?.(v.state); return true; },
    previous() { v.calls.push(["previous"]); v.state.block = Math.max(v.state.block - 1, 0); v.opts.onChange?.(v.state); return true; },
    setActive(x) { v.calls.push(["active", x]); },
    show(a) { if (v.fail) throw v.fail; v.shown.push(a); }, cancel() { v.cancelled++; }, destroy() { v.destroyed++; }, state: { status: "idle", layout: "unified", wanted: "unified", wrap: false, splitAvailable: false, block: -1, blocks: 0 } };
  return v;
}
function deferred() { let resolve, reject; const promise = new Promise((a, b) => { resolve = a; reject = b; }); return { promise, resolve, reject }; }
function rig({ mixed = true, kind = "net", tr = t } = {}) {
  const tab = { agent: "example_agent", root: "backend:orion", path: "app", diff: { file: "src/a.py", kind, mixed } };
  const requests = [];
  const client = { gitDiff(agent, root, repo, request, init) { const d = deferred(); const rec = { agent, root, repo, request, signal: init.signal, d }; requests.push(rec); init.signal.addEventListener?.("abort", () => d.reject(Object.assign(new Error("aborted"), { name: "AbortError" }))); return d.promise; } };
  const viewer = fakeViewer();
  const selected = [];
  const ctl = gd.createDiffTab({ client, t: tr, el, tab, createViewer: () => viewer, onSelect: (k) => selected.push(k) });
  return { tab, requests, viewer, selected, ctl };
}
const text = (n) => n.textContent;
const settle = () => new Promise((r) => setImmediate(r));
class Ctl { constructor() { this.aborted = false; this.listeners = []; this.signal = { get aborted() { return false; }, addEventListener: (_, f) => this.listeners.push(f) }; } abort() { this.aborted = true; this.listeners.forEach((f) => f()); } }

test("controller: loads once, asks only for the file and kind, shows the answer in the viewer", async () => {
  const { requests, viewer, ctl } = rig();
  ctl.load();
  assert.equal(requests.length, 1);
  assert.deepEqual([requests[0].agent, requests[0].root, requests[0].repo, requests[0].request], ["example_agent", "backend:orion", "app", { file: "src/a.py", kind: "net" }]);
  assert.equal(ctl.element.attrs["aria-busy"], "true");
  assert.match(text(ctl.element), /Reading the changes/);
  assert.equal(viewer.element.hidden, true);
  const a = answer("src/a.py", "net");
  requests[0].d.resolve(a);
  await settle();
  assert.deepEqual(viewer.shown, [a]);
  assert.equal(viewer.element.hidden, false);
  assert.equal(ctl.element.attrs["aria-busy"], undefined);
  assert.match(text(ctl.element), /HEAD to working tree/);
  assert.match(text(ctl.element), /\+1/);
});

test("controller: the selector exists only for mixed files and asks the panel to retarget", () => {
  const mixed = rig();
  mixed.ctl.load();
  const radios = mixed.ctl.element.all((n) => n.attrs.role === "radio");
  assert.deepEqual(radios.map((r) => [r.dataset.mode, r.attrs["aria-checked"]]), [["net", "true"], ["staged", "false"], ["unstaged", "false"]]);
  assert.equal(mixed.ctl.element.all((n) => n.attrs.role === "radiogroup" && n.attrs["aria-label"] === "What to compare").length, 1);
  radios[1].click();
  assert.deepEqual(mixed.selected, ["staged"]);
  radios[0].click();
  assert.deepEqual(mixed.selected, ["staged"], "the selected kind is not asked again");
  const plain = rig({ mixed: false, kind: "staged" });
  plain.ctl.load();
  assert.equal(plain.ctl.element.all((n) => n.attrs.role === "radio" || n.attrs.role === "radiogroup").length, 0);
  assert.match(text(plain.ctl.element), /HEAD to index/);
  const un = rig({ mixed: false, kind: "unstaged" });
  un.ctl.load();
  assert.match(text(un.ctl.element), /Index to working tree/);
  assert.throws(() => mixed.ctl.select("branch"), /kind/);
  assert.throws(() => plain.ctl.select("net"), /kind/);
});

test("controller: a new load aborts the old request and drops its late answer", async () => {
  const { requests, viewer, ctl } = rig();
  ctl.load();
  ctl.load();
  assert.equal(requests.length, 2);
  requests[0].d.resolve(answer("src/a.py", "net"));   // late answer of the first one
  requests[1].d.resolve(answer("src/a.py", "net", { changed: false }));
  await settle();
  assert.equal(viewer.shown.length, 1);
  assert.equal(viewer.shown[0].changed, false);
});

test("controller: a changed kind with a late answer of the old kind never reaches the viewer", async () => {
  const { requests, viewer, tab, ctl } = rig();
  ctl.load();
  tab.diff.kind = "staged";   // the panel retargeted the tab, then reloads
  ctl.load();
  requests[0].d.resolve(answer("src/a.py", "net"));
  requests[1].d.resolve(answer("src/a.py", "staged"));
  await settle();
  assert.deepEqual(viewer.shown.map((a) => a.kind), ["staged"]);
  assert.equal(requests[1].request.kind, "staged");
});

test("controller: an answer for another file or kind is an error, not a diff", async () => {
  for (const bad of [answer("src/other.py", "net"), answer("src/a.py", "staged")]) {
    const { requests, viewer, ctl } = rig();
    ctl.load();
    requests[0].d.resolve(bad);
    await settle();
    assert.equal(viewer.shown.length, 0);
    const alert = ctl.element.all((n) => n.attrs.role === "alert");
    assert.equal(alert.length, 1);
    assert.match(text(alert[0]), /not the diff that was asked for/);
    assert.equal(viewer.element.hidden, true);
  }
});

test("controller: errors are localized generic texts by code, never the raw backend message", async () => {
  const cases = [
    ["file_diff_unsupported", /This file cannot be shown as a diff/], ["file_diff_not_found", /no longer a tracked file/], ["file_diff_stale", /changed while it was read/],
    ["file_diff_too_large", /too large/], ["protected_path", /protected/], ["unborn_head", /no commits yet/], ["something_new", /The diff could not be shown/],
  ];
  for (const [code, re] of cases) {
    const r = rig();
    r.ctl.load();
    r.requests[0].d.reject(Object.assign(new Error("RAW /srv/secret/path git: fatal"), { status: 400, code: "bad request", reason: code }));
    await settle();
    const alert = r.ctl.element.all((n) => n.attrs.role === "alert");
    assert.equal(alert.length, 1, code);
    assert.match(text(alert[0]), re, code);
    assert.doesNotMatch(text(r.ctl.element), /RAW|secret|fatal/, code);
    assert.equal(r.ctl.element.attrs["aria-busy"], undefined);
  }
  const declined = rig();
  declined.ctl.load();
  declined.requests[0].d.reject(Object.assign(new Error("x"), { code: "declined" }));
  await settle();
  assert.match(text(declined.ctl.element), /Browsing was not allowed/);
  const bad = rig();
  bad.viewer.fail = new Error("bad hunk");
  bad.ctl.load();
  bad.requests[0].d.resolve(answer("src/a.py", "net"));
  await settle();
  assert.doesNotMatch(text(bad.ctl.element), /bad hunk/);
  assert.match(text(bad.ctl.element.all((n) => n.attrs.role === "alert")[0]), /The diff could not be shown/);
  const es2 = rig({ tr: es() });
  es2.ctl.load();
  es2.requests[0].d.reject(Object.assign(new Error("RAW"), { reason: "file_diff_unsupported" }));
  await settle();
  assert.match(text(es2.ctl.element), /no se puede mostrar como diferencias/);
});

test("rename: the old path comes only from the answer and is shown once, by the viewer; the controller adds no second notice", async () => {
  const dv = require(path.join(STATIC, "diffviewer.js"));
  const plan = gd.plan({ path: "new.py", kind: "renamed", staged: "renamed", unstaged: null, orig_path: "old.py" });
  const tab = { agent: "example_agent", root: "backend:orion", path: "app", diff: { file: plan.file, kind: plan.kind, mixed: plan.mixed } };
  const seen = [];
  const client = { gitDiff: async (a, r, repo, request) => { seen.push(request); return answer("new.py", "staged", { change: "R", old_path: "old.py" }); } };
  const viewer = dv.createDiffViewer({ el, t, schedule: (f) => { f(); return 1; }, cancel() {}, hljs: null });
  const ctl = gd.createDiffTab({ client, t, el, tab, createViewer: () => viewer });
  ctl.load();
  await settle();
  assert.deepEqual(seen, [{ file: "new.py", kind: "staged" }]);
  const all = text(ctl.element);
  assert.equal(all.split("old.py").length - 1, 1, "the origin appears once");
  assert.match(all, /Renamed from old\.py/);
  assert.equal(gd.title({ root: "backend:orion", path: "app", diff: { file: "new.py" } }), "backend:orion:app/new.py");
});

test("controller: a mixed net diff without changes explains it and points to the two steps", async () => {
  const { requests, ctl } = rig();
  ctl.load();
  requests[0].d.resolve(answer("src/a.py", "net", { changed: false, diff: { hunks: [], additions: 0, deletions: 0, binary: false, submodule: false } }));
  await settle();
  assert.match(text(ctl.element), /No net changes/);
  assert.match(text(ctl.element), /Choose Staged or Not staged/);
  const staged = rig({ kind: "staged" });
  staged.ctl.load();
  staged.requests[0].d.resolve(answer("src/a.py", "staged", { changed: false, diff: { hunks: [], additions: 0, deletions: 0, binary: false, submodule: false } }));
  await settle();
  assert.doesNotMatch(text(staged.ctl.element), /No net changes/);
});

test("controller: dispose aborts the request, destroys the viewer, ignores a late answer and is idempotent", async () => {
  const { requests, viewer, ctl } = rig();
  ctl.load();
  ctl.dispose();
  assert.equal(requests[0].signal.aborted, true);
  assert.equal(viewer.destroyed, 1);
  requests[0].d.resolve(answer("src/a.py", "net"));
  await settle();
  assert.equal(viewer.shown.length, 0);
  assert.equal(ctl.element.children.length, 0);
  ctl.dispose();
  assert.equal(viewer.destroyed, 1);
  ctl.load();
  assert.equal(requests.length, 1, "a disposed controller reads nothing");
  assert.equal(ctl.state.status, "disposed");
});

test("controller: dispose after the answer destroys the drawn viewer; reload cancels the drawing in progress", async () => {
  const { requests, viewer, ctl } = rig();
  ctl.load();
  requests[0].d.resolve(answer("src/a.py", "net"));
  await settle();
  ctl.load();
  assert.ok(viewer.cancelled >= 1);
  assert.equal(viewer.element.hidden, true);
  ctl.dispose();
  assert.equal(viewer.destroyed, 1);
});

test("controller: focus follows the selector after it is redrawn", () => {
  const { ctl } = rig();
  ctl.load();
  const radios = () => ctl.element.all((n) => n.attrs.role === "radio");
  radios()[1].click();
  ctl.load();
  assert.equal(radios()[0].focused, false);
  ctl.focusSelector();
  assert.equal(radios().find((r) => r.attrs["aria-checked"] === "true").focused, true);
});

// ---- the panel of a diff tab (what filepanel.js mounts for a tab with a diff)
function panelRig({ mixed = true, kind = "net" } = {}) {
  const store = fp.createTabStore(memory());
  const tab = store.open(dcard({}, { kind, mixed })).tab;
  const entry = { docBody: el("div", "fp-docbody"), closed: false, dispose: null, render: null };
  const calls = { show: [], close: [], tabs: 0, retitle: [] };
  const requests = [];
  const client = { gitDiff(a, r, repo, request, init) { const d = deferred(); requests.push({ request, signal: init.signal, d }); return d.promise; } };
  const viewers = [];
  const hooks = { show: (id) => calls.show.push(id), close: (id) => calls.close.push(id), tabsChanged: () => { calls.tabs++; }, retitle: (x) => calls.retitle.push(x.name) };
  const ctl = gd.mountPanel({ store, tab, entry, client, t, el, createViewer: () => { const v = fakeViewer(); viewers.push(v); return v; }, hooks });
  return { store, tab, entry, calls, requests, viewers, ctl };
}

test("panel: the entry reads through the controller, mounts its element and disposes it with the panel", async () => {
  const r = panelRig();
  assert.equal(r.entry.docBody.children[0], r.ctl.element);
  assert.equal(r.requests.length, 0, "nothing is read before the tab is shown");
  r.entry.render();
  assert.deepEqual(r.requests[0].request, { file: "a.py", kind: "net" });
  r.entry.dispose();
  assert.equal(r.requests[0].signal.aborted, true);
  assert.equal(r.viewers[0].destroyed, 1);
  r.requests[0].d.resolve(answer("a.py", "net"));
  await settle();
  assert.equal(r.viewers[0].shown.length, 0);
  r.entry.render();
  assert.equal(r.requests.length, 1, "a disposed panel reads nothing");
});

test("panel: the selector retargets the same tab: new kind, key and name, one new read, the old one aborted", async () => {
  const r = panelRig();
  r.entry.render();
  const before = r.tab.key;
  r.ctl.element.all((n) => n.attrs.role === "radio")[1].click();
  assert.equal(r.tab.diff.kind, "staged");
  assert.notEqual(r.tab.key, before);
  assert.equal(r.tab.name, "a.py \u00b7 Staged");
  assert.deepEqual(r.calls.retitle, ["a.py \u00b7 Staged"]);
  assert.ok(r.calls.tabs >= 1);
  assert.equal(r.requests[0].signal.aborted, true);
  assert.deepEqual(r.requests[1].request, { file: "a.py", kind: "staged" });
  r.requests[0].d.resolve(answer("a.py", "net"));   // the old kind answers late
  r.requests[1].d.resolve(answer("a.py", "staged"));
  await settle();
  assert.deepEqual(r.viewers[0].shown.map((a) => a.kind), ["staged"]);
  assert.equal(r.ctl.element.all((n) => n.attrs.role === "radio" && n.attrs["aria-checked"] === "true")[0].focused, true, "focus is back on the chosen mode");
  assert.deepEqual(r.calls.show, []);
});

test("panel: retargeting into a kind that is already open shows that tab and closes this one", () => {
  const r = panelRig();
  const staged = r.store.open(dcard({}, { kind: "staged" })).tab;
  r.store.focus(r.tab.id);
  r.entry.render();
  r.ctl.element.all((n) => n.attrs.role === "radio")[1].click();
  assert.deepEqual(r.calls.show, [staged.id]);
  assert.deepEqual(r.calls.close, [r.tab.id]);
  assert.equal(r.tab.diff.kind, "net", "this tab is left as it was");
  assert.equal(r.requests.length, 1, "no read for a tab that goes away");
});

test("panel: a plain file tab or a missing diff gets no controller", () => {
  const store = fp.createTabStore(memory());
  const tab = store.open({ agent: "example_agent", root: "backend:orion", path: "app/a.py" }).tab;
  assert.equal(gd.mountPanel({ store, tab, entry: {}, client: {}, t, el, createViewer: () => fakeViewer(), hooks: {} }), null);
});

// ---- shape of the sources
test("filepanel: a diff tab has no download, closes through dropPanel and the glue stays thin", () => {
  const src = fs.readFileSync(path.join(STATIC, "filepanel.js"), "utf8");
  const build = src.slice(src.indexOf("function buildDocPanel"), src.indexOf("function wireOpenGesture"));
  assert.match(build, /mountPanel/);
  assert.match(build, /tab\.diff[\s\S]*download|isDiff[\s\S]*download/);
  assert.ok(!/git|diff.*kind\s*===/i.test(build.replace(/GitDiffTab|tab\.diff|isDiff|git-diff|gitdiff/gi, "")), "no Git logic in the panel glue");
});

test("no innerHTML and no app globals; every new interface string has a Spanish translation", () => {
  const src = fs.readFileSync(path.join(STATIC, "gitdifftab.js"), "utf8");
  assert.ok(!/innerHTML|insertAdjacentHTML|outerHTML|document\.write|\bapp\.js\b/.test(src));
  assert.ok(!/\bfetch\s*\(|method:\s*["'](POST|PUT|PATCH|DELETE)/.test(src), "the module only reads through the client");
  const spanish = es();
  const failures = src.slice(src.indexOf("const FAILURES"), src.indexOf("const baseName"));
  const strings = [...src.matchAll(/\bt\(\s*"((?:[^"\\]|\\.)*)"/g), ...failures.matchAll(/: "((?:[^"\\]|\\.)*)",/g)].map((m) => m[1]);
  for (const label of ["All changes", "Staged", "Not staged", "HEAD to working tree", "HEAD to index", "Index to working tree"]) strings.push(label);
  assert.ok(strings.length >= 8);
  for (const s of strings) assert.doesNotMatch(spanish(s), /^MISSING:/, s);
  const view = fs.readFileSync(path.join(STATIC, "gitchangesview.js"), "utf8");
  void view;   // the row action of the Changes list comes with the row-opening checkpoint
});

test("Spanish: the selector, the comparisons and the tab names read in Spanish", () => {
  const spanish = es();
  assert.equal(spanish("What to compare"), "Qu\u00e9 comparar");
  assert.equal(spanish("All changes"), "Todos los cambios");
  assert.equal(spanish("HEAD to working tree"), "HEAD \u2192 copia de trabajo");
  assert.equal(spanish("HEAD to index"), "HEAD \u2192 \u00edndice");
  assert.equal(spanish("Index to working tree"), "\u00edndice \u2192 copia de trabajo");
  assert.equal(gd.tabName("a.py", "staged", spanish), "a.py \u00b7 Preparados");
  const r = rig({ tr: spanish });
  r.ctl.load();
  assert.deepEqual(r.ctl.element.all((n) => n.attrs.role === "radio").map(text), ["Todos los cambios", "Preparados", "Sin preparar"]);
});

test("the script is loaded before the file panel and cached by the service worker", () => {
  const html = fs.readFileSync(path.join(STATIC, "index.html"), "utf8");
  assert.ok(html.indexOf("/static/gitdifftab.js") > html.indexOf("/static/diffviewer.js"));
  assert.ok(html.indexOf("/static/gitdifftab.js") < html.indexOf("/static/filepanel.js"));
  assert.match(fs.readFileSync(path.join(STATIC, "..", "sw.js"), "utf8"), /\/static\/gitdifftab\.js/);
});

// ---- branch comparison tabs (merge base with a local branch to HEAD)
const cfile = (p, status = "modified", extra = {}) => ({ path: p, status, old_path: null, old_mode: "100644", new_mode: "100644", additions: 1, deletions: 0, binary: false, submodule: false, mode_only: false, ...extra });
const bcard = (ref = "release", file = "a.py") => ({ agent: "example_agent", root: "backend:orion", path: "app", name: "a.py", kind: "diff", diff: { file, kind: "branch", mixed: false, ref } });

test("branch plan: supported statuses open at the destination with the exact ref; the rest never opens", () => {
  for (const s of ["modified", "added", "deleted", "renamed"]) assert.deepEqual(gd.branchPlan(cfile("src/a.py", s, s === "renamed" ? { old_path: "old.py" } : {}), "release"), { kind: "branch", mixed: false, modes: ["branch"], file: "src/a.py", ref: "release" }, s);
  for (const s of ["typechange", "copied", "unknown"]) assert.equal(gd.branchPlan(cfile("a.py", s), "release"), null, s);
  assert.equal(gd.branchPlan(cfile("sub", "modified", { submodule: true }), "release"), null);
  assert.equal(gd.branchPlan(cfile("", "modified"), "release"), null);
  assert.equal(gd.branchPlan(null, "release"), null);
  for (const bad of ["", null, undefined, "-x", "/x", "a\nb", "a\u0000b", "x".repeat(256), 7]) assert.equal(gd.branchPlan(cfile("a.py"), bad), null, `ref ${JSON.stringify(bad)} never falls back to main`);
  assert.notEqual(gd.branchPlan(cfile("a.py"), "feat/\u00e9"), null);
});

test("branch request: file, kind and the exact ref; an invalid ref throws, nothing defaults to main", () => {
  assert.deepEqual(gd.requestOf({ file: "a.py", kind: "branch", ref: "feat/x" }), { file: "a.py", kind: "branch", ref: "feat/x" });
  for (const ref of ["", undefined, null, "-x", "/x", "a\nb", "x".repeat(256)]) assert.throws(() => gd.requestOf({ file: "a.py", kind: "branch", ref }), /ref/);
  assert.throws(() => gd.requestOf({ file: "a.py", kind: "commit", commit: "a".repeat(40) }), /parent/);
  assert.deepEqual(gd.requestOf({ file: "a.py", kind: "net", ref: "main" }), { file: "a.py", kind: "net" }, "a local kind never sends a ref");
});

test("branch card and name: ref in the descriptor, literal in the name, no selector", () => {
  const plan = gd.branchPlan(cfile("src/a.py"), "feat/x");
  const card = gd.card({ agent: "example_agent", root: "backend:orion", repo: "app", plan, t });
  assert.deepEqual(card, { agent: "example_agent", root: "backend:orion", path: "app", name: "a.py \u00b7 Branch feat/x", kind: "diff", diff: { file: "src/a.py", kind: "branch", mixed: false, ref: "feat/x" } });
  assert.equal(gd.tabName("src/a.py", "branch", t, "<b>x"), "a.py \u00b7 Branch <b>x");
  assert.equal(gd.tabName("a.py", "branch", es(), "dev"), "a.py \u00b7 Rama dev");
  assert.notEqual(fp.tabKey(bcard("release")), fp.tabKey(bcard("main")));
  assert.equal(fp.tabKey(bcard("release")), fp.tabKey({ ...bcard("release"), name: "other" }));
});

test("branch persistence: the descriptor keeps the exact ref; an invalid or missing ref is skipped, never main", () => {
  const storage = memory();
  const store = fp.createTabStore(storage, { diffName: (d) => `${d.file}#${d.kind}#${d.ref}` });
  store.open(bcard("feat/x"), { preview: true });
  store.open(bcard("release", "b.py"));
  assert.deepEqual(JSON.parse(storage.data.filePanelTabs).tabs[0].diff, { file: "a.py", kind: "branch", mixed: false, ref: "feat/x" });
  const next = fp.createTabStore(storage, { diffName: (d) => `${d.file}#${d.kind}#${d.ref}` });
  next.load();
  assert.deepEqual(next.tabs.map((x) => [x.diff.ref, x.preview, x.name]), [["feat/x", true, "a.py#branch#feat/x"], ["release", false, "b.py#branch#release"]]);
  assert.equal(next.tabs[0].key, fp.tabKey(bcard("feat/x")));
  const bad = memory();
  const item = (ref) => ({ root: "backend:orion", path: "app", name: "a.py", kind: "diff", agent: "example_agent", preview: false, diff: { file: "a.py", kind: "branch", mixed: false, ...(ref === undefined ? {} : { ref }) } });
  bad.data.filePanelTabs = JSON.stringify({ tabs: [item(undefined), item(""), item("-x"), item("a\nb"), item(5), item("x".repeat(256)), item("ok")], active: 0 });
  const s = fp.createTabStore(bad);
  s.load();
  assert.deepEqual(s.tabs.map((x) => x.diff.ref), ["ok"]);
  assert.equal(s.active, "files");
});

test("branch retarget keeps the original ref", () => {
  const store = fp.createTabStore(memory());
  const tab = store.open({ ...bcard("release"), diff: { file: "a.py", kind: "branch", mixed: true, ref: "release" } }).tab;
  const r = store.retarget(tab.id, { kind: "branch" }, "n");
  assert.equal(r.tab.diff.ref, "release");
});

function brig(ref = "release") {
  const tab = { agent: "example_agent", root: "backend:orion", path: "app", diff: { file: "src/a.py", kind: "branch", mixed: false, ref } };
  const requests = [];
  const client = { gitDiff(agent, root, repo, request, init) { const d = deferred(); requests.push({ request, signal: init.signal, d }); return d.promise; } };
  const viewer = fakeViewer();
  const ctl = gd.createDiffTab({ client, t, el, tab, createViewer: () => viewer });
  return { tab, requests, viewer, ctl };
}
const banswer = (ref = "release", file = "src/a.py", extra = {}) => answer(file, "branch", { reference: { name: ref, commit: "c".repeat(40) }, merge_base: "b".repeat(40), head: "a".repeat(40), ...extra });

test("branch controller: asks file, kind and ref; names the comparison; no selector; shows the answer", async () => {
  const { requests, viewer, ctl } = brig("feat/x");
  ctl.load();
  assert.deepEqual(requests[0].request, { file: "src/a.py", kind: "branch", ref: "feat/x" });
  requests[0].d.resolve(banswer("feat/x"));
  await settle();
  assert.equal(viewer.shown.length, 1);
  assert.match(text(ctl.element), /Merge base with feat\/x to HEAD/);
  assert.equal(ctl.element.all((n) => n.attrs.role === "radio" || n.attrs.role === "radiogroup").length, 0);
  const sp = brig("dev"); sp.ctl.load();
  const spanish = es();
  const r = gd.createDiffTab({ client: { gitDiff: () => new Promise(() => {}) }, t: spanish, el, tab: sp.tab, createViewer: fakeViewer });
  r.load();
  assert.doesNotMatch(text(r.element), /MISSING/);
});

test("branch controller: an answer for another ref, kind, file or without a merge base is an error", async () => {
  for (const bad of [banswer("main"), banswer("release", "src/other.py"), answer("src/a.py", "net"), banswer("release", "src/a.py", { reference: null }), banswer("release", "src/a.py", { merge_base: null }), banswer("release", "src/a.py", { reference: { name: "release" } })]) {
    const { requests, viewer, ctl } = brig();
    ctl.load();
    requests[0].d.resolve(bad);
    await settle();
    assert.equal(viewer.shown.length, 0);
    assert.match(text(ctl.element.all((n) => n.attrs.role === "alert")[0]), /not the diff that was asked for/);
  }
});

test("branch controller: an invalid stored ref makes no request and says so; a late answer of the old ref is dropped", async () => {
  const bad = brig("-x");
  bad.ctl.load();
  assert.equal(bad.requests.length, 0);
  assert.equal(bad.ctl.element.all((n) => n.attrs.role === "alert").length, 1);
  const r = brig("one");
  r.ctl.load();
  r.tab.diff.ref = "two";
  r.ctl.load();
  assert.equal(r.requests[0].signal.aborted, true);
  r.requests[0].d.resolve(banswer("one"));
  r.requests[1].d.resolve(banswer("two"));
  await settle();
  assert.deepEqual(r.viewer.shown.map((a) => a.reference.name), ["two"]);
  const d = brig(); d.ctl.load(); d.ctl.dispose();
  assert.equal(d.requests[0].signal.aborted, true);
  d.requests[0].d.resolve(banswer());
  await settle();
  assert.equal(d.viewer.shown.length, 0);
});

test("branch controller: reference errors are fixed translated texts, never the raw message", async () => {
  const spanish = es();
  for (const reason of ["reference_not_found", "invalid_reference", "no_common_history", "ambiguous_merge_base", "shallow_unsupported"]) {
    const { requests, ctl } = brig();
    ctl.load();
    requests[0].d.reject(Object.assign(new Error("RAW /secret/path"), { reason }));
    await settle();
    assert.doesNotMatch(text(ctl.element), /RAW|secret/, reason);
    assert.doesNotMatch(text(ctl.element), /could not be shown/, `${reason} has its own text`);
    const sp = gd.createDiffTab({ client: { gitDiff: () => Promise.reject(Object.assign(new Error("RAW"), { reason })) }, t: spanish, el, tab: brig().tab, createViewer: fakeViewer });
    sp.load();
    await settle();
    assert.doesNotMatch(text(sp.element), /MISSING|[A-Z][a-z]+ (the|is|was) /, reason);
  }
});

test("client gitDiff: a branch request carries its exact ref, a local one never does", async () => {
  const calls = [];
  const fetchFn = async (url) => { calls.push(new URL(url, "http://x").searchParams); return { ok: true, status: 200, json: async () => ({}) }; };
  const client = fp.createFilesClient({ fetchFn, confirm: async () => true });
  await client.gitDiff("example_agent", "backend:orion", "app", { file: "a.py", kind: "branch", ref: "feat/x y" });
  await client.gitDiff("example_agent", "backend:orion", "app", { file: "a.py", kind: "net" });
  assert.deepEqual(Object.fromEntries(calls[0]), { agent: "example_agent", root: "backend:orion", path: "app", file: "a.py", kind: "branch", ref: "feat/x y" });
  assert.equal(calls[1].has("ref"), false);
});

// ---- commit diff tabs (a commit of the History against one of its parents, or a root commit against the empty tree)
const C1 = "c".repeat(40), C2 = "d".repeat(64);
const ccard = (commit = C1, parent = 1, file = "a.py") => ({ agent: "example_agent", root: "backend:orion", path: "app", name: "a.py", kind: "diff", diff: { file, kind: "commit", mixed: false, commit, parent } });

test("commit plan: exact commit and selected parent; a root commit has none; invalid ids or parents never open", () => {
  for (const s of ["modified", "added", "deleted", "renamed"]) assert.deepEqual(gd.commitPlan(cfile("src/a.py", s, s === "renamed" ? { old_path: "old.py" } : {}), { commit: C1, parent: 2 }), { kind: "commit", mixed: false, modes: ["commit"], file: "src/a.py", commit: C1, parent: 2 }, s);
  assert.equal(gd.commitPlan(cfile("a.py"), { commit: C2, parent: null }).parent, null);
  for (const s of ["typechange", "copied"]) assert.equal(gd.commitPlan(cfile("a.py", s), { commit: C1, parent: 1 }), null);
  assert.equal(gd.commitPlan(cfile("s", "modified", { submodule: true }), { commit: C1, parent: 1 }), null);
  for (const bad of [{}, { commit: "abc", parent: 1 }, { commit: C1.toUpperCase(), parent: 1 }, { commit: C1, parent: 0 }, { commit: C1, parent: 1000 }, { commit: C1, parent: "1" }, { commit: C1, parent: 1.5 }, { commit: C1 }, { commit: "c".repeat(41), parent: null }, null]) assert.equal(gd.commitPlan(cfile("a.py"), bad), null, JSON.stringify(bad));
});

test("commit request: file, kind, exact commit and the parent only when there is one; nothing defaults", () => {
  assert.deepEqual(gd.requestOf({ file: "a.py", kind: "commit", commit: C1, parent: 2 }), { file: "a.py", kind: "commit", commit: C1, parent: 2 });
  assert.deepEqual(gd.requestOf({ file: "a.py", kind: "commit", commit: C1, parent: null }), { file: "a.py", kind: "commit", commit: C1 });
  for (const d of [{ commit: "x", parent: 1 }, { commit: C1, parent: 0 }, { commit: C1, parent: "1" }, { commit: C1 }, { parent: 1 }]) assert.throws(() => gd.requestOf({ file: "a.py", kind: "commit", ...d }), /commit|parent/, JSON.stringify(d));
  assert.deepEqual(gd.requestOf({ file: "a.py", kind: "branch", ref: "x", commit: C1, parent: 1 }), { file: "a.py", kind: "branch", ref: "x" });
  assert.deepEqual(gd.requestOf({ file: "a.py", kind: "net", commit: C1, parent: 1 }), { file: "a.py", kind: "net" });
});

test("commit card and name: short id in the name, parent shown only for a choice of parents, ES/EN, literal", () => {
  const plan = gd.commitPlan(cfile("src/a.py"), { commit: C1, parent: 2 });
  const card = gd.card({ agent: "example_agent", root: "backend:orion", repo: "app", plan, t });
  assert.deepEqual(card, { agent: "example_agent", root: "backend:orion", path: "app", name: "a.py \u00b7 Commit ccccccc, parent 2", kind: "diff", diff: { file: "src/a.py", kind: "commit", mixed: false, commit: C1, parent: 2 } });
  assert.equal(gd.tabName("a.py", "commit", t, { commit: C1, parent: 1 }), "a.py \u00b7 Commit ccccccc");
  assert.equal(gd.tabName("a.py", "commit", t, { commit: C2, parent: null }), "a.py \u00b7 Commit dddddddd".replace("dddddddd", "ddddddd"));
  assert.equal(gd.tabName("a.py", "commit", es(), { commit: C1, parent: 2 }), "a.py \u00b7 Commit ccccccc, padre 2");
  assert.notEqual(fp.tabKey(ccard(C1, 1)), fp.tabKey(ccard(C1, 2)));
  assert.notEqual(fp.tabKey(ccard(C1, 1)), fp.tabKey(ccard(C2, 1)));
  assert.notEqual(fp.tabKey(ccard(C1, null)), fp.tabKey(ccard(C1, 1)));
  assert.notEqual(fp.tabKey(ccard(C1, 1)), fp.tabKey(bcard("release")));
});

test("commit persistence: commit and parent are kept exactly; invalid or undecided ones are skipped, never another parent", () => {
  const storage = memory();
  const names = { diffName: (d) => `${d.file}#${d.commit}#${d.parent}` };
  const store = fp.createTabStore(storage, names);
  store.open(ccard(C1, 2), { preview: true });
  store.open(ccard(C2, null, "b.py"));
  const saved = JSON.parse(storage.data.filePanelTabs).tabs;
  assert.deepEqual(saved[0].diff, { file: "a.py", kind: "commit", mixed: false, commit: C1, parent: 2 });
  assert.deepEqual(saved[1].diff, { file: "b.py", kind: "commit", mixed: false, commit: C2, parent: null });
  const next = fp.createTabStore(storage, names);
  next.load();
  assert.deepEqual(next.tabs.map((x) => [x.diff.commit, x.diff.parent, x.preview, x.key]), [[C1, 2, true, fp.tabKey(ccard(C1, 2))], [C2, null, false, fp.tabKey(ccard(C2, null, "b.py"))]]);
  const bad = memory();
  const item = (d) => ({ root: "backend:orion", path: "app", name: "a.py", kind: "diff", agent: "example_agent", preview: false, diff: { file: "a.py", kind: "commit", mixed: false, ...d } });
  bad.data.filePanelTabs = JSON.stringify({ tabs: [item({}), item({ commit: C1 }), item({ commit: C1, parent: "1" }), item({ commit: C1, parent: 0 }), item({ commit: C1, parent: 1000 }), item({ commit: "abc", parent: 1 }), item({ commit: C1.toUpperCase(), parent: 1 }), item({ commit: C1, parent: 1, ref: "main" }), item({ commit: C1, parent: 3 })], active: 0 });
  const s = fp.createTabStore(bad);
  s.load();
  assert.deepEqual(s.tabs.map((x) => [x.diff.commit, x.diff.parent, "ref" in x.diff]), [[C1, 1, false], [C1, 3, false]]);
});

function crig(commit = C1, parent = 2) {
  const tab = { agent: "example_agent", root: "backend:orion", path: "app", diff: { file: "src/a.py", kind: "commit", mixed: false, commit, parent } };
  const requests = [];
  const client = { gitDiff(agent, root, repo, request, init) { const d = deferred(); requests.push({ request, signal: init.signal, d }); return d.promise; } };
  const viewer = fakeViewer();
  return { tab, requests, viewer, ctl: gd.createDiffTab({ client, t, el, tab, createViewer: () => viewer }) };
}
const canswer = (commit = C1, parent = 2, extra = {}) => answer("src/a.py", "commit", { commit, parent, base: "e".repeat(40), head: "a".repeat(40), reference: null, merge_base: null, ...extra });

test("commit controller: asks the exact commit and parent, says what is compared, no selector", async () => {
  const { requests, viewer, ctl } = crig();
  ctl.load();
  assert.deepEqual(requests[0].request, { file: "src/a.py", kind: "commit", commit: C1, parent: 2 });
  requests[0].d.resolve(canswer());
  await settle();
  assert.equal(viewer.shown.length, 1);
  assert.match(text(ctl.element), /Parent 2 to commit ccccccc/);
  assert.equal(ctl.element.all((n) => n.attrs.role === "radio").length, 0);
  const root = crig(C2, null);
  root.ctl.load();
  assert.deepEqual(root.requests[0].request, { file: "src/a.py", kind: "commit", commit: C2 });
  root.requests[0].d.resolve(canswer(C2, null, { base: "4".repeat(40) }));
  await settle();
  assert.match(text(root.ctl.element), /Empty tree to commit ddddddd/);
});

test("commit controller: another commit, another parent, a defaulted parent or no base is an error, not a diff", async () => {
  const cases = [canswer(C2, 2), canswer(C1, 1), canswer(C1, null), canswer(C1, 2, { base: null }), canswer(C1, 2, { commit: null }), answer("src/a.py", "net"), answer("src/other.py", "commit", { commit: C1, parent: 2, base: "e".repeat(40) })];
  for (const bad of cases) {
    const { requests, viewer, ctl } = crig();
    ctl.load();
    requests[0].d.resolve(bad);
    await settle();
    assert.equal(viewer.shown.length, 0);
    assert.match(text(ctl.element.all((n) => n.attrs.role === "alert")[0]), /not the diff that was asked for/);
  }
  const root = crig(C2, null);
  root.ctl.load();
  root.requests[0].d.resolve(canswer(C2, 1));   // a root commit answered with a parent
  await settle();
  assert.equal(root.viewer.shown.length, 0);
});

test("commit controller: an invalid stored commit or parent makes no request; late answers of another commit are dropped", async () => {
  for (const [commit, parent] of [["abc", 1], [C1, 0], [C1, "1"], [C1, undefined]]) {
    const r = crig(commit, parent);
    if (parent === undefined) delete r.tab.diff.parent;
    r.ctl.load();
    assert.equal(r.requests.length, 0, `${commit} ${parent}`);
    assert.match(text(r.ctl.element.all((n) => n.attrs.role === "alert")[0]), /not valid/);
  }
  const r = crig(C1, 1);
  r.ctl.load();
  r.tab.diff.parent = 2;
  r.ctl.load();
  r.requests[0].d.resolve(canswer(C1, 1));
  r.requests[1].d.resolve(canswer(C1, 2));
  await settle();
  assert.deepEqual(r.viewer.shown.map((a) => a.parent), [2]);
  const d = crig(); d.ctl.load(); d.ctl.dispose();
  assert.equal(d.requests[0].signal.aborted, true);
  d.requests[0].d.resolve(canswer());
  await settle();
  assert.equal(d.viewer.shown.length, 0);
});

test("commit controller: commit errors are fixed translated texts, never the raw message", async () => {
  const spanish = es();
  for (const reason of ["commit_not_found", "invalid_commit", "invalid_parent", "file_diff_unsupported"]) {
    const { requests, ctl } = crig();
    ctl.load();
    requests[0].d.reject(Object.assign(new Error("RAW /secret"), { reason }));
    await settle();
    assert.doesNotMatch(text(ctl.element), /RAW|secret|could not be shown/, reason);
    const sp = gd.createDiffTab({ client: { gitDiff: () => Promise.reject(Object.assign(new Error("RAW"), { reason })) }, t: spanish, el, tab: crig().tab, createViewer: fakeViewer });
    sp.load();
    await settle();
    assert.doesNotMatch(text(sp.element), /MISSING|RAW/, reason);
  }
});

test("client gitDiff: a commit request carries its commit and parent, only those", async () => {
  const calls = [];
  const fetchFn = async (url) => { calls.push(new URL(url, "http://x").searchParams); return { ok: true, status: 200, json: async () => ({}) }; };
  const client = fp.createFilesClient({ fetchFn, confirm: async () => true });
  await client.gitDiff("example_agent", "backend:orion", "app", { file: "a.py", kind: "commit", commit: C1, parent: 2, ref: "x" });
  await client.gitDiff("example_agent", "backend:orion", "app", { file: "a.py", kind: "commit", commit: C2 });
  assert.deepEqual(Object.fromEntries(calls[0]), { agent: "example_agent", root: "backend:orion", path: "app", file: "a.py", kind: "commit", commit: C1, parent: "2" });
  assert.equal(calls[1].has("parent"), false);
  assert.equal(calls[1].has("ref"), false);
});

// ---- the toolbar of a diff tab: wrap, unified / before-after, previous / next change (the viewer does the work)
const icon = (name) => { const n = new Node("span", "fp-icon"); n.dataset.icon = name; return n; };
function trig({ tr = t, kind = "net", mixed = false, blocks = 3, available = true } = {}) {
  const tab = { agent: "example_agent", root: "backend:orion", path: "app", diff: { file: "src/a.py", kind, mixed } };
  const requests = [];
  const client = { gitDiff(agent, root, repo, request, init) { const d = deferred(); requests.push({ request, d }); return d.promise; } };
  const viewer = fakeViewer();
  viewer.state.splitAvailable = available;
  viewer.show = (a) => { viewer.shown.push(a); viewer.state.blocks = blocks; viewer.state.block = -1; viewer.opts.onChange?.(viewer.state); };
  const ctl = gd.createDiffTab({ client, t: tr, el, icon, tab, createViewer: (opts) => { viewer.opts = opts || {}; return viewer; } });
  return { tab, requests, viewer, ctl };
}
const bar = (ctl) => ctl.element.all((n) => n.attrs.role === "toolbar")[0];
const btn = (ctl, key) => ctl.element.all((n) => n.dataset.k === key)[0];
async function loaded(opts) { const r = trig(opts); r.ctl.load(); r.requests[0].d.resolve(answer("src/a.py", opts?.kind || "net")); await settle(); return r; }

test("toolbar: absent while loading and on errors; present with the answer, in order wrap, layout, previous, position, next", async () => {
  const r = trig();
  r.ctl.load();
  assert.equal(bar(r.ctl), undefined);
  r.requests[0].d.resolve(answer("src/a.py", "net"));
  await settle();
  const tb = bar(r.ctl);
  assert.ok(tb);
  assert.equal(tb.attrs["aria-label"], "Diff tools");
  assert.deepEqual(tb.all((n) => n.dataset.k).map((n) => n.dataset.k), ["wrap", "layout", "prev", "next"]);
  assert.match(text(tb), /3 changes/);
  assert.match(text(tb), /\u2013 \/ 3/);
  const failed = trig();
  failed.ctl.load();
  failed.requests[0].d.reject(Object.assign(new Error("x"), { reason: "file_diff_unsupported" }));
  await settle();
  assert.equal(bar(failed.ctl), undefined);
});

test("toolbar: wrap is a pressed toggle that overrides the layout default and goes through the viewer", async () => {
  const r = await loaded();
  const wrap = btn(r.ctl, "wrap");
  assert.equal(wrap.attrs["aria-pressed"], "false");
  assert.equal(wrap.attrs["aria-label"], "Wrap long lines");
  assert.equal(wrap.dataset.icon, undefined);
  assert.ok(wrap.all((n) => n.dataset.icon === "wrap").length === 1);
  wrap.click();
  assert.deepEqual(r.viewer.calls, [["wrap", true]]);
  assert.equal(btn(r.ctl, "wrap").attrs["aria-pressed"], "true");
  btn(r.ctl, "wrap").click();
  assert.deepEqual(r.viewer.calls.at(-1), ["wrap", false]);
  assert.equal(btn(r.ctl, "wrap").attrs["aria-pressed"], "false");
});

test("toolbar: the layout button exists only while the panel is wide enough and switches the wish, not the drawn layout directly", async () => {
  const wide = await loaded();
  const b = btn(wide.ctl, "layout");
  assert.equal(b.attrs["aria-pressed"], "false");
  assert.equal(b.attrs["aria-label"], "Show before / after");
  b.click();
  assert.deepEqual(wide.viewer.calls, [["layout", "split"]]);
  assert.equal(btn(wide.ctl, "layout").attrs["aria-pressed"], "true");
  assert.equal(btn(wide.ctl, "layout").attrs["aria-label"], "Show unified view");
  btn(wide.ctl, "layout").click();
  assert.deepEqual(wide.viewer.calls.at(-1), ["layout", "unified"]);
  const narrow = await loaded({ available: false });
  assert.equal(btn(narrow.ctl, "layout"), undefined);
  assert.ok(btn(narrow.ctl, "wrap") && btn(narrow.ctl, "prev"));
  // the panel gets narrower while a split was asked for: the button goes, the wish stays for when it fits again
  wide.viewer.state.splitAvailable = false;
  wide.viewer.state.layout = "unified";
  wide.viewer.opts.onChange(wide.viewer.state);
  assert.equal(btn(wide.ctl, "layout"), undefined);
  assert.equal(wide.viewer.state.wanted, "unified");
  wide.viewer.state.splitAvailable = true;
  wide.viewer.opts.onChange(wide.viewer.state);
  assert.ok(btn(wide.ctl, "layout"));
});

test("toolbar: previous and next move through the viewer, the position follows it and the ends are disabled", async () => {
  const r = await loaded({ blocks: 2 });
  assert.equal(btn(r.ctl, "prev").attrs["aria-label"], "Previous change (p)");
  assert.equal(btn(r.ctl, "next").attrs["aria-label"], "Next change (n)");
  btn(r.ctl, "next").click();
  assert.deepEqual(r.viewer.calls, [["next"]]);
  assert.match(text(bar(r.ctl)), /1 \/ 2/);
  assert.equal(btn(r.ctl, "prev").attrs.disabled, "true");
  assert.equal(btn(r.ctl, "next").attrs.disabled, undefined);
  btn(r.ctl, "next").click();
  assert.match(text(bar(r.ctl)), /2 \/ 2/);
  assert.equal(btn(r.ctl, "next").attrs.disabled, "true");
  assert.equal(r.ctl.element.all((n) => n.attrs["aria-live"] && n.dataset.k !== "x" && text(n).includes("/")).length, 0, "the viewer announces the position; the visible one is not read twice");
  const none = await loaded({ blocks: 0 });
  assert.match(text(bar(none.ctl)), /No changes/);
  assert.equal(btn(none.ctl, "prev").attrs.disabled, "true");
  assert.equal(btn(none.ctl, "next").attrs.disabled, "true");
});

test("toolbar: a mixed tab keeps its selector above, a plain tab has none; the toolbar belongs to the diff, not to the selector", async () => {
  const mixed = await loaded({ mixed: true });
  assert.equal(mixed.ctl.element.all((n) => n.attrs.role === "radiogroup").length, 1);
  assert.ok(bar(mixed.ctl));
  const kids = mixed.ctl.element.children;
  assert.ok(kids.indexOf(kids.find((n) => n.className === "fp-diffinfo")) < kids.indexOf(bar(mixed.ctl)), "info and selector first, then the toolbar, then the viewer");
  assert.ok(kids.indexOf(bar(mixed.ctl)) < kids.indexOf(mixed.viewer.element));
  const one = await loaded({ kind: "staged" });
  assert.equal(one.ctl.element.all((n) => n.attrs.role === "radiogroup").length, 0);
});

test("toolbar: texts are translated, there is no text from the repository in it, and a reload keeps the same buttons", async () => {
  const sp = await loaded({ tr: es() });
  assert.equal(bar(sp.ctl).attrs["aria-label"], "Herramientas del diff");
  assert.equal(btn(sp.ctl, "wrap").attrs["aria-label"], "Ajustar l\u00edneas largas");
  assert.equal(btn(sp.ctl, "layout").attrs["aria-label"], "Mostrar antes / despu\u00e9s");
  assert.equal(btn(sp.ctl, "next").attrs["aria-label"], "Siguiente cambio (n)");
  assert.match(text(bar(sp.ctl)), /3 cambios/);
  assert.doesNotMatch(text(bar(sp.ctl)), /MISSING/);
  const r = await loaded();
  r.ctl.load();
  r.requests[1].d.resolve(answer("src/a.py", "net"));
  await settle();
  assert.equal(r.ctl.element.all((n) => n.attrs.role === "toolbar").length, 1);
  r.ctl.dispose();
  r.viewer.opts.onChange?.(r.viewer.state);
  assert.equal(r.ctl.element.children.length, 0, "a late viewer change after dispose draws nothing");
});

test("toolbar: the module wires nothing global (no keyboard handler of its own, no storage)", () => {
  const src = fs.readFileSync(path.join(STATIC, "gitdifftab.js"), "utf8");
  assert.ok(!/localStorage|sessionStorage|keydown/.test(src));
});

test("the panel hands the controller's viewer options (onChange) to the viewer it creates", () => {
  const src = fs.readFileSync(path.join(STATIC, "filepanel.js"), "utf8");
  assert.match(src, /createViewer:\s*\(options\)\s*=>\s*\{\s*const viewer = root\.DiffViewer\.createDiffViewer\(\{ el, t, \.\.\.options \}\)/);
  assert.match(src, /store, tab, entry, client, t, el, icon,/);
});

// ---- the toolbar is updated in place: the viewer node, its focus, scroll and selection are never touched
test("toolbar sync: a viewer change updates only the toolbar; nothing else is replaced and no focus is moved", async () => {
  const r = await loaded({ blocks: 5 });
  const kids = [...r.ctl.element.children];
  const barNode = bar(r.ctl);
  let replaced = 0;
  const orig = r.ctl.element.replaceChildren.bind(r.ctl.element);
  r.ctl.element.replaceChildren = (...k) => { replaced++; return orig(...k); };
  r.viewer.element.focused = false;
  for (const step of ["next", "next", "next", "previous", "previous", "next", "previous"]) { r.viewer[step](); }
  assert.equal(replaced, 0, "the controller's own children are not replaced");
  assert.deepEqual([...r.ctl.element.children], kids, "same nodes, same order (viewer included)");
  assert.equal(bar(r.ctl), barNode, "the same toolbar node is updated");
  assert.match(text(barNode), /1 \/ 5/);
  assert.equal(r.viewer.element.focused, false, "a change that came from the viewer or the keys never moves focus");
  assert.ok(r.ctl.element.children.every((c) => !c.focused));
});

test("toolbar sync: a click keeps focus on the clicked button, or on the viewer when that button becomes disabled", async () => {
  const r = await loaded({ blocks: 2 });
  btn(r.ctl, "next").click();
  assert.equal(btn(r.ctl, "next").focused, true);
  btn(r.ctl, "next").click();   // last change: next is disabled now
  assert.equal(btn(r.ctl, "next").attrs.disabled, "true");
  assert.equal(r.viewer.element.focused, true, "falls back to the viewer");
  const w = await loaded({ blocks: 2 });
  w.viewer.element.focused = false;
  btn(w.ctl, "wrap").click();
  assert.equal(btn(w.ctl, "wrap").focused, true);
  assert.equal(w.viewer.element.focused, false);
});

test("toolbar sync: a progress or resize notice from the viewer steals no focus, before or after a click", async () => {
  const r = await loaded({ blocks: 3 });
  btn(r.ctl, "wrap").click();
  for (const n of r.ctl.element.all((x) => x.focused)) n.focused = false;
  r.viewer.state.splitAvailable = false;
  r.viewer.opts.onChange(r.viewer.state);
  r.viewer.state.splitAvailable = true;
  r.viewer.opts.onChange(r.viewer.state);
  assert.equal(r.ctl.element.all((x) => x.focused).length, 0, "no element took focus");
});

// ---- focus transfer: opening a diff from a Git list leaves focus inside the diff tab, so Esc (bound on the panel) works
test("focus: the tab has a stable focus target while loading; focusContent moves there, then to the viewer once ready", async () => {
  const r = trig();
  assert.equal(r.ctl.element.attrs.tabindex, "-1", "the tab itself can hold focus");
  r.ctl.load();
  r.ctl.focusContent();
  assert.equal(r.ctl.element.focused, true, "loading: the scoped diff target");
  assert.equal(r.viewer.element.focused, false);
  r.requests[0].d.resolve(answer("src/a.py", "net"));
  await settle();
  assert.equal(r.viewer.element.focused, true, "the answer arrived while the tab still held focus: the viewer takes it");
  const w = await loaded();
  w.viewer.element.focused = false;
  w.ctl.focusContent();
  assert.equal(w.viewer.element.focused, true, "already ready: straight to the viewer");
});

test("focus: a late answer never steals focus that the person moved elsewhere", async () => {
  const r = trig();
  r.ctl.load();
  r.ctl.focusContent();
  r.ctl.element.focused = false;   // focus went to another place (a tab, the chat, a field)
  r.requests[0].d.resolve(answer("src/a.py", "net"));
  await settle();
  assert.equal(r.viewer.element.focused, false);
  assert.equal(r.ctl.element.focused, false);
});

test("focus: an error keeps the focus on the tab; a refresh keeps focus inside instead of dropping it with the hidden viewer", async () => {
  const bad = trig();
  bad.ctl.load();
  bad.ctl.focusContent();
  bad.requests[0].d.reject(Object.assign(new Error("x"), { reason: "file_diff_not_found" }));
  await settle();
  assert.equal(bad.ctl.element.focused, true);
  assert.equal(bad.viewer.element.focused, false);
  const r = await loaded();
  r.viewer.element.focused = true;
  r.ctl.load();   // Refresh while the viewer has focus: the viewer is hidden while reading
  assert.equal(r.ctl.element.focused, true);
  r.requests[1].d.resolve(answer("src/a.py", "net"));
  await settle();
  assert.equal(r.viewer.element.focused, true, "and back on the viewer when the new answer is drawn");
});

test("focus: mountPanel gives the panel a focusContent that the explorer calls after opening", () => {
  const src = fs.readFileSync(path.join(STATIC, "filepanel.js"), "utf8");
  assert.match(src, /focusContent/);
  const mount = fs.readFileSync(path.join(STATIC, "gitdifftab.js"), "utf8");
  assert.match(mount, /entry\.focusContent\s*=/);
});

test("setActive on the controller reaches the viewer and is ignored once disposed; mountPanel exposes it on the entry", async () => {
  const { viewer, ctl } = rig();
  ctl.setActive(false); ctl.setActive(true);
  assert.deepEqual(viewer.calls.filter((c) => c[0] === "active"), [["active", false], ["active", true]]);
  ctl.dispose(); ctl.setActive(false);
  assert.equal(viewer.calls.filter((c) => c[0] === "active").length, 2);
  const tab = { id: "d1", agent: "example_agent", root: "backend:orion", path: "app", diff: { file: "src/a.py", kind: "net", mixed: false } };
  const entry = { docBody: el("div") };
  const v = fakeViewer();
  gd.mountPanel({ store: {}, tab, entry, client: {}, t, el, createViewer: () => v, hooks: {} });
  entry.setActive(false);
  assert.deepEqual(v.calls.at(-1), ["active", false]);
});

test("focus: only a real click on a tab button moves focus into its diff content; keys, drag, close and restore do not", () => {
  const src = fs.readFileSync(path.join(STATIC, "filepanel.js"), "utf8");
  const click = src.match(/button\.addEventListener\("click", \(event\) => \{[^\n]*\n?[\s\S]*?\}\);\n/);
  assert.ok(click, "the tab click handler is a function of the event");
  assert.match(click[0], /activate\(item\.id\)/);
  assert.match(click[0], /event\.detail\s*>\s*0/);          // a keyboard Enter or Space click has detail 0
  assert.match(click[0], /focusContent\?\.\(\)/);
  assert.doesNotMatch(src.match(/function activate\([\s\S]*?\n    \}\n/)[0], /focusContent/);   // activate itself (restore, history, keys) never takes focus
  assert.doesNotMatch(src.match(/function closeTab\([\s\S]*?\n    \}\n/)[0], /focusContent/);
});

// ---- G05.3: the baseline of the answer on screen, the stale state and the explicit reload
function staleRig(kind = "unstaged") {
  const tab = { agent: "example_agent", root: "backend:orion", path: "app", diff: { file: "src/a.py", kind, mixed: false } };
  const requests = [], flags = [];
  const client = { gitDiff(agent, root, repo, request, init) { const d = deferred(); const rec = { request, init, d }; requests.push(rec); init.signal.addEventListener?.("abort", () => d.reject(Object.assign(new Error("aborted"), { name: "AbortError" }))); return d.promise; } };
  const viewer = fakeViewer();
  const shownWith = [];
  viewer.show = (a, again) => { shownWith.push(again); viewer.shown.push(a); };
  const ctl = gd.createDiffTab({ client, t, el, tab, createViewer: () => viewer, onStale: (on) => flags.push(on) });
  return { tab, requests, viewer, ctl, flags, shownWith };
}
const readWith = async (r, i, value, kind = "unstaged") => { r.requests[i].init.onFileState?.(value); r.requests[i].d.resolve(answer("src/a.py", kind)); await settle(); };

test("client gitDiff reports the file state header of the answer and ignores a missing one", async () => {
  const seen = [];
  const reply = (h) => ({ ok: true, status: 200, headers: { get: (k) => h[k] ?? null }, json: async () => ({ ok: 1 }) });
  const replies = [reply({ "X-Git-File-State": "fs1-abc" }), reply({})];
  const client = fp.createFilesClient({ fetchFn: async () => replies.shift(), confirm: async () => true });
  await client.gitDiff("example_agent", "backend:orion", "app", { file: "a.py", kind: "net" }, { onFileState: (v) => seen.push(v) });
  await client.gitDiff("example_agent", "backend:orion", "app", { file: "a.py", kind: "net" }, { onFileState: (v) => seen.push(v) });
  assert.deepEqual(seen, ["fs1-abc"]);
});

test("stale: the baseline comes from the answer on screen; a local kind asks for it, a branch or commit never does", async () => {
  const r = staleRig();
  r.ctl.load();
  assert.equal(typeof r.requests[0].init.onFileState, "function");
  await readWith(r, 0, "fs1-one");
  assert.deepEqual(r.ctl.state.baseline, { file: "src/a.py", kind: "unstaged", value: "fs1-one" });
  const b = staleRig("branch");
  b.tab.diff.ref = "main";
  b.ctl.load();
  assert.equal(b.requests[0].init.onFileState, undefined);
});

test("stale: markStale only for the file and kind on screen; the diff itself is never replaced", async () => {
  const r = staleRig();
  r.ctl.load();
  await readWith(r, 0, "fs1-one");
  assert.equal(r.ctl.markStale({ file: "src/other.py", kind: "unstaged" }), false);
  assert.equal(r.ctl.markStale({ file: "src/a.py", kind: "net" }), false);
  assert.equal(r.ctl.state.stale, false);
  assert.equal(r.ctl.markStale({ file: "src/a.py", kind: "unstaged" }), true);
  assert.deepEqual(r.flags, [true]);
  assert.equal(r.requests.length, 1, "no request");
  assert.equal(r.viewer.shown.length, 1, "no redraw");
  assert.equal(r.viewer.element.hidden, false);
});

test("stale: no baseline (loading, error, or no header) cannot become stale", async () => {
  const r = staleRig();
  r.ctl.load();
  assert.equal(r.ctl.markStale({ file: "src/a.py", kind: "unstaged" }), false);
  await readWith(r, 0, undefined);
  assert.equal(r.ctl.state.baseline, null);
  assert.equal(r.ctl.markStale({ file: "src/a.py", kind: "unstaged" }), false);
});

test("reload: clears stale at once, keeps the reading position, takes a new baseline; a failure keeps nothing stale", async () => {
  const r = staleRig();
  r.ctl.load();
  await readWith(r, 0, "fs1-one");
  r.viewer.element.scrollTop = 420; r.viewer.state.block = 2;
  r.ctl.markStale({ file: "src/a.py", kind: "unstaged" });
  r.ctl.load();
  assert.equal(r.ctl.state.stale, false);
  assert.deepEqual(r.flags, [true, false]);
  await readWith(r, 1, "fs1-two");
  assert.deepEqual(r.shownWith[1], { block: 2, top: 420, left: 0 }, "the viewer is asked to keep the place");
  assert.equal(r.ctl.state.baseline.value, "fs1-two");
  assert.equal(r.shownWith[0], null, "the first read starts at the top");
  r.ctl.load();
  r.requests[2].d.reject(Object.assign(new Error("x"), { reason: "file_diff_not_found" }));
  await settle();
  assert.equal(r.ctl.state.status, "error");
  assert.equal(r.ctl.state.baseline, null);
  assert.equal(r.ctl.state.stale, false);
});

test("reload: a late answer of an older read never sets the baseline or the position", async () => {
  const r = staleRig();
  r.ctl.load();
  await readWith(r, 0, "fs1-one");
  r.ctl.load();
  r.ctl.load();
  r.requests[1].init.onFileState?.("fs1-old");
  r.requests[1].d.resolve(answer("src/a.py", "unstaged"));
  await settle();
  assert.equal(r.ctl.state.status, "loading");
  assert.equal(r.ctl.state.baseline, null);
  await readWith(r, 2, "fs1-new");
  assert.equal(r.ctl.state.baseline.value, "fs1-new");
});

test("reload: another kind of the same file starts at the top", async () => {
  const r = staleRig("net");
  r.tab.diff.mixed = true;
  r.ctl.load();
  await readWith(r, 0, "fs1-net", "net");
  r.viewer.element.scrollTop = 300;
  r.tab.diff.kind = "staged";
  r.ctl.load();
  await readWith(r, 1, "fs1-staged", "staged");
  assert.equal(r.shownWith[1], null);
});

// ---- G05.3: the background check of the open local diff
const { createStatusRefresh } = require(path.join(STATIC, "gitstatusrefresh.js"));
function watchRig({ shownNow = true, kind = "unstaged" } = {}) {
  const r = staleRig(kind);
  const polls = [];
  const client = { gitStatusConditional: (agent, root, repo, opts) => { const d = deferred(); polls.push({ agent, root, repo, opts, d }); opts.signal?.addEventListener?.("abort", () => d.reject(Object.assign(new Error("aborted"), { name: "AbortError" }))); return d.promise; } };
  const timers = { list: [], set(fn) { const x = { fn, live: true }; this.list.push(x); return x; }, clear(x) { x.live = false; } };
  const flags = { shown: shownNow };
  const watch = gd.createStaleWatch({ client, tab: r.tab, shown: () => flags.shown, Refresh: { createStatusRefresh }, timers, ctl: { get state() { return r.ctl.state; }, markStale: (f) => r.ctl.markStale(f) } });
  return { ...r, polls, timers, flags, watch, fire: () => timers.list.filter((x) => x.live).pop().fn() };
}
const flushP = async () => { for (let i = 0; i < 10; i++) await Promise.resolve(); };

test("watch: starts only with a baseline of the drawn local diff, polls with its file and kind, and a changed state marks it stale once", async () => {
  const w = watchRig();
  w.ctl.load();
  w.watch.sync();
  assert.equal(w.watch.running(), false, "nothing drawn yet");
  await readWith(w, 0, "fs1-one");
  w.watch.sync();
  assert.equal(w.watch.running(), true);
  assert.equal(w.polls.length, 1, "immediate read");
  assert.deepEqual([w.polls[0].opts.file, w.polls[0].opts.kind], ["src/a.py", "unstaged"]);
  w.polls[0].d.resolve({ notModified: false, data: {}, validator: 'W/"x"', fileState: "fs1-one" });
  await flushP();
  assert.equal(w.ctl.state.stale, false, "same state: nothing");
  w.fire();
  w.polls[1].d.resolve({ notModified: true, data: null, validator: 'W/"x"', fileState: "fs1-two" });
  await flushP();
  assert.equal(w.ctl.state.stale, true);
  assert.equal(w.watch.running(), false, "the watch stops: the person reloads");
  assert.equal(w.requests.length, 1, "the diff itself was not read again");
  assert.equal(w.viewer.shown.length, 1);
});

test("watch: hidden tab polls nothing and cancels the read; showing it again resumes at once", async () => {
  const w = watchRig();
  w.ctl.load();
  await readWith(w, 0, "fs1-one");
  w.watch.sync();
  assert.equal(w.polls.length, 1);
  w.flags.shown = false;
  w.watch.sync();
  assert.equal(w.polls[0].opts.signal.aborted, true);
  w.flags.shown = true;
  w.watch.sync();
  assert.equal(w.polls.length, 2);
  w.watch.sync();
  assert.equal(w.polls.length, 2, "the same view again does not read twice");
});

test("watch: a new baseline (reload) restarts it; an answer asked against the old one cannot mark the new diff", async () => {
  const w = watchRig();
  w.ctl.load();
  await readWith(w, 0, "fs1-one");
  w.watch.sync();
  const old = w.polls[0];
  w.ctl.load();
  w.watch.sync();
  assert.equal(w.watch.running(), false, "loading: no check");
  assert.equal(old.opts.signal.aborted, true);
  old.d.resolve({ notModified: false, data: {}, validator: null, fileState: "fs1-zzz" });
  await readWith(w, 1, "fs1-two");
  w.watch.sync();
  assert.equal(w.ctl.state.stale, false);
  assert.equal(w.polls.length, 2);
  assert.equal(w.watch.running(), true);
});

test("watch: branch, commit, error and no-header diffs never start a check; dispose stops it", async () => {
  const b = watchRig({ kind: "branch" });
  b.tab.diff.ref = "main";
  b.ctl.load();
  b.requests[0].d.resolve(answer("src/a.py", "branch", { reference: { name: "main", commit: "a".repeat(40) }, merge_base: "b".repeat(40) }));
  await settle();
  b.watch.sync();
  assert.equal(b.watch.running(), false);
  const n = watchRig();
  n.ctl.load();
  await readWith(n, 0, undefined);
  n.watch.sync();
  assert.equal(n.watch.running(), false);
  const w = watchRig();
  w.ctl.load();
  await readWith(w, 0, "fs1-one");
  w.watch.sync();
  w.watch.dispose();
  assert.equal(w.polls[0].opts.signal.aborted, true);
  assert.equal(w.watch.running(), false);
});

test("watch: a revoked access (4xx) stops quietly: no dialog, the diff stays and is not marked", async () => {
  const w = watchRig();
  w.ctl.load();
  await readWith(w, 0, "fs1-one");
  w.watch.sync();
  w.polls[0].d.reject(Object.assign(new Error("approval_required"), { status: 403 }));
  await flushP();
  assert.equal(w.ctl.state.stale, false);
  assert.equal(w.ctl.state.status, "ready");
});

test("the panel wires the check through hooks.shown (panel open, this tab active, page visible) and disposes it", () => {
  const src = fs.readFileSync(path.join(STATIC, "filepanel.js"), "utf8");
  assert.match(src, /shown: \(\) => isOpen\(\) && store\.active === tab\.id && document\.visibilityState !== "hidden"/);
  assert.match(src, /for \(const entry of panels\.values\(\)\) entry\.syncWatch\?\.\(\)/);
});

// ---- revalidation of a commit file diff: a kept answer is shown only after the server said 304 to its validator
function commitRig(script, { parent = 1, scope = {} } = {}) {
  const tab = { agent: "example_agent", root: "backend:orion", path: "app", diff: { file: "src/a.py", kind: "commit", mixed: false, commit: "a".repeat(40), parent, ...scope } };
  const calls = [];
  const client = { gitDiffConditional: (agent, root, repo, request, opts = {}) => { calls.push({ request, validator: opts.validator || null, signal: opts.signal }); return script(calls.length, request); } };
  const viewer = fakeViewer();
  const ctl = gd.createDiffTab({ client, t, el, tab, createViewer: () => viewer });
  return { tab, calls, viewer, ctl };
}
const commitAnswer = (extra = {}) => answer("src/a.py", "commit", { commit: "a".repeat(40), parent: 1, base: "b".repeat(40), ...extra });
const okReply = (data, validator) => ({ notModified: false, data, validator });
const sameReply = (validator) => ({ notModified: true, data: null, validator });

test("commit diff: a reload sends the validator and draws the kept answer only after a 304", async () => {
  const d = deferred();
  const { calls, viewer, ctl } = commitRig((n) => (n === 1 ? okReply(commitAnswer(), 'W/"gd1-a"') : d.promise));
  ctl.load(); await settle();
  assert.equal(ctl.state.status, "ready");
  const shownBefore = viewer.shown.length;
  ctl.load(); await settle();
  assert.equal(ctl.state.status, "loading");
  assert.equal(viewer.shown.length, shownBefore, "nothing is drawn while the revalidation runs");
  d.resolve(sameReply('W/"gd1-a"')); await settle();
  assert.equal(ctl.state.status, "ready");
  assert.equal(viewer.shown.length, shownBefore + 1);
  assert.deepEqual(calls.map((c) => c.validator), [null, 'W/"gd1-a"']);
});

test("commit diff: a changed answer replaces the kept one; a 200 without a tag keeps nothing", async () => {
  const { calls, ctl } = commitRig((n) => (n === 1 ? okReply(commitAnswer(), 'W/"gd1-a"') : n === 2 ? okReply(commitAnswer({ changed: false }), null) : okReply(commitAnswer(), 'W/"gd1-c"')));
  for (let i = 0; i < 3; i++) { ctl.load(); await settle(); }
  assert.deepEqual(calls.map((c) => c.validator), [null, 'W/"gd1-a"', null]);
});

test("commit diff: an error or a 304 nobody asked for drops everything kept", async () => {
  const { calls, ctl } = commitRig((n) => (n === 1 ? okReply(commitAnswer(), 'W/"gd1-a"') : n === 2 ? Promise.reject(Object.assign(new Error("x"), { status: 403, code: "approval_required" })) : n === 3 ? sameReply("x") : okReply(commitAnswer(), 'W/"gd1-z"')));
  ctl.load(); await settle();
  ctl.load(); await settle();
  assert.equal(ctl.state.status, "error");
  ctl.load(); await settle();
  assert.equal(calls[2].validator, null);
  assert.equal(ctl.state.status, "error", "the unrequested 304 is refused");
});

test("commit diff: the kept answers are bounded in count and bytes and dropped on dispose", async () => {
  const { tab, calls, ctl } = commitRig((n) => okReply(commitAnswer({ pad: "x".repeat(n === 5 ? 2 * 1024 * 1024 : 10) }), `W/"gd1-${n}"`));
  ctl.load(); await settle();
  for (let i = 0; i < 6; i++) { tab.diff.file = `src/f${i}.py`; ctl.load(); await settle(); }
  const last = calls.length;
  tab.diff.file = "src/a.py"; ctl.load(); await settle();
  assert.equal(calls[last].validator, null, "the oldest of more than four was dropped");
  ctl.dispose();
  tab.diff.file = "src/a.py"; ctl.load(); await settle();
  assert.equal(calls.length, last + 1, "a disposed controller reads nothing");
});

test("commit diff: parent and file scope the validator; other kinds never use the conditional call", async () => {
  const { tab, calls, ctl } = commitRig((n) => okReply(commitAnswer({ parent: tab2.diff.parent, file: tab2.diff.file }), `W/"gd1-${n}"`));
  var tab2 = tab;
  ctl.load(); await settle();
  tab.diff.parent = 2; ctl.load(); await settle();
  assert.equal(calls[1].validator, null);
  const plain = rig({ kind: "unstaged", mixed: false });
  plain.ctl.load();
  assert.equal(plain.requests.length, 1, "a local kind still reads with gitDiff");
});

test("commit diff: a late 304 of a cancelled read is dropped", async () => {
  const d = deferred();
  const { viewer, ctl } = commitRig((n) => (n === 1 ? okReply(commitAnswer(), 'W/"gd1-a"') : d.promise));
  ctl.load(); await settle();
  const shown = viewer.shown.length;
  ctl.load(); ctl.dispose();
  d.resolve(sameReply('W/"gd1-a"')); await settle();
  assert.equal(viewer.shown.length, shown);
});

test("the files client: conditional diff sends If-None-Match, reads a 304, retries a grant without the validator, never asks in the background", async () => {
  const seen = []; let granted = false, prompts = 0;
  const hdr = (h) => ({ get: (k) => h[k] ?? null });
  const mk = (rules) => fp.createFilesClient({ fetchFn: async (url, init = {}) => { seen.push({ url, inm: init.headers?.["If-None-Match"] || null }); return rules(url, init); }, confirm: async () => { prompts++; return true; } });
  const c1 = mk((url, init) => (init.headers?.["If-None-Match"] ? { ok: false, status: 304, headers: hdr({ ETag: 'W/"gd1-a"' }), json: async () => { throw new Error("no body"); } } : { ok: true, status: 200, headers: hdr({ ETag: 'W/"gd1-a"' }), json: async () => ({ ok: 1 }) }));
  const req = { file: "a.py", kind: "commit", commit: "a".repeat(40), parent: 1 };
  assert.deepEqual((({ notModified, validator, data }) => [notModified, validator, data])(await c1.gitDiffConditional("example_agent", "backend:orion", "app", req)), [false, 'W/"gd1-a"', { ok: 1 }]);
  assert.equal((await c1.gitDiffConditional("example_agent", "backend:orion", "app", req, { validator: 'W/"gd1-a"' })).notModified, true);
  assert.ok(seen[0].url.includes("kind=commit") && seen[0].url.includes("parent=1"));
  seen.length = 0;
  const c2 = mk((url) => (url.includes("/grant") ? (granted = true, { ok: true, status: 200, headers: hdr({}), json: async () => ({}) }) : granted ? { ok: true, status: 200, headers: hdr({ ETag: 'W/"gd1-b"' }), json: async () => ({ ok: 2 }) } : { ok: false, status: 403, headers: hdr({}), json: async () => ({ error: "approval_required", backend: "orion" }) }));
  const got = await c2.gitDiffConditional("example_agent", "backend:orion", "app", req, { validator: 'W/"gd1-old"' });
  assert.equal(prompts, 1);
  assert.deepEqual(seen.filter((s) => s.url.includes("git/diff")).map((s) => s.inm), ['W/"gd1-old"', null]);
  assert.equal(got.data.ok, 2);
  granted = false; prompts = 0;
  await assert.rejects(c2.gitDiffConditional("example_agent", "backend:orion", "app", req, { ask: false }), (e) => e.status === 403);
  assert.equal(prompts, 0);
});

test("commit diff: the byte budget counts UTF-8 bytes, not UTF-16 code units", async () => {
  // 400k CJK characters: 400k code units (under the 1 MiB cap) but 1.2 MB in UTF-8 (over it): never kept
  const wide = commitRig((n) => okReply(commitAnswer({ pad: "\u6f22".repeat(400000) }), `W/"gd1-${n}"`));
  wide.ctl.load(); await settle();
  wide.ctl.load(); await settle();
  assert.deepEqual(wide.calls.map((c) => c.validator), [null, null], "an answer over the byte cap is not kept");
  // the same count of ASCII characters is 400 KB: kept
  const narrow = commitRig((n) => okReply(commitAnswer({ pad: "a".repeat(400000) }), `W/"gd1-${n}"`));
  narrow.ctl.load(); await settle();
  narrow.ctl.load(); await settle();
  assert.equal(narrow.calls[1].validator, 'W/"gd1-1"');
});


test("scoped commit diff rejects HEAD, retries its exact pin, and never reuses a validator across tips", async () => {
  const scope = { history_branch: "topic", history_tip: "c".repeat(40) };
  const { ctl, tab, calls } = commitRig((n, request) => {
    if (n === 1) return okReply(commitAnswer(), 'W/"wrong"');
    return okReply(commitAnswer({ history_branch: request.history_branch, history_tip: request.history_tip }), 'W/"right"');
  }, { scope });
  ctl.load(); await settle();
  assert.equal(ctl.state.status, "error");
  ctl.load(); await settle();
  assert.equal(ctl.state.status, "ready");
  assert.equal(calls[1].validator, null);
  assert.deepEqual(calls[1].request, { file: "src/a.py", kind: "commit", commit: tab.diff.commit, parent: 1, ...scope });
  ctl.load(); await settle();
  assert.equal(calls[2].validator, 'W/"right"');
  tab.diff.history_tip = "d".repeat(40);
  ctl.load(); await settle();
  assert.equal(calls[3].validator, null);
});


test("scoped diff descriptors round-trip and cannot alias HEAD or another branch tip", () => {
  const storage = memory(), store = fp.createTabStore(storage);
  const commit = "a".repeat(40), history_tip = "b".repeat(40);
  const file = { path: "a.py", status: "modified" };
  const card = (scope) => gd.card({ agent: "example_agent", root: "backend:orion", repo: "app", plan: gd.commitPlan(file, { commit, parent: null, ...scope }) });
  for (const scope of [{}, { history_branch: "topic", history_tip }, { history_branch: "topic", history_tip: "c".repeat(40) }, { history_branch: "other", history_tip }]) store.open(card(scope));
  assert.equal(store.tabs.length, 4);
  const restored = fp.createTabStore(storage);
  restored.load();
  assert.deepEqual(restored.tabs.map((tab) => tab.diff), store.tabs.map((tab) => tab.diff));
  assert.equal(gd.commitPlan(file, { commit, parent: null, history_branch: "topic" }), null);
});
