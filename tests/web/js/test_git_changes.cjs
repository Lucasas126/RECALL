const assert = require("node:assert/strict");
const path = require("node:path");
const { test } = require("node:test");

// The Changes section of an opened Git project: state machine, stale answers and the list / tree view model (no DOM).
const gc = require(path.join(__dirname, "..", "..", "..", "src", "web", "static", "gitchanges.js"));

const deferred = () => { let resolve, reject; const promise = new Promise((a, b) => { resolve = a; reject = b; }); return { promise, resolve, reject }; };
const fail = (status, error, code) => Object.assign(new Error(error), { status, code: error, reason: code });
const entry = (p, extra = {}) => ({ path: p, kind: "changed", staged: null, unstaged: "modified", orig_path: null, is_dir: false, conflict: null, ...extra });
const status = (entries, extra = {}) => ({
  root: "backend:orion", path: "app", head: { state: "branch", branch: "main", commit: "a".repeat(40) },
  upstream: null, ahead: null, behind: null, entries, partial: false, exclusions: ["submodules"], ...extra,
});
const sample = () => [
  entry("src/util/dates.py", { staged: "modified", unstaged: "modified" }),
  entry("src/util/rounding.py", { staged: "added", unstaged: null }),
  entry("README.md"),
  entry("notes", { kind: "untracked", unstaged: null, is_dir: true }),
  entry("src/merge.py", { kind: "conflict", unstaged: null, conflict: "UU" }),
];

function make(client) {
  const seen = [];
  const ctl = gc.createGitChanges({ client, onChange: (s) => seen.push(s.status) });
  ctl.reset("example_agent");
  return { ctl, seen };
}

test("groups: conflicts, staged, not staged, untracked; an entry changed on both sides is in both", () => {
  const g = gc.groups(sample());
  assert.deepEqual(g.map((x) => [x.id, x.count]), [["conflicts", 1], ["staged", 2], ["unstaged", 2], ["untracked", 1]]);
  assert.deepEqual(g[1].items.map((i) => i.entry.path), ["src/util/dates.py", "src/util/rounding.py"]);
  assert.equal(g[1].items[0].mark.staged, true);
  assert.equal(g[2].items[0].mark.staged, false);
  assert.equal(g[0].items[0].mark.letter, "!");
  assert.equal(g[3].items[0].mark.letter, "U");
  assert.deepEqual(gc.groups([]), []);
});

test("marks carry a translated accessible label and never an invented state", () => {
  assert.equal(gc.mark(entry("a", { staged: "renamed", unstaged: null }), "staged").label, "Staged: Renamed");
  assert.equal(gc.mark(entry("a", { staged: "renamed", unstaged: null }), "unstaged"), null);
  const t = (text, values) => `~${String(text).replace(/\{(\w+)\}/g, (_, k) => values?.[k] ?? "")}`;
  assert.equal(gc.mark(entry("a"), "unstaged", t).label, "~Not staged: ~Modified");
  assert.equal(gc.mark(entry("a", { kind: "conflict", conflict: "AA" }), null).label, "In conflict: AA");
});

test("tree: only changed paths, single-child chains join, folders count their files, folded hides children", () => {
  const items = [entry("src/export/utils/a.py"), entry("src/export/utils/b.py"), entry("src/util/c.py"), entry("README.md")];
  const { rows, dirPaths } = gc.treeRows(items);
  assert.deepEqual(rows.map((r) => [r.type, r.name, r.depth]), [
    ["dir", "src", 0], ["dir", "export/utils", 1], ["file", "a.py", 2], ["file", "b.py", 2], ["dir", "util", 1], ["file", "c.py", 2], ["file", "README.md", 0],
  ]);
  assert.equal(rows[0].count, 3);
  assert.equal(rows[1].path, "src/export/utils");
  assert.deepEqual(dirPaths, ["src", "src/export/utils", "src/util"]);
  const folded = gc.treeRows(items, new Set(["src"])).rows;
  assert.deepEqual(folded.map((r) => r.name), ["src", "README.md"]);
  assert.equal(folded[0].open, false);
});

test("tree: an untracked directory is one leaf with a trailing slash and a rename keeps its origin", () => {
  const rows = gc.treeRows([entry("build", { kind: "untracked", is_dir: true, unstaged: null }), entry("lib/new.py", { kind: "renamed", staged: "renamed", unstaged: null, orig_path: "lib/old.py" })]).rows;
  assert.deepEqual(rows.map((r) => r.name), ["lib", "new.py", "build/"]);
  assert.equal(rows[1].entry.orig_path, "lib/old.py");
});

test("a read is explicit: nothing is requested until load, and the answer fills the state", async () => {
  const calls = [];
  const { ctl } = make({ gitStatus: async (...a) => { calls.push(a); return status(sample()); } });
  assert.equal(calls.length, 0);
  await ctl.load("backend:orion", "/app/");
  assert.deepEqual(calls, [["example_agent", "backend:orion", "app"]]);
  assert.equal(ctl.state.status, "ready");
  assert.equal(gc.view(ctl.state).head.label, "main");
});

test("an older answer never replaces a newer one", async () => {
  const slow = deferred();
  let n = 0;
  const { ctl } = make({ gitStatus: () => (++n === 1 ? slow.promise : Promise.resolve(status([entry("new.py")]))) });
  const first = ctl.load("backend:orion", "app");
  await ctl.load("backend:orion", "app");
  slow.resolve(status([entry("old.py")]));
  await first;
  assert.deepEqual(ctl.state.data.entries.map((e) => e.path), ["new.py"]);
});

test("an answer after switching agent or leaving the project is dropped", async () => {
  const slow = deferred();
  const { ctl } = make({ gitStatus: () => slow.promise });
  const pending = ctl.load("backend:orion", "app");
  ctl.reset("other_agent");
  slow.resolve(status(sample()));
  await pending;
  assert.equal(ctl.state.status, "idle");
  assert.equal(ctl.state.data, null);

  const late = deferred();
  const second = make({ gitStatus: () => late.promise });
  const wait = second.ctl.load("backend:orion", "app");
  second.ctl.forget();
  late.resolve(status(sample()));
  await wait;
  assert.equal(second.ctl.state.status, "idle");
  assert.equal(second.ctl.state.data, null);
});

test("another project never shows the data of the previous one while loading or after an error", async () => {
  let fails = false;
  const { ctl } = make({ gitStatus: async () => { if (fails) throw fail(413, "the status is too large", "status_too_large"); return status(sample()); } });
  await ctl.load("backend:orion", "app");
  fails = true;
  const next = ctl.load("backend:orion", "other");
  assert.equal(ctl.state.data, null);
  await next;
  assert.equal(ctl.state.status, "error");
  assert.equal(gc.view(ctl.state).groups.length, 0);
  assert.ok(ctl.state.error.message);
});

test("a refresh of the same project keeps the folding and the old data until the answer comes", async () => {
  const next = deferred();
  let n = 0;
  const { ctl } = make({ gitStatus: () => (++n === 1 ? Promise.resolve(status(sample())) : next.promise) });
  await ctl.load("backend:orion", "app");
  ctl.toggleFolder("src");
  const again = ctl.load("backend:orion", "app");
  assert.equal(ctl.state.status, "loading");
  assert.ok(ctl.state.data);
  assert.ok(ctl.state.folded.has("src"));
  next.resolve(status([]));
  await again;
  assert.equal(gc.view(ctl.state).empty, true);
});

test("view: empty and partial are reported as they are, with no counts the server did not send", async () => {
  const { ctl } = make({ gitStatus: async () => status([], { partial: true }) });
  await ctl.load("backend:orion", "app");
  const v = gc.view(ctl.state);
  assert.equal(v.empty, true);
  assert.equal(v.partial, true);
  assert.deepEqual(v.groups, []);
  assert.match(v.note, /Submodules/);
});

test("view: upstream is shown only when the server sent it; detached and unborn heads are labelled", async () => {
  const withUp = status([], { upstream: "origin/main", ahead: 2, behind: 0 });
  const { ctl } = make({ gitStatus: async () => withUp });
  await ctl.load("backend:orion", "app");
  assert.deepEqual(gc.view(ctl.state).head.upstream, { name: "origin/main", ahead: 2, behind: 0 });
  const detached = make({ gitStatus: async () => status([], { head: { state: "detached", branch: null, commit: "b".repeat(40) } }) });
  await detached.ctl.load("backend:orion", "app");
  assert.equal(gc.view(detached.ctl.state).head.label, "Detached at bbbbbbb");
  assert.equal(gc.view(detached.ctl.state).head.upstream, null);
});

test("list/tree toggle: view mode switches the model; folding all and expanding all", async () => {
  const { ctl } = make({ gitStatus: async () => status(sample()) });
  await ctl.load("backend:orion", "app");
  ctl.setView("bogus");
  assert.equal(ctl.state.view, "list");
  assert.ok(gc.view(ctl.state).groups.length);
  ctl.setView("tree");
  let v = gc.view(ctl.state);
  assert.equal(v.groups.length, 0);
  assert.ok(v.rows.length);
  assert.equal(v.allFolded, false);
  ctl.setAllFolders(v.dirPaths, true);
  v = gc.view(ctl.state);
  assert.equal(v.allFolded, true);
  assert.ok(v.rows.every((r) => r.type === "file" || r.open === false));
  ctl.setAllFolders(v.dirPaths, false);
  assert.equal(gc.view(ctl.state).allFolded, false);
});

test("sources never touch innerHTML or invent counts from text", () => {
  const src = require("node:fs").readFileSync(path.join(__dirname, "..", "..", "..", "src", "web", "static", "gitchanges.js"), "utf8");
  assert.equal(/innerHTML|document\./.test(src), false);
});

test("a status that is too large, unreadable or from a partial clone gets a friendly translated message, not the server text", async () => {
  const gp = require(path.join(__dirname, "..", "..", "..", "src", "web", "static", "gitprojects.js"));
  const t = (s) => `~${s}`;
  for (const [reason, kind] of [["status_too_large", "too_large"], ["status_unreadable", "unreadable"], ["partial_clone_unsupported", "unsupported"]]) {
    const out = gp.describeError(fail(reason === "status_too_large" ? 413 : 400, "the server text", reason), t);
    assert.equal(out.kind, kind, reason);
    assert.notEqual(out.message, "the server text");
    assert.ok(out.message.startsWith("~"), `translated: ${reason}`);
  }
  const { ctl } = make({ gitStatus: async () => { throw fail(413, "the status is too large", "status_too_large"); } });
  await ctl.load("backend:orion", "app");
  assert.equal(ctl.state.error.kind, "too_large");
  assert.notEqual(ctl.state.error.message, "the status is too large");
});

test("untracked and conflict entries have one mark, in the right-hand column only; staged + unstaged stay dual", () => {
  const un = entry("n.txt", { kind: "untracked", unstaged: null });
  const co = entry("c.py", { kind: "conflict", unstaged: null, conflict: "UU" });
  for (const e of [un, co]) {
    assert.equal(gc.mark(e, "staged"), null, e.kind);
    assert.ok(gc.mark(e, "unstaged"), e.kind);
  }
  const rows = gc.treeRows([un, co, entry("both.py", { staged: "modified", unstaged: "modified" })]).rows.filter((r) => r.type === "file");
  const byName = Object.fromEntries(rows.map((r) => [r.name, r]));
  assert.equal(byName["n.txt"].staged, null);
  assert.equal(byName["n.txt"].unstaged.letter, "U");
  assert.equal(byName["c.py"].staged, null);
  assert.equal(byName["c.py"].unstaged.letter, "!");
  assert.ok(byName["both.py"].staged && byName["both.py"].unstaged);
  assert.equal(gc.groups([un])[0].items[0].mark.letter, "U");
});

test("the head line repeats nothing: hidden when it equals the header and there is no upstream", async () => {
  const a = make({ gitStatus: async () => status([]) });
  await a.ctl.load("backend:orion", "app");
  assert.equal(gc.view(a.ctl.state, undefined, { headerLabel: "main" }).head, null);
  assert.equal(gc.view(a.ctl.state, undefined, { headerLabel: "other" }).head.label, "main");   // HEAD moved: still useful
  assert.equal(gc.view(a.ctl.state).head.label, "main");                                         // no header known: shown
  const b = make({ gitStatus: async () => status([], { upstream: "origin/main", ahead: 1, behind: 0 }) });
  await b.ctl.load("backend:orion", "app");
  assert.deepEqual(gc.view(b.ctl.state, undefined, { headerLabel: "main" }).head.upstream, { name: "origin/main", ahead: 1, behind: 0 });
});

test("tab count: unique entries of a fresh answer, flagged when partial, absent while loading, failing or unknown", async () => {
  const entries = sample();   // dates.py is both staged and unstaged: one entry, not two
  const { ctl } = make({ gitStatus: async () => status(entries) });
  assert.equal(gc.tabCount(ctl.state), null);
  await ctl.load("backend:orion", "app");
  assert.deepEqual(gc.tabCount(ctl.state), { n: 5, partial: false, label: "5" });
  const again = ctl.load("backend:orion", "app");
  assert.equal(gc.tabCount(ctl.state), null);   // the old number would be stale
  await again;
  assert.equal(gc.tabCount(ctl.state).n, 5);
  const p = make({ gitStatus: async () => status(entries, { partial: true }) });
  await p.ctl.load("backend:orion", "app");
  assert.deepEqual(gc.tabCount(p.ctl.state), { n: 5, partial: true, label: "5+" });
  const z = make({ gitStatus: async () => status([]) });
  await z.ctl.load("backend:orion", "app");
  assert.equal(gc.tabCount(z.ctl.state).n, 0);
  const f = make({ gitStatus: async () => { throw fail(502, "x", "status_unreadable"); } });
  await f.ctl.load("backend:orion", "app");
  assert.equal(gc.tabCount(f.ctl.state), null);
  ctl.reset("other_agent");
  assert.equal(gc.tabCount(ctl.state), null);
});
