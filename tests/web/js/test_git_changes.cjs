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

// ---------------------------------------------------------------- G03.4c: branch comparison inside Changes
const file = (p, extra = {}) => ({ path: p, status: "modified", old_path: null, old_mode: "100644", new_mode: "100644", additions: 3, deletions: 1, binary: false, submodule: false, mode_only: false, ...extra });
const compare = (files, extra = {}) => ({
  root: "backend:orion", path: "app", reference: { name: "main", commit: "b".repeat(40) }, head: { commit: "a".repeat(40), detached: false }, merge_base: "c".repeat(40),
  files, totals: { files: files.length, additions: files.reduce((s, f) => s + (f.additions || 0), 0), deletions: files.reduce((s, f) => s + (f.deletions || 0), 0), binary: 0 },
  partial: false, exclusions: ["submodule_contents", "working_tree"], ...extra,
});
const BRANCHES = [{ name: "main", current: false, worktree: null }, { name: "feature", current: true, worktree: "app" }, { name: "topic", current: false, worktree: null }];
function makeBoth(over = {}) {
  const calls = [];
  const client = {
    gitStatus: async (...a) => { calls.push(["status", ...a]); return status(sample()); },
    gitCompare: async (...a) => { calls.push(["compare", ...a]); return compare([file("src/a.py"), file("README.md", { status: "added", additions: 5, deletions: 0 })]); },
    ...over,
  };
  const ctl = gc.createGitChanges({ client });
  ctl.reset("example_agent");
  return { ctl, calls };
}

test("compare is explicit: opening Changes reads the status only; Rama reads /compare once with the default main", async () => {
  const { ctl, calls } = makeBoth();
  await ctl.load("backend:orion", "/app/");
  assert.deepEqual(calls.map((c) => c[0]), ["status"]);
  assert.equal(ctl.state.mode, "work");
  await ctl.setMode("compare");
  assert.deepEqual(calls[1], ["compare", "example_agent", "backend:orion", "app", "main"]);
  assert.equal(ctl.state.mode, "compare");
  assert.equal(calls.length, 2);
  await ctl.setMode("compare");
  assert.equal(calls.length, 2, "same mode again reads nothing");
});

test("switching back to Locales reads the status again; the compare data is not reused for the local list", async () => {
  const { ctl, calls } = makeBoth();
  await ctl.load("backend:orion", "app");
  await ctl.setMode("compare");
  await ctl.setMode("work");
  assert.deepEqual(calls.map((c) => c[0]), ["status", "compare", "status"]);
  assert.equal(gc.view(ctl.state).section, "work");
});

test("choosing a reference reads again with that name and clears the old answer first", async () => {
  const { ctl, calls } = makeBoth();
  await ctl.load("backend:orion", "app");
  await ctl.setMode("compare");
  const pending = ctl.setRef("topic");
  assert.equal(ctl.state.compare.data, null);
  assert.equal(gc.view(ctl.state).files.length, 0);
  await pending;
  assert.equal(calls[calls.length - 1][4], "topic");
  assert.equal(ctl.state.ref, "topic");
  await ctl.setRef("");
  assert.equal(ctl.state.ref, "topic", "an empty name is ignored");
});

test("a slow answer for an old reference never replaces the newer one", async () => {
  const slow = deferred();
  let n = 0;
  const { ctl } = makeBoth({ gitCompare: (a, r, p, ref) => (++n === 1 ? slow.promise : Promise.resolve(compare([file(`${ref}.py`)]))) });
  await ctl.load("backend:orion", "app");
  const first = ctl.setMode("compare");
  await ctl.setRef("topic");
  slow.resolve(compare([file("old.py")]));
  await first;
  assert.deepEqual(ctl.state.compare.data.files.map((f) => f.path), ["topic.py"]);
});

test("compare answers are dropped after a reset, leaving the project or opening another project", async () => {
  const slow = deferred();
  const a = makeBoth({ gitCompare: () => slow.promise });
  await a.ctl.load("backend:orion", "app");
  const p1 = a.ctl.setMode("compare");
  a.ctl.reset("other_agent");
  slow.resolve(compare([file("x.py")]));
  await p1;
  assert.equal(a.ctl.state.compare.data, null);
  assert.equal(a.ctl.state.mode, "work");

  const late = deferred();
  const b = makeBoth({ gitCompare: () => late.promise });
  await b.ctl.load("backend:orion", "app");
  const p2 = b.ctl.setMode("compare");
  b.ctl.forget();
  late.resolve(compare([file("y.py")]));
  await p2;
  assert.equal(b.ctl.state.compare.data, null);
  assert.equal(b.ctl.state.mode, "work");
  assert.equal(b.ctl.state.ref, "main");

  const c = makeBoth();
  await c.ctl.load("backend:orion", "app");
  await c.ctl.setMode("compare");
  await c.ctl.setRef("topic");
  await c.ctl.load("backend:orion", "other");
  assert.equal(c.ctl.state.ref, "main", "another project starts at main again");
  assert.equal(c.ctl.state.compare.data, null);
});

test("refresh reads the status, and the comparison only when Rama is the visible mode", async () => {
  const { ctl, calls } = makeBoth();
  await ctl.refresh("backend:orion", "app");
  assert.deepEqual(calls.map((c) => c[0]), ["status"]);
  await ctl.setMode("compare");
  calls.length = 0;
  await ctl.refresh("backend:orion", "app");
  assert.deepEqual(calls.map((c) => c[0]).sort(), ["compare", "status"]);
});

test("the tab count stays the local one in Rama and is never taken from the comparison", async () => {
  const { ctl } = makeBoth();
  await ctl.load("backend:orion", "app");
  await ctl.setMode("compare");
  assert.deepEqual(gc.tabCount(ctl.state), { n: 5, partial: false, label: "5" });
  const loading = ctl.load("backend:orion", "app");
  assert.equal(gc.tabCount(ctl.state), null, "a local re-read hides the old number");
  await loading;
});

test("compare errors are friendly, translated and keep the reference choice usable", () => {
  const gp = require(path.join(__dirname, "..", "..", "..", "src", "web", "static", "gitprojects.js"));
  const t = (s) => `~${s}`;
  const codes = { reference_not_found: 404, invalid_reference: 400, unborn_head: 409, no_common_history: 409, ambiguous_merge_base: 409, shallow_unsupported: 400, compare_too_large: 413, compare_unreadable: 502 };
  const kinds = new Set();
  for (const [code, st] of Object.entries(codes)) {
    const out = gp.describeError(fail(st, "server text", code), t);
    assert.ok(out.message.startsWith("~"), code);
    assert.notEqual(out.message, "server text", code);
    assert.notEqual(out.kind, "other", code);
    kinds.add(out.kind);
  }
  assert.ok(kinds.size >= 7);
});

test("a compare failure shows the error but still offers the reference choices; the local list is untouched", async () => {
  const { ctl } = makeBoth({ gitCompare: async () => { throw fail(404, "no such local branch", "reference_not_found"); } });
  await ctl.load("backend:orion", "app");
  await ctl.setMode("compare");
  const v = gc.view(ctl.state, undefined, { branches: BRANCHES, headerLabel: "feature" });
  assert.equal(v.status, "error");
  assert.equal(v.error.kind, "missing_reference");
  assert.ok(v.compare.choices.length > 0);
  assert.equal(ctl.state.data.entries.length, 5);
});

test("reference choices come from the project data: local branches with or without a worktree, never the current one, the selected one is checked", async () => {
  const { ctl } = makeBoth();
  await ctl.load("backend:orion", "app");
  await ctl.setMode("compare");
  let v = gc.view(ctl.state, undefined, { branches: BRANCHES, headerLabel: "feature" });
  assert.deepEqual(v.compare.choices.map((c) => [c.name, c.checked]), [["main", true], ["topic", false]]);
  assert.equal(v.compare.ref, "main");
  assert.equal(v.compare.headLabel, "feature");
  await ctl.setRef("topic");
  v = gc.view(ctl.state, undefined, { branches: BRANCHES, headerLabel: "feature" });
  assert.deepEqual(v.compare.choices.map((c) => c.checked), [false, true]);
  v = gc.view(ctl.state, undefined, { branches: [], headerLabel: "feature" });
  assert.deepEqual(v.compare.choices, []);
  assert.equal(v.compare.ref, "topic", "the shown reference is the selected one even when the list is empty");
});

test("compare view: totals come from the answer, base is short, partial and empty are reported, never a plain 'clean'", async () => {
  const { ctl } = makeBoth({ gitCompare: async () => compare([file("b.py", { additions: 10, deletions: 2 }), file("a.py", { additions: 1, deletions: 0 })], { partial: true }) });
  await ctl.load("backend:orion", "app");
  await ctl.setMode("compare");
  const v = gc.view(ctl.state, undefined, { branches: BRANCHES });
  assert.deepEqual(v.compare.totals, { files: 2, additions: 11, deletions: 2 });
  assert.equal(v.compare.base, "ccccccc");
  assert.equal(v.partial, true);
  assert.deepEqual(v.files.map((f) => f.entry.path), ["a.py", "b.py"], "list sorted by path");
  const empty = makeBoth({ gitCompare: async () => compare([]) });
  await empty.ctl.load("backend:orion", "app");
  await empty.ctl.setMode("compare");
  const e = gc.view(empty.ctl.state, undefined, { branches: BRANCHES });
  assert.equal(e.empty, true);
  assert.match(e.compare.emptyText, /main/);
  assert.doesNotMatch(e.compare.emptyText, /clean/i);
  assert.match(e.note, /committed|Only/i);
});

test("diff rows: status letter, + and − from the answer, a word instead of counts for binary, submodule and mode-only, and a spoken label", () => {
  const f = gc.diffFields(file("src/a.py", { additions: 27, deletions: 0, status: "added", old_mode: null }));
  assert.equal(f.mark.letter, "A");
  assert.equal(f.mark.staged, false);
  assert.deepEqual([f.add, f.del, f.meta], ["+27", "", null], "a zero side is hidden, the slot stays");
  assert.match(f.label, /src\/a\.py/);
  assert.match(f.label, /27/);
  const bin = gc.diffFields(file("i.png", { binary: true, additions: null, deletions: null }));
  assert.equal(bin.meta.word, "binary");
  assert.equal(bin.add, null);
  assert.equal(gc.diffFields(file("sub", { submodule: true, additions: null, deletions: null, new_mode: "160000" })).meta.word, "submodule");
  const mode = gc.diffFields(file("run.sh", { mode_only: true, additions: 0, deletions: 0, old_mode: "100644", new_mode: "100755" }));
  assert.deepEqual([mode.meta.word, mode.meta.mono], ["644\u2192755", true]);
  const ren = gc.diffFields(file("new.py", { status: "renamed", old_path: "old.py" }));
  assert.equal(ren.mark.letter, "R");
  assert.match(ren.label, /old\.py/);
});

test("the shared tree works for comparisons: changed paths only, chains join, folds are kept per mode", async () => {
  const files = [file("src/export/utils/a.py"), file("src/export/utils/b.py"), file("README.md")];
  const { ctl } = makeBoth({ gitCompare: async () => compare(files) });
  await ctl.load("backend:orion", "app");
  await ctl.setMode("compare");
  ctl.setView("tree");
  let v = gc.view(ctl.state, undefined, { branches: BRANCHES });
  assert.deepEqual(v.rows.map((r) => [r.type, r.name]), [["dir", "src/export/utils"], ["file", "a.py"], ["file", "b.py"], ["file", "README.md"]]);
  assert.equal(v.rows[1].mark.letter, "M");
  assert.equal(v.rows[1].add, "+3");
  ctl.toggleFolder("src/export/utils");
  v = gc.view(ctl.state, undefined, { branches: BRANCHES });
  assert.deepEqual(v.rows.map((r) => r.name), ["src/export/utils", "README.md"]);
  await ctl.setMode("work");
  v = gc.view(ctl.state);
  assert.ok(v.rows.some((r) => r.type === "file" && r.name === "dates.py"), "the local tree is not folded by the comparison fold");
  assert.ok(v.rows.every((r) => r.type !== "dir" || r.open), "no local folder is folded");
});

test("a zero count is hidden per side, never both slots dropped; the spoken label keeps the real numbers", () => {
  const onlyDel = gc.diffFields(file("old.py", { status: "deleted", additions: 0, deletions: 9 }));
  assert.deepEqual([onlyDel.add, onlyDel.del], ["", "\u22129"]);
  const none = gc.diffFields(file("same.py", { status: "renamed", old_path: "was.py", additions: 0, deletions: 0 }));
  assert.deepEqual([none.add, none.del, none.meta], ["", "", null]);
  assert.match(none.label, /0 added, 0 removed/);
  assert.equal(gc.diffFields(file("big.py", { additions: 12034, deletions: 11 })).add, "+12034");
});

test("group folds are in memory: a refresh of the same project keeps them, another project or agent resets them", async () => {
  const { ctl } = make({ gitStatus: async () => status(sample()) });
  await ctl.load("backend:orion", "app");
  assert.equal(ctl.state.foldedGroups.size, 0);
  ctl.toggleGroup("staged");
  assert.ok(ctl.state.foldedGroups.has("staged"));
  assert.equal(gc.view(ctl.state).groups.find((g) => g.id === "staged")?.open ?? true, false);
  await ctl.load("backend:orion", "app");
  assert.ok(ctl.state.foldedGroups.has("staged"), "same project");
  await ctl.load("backend:orion", "other");
  assert.equal(ctl.state.foldedGroups.size, 0, "another project");
  ctl.toggleGroup("unstaged");
  ctl.reset("example_agent");
  assert.equal(ctl.state.foldedGroups.size, 0, "another agent");
  ctl.toggleGroup("unstaged");
  ctl.toggleGroup("unstaged");
  assert.equal(ctl.state.foldedGroups.size, 0);
});
