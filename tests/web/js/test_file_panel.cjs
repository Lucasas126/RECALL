const assert = require("node:assert/strict");
const path = require("node:path");
const { test } = require("node:test");

// the pure helpers of the file panel (no DOM): CSV parser, paths, tab store and the approval-aware API client
const fp = require(path.join(__dirname, "..", "..", "..", "src", "web", "static", "filepanel.js"));

const memory = () => ({ data: {}, getItem(k) { return k in this.data ? this.data[k] : null; }, setItem(k, v) { this.data[k] = String(v); } });

test("csv: quotes, doubled quotes, embedded newlines and CRLF", () => {
  const { rows } = fp.parseCsv('name,note\r\n"Ann, Jr.","said ""hi"""\r\nBob,"line1\nline2"\r\n');
  assert.deepEqual(rows, [["name", "note"], ["Ann, Jr.", 'said "hi"'], ["Bob", "line1\nline2"]]);
});

test("csv: semicolon and tab delimiters are detected, BOM dropped, last row without newline kept", () => {
  assert.deepEqual(fp.parseCsv("\uFEFFa;b\n1;2").rows, [["a", "b"], ["1", "2"]]);
  assert.deepEqual(fp.parseCsv("a\tb\n1\t2\n").rows, [["a", "b"], ["1", "2"]]);
  assert.deepEqual(fp.parseCsv("").rows, []);
});

test("csv: stops at the row limit and says so", () => {
  const text = Array.from({ length: 600 }, (_, i) => `r${i},x`).join("\n");
  const result = fp.parseCsv(text, fp.CSV_MAX_ROWS);
  assert.equal(result.rows.length, 500);
  assert.equal(result.truncated, true);
  assert.equal(fp.parseCsv("a,b\n1,2").truncated, false);
});

test("paths: normalise, join, parent and breadcrumbs", () => {
  assert.equal(fp.normalizePath("/a//b/./c/"), "a/b/c");
  assert.equal(fp.joinPath("", "x.md"), "x.md");
  assert.equal(fp.joinPath("a/b", "x.md"), "a/b/x.md");
  assert.equal(fp.parentPath("a/b/c"), "a/b");
  assert.equal(fp.parentPath("a"), "");
  assert.deepEqual(fp.breadcrumbs("Uploads", "a/b"), [
    { label: "Uploads", path: "" }, { label: "a", path: "a" }, { label: "b", path: "a/b" }]);
  assert.deepEqual(fp.breadcrumbs("Uploads", ""), [{ label: "Uploads", path: "" }]);
  assert.equal(fp.baseName("a/b/c.txt"), "c.txt");
});

test("sizes, kinds and entry order", () => {
  assert.equal(fp.formatSize(512), "512 B");
  assert.equal(fp.formatSize(1536), "1.5 KB");
  assert.equal(fp.formatSize(5 * 1024 * 1024), "5.0 MB");
  assert.equal(fp.guessKind("a.zip"), "binary");
  assert.equal(fp.guessKind("a.py"), "code");
  assert.equal(fp.guessKind("a.PDF"), "pdf");
  const sorted = fp.sortEntries([{ name: "b.txt", type: "file" }, { name: "z", type: "dir" }, { name: "a10", type: "file" }, { name: "a2", type: "file" }]);
  assert.deepEqual(sorted.map((e) => e.name), ["z", "a2", "a10", "b.txt"]);
  const dated = [{ name: "old", type: "file", mtime: 100 }, { name: "new", type: "file", mtime: 300 }, { name: "mid", type: "file", mtime: 200 }, { name: "d", type: "dir", mtime: 1 }];
  assert.deepEqual(fp.sortEntries(dated, "date", true).map((e) => e.name), ["d", "new", "mid", "old"]);
  assert.deepEqual(fp.sortEntries(dated, "date", false).map((e) => e.name), ["d", "old", "mid", "new"]);
  assert.deepEqual(fp.sortEntries(dated, "name", true).map((e) => e.name), ["d", "old", "new", "mid"]);
});

test("tabs: open adds and focuses, opening again only focuses", () => {
  const store = fp.createTabStore(memory());
  const a = store.open({ root: "uploads", path: "a.pdf", name: "a.pdf", agent: "example_agent" });
  assert.equal(a.created, true);
  assert.equal(store.active, a.tab.id);
  const b = store.open({ root: "uploads", path: "b.md", name: "b.md", agent: "example_agent" });
  assert.equal(store.tabs.length, 2);
  const again = store.open({ root: "uploads", path: "a.pdf", name: "a.pdf", agent: "example_agent" });
  assert.equal(again.created, false);
  assert.equal(store.tabs.length, 2);
  assert.equal(store.active, a.tab.id);
  assert.notEqual(a.tab.id, b.tab.id);
});

test("tabs: closing the active tab focuses a neighbour, the last one falls back to Files", () => {
  const store = fp.createTabStore(memory());
  const a = store.open({ root: "uploads", path: "a" }).tab;
  const b = store.open({ root: "uploads", path: "b" }).tab;
  const c = store.open({ root: "uploads", path: "c" }).tab;
  store.focus(b.id);
  store.close(b.id);
  assert.equal(store.active, c.id);
  store.close(c.id);
  assert.equal(store.active, a.id);
  store.close(a.id);
  assert.equal(store.active, "files");
  assert.equal(store.close("nope"), false);
});

test("tabs: the list survives a reload through the storage", () => {
  const storage = memory();
  const first = fp.createTabStore(storage);
  first.open({ root: "uploads", path: "a.pdf", name: "a.pdf", agent: "nova" });
  const second = first.open({ root: "palace", path: "n/b.md", name: "b.md", agent: "nova" }).tab;
  first.focus(second.id);
  const next = fp.createTabStore(storage);
  next.load();
  assert.deepEqual(next.tabs.map((t) => t.path), ["a.pdf", "n/b.md"]);
  assert.equal(next.get(next.active).path, "n/b.md");
  const broken = fp.createTabStore({ getItem() { return "{not json"; }, setItem() { throw new Error("denied"); } });
  assert.doesNotThrow(() => broken.load());
  assert.doesNotThrow(() => broken.open({ root: "uploads", path: "x" }));
});

test("file card while the panel is open: a tab is added, the active tab keeps the focus, the new tab has a dot", () => {
  const store = fp.createTabStore(memory());
  const reading = store.open({ root: "uploads", path: "a.md", agent: "sage" }).tab;
  const result = store.receive({ root: "uploads", path: "x.pdf", name: "x.pdf", kind: "pdf", agent: "sage" }, { panelOpen: true });
  assert.equal(result.created, true);
  assert.equal(store.active, reading.id);
  assert.equal(result.tab.dot, true);
  assert.equal(result.buttonDot, false);
  store.focus(result.tab.id);
  assert.equal(result.tab.dot, false);
});

test("file card while the panel is closed: the button gets the dot; the tab is still kept", () => {
  const store = fp.createTabStore(memory());
  const result = store.receive({ root: "uploads", path: "x.pdf", agent: "sage" }, { panelOpen: false });
  assert.equal(result.buttonDot, true);
  assert.equal(store.tabs.length, 1);
  assert.equal(store.active, "files");
});

test("a card for the tab already shown adds no dot", () => {
  const store = fp.createTabStore(memory());
  const tab = store.open({ root: "uploads", path: "a.md", agent: "sage" }).tab;
  store.receive({ root: "uploads", path: "a.md", agent: "sage" }, { panelOpen: true });
  assert.equal(tab.dot, false);
});

function response(status, body) {
  return { ok: status < 400, status, json: async () => body, text: async () => JSON.stringify(body) };
}

test("approval_required: asks once, posts the grant and retries", async () => {
  const calls = [];
  let granted = false;
  const fetchFn = async (url, options = {}) => {
    calls.push(`${options.method || "GET"} ${url}`);
    if (url === "/api/files/grant?agent=example_agent") { granted = true; assert.equal(options.body, JSON.stringify({ backend: "orion" })); return response(200, { ok: true }); }
    if (!granted) return response(403, { error: "approval_required", backend: "orion" });
    return response(200, { root: "backend:orion", path: "", entries: [], truncated: false });
  };
  const questions = [];
  const client = fp.createFilesClient({ fetchFn, confirm: async (o) => { questions.push(o.message); return true; } });
  const data = await client.list("example_agent", "backend:orion", "");
  assert.equal(data.truncated, false);
  assert.deepEqual(questions, ["Allow read-only browsing of orion for this session?"]);
  assert.equal(calls.length, 3);
  assert.equal(calls[1], "POST /api/files/grant?agent=example_agent");
  assert.match(calls[0], /root=backend%3Aorion/);
});

test("approval_required: declining does not post a grant and surfaces an error", async () => {
  const calls = [];
  const fetchFn = async (url) => { calls.push(url); return response(403, { error: "approval_required", backend: "orion" }); };
  const client = fp.createFilesClient({ fetchFn, confirm: async () => false });
  await assert.rejects(client.list("a", "backend:orion", ""), (e) => e.code === "declined" && e.status === 403);
  assert.equal(calls.length, 1);
});

test("approval_required: parallel requests share one question; a second refusal does not loop", async () => {
  let granted = false;
  let asked = 0;
  const fetchFn = async (url) => {
    if (url === "/api/files/grant?agent=a") { granted = true; return response(200, {}); }
    return granted ? response(200, { entries: [] }) : response(403, { error: "approval_required", backend: "atlas" });
  };
  const client = fp.createFilesClient({ fetchFn, confirm: async () => { asked++; return true; } });
  await Promise.all([client.list("a", "backend:atlas", ""), client.info("a", "backend:atlas", "x")]);
  assert.equal(asked, 1);
  const stubborn = fp.createFilesClient({
    fetchFn: async (url) => (url === "/api/files/grant?agent=a" ? response(200, {}) : response(403, { error: "approval_required", backend: "atlas" })),
    confirm: async () => true,
  });
  await assert.rejects(stubborn.list("a", "backend:atlas", ""), (e) => e.code === "approval_required");
});

test("other errors keep their message and status", async () => {
  const client = fp.createFilesClient({ fetchFn: async () => response(404, { error: "not found" }), confirm: async () => true });
  await assert.rejects(client.info("a", "uploads", "x"), (e) => e.status === 404 && e.message === "not found");
});

test("urls carry agent, root, path and the download flag", () => {
  const client = fp.createFilesClient({ fetchFn: async () => response(200, {}), confirm: async () => true });
  const url = client.contentUrl("nova", "uploads", "a b/c.pdf", { download: 1 });
  assert.equal(url, "/api/files/content?agent=nova&root=uploads&path=a+b%2Fc.pdf&download=1");
  assert.match(client.pdfPageUrl("nova", "uploads", "c.pdf", 2, 600), /page=2&width=600/);
});

test("locations that need approval always come last, the rest keep the server order", () => {
  const roots = [
    { id: "mind_palace", kind: "source" },
    { id: "backend:orion", kind: "backend", open: false, granted: false },
    { id: "backend:dev", kind: "backend", open: true, granted: true },
    { id: "uploads", kind: "source" },
    { id: "backend:atlas", kind: "backend", open: false, granted: false },
    { id: "backend:desktop", kind: "backend", open: false, granted: true },
  ];
  assert.deepEqual(fp.orderRoots(roots).map((r) => r.id), ["mind_palace", "backend:dev", "uploads", "backend:desktop", "backend:orion", "backend:atlas"]);
  assert.equal(fp.isLockedRoot({ kind: "source" }), false);
});

test("collapseCrumbs: keeps the first and the last crumbs and hides the middle", () => {
  const crumbs = ["r", "a", "b", "c", "d", "e"].map((label) => ({ label, path: label }));
  assert.deepEqual(fp.collapseCrumbs(crumbs.slice(0, 4), 4).map((c) => c.label), ["r", "a", "b", "c"]);
  const out = fp.collapseCrumbs(crumbs, 4);
  assert.equal(out.length, 4);
  assert.equal(out[0].label, "r");
  assert.equal(out[1].ellipsis, true);
  assert.deepEqual(out[1].hidden.map((c) => c.label), ["a", "b", "c"]);
  assert.deepEqual(out.slice(2).map((c) => c.label), ["d", "e"]);
  assert.equal(fp.collapseCrumbs(crumbs, 1).length, 3);  // never fewer than three slots
});

test("sort choices: four options and the one in use is found", () => {
  assert.equal(fp.SORT_CHOICES.length, 4);
  assert.deepEqual(fp.SORT_CHOICES.filter((c) => fp.sameSort(c, "name", false)).map((c) => c.label), ["Name (A to Z)"]);
  assert.deepEqual(fp.SORT_CHOICES.filter((c) => fp.sameSort(c, "date", true)).map((c) => c.label), ["Newest first"]);
  assert.equal(fp.SORT_CHOICES.filter((c) => fp.sameSort(c, "date", undefined)).length, 1);
});

test("fileIconName: folders and file kinds", () => {
  assert.equal(fp.fileIconName("x", true), "folder");
  assert.equal(fp.fileIconName("notes.md"), "doc");
  assert.equal(fp.fileIconName("main.py"), "code");
  assert.equal(fp.fileIconName("a.png"), "image");
  assert.equal(fp.fileIconName("a.csv"), "table");
  assert.equal(fp.fileIconName("a.pdf"), "pdf");
  assert.equal(fp.fileIconName("a.zip"), "archive");
});

test("pickAgent: follows the focus unless one was picked by hand since the focus changed", () => {
  const agents = ["a", "b", "c"];
  assert.deepEqual(fp.pickAgent(null, agents, "b"), { selected: "b", manual: false, focus: "b" });
  assert.deepEqual(fp.pickAgent({ selected: "c", manual: true, focus: "b" }, agents, "b"), { selected: "c", manual: true, focus: "b" });
  assert.deepEqual(fp.pickAgent({ selected: "c", manual: true, focus: "b" }, agents, "a"), { selected: "a", manual: false, focus: "a" });
  assert.deepEqual(fp.pickAgent({ selected: "z", manual: true, focus: "b" }, agents, "b"), { selected: "b", manual: false, focus: "b" });
  assert.deepEqual(fp.pickAgent(null, agents, "nope"), { selected: "a", manual: false, focus: "a" });
  assert.deepEqual(fp.pickAgent(null, [], "a"), { selected: "", manual: false, focus: "" });
});

const stopAt = (path) => ({ kind: "loc", root: "r", path });

test("history: push, back and forward walk the visited places", () => {
  let h = fp.historyNew();
  assert.equal(fp.historyCan(h, -1), false);
  assert.equal(fp.historyCan(h, 1), false);
  for (const p of ["", "a", "a/b"]) h = fp.historyPush(h, stopAt(p));
  assert.equal(h.stops.length, 3);
  assert.equal(h.index, 2);
  assert.equal(fp.historyCan(h, 1), false);
  const back = fp.historyStep(h, -1);
  assert.equal(back.stop.path, "a");
  const again = fp.historyStep(back.history, -1);
  assert.equal(again.stop.path, "");
  assert.equal(fp.historyStep(again.history, -1), null);
  assert.equal(fp.historyStep(again.history, 1).stop.path, "a");
});

test("history: a new visit drops what was ahead; the same place twice is one stop", () => {
  let h = fp.historyNew();
  for (const p of ["", "a", "b"]) h = fp.historyPush(h, stopAt(p));
  h = fp.historyStep(h, -1).history;
  h = fp.historyStep(h, -1).history;
  h = fp.historyPush(h, stopAt("c"));
  assert.deepEqual(h.stops.map((s) => s.path), ["", "c"]);
  assert.equal(fp.historyCan(h, 1), false);
  assert.equal(fp.historyPush(h, stopAt("c/")), h);  // normalised: same place
});

test("history: capped at 50 stops, the oldest fall off", () => {
  let h = fp.historyNew();
  for (let i = 0; i < 80; i++) h = fp.historyPush(h, stopAt(`d${i}`));
  assert.equal(h.stops.length, fp.HISTORY_CAP);
  assert.equal(h.stops[0].path, "d30");
  assert.equal(h.stops[49].path, "d79");
  assert.equal(h.index, 49);
});

test("history: tab stops count, and a closed tab is skipped", () => {
  let h = fp.historyNew();
  h = fp.historyPush(h, stopAt(""));
  h = fp.historyPush(h, { kind: "tab", id: "fp1" });
  h = fp.historyPush(h, { kind: "tab", id: "fp2" });
  assert.equal(fp.historyStep(h, -1).stop.id, "fp1");
  const open = (stop) => stop.kind !== "tab" || stop.id === "fp2";
  assert.equal(fp.historyStep(h, -1, open).stop.kind, "loc");  // fp1 is closed: skipped
  assert.equal(fp.historyCan({ stops: h.stops, index: 1 }, 1, open), true);
  assert.equal(fp.historyCan({ stops: h.stops, index: 0 }, -1, open), false);
});

test("tab reorder: drop index counts the tab centres left of the pointer", () => {
  assert.equal(fp.tabDropIndex([50, 150, 250], 10), 0);
  assert.equal(fp.tabDropIndex([50, 150, 250], 100), 1);
  assert.equal(fp.tabDropIndex([50, 150, 250], 400), 3);
  assert.equal(fp.tabDropIndex([], 100), 0);
});

test("tab reorder: move keeps the active tab and the saved order", () => {
  const storage = memory();
  const store = fp.createTabStore(storage);
  const a = store.open({ root: "uploads", path: "a.md", name: "a.md", agent: "example_agent" }).tab;
  const b = store.open({ root: "uploads", path: "b.md", name: "b.md", agent: "example_agent" }).tab;
  const c = store.open({ root: "uploads", path: "c.md", name: "c.md", agent: "example_agent" }).tab;
  assert.equal(store.active, c.id);
  assert.equal(store.move(c.id, 0), true);
  assert.deepEqual(store.tabs.map((tab) => tab.name), ["c.md", "a.md", "b.md"]);
  assert.equal(store.active, c.id);
  assert.equal(store.move(a.id, 99), true);   // clamped to the end
  assert.deepEqual(store.tabs.map((tab) => tab.name), ["c.md", "b.md", "a.md"]);
  assert.equal(store.move(a.id, 2), false);   // already there
  assert.equal(store.move("missing", 0), false);
  const next = fp.createTabStore(storage);
  next.load();
  assert.deepEqual(next.tabs.map((tab) => tab.name), ["c.md", "b.md", "a.md"]);
  assert.equal(b.name, "b.md");
});

test("preview tabs: one replaceable tab per agent, permanent tabs are never replaced", () => {
  const store = fp.createTabStore(memory());
  const keep = store.open({ root: "uploads", path: "keep.md", agent: "nova" }).tab;
  const first = store.open({ root: "uploads", path: "a.md", agent: "nova" }, { preview: true });
  assert.equal(first.tab.preview, true);
  assert.equal(first.replaced, null);
  const second = store.open({ root: "uploads", path: "b.md", agent: "nova" }, { preview: true });
  assert.equal(second.replaced, first.tab.id);
  assert.deepEqual(store.tabs.map((t) => t.path), ["keep.md", "b.md"]);
  assert.equal(store.active, second.tab.id);
  assert.equal(store.get(keep.id).preview, false);
  const other = store.open({ root: "uploads", path: "c.md", agent: "sage" }, { preview: true });
  assert.equal(other.replaced, null);
  assert.equal(store.tabs.length, 3);
});

test("preview tabs: opening an existing tab activates it, never duplicates and never turns a permanent tab into a preview", () => {
  const store = fp.createTabStore(memory());
  const perm = store.open({ root: "uploads", path: "a.md", agent: "nova" }).tab;
  const prev = store.open({ root: "uploads", path: "b.md", agent: "nova" }, { preview: true }).tab;
  store.focus(perm.id);
  const again = store.open({ root: "uploads", path: "a.md", agent: "nova" }, { preview: true });
  assert.equal(again.created, false);
  assert.equal(again.replaced, null);
  assert.equal(again.tab.preview, false);
  assert.equal(store.tabs.length, 2);
  const same = store.open({ root: "uploads", path: "b.md", agent: "nova" }, { preview: true });
  assert.equal(same.created, false);
  assert.equal(same.tab.id, prev.id);
  assert.equal(same.tab.preview, true);
  assert.equal(store.active, prev.id);
});

test("preview tabs: keep makes a preview permanent and a later preview opens beside it", () => {
  const store = fp.createTabStore(memory());
  const prev = store.open({ root: "uploads", path: "a.md", agent: "nova" }, { preview: true }).tab;
  assert.equal(store.keep(prev.id), true);
  assert.equal(store.keep(prev.id), false);
  assert.equal(store.keep("nope"), false);
  const next = store.open({ root: "uploads", path: "b.md", agent: "nova" }, { preview: true });
  assert.equal(next.replaced, null);
  assert.deepEqual(store.tabs.map((t) => t.path), ["a.md", "b.md"]);
});

test("preview tabs: an explicit open or an agent card of a preview file keeps it; a replaced active tab hands over the focus", () => {
  const store = fp.createTabStore(memory());
  const prev = store.open({ root: "uploads", path: "a.md", agent: "nova" }, { preview: true }).tab;
  store.open({ root: "uploads", path: "a.md", agent: "nova" });
  assert.equal(prev.preview, false);
  const p2 = store.open({ root: "uploads", path: "b.md", agent: "nova" }, { preview: true }).tab;
  store.receive({ root: "uploads", path: "b.md", agent: "nova" }, { panelOpen: true });
  assert.equal(p2.preview, false);
  const p3 = store.open({ root: "uploads", path: "c.md", agent: "nova" }, { preview: true, focus: false }).tab;
  store.focus(p3.id);
  const p4 = store.open({ root: "uploads", path: "d.md", agent: "nova" }, { preview: true, focus: false });
  assert.equal(p4.replaced, p3.id);
  assert.equal(store.active, p4.tab.id);
});

test("preview tabs: the flag survives a reload; closing a preview works like any tab", () => {
  const storage = memory();
  const first = fp.createTabStore(storage);
  first.open({ root: "uploads", path: "a.md", agent: "nova" });
  const prev = first.open({ root: "uploads", path: "b.md", agent: "nova" }, { preview: true }).tab;
  const next = fp.createTabStore(storage);
  next.load();
  assert.deepEqual(next.tabs.map((t) => Boolean(t.preview)), [false, true]);
  const loadedPreview = next.tabs[1].id;
  assert.equal(next.open({ root: "uploads", path: "c.md", agent: "nova" }, { preview: true }).replaced, loadedPreview);
  assert.deepEqual(next.tabs.map((t) => t.path), ["a.md", "c.md"]);
  first.close(prev.id);
  assert.equal(first.tabs.length, 1);
});

// the opening gesture of a preview: only the native second click of the same double-click is taken
const press = (extra = {}) => ({ detail: 1, button: 0, clientX: 100, clientY: 50, isTrusted: true, ...extra });
const activePreview = (id) => (candidate) => candidate === id;

test("open gesture: the second click at the same spot is taken, then its clicks are swallowed once", () => {
  const g = fp.createOpenGesture();
  g.note(press(), "fp1");
  assert.equal(g.take(press({ detail: 2, clientX: 103, clientY: 46 }), activePreview("fp1")), "fp1");
  assert.equal(g.swallow({ detail: 2 }, "click"), true);
  assert.equal(g.swallow({ detail: 2 }, "dblclick"), true);
  assert.equal(g.swallow({ detail: 1 }, "click"), false);   // the suppression ended with the dblclick
});

test("open gesture: another button, a far spot, a plain press or a tab that is no longer the active preview is not taken", () => {
  const take = (second, active = "fp1") => { const g = fp.createOpenGesture(); g.note(press(), "fp1"); return g.take(second, activePreview(active)); };
  assert.equal(take(press({ detail: 2, button: 2 })), null);
  assert.equal(take(press({ detail: 2, clientX: 100 + fp.GESTURE_SLOP_PX + 1 })), null);
  assert.equal(take(press({ detail: 1 })), null);
  assert.equal(take(press({ detail: 3 })), null);
  assert.equal(take(press({ detail: 2 }), "fp2"), null);
});

test("open gesture: any earlier press, key or click without a pointer disarms it", () => {
  const g = fp.createOpenGesture();
  g.note(press(), "fp1");
  assert.equal(g.take(press({ detail: 1 }), activePreview("fp1")), null);                // an unrelated press in the document
  assert.equal(g.take(press({ detail: 2 }), activePreview("fp1")), null);                // so its double-click only selects a word
  g.note(press(), "fp1");
  g.clear();                                                                           // a key press
  assert.equal(g.take(press({ detail: 2 }), activePreview("fp1")), null);
  g.note(press(), "fp1");
  assert.equal(g.take(press({ detail: 2 }), activePreview("fp1")), "fp1");
  assert.equal(g.swallow({ detail: 0 }, "click"), false);                              // a keyboard click is never swallowed
  assert.equal(g.swallow({ detail: 2 }, "click"), false);                              // and the suppression is gone
  g.note(press(), "fp1");
  g.take(press({ detail: 2 }), activePreview("fp1"));
  g.clear();
  assert.equal(g.swallow({ detail: 2 }, "click"), false);
});

test("open gesture: a synthetic or non-first opening click arms nothing", () => {
  const g = fp.createOpenGesture();
  g.note(press({ isTrusted: false }), "fp1");
  assert.equal(g.take(press({ detail: 2 }), activePreview("fp1")), null);
  g.note(press({ detail: 2 }), "fp1");
  assert.equal(g.take(press({ detail: 2 }), activePreview("fp1")), null);
});

test("reader hover: the line box under the pointer from the rendered line height, nothing outside the text", () => {
  const box = (y) => fp.hoverLineBox(y, { padTop: 8, lineHeight: 20, contentHeight: 60 });
  assert.equal(box(7), null, "above the text");
  assert.deepEqual(box(8), { top: 8, height: 20 });
  assert.deepEqual(box(47), { top: 28, height: 20 });
  assert.deepEqual(box(67), { top: 48, height: 20 });
  assert.equal(box(68), null, "below the last line");
  assert.equal(fp.hoverLineBox(10, { padTop: 0, lineHeight: 0, contentHeight: 50 }), null, "no usable line height");
  assert.equal(fp.hoverLineBox(NaN, { padTop: 0, lineHeight: 20, contentHeight: 50 }), null);
});
