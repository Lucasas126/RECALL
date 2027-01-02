const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");

// The History section of an opened Git project: paged reads anchored at the first page's tip, stale guards, the view model
// (flat timeline rows, merge marker, short ids, honest counts) and the drawing on a tiny fake DOM. No polling, no detail.
const STATIC = path.join(__dirname, "..", "..", "..", "src", "web", "static");
const gh = require(path.join(STATIC, "githistory.js"));
const gv = require(path.join(STATIC, "githistoryview.js"));
const gp = require(path.join(STATIC, "gitprojects.js"));

const deferred = () => { let resolve, reject; const promise = new Promise((a, b) => { resolve = a; reject = b; }); return { promise, resolve, reject }; };
const fail = (status, error, code) => Object.assign(new Error(error), { status, code: error, reason: code });
const oid = (n) => String(n).padEnd(40, "0");
const NOW = Date.UTC(2026, 11, 25, 12, 0, 0) / 1000;
const commit = (n, extra = {}) => ({ commit: oid(n), parents: n > 1 ? [oid(n - 1)] : [], author: "Example Author", time: NOW - n * 3600, subject: `change ${n}`, ...extra });
const page = (from, n, { more = true, tip = oid(999), skip = from - 1, extra } = {}) => ({
  root: "backend:orion", path: "app", head: { commit: tip, detached: false }, tip, skip, count: 50,
  commits: Array.from({ length: n }, (_, i) => commit(from + i, extra?.(from + i))), more, next_skip: more ? skip + n : null,
});
function make(client) {
  const seen = [];
  const ctl = gh.createGitHistory({ client, onChange: (s) => seen.push(s.status) });
  ctl.reset("example_agent");
  return { ctl, seen };
}

test("nothing is read until open; the first page has no tip and no skip, the next ones send the first page's tip and next_skip", async () => {
  const calls = [];
  const { ctl } = make({ gitHistory: async (agent, root, p, q) => { calls.push([agent, root, p, q]); return calls.length === 1 ? page(1, 3) : page(4, 2, { more: false, skip: 3 }); } });
  assert.equal(calls.length, 0);
  await ctl.open("backend:orion", "/app/");
  assert.deepEqual(calls[0], ["example_agent", "backend:orion", "app", {}]);
  assert.equal(ctl.state.status, "ready");
  assert.equal(ctl.state.more, true);
  await ctl.loadMore();
  assert.deepEqual(calls[1][3], { skip: 3, tip: oid(999) });
  assert.equal(ctl.state.commits.length, 5);
  assert.equal(ctl.state.more, false);
  await ctl.loadMore();
  assert.equal(calls.length, 2, "no more pages: no request");
});

test("a second load more while one is in flight is ignored", async () => {
  const slow = deferred();
  let n = 0;
  const { ctl } = make({ gitHistory: () => (++n === 1 ? Promise.resolve(page(1, 3)) : slow.promise) });
  await ctl.open("backend:orion", "app");
  const a = ctl.loadMore();
  const b = ctl.loadMore();
  assert.equal(ctl.state.loadingMore, true);
  slow.resolve(page(4, 2, { more: false, skip: 3 }));
  await Promise.all([a, b]);
  assert.equal(n, 2);
  assert.equal(ctl.state.commits.length, 5);
});

test("an answer that does not echo the requested position is an error, never merged into the list", async () => {
  let n = 0;
  const { ctl } = make({ gitHistory: async () => (++n === 1 ? page(1, 3) : page(4, 2, { tip: oid(888), skip: 3 })) });
  await ctl.open("backend:orion", "app");
  await ctl.loadMore();
  assert.equal(ctl.state.commits.length, 3);
  assert.ok(ctl.state.moreError);
  assert.equal(ctl.state.stale, false);
});

test("stale_history keeps the loaded commits, stops paging and offers a restart that reads the first page again", async () => {
  const calls = [];
  const { ctl } = make({ gitHistory: async (a, r, p, q) => { calls.push(q); if (calls.length === 2) throw fail(409, "x", "stale_history"); return page(calls.length === 3 ? 1 : 1, 3, { tip: calls.length === 3 ? oid(1000) : oid(999) }); } });
  await ctl.open("backend:orion", "app");
  await ctl.loadMore();
  assert.equal(ctl.state.stale, true);
  assert.equal(ctl.state.commits.length, 3);
  const v = gh.view(ctl.state);
  assert.equal(v.stale, true);
  assert.equal(v.more, false, "no load more once stale");
  await ctl.loadMore();
  assert.equal(calls.length, 2, "paging stays stopped");
  await ctl.restart();
  assert.deepEqual(calls[2], {});
  assert.equal(ctl.state.stale, false);
  assert.equal(ctl.state.tip, oid(1000));
});

test("a failed next page keeps the list, shows a translated retry, and retrying reads the same position", async () => {
  const calls = [];
  const { ctl } = make({ gitHistory: async (a, r, p, q) => { calls.push(q); if (calls.length === 2) throw fail(502, "raw server text", "history_unreadable"); return calls.length === 1 ? page(1, 3) : page(4, 2, { more: false, skip: 3 }); } });
  await ctl.open("backend:orion", "app");
  await ctl.loadMore();
  assert.equal(ctl.state.commits.length, 3);
  assert.equal(ctl.state.moreError.kind, "unreadable");
  assert.notEqual(ctl.state.moreError.message, "raw server text");
  await ctl.loadMore();
  assert.deepEqual(calls[2], calls[1]);
  assert.equal(ctl.state.commits.length, 5);
  assert.equal(ctl.state.moreError, null);
});

test("a first-page failure is an error state with nothing from another project; unborn is an empty state, not an alert", async () => {
  const bad = make({ gitHistory: async () => { throw fail(413, "x", "history_too_large"); } });
  await bad.ctl.open("backend:orion", "app");
  assert.equal(bad.ctl.state.status, "error");
  assert.equal(bad.ctl.state.error.kind, "too_large");
  const unborn = make({ gitHistory: async () => { throw fail(409, "x", "unborn_head"); } });
  await unborn.ctl.open("backend:orion", "app");
  const v = gh.view(unborn.ctl.state);
  assert.equal(v.empty, true);
  assert.equal(v.error, null);
  assert.match(v.emptyText, /no commits/i);
});

test("error codes of history are friendly, translated and never the server text", () => {
  const t = (s) => `~${s}`;
  for (const code of ["stale_history", "history_too_large", "history_too_deep", "history_unreadable", "invalid_tip", "invalid_skip", "invalid_count"]) {
    const out = gp.describeError(fail(409, "server text", code), t);
    assert.ok(out.message.startsWith("~"), code);
    assert.notEqual(out.kind, "other", code);
  }
});

test("a late first page after a restart, a reset, leaving the project or another project is dropped", async () => {
  const slow = deferred();
  let n = 0;
  const a = make({ gitHistory: () => (++n === 1 ? slow.promise : Promise.resolve(page(10, 2, { more: false }))) });
  const first = a.ctl.open("backend:orion", "app");
  await a.ctl.open("backend:orion", "app");
  slow.resolve(page(1, 3));
  await first;
  assert.deepEqual(a.ctl.state.commits.map((c) => c.subject), ["change 10", "change 11"]);

  const s2 = deferred();
  const b = make({ gitHistory: () => s2.promise });
  const p2 = b.ctl.open("backend:orion", "app");
  b.ctl.reset("other_agent");
  s2.resolve(page(1, 3));
  await p2;
  assert.equal(b.ctl.state.status, "idle");
  assert.equal(b.ctl.state.commits.length, 0);

  const s3 = deferred();
  const c = make({ gitHistory: () => s3.promise });
  const p3 = c.ctl.open("backend:orion", "app");
  c.ctl.forget();
  s3.resolve(page(1, 3));
  await p3;
  assert.equal(c.ctl.state.status, "idle");
});

test("a late next page after a restart or leaving never lands in the new list", async () => {
  const slow = deferred();
  let n = 0;
  const { ctl } = make({ gitHistory: () => { n++; if (n === 2) return slow.promise; return Promise.resolve(page(n === 1 ? 1 : 100, 2, { more: true })); } });
  await ctl.open("backend:orion", "app");
  const more = ctl.loadMore();
  await ctl.restart();
  slow.resolve(page(3, 2, { more: false, skip: 2 }));
  await more;
  assert.deepEqual(ctl.state.commits.map((c) => c.subject), ["change 100", "change 101"]);
  assert.equal(ctl.state.loadingMore, false);
});

test("another project never shows the commits of the previous one while it loads", async () => {
  const slow = deferred();
  let n = 0;
  const { ctl } = make({ gitHistory: () => (++n === 1 ? Promise.resolve(page(1, 3)) : slow.promise) });
  await ctl.open("backend:orion", "app");
  const next = ctl.open("backend:orion", "other");
  assert.equal(ctl.state.commits.length, 0);
  assert.equal(gh.view(ctl.state).rows.length, 0);
  slow.resolve(page(7, 1, { more: false }));
  await next;
  assert.equal(ctl.state.commits.length, 1);
});

test("view rows: short id, author, relative time, merge marker, honest counts and a spoken label; subject stays text", async () => {
  const { ctl } = make({ gitHistory: async () => page(1, 3, { more: true, extra: (n) => (n === 2 ? { parents: [oid(1), oid(50)], subject: "Merge branch 'x'" } : n === 3 ? { subject: "" } : {}) }) });
  await ctl.open("backend:orion", "app");
  const v = gh.view(ctl.state, undefined, { now: NOW });
  assert.deepEqual(v.rows.map((r) => [r.short, r.merge]), [["1000000", false], ["2000000", true], ["3000000", false]]);
  assert.equal(v.rows[0].when, "1 h ago");
  assert.equal(v.rows[1].mergeLabel, "merge");
  assert.equal(v.rows[2].subject, "(no subject)");
  assert.match(v.rows[1].label, /change 2|Merge branch/);
  assert.match(v.rows[1].label, /merge commit/);
  assert.equal(v.count, 3);
  assert.equal(v.more, true);
  assert.equal(v.tipShort, "9990000");
  assert.deepEqual(gh.view({ ...ctl.state, more: false }, undefined, { now: NOW }).endText, "End of history \u00b7 3 commits");
});

test("relative time: seconds, minutes, hours, days, then the date; future and missing times are not invented", () => {
  const t = (s, v) => String(s).replace(/\{(\w+)\}/g, (_, k) => v?.[k] ?? "");
  assert.equal(gh.timeLabel(NOW - 20, NOW, t), "just now");
  assert.equal(gh.timeLabel(NOW - 5 * 60, NOW, t), "5 min ago");
  assert.equal(gh.timeLabel(NOW - 3 * 3600, NOW, t), "3 h ago");
  assert.equal(gh.timeLabel(NOW - 2 * 86400, NOW, t), "2 d ago");
  assert.match(gh.timeLabel(NOW - 60 * 86400, NOW, t), /^2026-10-2\d$/);
  assert.match(gh.timeLabel(NOW + 3600, NOW, t), /^2026-12-25$/);
  assert.equal(gh.timeLabel(null, NOW, t), "");
});

// ------------------------------------------------------------------------------------------------ drawing (fake DOM)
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
async function drawn(client, { more, on = {}, steps = [] } = {}) {
  const ctl = gh.createGitHistory({ client });
  ctl.reset("example_agent");
  await ctl.open("backend:orion", "app");
  for (const s of steps) await s(ctl);
  return gv.draw(helpers, gh.view(ctl.state, undefined, { now: NOW, headerLabel: "feature" }), { loadMore() {}, restart() {}, ...on });
}

test("the timeline rows hold one button each (the commit detail); the dots and the rail are decoration", async () => {
  const root = await drawn({ gitHistory: async () => page(1, 3, { extra: (n) => (n === 2 ? { parents: [oid(1), oid(50)] } : {}) }) });
  const items = root.all((n) => n.tag === "li");
  assert.equal(items.length, 3);
  for (const li of items) {
    assert.equal(li.all((n) => n.tag === "a").length, 0);
    const buttons = li.all((n) => n.tag === "button");
    assert.equal(buttons.length, 1);
    assert.ok(buttons[0].attrs["aria-label"]);
  }
  assert.equal(items[1].all((n) => n.className.includes("fp-hdot-merge")).length, 1);
  assert.equal(items[0].all((n) => n.className.includes("fp-hdot-merge")).length, 0);
  assert.match(items[1].all((n) => n.tag === "button")[0].attrs["aria-label"], /merge commit/);
  assert.ok(items[0].all((n) => n.className.includes("fp-hsha") && n.text === "1000000").length === 1);
});

test("load more is a labelled button that calls back; while loading it says so and is not offered", async () => {
  const calls = [];
  const root = await drawn({ gitHistory: async () => page(1, 3) }, { on: { loadMore: () => calls.push("more") } });
  const btn = root.all((n) => n.dataset.gp === "history:more" && n.tag === "button")[0];
  assert.ok(btn);
  btn.handlers.click();
  assert.deepEqual(calls, ["more"]);
  assert.match(root.textContent, /3 loaded/);
  const slow = deferred();
  const ctl = gh.createGitHistory({ client: { gitHistory: (() => { let n = 0; return () => (++n === 1 ? Promise.resolve(page(1, 3)) : slow.promise); })() } });
  ctl.reset("example_agent");
  await ctl.open("backend:orion", "app");
  ctl.loadMore();
  const r2 = gv.draw(helpers, gh.view(ctl.state, undefined, { now: NOW }), {});
  assert.equal(r2.all((n) => n.tag === "button" && n.dataset.gp === "history:more").length, 0);
  assert.equal(r2.all((n) => n.attrs["aria-live"] === "polite").length, 1);
  assert.match(r2.textContent, /Loading more/);
});

test("the end of history keeps a focusable stand-in with the same focus key, so keyboard focus is not lost", async () => {
  const root = await drawn({ gitHistory: async () => page(1, 3, { more: false }) });
  const end = root.all((n) => n.dataset.gp === "history:more")[0];
  assert.equal(end.tag, "p");
  assert.equal(end.attrs.tabindex, "-1");
  assert.match(end.textContent, /End of history \u00b7 3 commits/);
});

test("stale shows an alert with a restart button; errors, empty and loading are announced", async () => {
  const restarts = [];
  let n = 0;
  const stale = await drawn({ gitHistory: async () => { if (++n === 2) throw fail(409, "x", "stale_history"); return page(1, 3); } }, { steps: [(c) => c.loadMore()], on: { restart: () => restarts.push(1) } });
  const alert = stale.all((x) => x.attrs.role === "alert")[0];
  assert.ok(alert);
  alert.all((b) => b.tag === "button")[0].handlers.click();
  assert.deepEqual(restarts, [1]);
  assert.equal(stale.all((x) => x.tag === "li").length, 3);
  assert.equal(stale.all((x) => x.dataset.gp === "history:more" && x.tag === "button").length, 0);

  const failed = await drawn({ gitHistory: async () => { throw fail(502, "x", "history_unreadable"); } });
  assert.equal(failed.all((x) => x.attrs.role === "alert").length, 1);
  assert.equal(failed.all((x) => x.tag === "button" && x.dataset.gp === "history:restart").length, 1);
  const unborn = await drawn({ gitHistory: async () => { throw fail(409, "x", "unborn_head"); } });
  assert.equal(unborn.all((x) => x.attrs.role === "alert").length, 0);
  assert.match(unborn.textContent, /no commits/i);
  const pending = gh.createGitHistory({ client: { gitHistory: () => new Promise(() => {}) } });
  pending.reset("example_agent");
  pending.open("backend:orion", "app");
  assert.equal(gv.draw(helpers, gh.view(pending.state, undefined, { now: NOW }), {}).all((x) => x.attrs.role === "status").length, 1);
});

test("a failed next page keeps the commits and offers a retry in an alert", async () => {
  let n = 0;
  const root = await drawn({ gitHistory: async () => { if (++n === 2) throw fail(502, "x", "history_unreadable"); return page(1, 3); } }, { steps: [(c) => c.loadMore()] });
  assert.equal(root.all((x) => x.tag === "li").length, 3);
  assert.equal(root.all((x) => x.attrs.role === "alert").length, 1);
  assert.equal(root.all((x) => x.tag === "button" && x.dataset.gp === "history:more").length, 1, "the retry is the load more button");
});

test("hostile text in a subject or author stays text", async () => {
  const bad = "<img src=x onerror=alert(1)>";
  const root = await drawn({ gitHistory: async () => page(1, 2, { extra: () => ({ subject: bad, author: bad }) }) });
  assert.equal(root.all((n) => n.tag === "img").length, 0);
  assert.ok(root.all((n) => n.text === bad).length >= 2);
});

test("the sources use no markup injection and no timers", () => {
  for (const f of ["githistory.js", "githistoryview.js"]) {
    const src = fs.readFileSync(path.join(STATIC, f), "utf8");
    assert.equal(/innerHTML|insertAdjacentHTML|setInterval|setTimeout/.test(src), false, f);
  }
});

test("the timeline CSS: fixed dot rail, mono short id with normal tracking, merge dot hollow", () => {
  const css = fs.readFileSync(path.join(STATIC, "filepanel.css"), "utf8");
  assert.match(css, /\.fp-hsha[^{]*\{[^}]*font-family:\s*var\(--mono\)[^}]*letter-spacing:\s*normal/);
  assert.match(css, /\.fp-hdot-merge\s*\{[^}]*box-shadow:\s*inset/);
  assert.match(css, /\.fp-hrowbtn[^{]*\{[^}]*padding:[^}]*34px/);
  assert.doesNotMatch(css, /\.fp-hrow:hover/, "the hover belongs to the row button");
});

test("every new interface string of the history files has a Spanish translation", () => {
  const i18n = fs.readFileSync(path.join(__dirname, "..", "..", "..", "src", "utils", "i18n.py"), "utf8");
  const keys = new Set();
  for (const f of ["githistory.js", "githistoryview.js", "gitprojects.js"]) {
    const src = fs.readFileSync(path.join(STATIC, f), "utf8");
    for (const m of src.matchAll(/\bt\("((?:[^"\\]|\\.)*)"/g)) keys.add(m[1]);
    for (const m of src.matchAll(/\["[a-z_]+",\s*"((?:[^"\\]|\\.)*)"\]/g)) keys.add(m[1]);
  }
  assert.ok(keys.size > 20);
  for (const key of keys) assert.ok(i18n.includes(`"${key}": "`), `missing Spanish for: ${key}`);
});

test("the panel offers History next to Files and Changes and loads it only on that action", () => {
  const src = fs.readFileSync(path.join(STATIC, "filepanel.js"), "utf8");
  assert.match(src, /\["history", t\("History"\)\]/);
  assert.match(src, /gitHistory: \(agent, rootId, path, \{ skip, tip, history_branch \}/);
  const open = src.slice(src.indexOf("function showSection(id)"), src.indexOf("function gitSection()"));
  assert.match(open, /id === "history"\) loadHistory\(\)/);
  assert.match(open, /id !== "history"\) gitHistory\?\.forget\(\)/);
  assert.equal(/setInterval|setTimeout/.test(open), false);
  assert.match(src, /warn: '<path/, "the warning icon the history view uses exists");
  const sw = fs.readFileSync(path.join(STATIC, "..", "sw.js"), "utf8");
  const html = fs.readFileSync(path.join(STATIC, "index.html"), "utf8");
  for (const f of ["githistory.js", "githistoryview.js"]) { assert.ok(sw.includes(`/static/${f}`), `${f} in the service worker`); assert.ok(html.includes(`/static/${f}`), `${f} in index.html`); }
  assert.ok(html.indexOf("githistory.js") < html.indexOf("filepanel.js"));
});

test("while a page loads, the load more slot stays a focus target with the same key, so the keyboard focus survives every redraw", async () => {
  const slow = deferred();
  let n = 0;
  const ctl = gh.createGitHistory({ client: { gitHistory: () => (++n === 1 ? Promise.resolve(page(1, 3)) : slow.promise) } });
  ctl.reset("example_agent");
  await ctl.open("backend:orion", "app");
  ctl.loadMore();
  const root = gv.draw(helpers, gh.view(ctl.state, undefined, { now: NOW }), {});
  const slot = root.all((x) => x.dataset.gp === "history:more")[0];
  assert.ok(slot, "a node with the focus key exists while loading");
  assert.notEqual(slot.tag, "button");
  assert.equal(slot.attrs.tabindex, "-1");
});


test("scoped pages and retries keep the exact local branch and reject HEAD answers", async () => {
  const branch = "topic@one#two", tip = oid(999), calls = [];
  const scoped = (result) => ({ ...result, history_branch: branch, history_tip: tip });
  const { ctl } = make({ gitHistory: async (a, r, p, q) => {
    calls.push(q);
    if (calls.length === 2) throw fail(409, "x", "stale_history");
    if (calls.length === 4) return page(1, 1);
    return scoped(page(1, 1));
  } });
  assert.ok(await ctl.open("backend:orion", "app", branch));
  await ctl.loadMore();
  assert.equal(ctl.state.stale, true);
  assert.ok(await ctl.restart());
  assert.equal(await ctl.restart(), null);
  assert.equal(ctl.state.error.kind, "unreadable");
  assert.deepEqual(calls, [{ history_branch: branch }, { skip: 1, tip, history_branch: branch }, { history_branch: branch }, { history_branch: branch }]);
});
