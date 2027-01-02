const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");

// The detail of one commit in the History section: one read of GET git/commit for a full object id, the parent choice of a merge,
// stale-answer guards, the view model (totals, files as list or tree reusing the Changes rows) and the drawing on a tiny fake DOM.
const STATIC = path.join(__dirname, "..", "..", "..", "src", "web", "static");
const gc = require(path.join(STATIC, "gitcommit.js"));
const gcv = require(path.join(STATIC, "gitcommitview.js"));
const gh = require(path.join(STATIC, "githistory.js"));
const ghv = require(path.join(STATIC, "githistoryview.js"));

const deferred = () => { let resolve, reject; const promise = new Promise((a, b) => { resolve = a; reject = b; }); return { promise, resolve, reject }; };
const fail = (status, error, code) => Object.assign(new Error(error), { status, code: error, reason: code });
const hex = (n) => n.toString(16).padStart(40, "0");
const NOW = Date.UTC(2026, 11, 25, 12, 0, 0) / 1000;
const file = (p, extra = {}) => ({ path: p, status: "modified", additions: 3, deletions: 0, binary: false, submodule: false, mode_only: false, ...extra });
const answer = (commit, parents, parent, files = [file("src/a.js"), file("docs/b.md", { additions: 0, deletions: 2 })], extra = {}) => ({
  root: "backend:orion", path: "app", head: { commit: hex(900) }, commit: { commit, parents, author: "Example Author", time: NOW - 3600, subject: "Tune the export" },
  parent, base: parent ? parents[parent - 1] : "4b825dc642cb6eb9a060e54bf8d69288fbee4904", files, totals: { files: files.length, additions: files.reduce((s, f) => s + (f.additions || 0), 0), deletions: files.reduce((s, f) => s + (f.deletions || 0), 0) },
  partial: false, exclusions: ["submodule_contents", "patches"], ...extra,
});
function make(client, t) {
  // plain reads of the tests are answers without a validator: always a full answer, never a 304
  if (client.gitCommit && !client.gitCommitConditional) client = { ...client, gitCommitConditional: async (...a) => ({ notModified: false, data: await client.gitCommit(...a.slice(0, 5)), validator: null }) };
  const ctl = gc.createGitCommit({ client, ...(t ? { t } : {}) });
  ctl.reset("example_agent");
  return ctl;
}
const single = hex(10), root = hex(1), merge = hex(20);

test("nothing is read until a commit is opened; the request carries the full id and the first parent by default", async () => {
  const calls = [];
  const ctl = make({ gitCommit: async (...a) => { calls.push(a); return answer(single, [hex(9)], 1); } });
  assert.equal(calls.length, 0);
  await ctl.open("backend:orion", "/app/", { commit: single, parents: [hex(9)] });
  assert.deepEqual(calls[0], ["example_agent", "backend:orion", "app", single, 1]);
  assert.equal(ctl.state.status, "ready");
  assert.equal(ctl.state.parent, 1);
});

test("a root commit sends no parent and is compared with the empty tree", async () => {
  const calls = [];
  const ctl = make({ gitCommit: async (...a) => { calls.push(a); return answer(root, [], null); } });
  await ctl.open("backend:orion", "app", { commit: root, parents: [] });
  assert.equal(calls[0].length, 5);
  assert.equal(calls[0][4], undefined);
  assert.equal(ctl.state.parent, null);
  const v = gc.view(ctl.state, undefined, { now: NOW });
  assert.equal(v.root, true);
  assert.equal(v.parents.length, 0);
  assert.match(v.baseText, /empty tree/);
});

test("only a full object id is ever sent: short ids, names and junk are refused before any request", async () => {
  let n = 0;
  const ctl = make({ gitCommit: async () => { n++; return answer(single, [hex(9)], 1); } });
  for (const bad of ["abc1234", "HEAD", "main~1", "", "A".repeat(40), `${hex(1)}\n`, "z".repeat(40), hex(1) + "0"]) {
    assert.equal(await ctl.open("backend:orion", "app", { commit: bad, parents: [] }), null, bad);
    assert.equal(ctl.state.status, "error");
  }
  assert.equal(n, 0);
  assert.equal(gc.isFullOid(hex(1)), true);
  assert.equal(gc.isFullOid("a".repeat(64)), true);
});

test("a merge offers every parent, 1-based, defaults to the first and a change refetches only the chosen parent", async () => {
  const calls = [];
  const parents = [hex(11), hex(12), hex(13)];
  const ctl = make({ gitCommit: async (a, r, p, c, par) => { calls.push(par); return answer(merge, parents, par); } });
  await ctl.open("backend:orion", "app", { commit: merge, parents });
  assert.deepEqual(calls, [1]);
  const v = gc.view(ctl.state, undefined, { now: NOW });
  assert.deepEqual(v.parents.map((p) => [p.index, p.short, p.checked]), [[1, hex(11).slice(0, 7), true], [2, hex(12).slice(0, 7), false], [3, hex(13).slice(0, 7), false]]);
  await ctl.setParent(3);
  assert.deepEqual(calls, [1, 3]);
  assert.equal(ctl.state.parent, 3);
  await ctl.setParent(3);
  assert.deepEqual(calls, [1, 3], "choosing the one shown reads nothing");
  assert.equal(await ctl.setParent(4), null, "an index beyond the list is never sent");
  assert.equal(await ctl.setParent(0), null);
  assert.deepEqual(calls, [1, 3]);
});

test("a one-parent commit has no parent selector", async () => {
  const ctl = make({ gitCommit: async () => answer(single, [hex(9)], 1) });
  await ctl.open("backend:orion", "app", { commit: single, parents: [hex(9)] });
  assert.equal(gc.view(ctl.state, undefined, { now: NOW }).parents.length, 0);
  assert.equal(await ctl.setParent(2), null);
});

test("an answer that does not echo the requested commit or parent is refused", async () => {
  const ctl = make({ gitCommit: async () => answer(hex(77), [hex(9)], 1) });
  await ctl.open("backend:orion", "app", { commit: single, parents: [hex(9)] });
  assert.equal(ctl.state.status, "error");
  assert.equal(ctl.state.data, null);
  const bad = make({ gitCommit: async () => answer(merge, [hex(11), hex(12)], 1) });
  await bad.open("backend:orion", "app", { commit: merge, parents: [hex(11), hex(12)] });
  assert.equal(bad.state.status, "ready");
  await bad.setParent(2);
  assert.equal(bad.state.status, "error", "the answer names parent 1 although 2 was asked");
});

test("late answers are dropped: closed, another commit, another parent, another agent", async () => {
  const d1 = deferred(), d2 = deferred();
  let n = 0;
  const parents = [hex(11), hex(12)];
  const ctl = make({ gitCommit: (a, r, p, c, par) => { n++; return n === 1 ? d1.promise : n === 2 ? d2.promise : Promise.resolve(answer(c, parents, par)); } });
  const first = ctl.open("backend:orion", "app", { commit: merge, parents });
  ctl.close();
  d1.resolve(answer(merge, parents, 1));
  await first;
  assert.equal(ctl.state.status, "idle");
  assert.equal(ctl.state.data, null);
  const second = ctl.open("backend:orion", "app", { commit: merge, parents });
  ctl.reset("other_agent");
  d2.resolve(answer(merge, parents, 1));
  await second;
  assert.equal(ctl.state.status, "idle");
  assert.equal(ctl.state.agent, "other_agent");
  const slow = deferred(); let k = 0;
  const c2 = make({ gitCommit: (a, r, p, c, par) => (++k === 1 ? slow.promise : Promise.resolve(answer(merge, parents, par, [file("only-p2.txt")]))) });
  const p1 = c2.open("backend:orion", "app", { commit: merge, parents });
  await c2.setParent(2);
  slow.resolve(answer(merge, parents, 1, [file("only-p1.txt")]));
  await p1;
  assert.equal(c2.state.parent, 2);
  assert.equal(c2.state.data.files[0].path, "only-p2.txt");
  const s3 = deferred(); let j = 0;
  const c3 = make({ gitCommit: (a, r, p, c) => (++j === 1 ? s3.promise : Promise.resolve(answer(c, [hex(9)], 1, [file("new.txt")]))) });
  const o1 = c3.open("backend:orion", "app", { commit: single, parents: [hex(9)] });
  await c3.open("backend:orion", "app", { commit: hex(30), parents: [hex(9)] });
  s3.resolve(answer(single, [hex(9)], 1, [file("old.txt")]));
  await o1;
  assert.equal(c3.state.commit, hex(30));
  assert.equal(c3.state.data.files[0].path, "new.txt");
});

test("another commit never shows the files of the previous one while it loads", async () => {
  const slow = deferred(); let n = 0;
  const ctl = make({ gitCommit: () => (++n === 1 ? Promise.resolve(answer(single, [hex(9)], 1)) : slow.promise) });
  await ctl.open("backend:orion", "app", { commit: single, parents: [hex(9)] });
  const next = ctl.open("backend:orion", "app", { commit: hex(30), parents: [hex(9)] });
  const v = gc.view(ctl.state, undefined, { now: NOW });
  assert.equal(v.files.length, 0);
  assert.equal(v.status, "loading");
  slow.resolve(answer(hex(30), [hex(9)], 1));
  await next;
});

test("errors are translated and never show the server text; retry reads the same commit and parent again", async () => {
  const t = (s) => `T:${s}`;
  const calls = [];
  const ctl = make({ gitCommit: async (...a) => { calls.push(a); if (calls.length === 1) throw fail(404, "commit_not_found", "commit_not_found"); return answer(single, [hex(9)], 1); } }, t);
  await ctl.open("backend:orion", "app", { commit: single, parents: [hex(9)] });
  assert.equal(ctl.state.status, "error");
  assert.match(ctl.state.error.message, /^T:/);
  assert.equal(/commit_not_found/.test(ctl.state.error.message), false);
  await ctl.retry();
  assert.deepEqual(calls[1], calls[0]);
  assert.equal(ctl.state.status, "ready");
  for (const code of ["invalid_commit", "invalid_parent", "commit_too_large", "compare_too_large", "commit_unreadable", "unborn_head", "shallow_unsupported", "partial_clone_unsupported"]) {
    const c = make({ gitCommit: async () => { throw fail(code === "commit_too_large" ? 413 : 400, code, code); } }, t);
    await c.open("backend:orion", "app", { commit: single, parents: [hex(9)] });
    assert.equal(c.state.status, "error", code);
    assert.ok(!c.state.error.message.includes(code), code);
    assert.ok(c.state.error.message.startsWith("T:"), `${code}: ${c.state.error.message}`);
  }
});

test("view: totals come from the answer, partial and empty are said, files sort by path and zero sides are hidden with their slots", async () => {
  const ctl = make({ gitCommit: async () => answer(single, [hex(9)], 1, [file("z.txt"), file("a/b.txt", { additions: 0, deletions: 4 })], { partial: true }) });
  await ctl.open("backend:orion", "app", { commit: single, parents: [hex(9)] });
  const v = gc.view(ctl.state, undefined, { now: NOW });
  assert.deepEqual(v.totals, { files: 2, additions: 3, deletions: 4 });
  assert.equal(v.partial, true);
  assert.deepEqual(v.files.map((f) => f.entry.path), ["a/b.txt", "z.txt"]);
  assert.equal(v.files[0].add, "");
  assert.equal(v.files[0].del, "\u22124");
  assert.equal(v.short, hex(10).slice(0, 7));
  assert.equal(v.subject, "Tune the export");
  assert.equal(v.author, "Example Author");
  assert.equal(v.dateText, "2026-12-25 11:00 UTC");
  assert.equal(v.mode, "list");
  const e = make({ gitCommit: async () => answer(single, [hex(9)], 1, []) });
  await e.open("backend:orion", "app", { commit: single, parents: [hex(9)] });
  const ev = gc.view(e.state, undefined, { now: NOW });
  assert.equal(ev.empty, true);
  assert.match(ev.emptyText, /no file changes/i);
  const bin = make({ gitCommit: async () => answer(single, [hex(9)], 1, [file("i.png", { binary: true, additions: null, deletions: null })]) });
  await bin.open("backend:orion", "app", { commit: single, parents: [hex(9)] });
  assert.equal(gc.view(bin.state).files[0].meta.word, "binary");
});

test("tree view reuses the changed-paths tree with folding per commit and parent", async () => {
  const parents = [hex(11), hex(12)];
  const ctl = make({ gitCommit: async (a, r, p, c, par) => answer(merge, parents, par, [file("src/a/x.js"), file("src/a/y.js"), file("README.md")]) });
  await ctl.open("backend:orion", "app", { commit: merge, parents });
  ctl.setView("tree");
  let v = gc.view(ctl.state);
  assert.equal(v.mode, "tree");
  assert.deepEqual(v.rows.map((r) => [r.type, r.name]), [["dir", "src/a"], ["file", "x.js"], ["file", "y.js"], ["file", "README.md"]]);
  ctl.toggleFolder("src/a");
  v = gc.view(ctl.state);
  assert.deepEqual(v.rows.map((r) => r.name), ["src/a", "README.md"]);
  await ctl.setParent(2);
  v = gc.view(ctl.state);
  assert.equal(v.rows.length, 4, "folding is kept per parent: parent 2 starts unfolded");
  await ctl.setParent(1);
  assert.equal(gc.view(ctl.state).rows.length, 2, "and parent 1 keeps its folding");
});

test("hostile subject, author, path and ids stay text", async () => {
  const ctl = make({ gitCommit: async () => { const a = answer(single, [hex(9)], 1, [file("<img src=x onerror=alert(1)>.txt")]); a.commit.subject = "<b>bold</b>"; a.commit.author = "<script>x</script>"; return a; } });
  await ctl.open("backend:orion", "app", { commit: single, parents: [hex(9)] });
  const out = gcv.draw(helpers, gc.view(ctl.state, undefined, { now: NOW }), noop);
  assert.equal(out.all((n) => ["img", "b", "script"].includes(n.tag)).length, 0);
  assert.match(out.textContent, /<b>bold<\/b>/);
});

// ------------------------------------------------------------------------------------------------ drawing (fake DOM)
class Node {
  constructor(tag, cls) { this.tag = tag; this.className = cls || ""; this.children = []; this.attrs = {}; this.dataset = {}; this.style = {}; this.text = ""; this.handlers = {}; }
  set textContent(v) { this.text = String(v); }
  get textContent() { return this.text + this.children.map((c) => c.textContent).join(""); }
  append(...k) { this.children.push(...k.filter((c) => c != null).map((c) => { if (typeof c === "string") { const n = new Node("#text"); n.textContent = c; return n; } return c; })); }
  setAttribute(k, v) { this.attrs[k] = String(v); }
  addEventListener(n, f) { this.handlers[n] = f; }
  walk(fn) { fn(this); this.children.forEach((c) => c.walk(fn)); }
  all(test) { const out = []; this.walk((n) => test(n) && out.push(n)); return out; }
  set innerHTML(_) { throw new Error("innerHTML must not be used"); }
}
const helpers = { el: (tag, cls, text) => { const n = new Node(tag, cls); if (text != null) n.textContent = text; return n; }, icon: (name) => { const n = new Node("span", "fp-icon"); n.dataset.icon = name; return n; }, t: (s, v) => String(s).replace(/\{(\w+)\}/g, (_, k) => v?.[k] ?? "") };
const noop = { back() {}, copy() {}, setParent() {}, setView() {}, toggleFolder() {}, foldAll() {}, retry() {} };
async function drawn(client, { on = {}, open = { commit: single, parents: [hex(9)] }, steps = [], extra = {} } = {}) {
  const ctl = make(client);
  await ctl.open("backend:orion", "app", open);
  for (const s of steps) await s(ctl);
  return gcv.draw(helpers, gc.view(ctl.state, undefined, { now: NOW, ...extra }), { ...noop, ...on });
}
const std = { gitCommit: async () => answer(single, [hex(9)], 1) };

test("the detail has a back button, the short id, a copy button, the subject, author, date and the totals", async () => {
  const calls = [];
  const out = await drawn(std, { on: { back: () => calls.push("back"), copy: () => calls.push("copy") } });
  const back = out.all((n) => n.tag === "button" && n.dataset.gp === "commit:back")[0];
  assert.ok(back && back.attrs["aria-label"]);
  back.handlers.click();
  const copy = out.all((n) => n.tag === "button" && n.dataset.gp === "commit:copy")[0];
  assert.ok(copy);
  copy.handlers.click();
  assert.deepEqual(calls, ["back", "copy"]);
  assert.ok(out.textContent.includes(hex(10).slice(0, 7)));
  assert.equal(out.textContent.includes(hex(10)), false, "the full id is not shown unless copying failed");
  assert.match(out.textContent, /Tune the export/);
  assert.match(out.textContent, /Example Author/);
  assert.match(out.textContent, /2026-12-25 11:00 UTC/);
  assert.match(out.textContent, /2 files/);
});

test("when copying is not possible the full id is shown as selectable text, and a copied note is announced politely", async () => {
  const failed = await drawn(std, { extra: { copy: "failed" } });
  assert.ok(failed.textContent.includes(hex(10)));
  assert.equal(failed.all((n) => n.className.includes("fp-cfull"))[0].attrs.tabindex, "0");
  const done = await drawn(std, { extra: { copy: "done" } });
  const live = done.all((n) => n.attrs["aria-live"] === "polite");
  assert.equal(live.length, 1);
  assert.match(live[0].textContent, /Copied/);
});

test("a merge shows a labelled parent selector of pressed buttons that call back with the 1-based index; others show none", async () => {
  const calls = [];
  const parents = [hex(11), hex(12)];
  const out = await drawn({ gitCommit: async (a, r, p, c, par) => answer(merge, parents, par) }, { open: { commit: merge, parents }, on: { setParent: (i) => calls.push(i) } });
  const group = out.all((n) => n.tag === "div" && n.attrs.role === "group" && /parent/i.test(n.attrs["aria-label"] || ""))[0];
  assert.ok(group);
  const buttons = group.all((n) => n.tag === "button");
  assert.deepEqual(buttons.map((b) => b.attrs["aria-pressed"]), ["true", "false"]);
  assert.deepEqual(buttons.map((b) => b.dataset.gp), ["parent:1", "parent:2"]);
  buttons[1].handlers.click();
  assert.deepEqual(calls, [2]);
  assert.match(buttons[0].textContent, /^1/);
  const plain = await drawn(std);
  assert.equal(plain.all((n) => n.attrs.role === "group" && /parent/i.test(n.attrs["aria-label"] || "")).length, 0);
});

test("while another parent loads the parent choice stays drawn with the same keys, so the keyboard focus survives the redraw", async () => {
  const parents = [hex(11), hex(12)];
  const slow = deferred(); let n = 0;
  const ctl = make({ gitCommit: (a, r, p, c, par) => (++n === 1 ? Promise.resolve(answer(merge, parents, par)) : slow.promise) });
  await ctl.open("backend:orion", "app", { commit: merge, parents });
  ctl.setParent(2);
  const out = gcv.draw(helpers, gc.view(ctl.state), noop);
  assert.ok(out.all((n) => n.attrs.role === "status").length >= 1);
  const buttons = out.all((n) => n.tag === "button" && /^parent:/.test(n.dataset.gp || ""));
  assert.deepEqual(buttons.map((b) => [b.dataset.gp, b.attrs["aria-pressed"]]), [["parent:1", "false"], ["parent:2", "true"]]);
  assert.equal(out.all((n) => n.className.includes("fp-chrow-dif")).length, 0, "no file of the other parent is shown");
});

test("files use the same four tracks as the branch comparison: name, +, - and status, with empty slots kept", async () => {
  const out = await drawn(std);
  const rows = out.all((n) => n.className.includes("fp-chrow-dif"));
  assert.equal(rows.length, 2);
  for (const r of rows) {
    const cells = r.children.map((c) => c.className);
    assert.equal(cells.length, 4, cells.join("|"));
    assert.ok(cells[1].includes("fp-chcell-add") && cells[2].includes("fp-chcell-del") && cells[3].includes("fp-chcell-st"));
  }
  assert.equal(rows[0].children[2].textContent, "\u22122");
  assert.equal(rows[0].children[1].textContent, "");
  assert.equal(rows[1].children[1].textContent, "+3");
  assert.equal(rows[1].children[2].textContent, "");
});

test("a tree view draws folders as buttons with a count and the same file tracks", async () => {
  const calls = [];
  const out = await drawn({ gitCommit: async () => answer(single, [hex(9)], 1, [file("src/a.js"), file("src/b.js")]) }, { steps: [(c) => c.setView("tree")], on: { toggleFolder: (p) => calls.push(p) } });
  const fold = out.all((n) => n.tag === "button" && n.className.includes("fp-chfold"))[0];
  assert.equal(fold.dataset.gp, "fold:src");
  fold.handlers.click();
  assert.deepEqual(calls, ["src"]);
  assert.equal(out.all((n) => n.className.includes("fp-chrow-dif")).length, 2);
  assert.equal(out.all((n) => n.attrs.role === "tree").length, 1);
});

test("loading, error with retry, partial, empty, root and the no-patches footer say only what is known", async () => {
  const slow = deferred();
  const ctl = make({ gitCommit: () => slow.promise });
  ctl.open("backend:orion", "app", { commit: single, parents: [hex(9)] });
  const loading = gcv.draw(helpers, gc.view(ctl.state), noop);
  assert.ok(loading.all((n) => n.attrs.role === "status").length >= 1);
  assert.equal(loading.all((n) => n.dataset.gp === "commit:back").length, 1, "back stays available while loading");
  const retries = [];
  const bad = make({ gitCommit: async () => { throw fail(502, "commit_unreadable", "commit_unreadable"); } });
  await bad.open("backend:orion", "app", { commit: single, parents: [hex(9)] });
  const err = gcv.draw(helpers, gc.view(bad.state), { ...noop, retry: () => retries.push(1) });
  assert.equal(err.all((n) => n.attrs.role === "alert").length, 1);
  err.all((n) => n.dataset.gp === "commit:retry")[0].handlers.click();
  assert.equal(retries.length, 1);
  const part = await drawn({ gitCommit: async () => answer(single, [hex(9)], 1, [file("a")], { partial: true }) });
  assert.match(part.textContent, /Partial list/);
  const empty = await drawn({ gitCommit: async () => answer(single, [hex(9)], 1, []) });
  assert.match(empty.textContent, /no file changes/i);
  const rootc = await drawn({ gitCommit: async () => answer(root, [], null) }, { open: { commit: root, parents: [] } });
  assert.match(rootc.textContent, /empty tree/);
  assert.match(rootc.textContent, /Root commit/);
  assert.match(rootc.textContent, /Patches are not shown yet/);
});

// ------------------------------------------------------------------------------------------------ history rows as buttons
const hpage = (n) => ({ root: "backend:orion", path: "app", head: { commit: hex(900) }, tip: hex(900), skip: 0, count: 50, more: false, next_skip: null,
  commits: Array.from({ length: n }, (_, i) => ({ commit: hex(i + 1), parents: i === 1 ? [hex(1), hex(50)] : i ? [hex(i)] : [], author: "Example Author", time: NOW - 3600, subject: `change ${i + 1}` })) });
async function history(on = {}) {
  const ctl = gh.createGitHistory({ client: { gitHistory: async () => hpage(3) } });
  ctl.reset("example_agent");
  await ctl.open("backend:orion", "app");
  return ghv.draw(helpers, gh.view(ctl.state, undefined, { now: NOW }), { loadMore() {}, restart() {}, openCommit() {}, ...on });
}

test("every history row is a button with an accessible name, a stable key and a callback with the full id and its parents", async () => {
  const calls = [];
  const out = await history({ openCommit: (row) => calls.push([row.id, row.parents]) });
  const items = out.all((n) => n.tag === "li" && n.className.includes("fp-hrow"));
  assert.equal(items.length, 3);
  for (const li of items) {
    const buttons = li.all((n) => n.tag === "button");
    assert.equal(buttons.length, 1);
    assert.ok(buttons[0].attrs["aria-label"]);
    assert.match(buttons[0].dataset.gp, /^commit:[0-9a-f]{40}$/);
    assert.equal(buttons[0].type, "button");
  }
  const b = items[1].all((n) => n.tag === "button")[0];
  assert.match(b.attrs["aria-label"], /merge commit/);
  b.handlers.click();
  assert.deepEqual(calls, [[hex(2), [hex(1), hex(50)]]]);
  assert.equal(items[1].all((n) => n.className.includes("fp-hdot-merge")).length, 1);
});

// ------------------------------------------------------------------------------------------------ wiring, sources, CSS, i18n
test("the sources use no markup injection and no timers", () => {
  for (const f of ["gitcommit.js", "gitcommitview.js"]) {
    const src = fs.readFileSync(path.join(STATIC, f), "utf8");
    assert.equal(/innerHTML|insertAdjacentHTML|setInterval|setTimeout/.test(src), false, f);
  }
});

test("the files client has gitCommit; the panel wires it in modules, not in app.js, and loads the scripts before filepanel.js", () => {
  const src = fs.readFileSync(path.join(STATIC, "filepanel.js"), "utf8");
  assert.match(src, /gitCommit: \(agent, rootId, path, commit, parent, \{ history_branch, history_tip \} = \{\}\) => request\("git\/commit", \{ agent, root: rootId, path, commit, parent, history_branch, history_tip \}\)/);
  assert.match(src, /GitCommit\.createGitCommit/);
  assert.match(src, /GitCommitView\.draw/);
  assert.equal(/git\/commit|GitCommit/.test(fs.readFileSync(path.join(STATIC, "app.js"), "utf8")), false);
  const sw = fs.readFileSync(path.join(STATIC, "..", "sw.js"), "utf8");
  const html = fs.readFileSync(path.join(STATIC, "index.html"), "utf8");
  for (const f of ["gitcommit.js", "gitcommitview.js"]) {
    assert.ok(sw.includes(`/static/${f}`), `${f} in the service worker`);
    assert.ok(html.includes(`/static/${f}`), `${f} in index.html`);
    assert.ok(html.indexOf(f) < html.indexOf("filepanel.js"));
  }
});

test("opening a commit keeps the loaded history, restores scroll and focus on Back or Esc, and never refetches the history", () => {
  const src = fs.readFileSync(path.join(STATIC, "filepanel.js"), "utf8");
  const a = src.indexOf("function openCommit(");
  assert.ok(a > 0, "openCommit exists");
  const body = src.slice(a, src.indexOf("function gitSection()"));
  assert.match(body, /scrollTop/);
  assert.match(body, /commit:\$\{/);
  assert.match(body, /Escape/);
  assert.equal(/gitHistory\.(open|restart|loadMore)\(/.test(body), false, "going back never reads the history");
  const show = src.slice(src.indexOf("function showSection(id)"), src.indexOf("function gitSection()"));
  assert.match(show, /gitCommit\?\.close\(\)/);
  assert.match(src, /gitCommit\?\.reset\(agent\)/);
});

test("the commit CSS: Geist Mono with normal tracking for ids, a focus ring on rows, no hover on a plain row", () => {
  const css = fs.readFileSync(path.join(STATIC, "filepanel.css"), "utf8");
  assert.match(css, /\.fp-hrowbtn[^{]*\{[^}]*width:\s*100%/);
  assert.match(css, /\.fp-hrowbtn:focus-visible/);
  assert.match(css, /\.fp-cid[^{]*\{[^}]*font-family:\s*var\(--mono\)[^}]*letter-spacing:\s*normal/);
  assert.match(css, /\.fp-cdetail\b/);
  assert.doesNotMatch(css, /\.fp-hrow:hover/);
});

test("the commit detail gets the same grid track sizes as Changes (the variables are not scoped to .fp-changes only)", () => {
  const css = fs.readFileSync(path.join(STATIC, "filepanel.css"), "utf8");
  for (const v of ["--ch-g", "--ch-gap", "--ch-n"]) {
    const rule = css.split("\n").find((l) => l.includes(`${v}:`) && /^\.fp-changes/.test(l));
    assert.ok(rule, `${v} defined`);
    assert.match(rule.split("{")[0], /\.fp-cdetail/, `${v} also applies to the commit detail`);
  }
});

// Spanish dictionary read from i18n.py, so the test sees what the panel really shows
const spanish = () => {
  const i18n = fs.readFileSync(path.join(__dirname, "..", "..", "..", "src", "utils", "i18n.py"), "utf8");
  const map = new Map([...i18n.matchAll(/^\s+"((?:[^"\\]|\\.)*)": "((?:[^"\\]|\\.)*)",?$/gm)].map((m) => [m[1], m[2]]));
  return (text, v) => String(map.get(text) ?? text).replace(/\{(\w+)\}/g, (_, k) => v?.[k] ?? "");
};
test("the file total says 1 file / 1 archivo, and 0 or many in the plural, in the commit detail and in the branch comparison", async () => {
  const es = spanish();
  const cases = [[0, "0 files", "0 archivos"], [1, "1 file", "1 archivo"], [2, "2 files", "2 archivos"], [11, "11 files", "11 archivos"]];
  for (const [n, en, sp] of cases) {
    const files = Array.from({ length: n }, (_, i) => file(`f${i}.txt`));
    const ctl = make({ gitCommit: async () => answer(single, [hex(9)], 1, files) });
    await ctl.open("backend:orion", "app", { commit: single, parents: [hex(9)] });
    for (const [t, want] of [[helpers.t, en], [es, sp]]) {
      const out = gcv.draw({ ...helpers, t }, gc.view(ctl.state, t, { now: NOW }), noop);
      const spans = out.all((x) => x.className.includes("fp-ctotals"))[0].children.map((c) => c.textContent);
      assert.ok(spans.includes(want), `${want}: ${spans.join("|")}`);
    }
  }
  const gcgv = require(path.join(STATIC, "gitchangesview.js"));
  const gch = require(path.join(STATIC, "gitchanges.js"));
  for (const [n, en, sp] of cases) {
    const ctl = gch.createGitChanges({ client: { gitStatus: async () => ({ entries: [], head: {} }), gitCompare: async () => ({ reference: { name: "main" }, merge_base: hex(5), files: Array.from({ length: n }, (_, i) => file(`f${i}.txt`)), totals: { files: n, additions: 0, deletions: 0 } }) } });
    ctl.reset("example_agent");
    await ctl.load("backend:orion", "app");
    await ctl.setMode("compare");
    for (const [t, want] of [[helpers.t, en], [es, sp]]) {
      const out = gcgv.draw({ ...helpers, t }, gch.view(ctl.state, t, { branches: [] }), { setMode() {}, setView() {}, foldAll() {} });
      assert.ok(out.all((x) => x.tag === "span" && x.text === want).length === 1, `${want}`);
    }
  }
});

test("every interface string of the commit files has a Spanish translation", () => {
  const i18n = fs.readFileSync(path.join(__dirname, "..", "..", "..", "src", "utils", "i18n.py"), "utf8");
  const keys = new Set();
  for (const f of ["gitcommit.js", "gitcommitview.js", "githistoryview.js", "gitprojects.js"]) {
    const src = fs.readFileSync(path.join(STATIC, f), "utf8");
    for (const m of src.matchAll(/\bt\("((?:[^"\\]|\\.)*)"/g)) keys.add(m[1]);
    for (const m of src.matchAll(/\["[a-z_]+",\s*"((?:[^"\\]|\\.)*)"\]/g)) keys.add(m[1]);
  }
  assert.ok(keys.size > 30);
  for (const key of keys) assert.ok(i18n.includes(`"${key}": "`), `missing Spanish for: ${key}`);
});

// ---- file rows of the commit detail open as diff tabs
const gdt = require(path.join(STATIC, "gitdifftab.js"));
const copener = (calls) => ({ canOpenCompare: (f) => Boolean(gdt.commitPlan(f, { commit: single, parent: 1 })), openCompare: (f, ev) => calls.push(["open", f.path, ev?.detail]), keepCompare: (f) => calls.push(["keep", f.path]) });

test("commit file rows: supported files are buttons (list and tree), others plain; click previews, double click keeps", async () => {
  for (const view of ["list", "tree"]) {
    const calls = [];
    const files = [file("src/a.js"), file("n.js", { status: "renamed", old_path: "o.js" }), file("t.js", { status: "typechange" }), file("sub", { submodule: true })];
    const out = await drawn({ gitCommit: async () => answer(single, [hex(9)], 1, files) }, { on: copener(calls), steps: [(c) => c.setView(view)] });
    const rows = out.all((n) => n.className.split(" ").includes("fp-chrow") && !n.className.includes("fp-chfold"));
    const by = (p) => rows.find((r) => r.attrs["aria-label"].startsWith(p));
    assert.equal(by("src/a.js").tag, "button", view);
    assert.equal(by("n.js").tag, "button", view);
    for (const p of ["t.js", "sub"]) { assert.notEqual(by(p).tag, "button"); assert.equal(by(p).handlers.click, undefined); }
    by("src/a.js").handlers.click({ detail: 1 });
    by("src/a.js").handlers.dblclick({});
    assert.deepEqual(calls, [["open", "src/a.js", 1], ["keep", "src/a.js"]], view);
  }
});

test("without handlers the commit file rows stay plain", async () => {
  const out = await drawn(std);
  assert.equal(out.all((n) => n.tag === "button" && n.className.includes("fp-chopen")).length, 0);
});

// ---- revalidation: a kept answer is shown only after the server said 304 to its validator
function conditional(script) {
  const calls = [];
  const client = { gitCommitConditional: async (agent, rootId, p, commit, parent, opts = {}) => { calls.push({ commit, parent, validator: opts.validator || null }); return script(calls.length, calls[calls.length - 1]); } };
  return { client, calls };
}
const full = (data, validator) => ({ notModified: false, data, validator });
const same = (validator) => ({ notModified: true, data: null, validator });
const hist = (c, parents) => ({ commit: c, parents });

test("a repeat open sends the validator and shows the kept answer only after a 304", async () => {
  const d = deferred();
  const { client, calls } = conditional((n) => (n === 1 ? full(answer(single, [hex(9)], 1), 'W/"gc1-a"') : d.promise));
  const ctl = make(client);
  await ctl.open("backend:orion", "app", hist(single, [hex(9)]));
  assert.equal(ctl.state.status, "ready");
  const pending = ctl.open("backend:orion", "app", hist(single, [hex(9)]));
  assert.equal(ctl.state.status, "loading");
  assert.equal(ctl.state.data, null, "nothing stale is shown while the read runs");
  d.resolve(same('W/"gc1-a"'));
  await pending;
  assert.equal(ctl.state.status, "ready");
  assert.equal(ctl.state.data.commit.commit, single);
  assert.deepEqual(calls.map((c) => c.validator), [null, 'W/"gc1-a"']);
});

test("a changed answer replaces the kept one and its validator", async () => {
  const { client, calls } = conditional((n) => (n === 1 ? full(answer(single, [hex(9)], 1), 'W/"gc1-a"') : n === 2 ? full(answer(single, [hex(9)], 1, [file("new.txt")]), 'W/"gc1-b"') : same('W/"gc1-b"')));
  const ctl = make(client);
  for (let i = 0; i < 3; i++) await ctl.open("backend:orion", "app", hist(single, [hex(9)]));
  assert.deepEqual(calls.map((c) => c.validator), [null, 'W/"gc1-a"', 'W/"gc1-b"']);
  assert.deepEqual(ctl.state.data.files.map((f) => f.path), ["new.txt"]);
});

test("the validator is scoped to the parent, the commit and the project", async () => {
  const parents = [hex(11), hex(12)];
  const { client, calls } = conditional((n, c) => full(answer(c.commit, c.commit === merge ? parents : [hex(9)], c.parent), `W/"gc1-${n}"`));
  const ctl = make(client);
  await ctl.open("backend:orion", "app", hist(merge, parents));
  await ctl.setParent(2);
  await ctl.open("backend:orion", "app", hist(single, [hex(9)]));
  await ctl.open("backend:orion", "other", hist(single, [hex(9)]));
  assert.deepEqual(calls.map((c) => c.validator), [null, null, null, null]);
  await ctl.open("backend:orion", "other", hist(single, [hex(9)]));
  assert.equal(calls[4].validator, 'W/"gc1-4"');
});

test("an error drops every kept answer, a 304 without a sent validator is refused", async () => {
  const { client, calls } = conditional((n) => (n === 1 ? full(answer(single, [hex(9)], 1), 'W/"gc1-a"') : n === 2 ? Promise.reject(fail(403, "approval_required", "approval_required")) : n === 3 ? same("x") : full(answer(single, [hex(9)], 1), 'W/"gc1-c"')));
  const ctl = make(client);
  await ctl.open("backend:orion", "app", hist(single, [hex(9)]));
  await ctl.open("backend:orion", "app", hist(single, [hex(9)]));
  assert.equal(ctl.state.status, "error");
  assert.equal(ctl.state.data, null);
  await ctl.open("backend:orion", "app", hist(single, [hex(9)]));
  assert.equal(calls[2].validator, null, "nothing kept after the error");
  assert.equal(ctl.state.status, "error", "a 304 nobody asked for is not an answer");
});

test("another agent, a move to another project and dispose forget the kept answers", async () => {
  const { client, calls } = conditional((n) => full(answer(single, [hex(9)], 1), `W/"gc1-${n}"`));
  const ctl = make(client);
  await ctl.open("backend:orion", "app", hist(single, [hex(9)]));
  ctl.reset("another_agent");
  await ctl.open("backend:orion", "app", hist(single, [hex(9)]));
  assert.equal(calls[1].validator, null);
  ctl.dispose();
  await ctl.open("backend:orion", "app", hist(single, [hex(9)]));
  assert.equal(calls[2].validator, null);
  await ctl.open("backend:orion", "app2", hist(single, [hex(9)]));
  await ctl.open("backend:orion", "app", hist(single, [hex(9)]));
  assert.equal(calls[4].validator, null, "the other project cleared the first");
});

test("the kept answers are bounded and the oldest goes first", async () => {
  const { client, calls } = conditional((n, c) => full(answer(c.commit, [hex(9)], 1), `W/"gc1-${n}"`));
  const ctl = make(client);
  for (let i = 100; i < 110; i++) await ctl.open("backend:orion", "app", hist(hex(i), [hex(9)]));
  await ctl.open("backend:orion", "app", hist(hex(100), [hex(9)]));
  await ctl.open("backend:orion", "app", hist(hex(109), [hex(9)]));
  assert.equal(calls[10].validator, null, "the oldest was dropped");
  assert.notEqual(calls[11].validator, null, "the newest is still kept");
});

test("a late 304 of a read the person left is dropped", async () => {
  const d = deferred();
  const { client } = conditional((n) => (n === 1 ? full(answer(single, [hex(9)], 1), 'W/"gc1-a"') : d.promise));
  const ctl = make(client);
  await ctl.open("backend:orion", "app", hist(single, [hex(9)]));
  const pending = ctl.open("backend:orion", "app", hist(single, [hex(9)]));
  ctl.close();
  d.resolve(same('W/"gc1-a"'));
  await pending;
  assert.equal(ctl.state.status, "idle");
  assert.equal(ctl.state.data, null);
});

test("the files client sends If-None-Match and reads a 304 without a body", async () => {
  const fp = require(path.join(STATIC, "filepanel.js"));
  const seen = [];
  const fetchFn = async (url, init) => { seen.push({ url, headers: init.headers || {} }); return init.headers?.["If-None-Match"] ? { ok: false, status: 304, headers: new Map([["ETag", 'W/"gc1-a"']]), json: async () => { throw new Error("no body"); } } : { ok: true, status: 200, headers: new Map([["ETag", 'W/"gc1-a"']]), json: async () => ({ ok: 1 }) }; };
  const client = (fp.createFilesClient || fp.createClient)({ fetchFn });
  const first = await client.gitCommitConditional("example_agent", "backend:orion", "app", single, 1);
  assert.deepEqual([first.notModified, first.validator, first.data], [false, 'W/"gc1-a"', { ok: 1 }]);
  const again = await client.gitCommitConditional("example_agent", "backend:orion", "app", single, 1, { validator: 'W/"gc1-a"' });
  assert.deepEqual([again.notModified, again.validator, again.data], [true, 'W/"gc1-a"', null]);
  assert.ok(seen[1].url.includes("git/commit") && !("If-None-Match" in seen[0].headers));
});

// ---- review fixes
test("a fresh 200 without a validator never inherits the previous one", async () => {
  const { client, calls } = conditional((n) => (n === 1 ? full(answer(single, [hex(9)], 1), 'W/"gc1-a"') : n === 2 ? full(answer(single, [hex(9)], 1, [file("n.txt")]), null) : same('W/"gc1-a"')));
  const ctl = make(client);
  await ctl.open("backend:orion", "app", hist(single, [hex(9)]));
  await ctl.open("backend:orion", "app", hist(single, [hex(9)]));
  await ctl.open("backend:orion", "app", hist(single, [hex(9)]));
  assert.deepEqual(calls.map((c) => c.validator), [null, 'W/"gc1-a"', null], "after a 200 with no tag nothing is kept");
  assert.equal(ctl.state.status, "error", "the 304 nobody asked for is refused, the old answer is not shown");
});

test("a 304 without an ETag header falls back to the validator that was sent", async () => {
  const { client } = conditional((n) => (n === 1 ? full(answer(single, [hex(9)], 1), 'W/"gc1-a"') : same(null)));
  const ctl = make(client);
  await ctl.open("backend:orion", "app", hist(single, [hex(9)]));
  await ctl.open("backend:orion", "app", hist(single, [hex(9)]));
  assert.equal(ctl.state.status, "ready");
  const { client: c2, calls } = conditional((n) => (n === 1 ? full(answer(single, [hex(9)], 1), 'W/"gc1-a"') : same(null)));
  const k = make(c2);
  for (let i = 0; i < 3; i++) await k.open("backend:orion", "app", hist(single, [hex(9)]));
  assert.equal(calls[2].validator, 'W/"gc1-a"');
});

test("close then another project then back does not reuse the first project's answers", async () => {
  const { client, calls } = conditional((n) => full(answer(single, [hex(9)], 1), `W/"gc1-${n}"`));
  const ctl = make(client);
  await ctl.open("backend:orion", "app", hist(single, [hex(9)]));
  ctl.close();
  await ctl.open("backend:orion", "other", hist(single, [hex(9)]));
  ctl.close();
  await ctl.open("backend:orion", "app", hist(single, [hex(9)]));
  assert.equal(calls[2].validator, null, "the project switch cleared the cache even through close()");
});

test("close then the same project keeps the answers", async () => {
  const { client, calls } = conditional((n) => (n === 1 ? full(answer(single, [hex(9)], 1), 'W/"gc1-a"') : same('W/"gc1-a"')));
  const ctl = make(client);
  await ctl.open("backend:orion", "app", hist(single, [hex(9)]));
  ctl.close();
  await ctl.open("backend:orion", "app", hist(single, [hex(9)]));
  assert.equal(calls[1].validator, 'W/"gc1-a"');
  assert.equal(ctl.state.status, "ready");
});

function clientWith(fetchFn, confirm = async () => true) {
  const fp = require(path.join(STATIC, "filepanel.js"));
  return fp.createFilesClient({ fetchFn, confirm });
}
const resp = (status, headers = {}, body = {}) => ({ ok: status >= 200 && status < 300, status, headers: { get: (k) => headers[k] ?? null }, json: async () => body });

test("an explicit commit read asks for the approval and retries once, without the old validator", async () => {
  const seen = [];
  let granted = false, prompts = 0;
  const fetchFn = async (url, init = {}) => {
    seen.push({ url, inm: init.headers?.["If-None-Match"] || null });
    if (url.includes("/grant")) { granted = true; return resp(200); }
    if (!granted) return resp(403, {}, { error: "approval_required", backend: "orion" });
    return resp(200, { ETag: 'W/"gc1-z"' }, { ok: 1 });
  };
  const client = clientWith(fetchFn, async () => { prompts++; return true; });
  const got = await client.gitCommitConditional("example_agent", "backend:orion", "app", single, 1, { validator: 'W/"gc1-old"' });
  assert.equal(prompts, 1);
  assert.deepEqual([got.notModified, got.validator, got.data], [false, 'W/"gc1-z"', { ok: 1 }]);
  const commits = seen.filter((s) => s.url.includes("git/commit"));
  assert.deepEqual(commits.map((s) => s.inm), ['W/"gc1-old"', null], "the retry after a grant change carries no old validator");
});

test("a background read (ask false) never prompts", async () => {
  let prompts = 0;
  const fetchFn = async () => resp(403, {}, { error: "approval_required", backend: "orion" });
  const client = clientWith(fetchFn, async () => { prompts++; return true; });
  await assert.rejects(client.gitCommitConditional("example_agent", "backend:orion", "app", single, 1, { ask: false }), (e) => e.status === 403);
  assert.equal(prompts, 0);
});

test("a declined approval is an error and the controller drops its kept answers", async () => {
  const { client, calls } = conditional((n) => (n === 1 ? full(answer(single, [hex(9)], 1), 'W/"gc1-a"') : n === 2 ? Promise.reject(fail(403, "declined", "declined")) : full(answer(single, [hex(9)], 1), 'W/"gc1-b"')));
  const ctl = make(client);
  await ctl.open("backend:orion", "app", hist(single, [hex(9)]));
  await ctl.open("backend:orion", "app", hist(single, [hex(9)]));
  await ctl.open("backend:orion", "app", hist(single, [hex(9)]));
  assert.equal(calls[2].validator, null);
});


test("scoped commit detail requests and retry pins stay distinct from HEAD and from another tip", async () => {
  const calls = [];
  const parents = [hex(9), hex(8)];
  let stale = false, mismatch = false;
  const ctl = make({ gitCommitConditional: async (a, r, p, id, parent, opts) => {
    calls.push({ parent, ...opts });
    if (stale) throw fail(409, "raw error", "stale_history");
    const { validator, ...scope } = opts;
    return { data: answer(id, parents, parent, undefined, mismatch ? {} : scope), notModified: false, validator: 'W/"c1"' };
  } });
  const row = { commit: merge, parents }, scoped = { ...row, history_branch: "topic", history_tip: hex(50) };
  await ctl.open("backend:orion", "app", row);
  await ctl.open("backend:orion", "app", scoped);
  await ctl.setParent(2);
  stale = true;
  await ctl.retry();
  assert.equal(ctl.state.error.kind, "stale");
  assert.deepEqual(calls, [{ parent: 1 }, { parent: 1, history_branch: "topic", history_tip: hex(50) }, { parent: 2, history_branch: "topic", history_tip: hex(50) }, { parent: 2, validator: 'W/"c1"', history_branch: "topic", history_tip: hex(50) }]);
  stale = false;
  mismatch = true;
  assert.equal(await ctl.open("backend:orion", "app", { ...scoped, history_tip: hex(51) }), null);
  assert.equal(ctl.state.error.kind, "unreadable");
  assert.equal(calls.at(-1).validator, undefined);
});
