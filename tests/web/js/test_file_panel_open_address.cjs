const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");
const vm = require("node:vm");

// api.openAddress({agent, root, path, folder, line}): what the chat uses for explorer links. The panel script runs against a fake DOM
// and a fake files API (a source `notes`, a backend `atlas` whose workdir is /work).
const lib = (name) => readFileSync(path.join(__dirname, "..", "..", "..", "src", "web", "static", name), "utf8");

function fakeElement(created = []) {
  const listeners = new Map(), classes = new Set();
  const target = { listeners, addEventListener: (type, cb) => listeners.set(type, cb), getAttribute: () => null, hidden: true, dataset: {}, style: { removeProperty() {}, setProperty() {} }, children: [], classList: { contains: (cls) => classes.has(cls), toggle: (cls, on) => on ? classes.add(cls) : classes.delete(cls), add() {}, remove() {} } };
  const node = new Proxy(target, {
    get(obj, key) {
      if (key in obj) return obj[key];
      if (key === "querySelector") return () => fakeElement();
      if (key === "querySelectorAll") return () => [];
      if (key === "getBoundingClientRect") return () => ({ width: 300, height: 100, left: 0, top: 0 });
      if (typeof key === "symbol") return undefined;
      return () => fakeElement();
    },
    set(obj, key, value) { obj[key] = value; return true; },
  });
  created.push(node);
  return node;
}

const ROOTS = [{ id: "notes", label: "notes", kind: "source", open: true, granted: true }, { id: "backend:atlas", label: "atlas", kind: "backend", open: true, granted: true }, { id: "backend:notes", label: "notes", kind: "backend", open: true, granted: true }];
// folders that exist, per root; files that exist
const FOLDERS = { notes: ["", "docs"], "backend:atlas": ["", "src", "src/deep"] };
const FILES = { notes: ["docs/a.md", "b.py"], "backend:atlas": ["src/x.py"] };

function load(agentId, { pane = false, splitView = undefined, declined = false, protectedPath = "", unreadablePath = "", historyError = "", historyGate, locked = false } = {}) {
  const created = [];
  const document = {
    body: fakeElement(), readyState: "complete", documentElement: pane ? Object.assign(fakeElement(), { classList: { contains: (c) => c === "pane", toggle() {}, add() {}, remove() {} } }) : fakeElement(),
    getElementById: () => fakeElement(), createElement: () => fakeElement(created), createElementNS: () => fakeElement(), createTextNode: () => fakeElement(),
    querySelector: () => fakeElement(), querySelectorAll: () => [], addEventListener() {}, removeEventListener() {},
  };
  const urls = [];
  const storage = { getItem: () => null, setItem() {} };
  const window = { localStorage: storage, sessionStorage: { getItem: () => null, setItem() {} }, matchMedia: () => ({ matches: false }), addEventListener() {}, confirm: () => !declined };
  const reply = (status, body) => Promise.resolve({ ok: status < 400, status, headers: { get: () => null }, json: () => Promise.resolve(body) });
  let granted = false;
  const fetch = (url, opts = {}) => {
    const raw = String(url);
    const text = decodeURIComponent(raw);
    urls.push(text);
    const params = new URL(raw, "https://example.com").searchParams;
    const root = params.get("root"), p = params.get("path") || "";
    if (text.startsWith("/api/files/grant?") && opts.method === "POST") { granted = true; return reply(200, {}); }
    if (text.startsWith("/api/files/roots")) return reply(200, { roots: ROOTS });
    if (text.startsWith("/api/files/resolve")) {
      if (root === "backend:atlas") {
        if (p.startsWith("/work/")) return reply(200, { root, path: p.slice(6) });
        if (p.startsWith("/") || p.startsWith("~")) return reply(400, { error: "outside", code: "outside" });
      }
      return reply(200, { root, path: p.replace(/\/$/, "") });
    }
    if ((declined || (locked && !granted)) && /^backend:(atlas|notes)$/.test(root || "")) return reply(403, { error: "approval_required", backend: "atlas" });
    if (text.startsWith("/api/files/git/project")) return reply(200, { root, path: p, head: { branch: "main", state: "branch" }, branches: [{ name: "topic" }], worktrees: [] });
    if (text.startsWith("/api/files/git/status")) return reply(200, { entries: [] });
    if (text.startsWith("/api/files/git/history")) {
      const history_branch = params.get("history_branch"), tip = "a".repeat(40);
      if (historyError && history_branch) return reply(historyError === "stale_history" ? 409 : 404, { error: "raw error", code: historyError });
      const response = () => reply(200, { tip, commits: [], ...(history_branch ? { history_branch, history_tip: tip } : {}) });
      return historyGate && history_branch === "slow" ? historyGate.then(response) : response();
    }
    if (protectedPath && p === protectedPath) return reply(403, { error: "protected path" });
    if (unreadablePath && p === unreadablePath) return reply(404, { error: "cannot list" });
    if (text.startsWith("/api/files/list")) return FOLDERS[root]?.includes(p) ? reply(200, { root, path: p, entries: [], truncated: false }) : reply(404, { error: "not found" });
    if (text.startsWith("/api/files/info")) {
      if (FOLDERS[root]?.includes(p)) return reply(400, { error: "is a directory" });
      return FILES[root]?.includes(p) ? reply(200, { name: p.split("/").pop(), size: 3, mime: "text/plain", kind: "text", pages: null }) : reply(404, { error: "not found" });
    }
    return reply(200, "x");
  };
  const context = vm.createContext({ document, window, console, fetch, URL, getComputedStyle: () => ({ getPropertyValue: () => "400" }), module: { exports: {} }, SplitView: splitView, state: { agentId }, URLSearchParams, encodeURIComponent });
  context.globalThis = context;
  context.module = undefined;
  for (const name of ["explorerlinks.js", "gitprojects.js", "gitchanges.js", "gitchangesview.js", "githistory.js", "githistoryview.js", "gitcommit.js", "gitcommitview.js"]) vm.runInContext(lib(name), context);
  context.module = { exports: {} };
  vm.runInContext(lib("filepanel.js"), context);
  return { api: context.module.exports, urls, created, context, notices: () => created.filter((n) => typeof n.className === "string" && n.className.includes("fp-notice")).map((n) => n.textContent) };
}
const plain = (value) => JSON.parse(JSON.stringify(value));
const listed = (page) => page.urls.filter((u) => u.startsWith("/api/files/list")).map((u) => new URLSearchParams(u.split("?")[1]).get("path"));
const open = (page, extra) => page.api.openAddress({ agent: "example_agent", root: "notes", path: "docs/a.md", folder: false, line: null, ...extra });

test("a file opens as a document tab with its line", async () => {
  const page = load("example_agent");
  assert.deepEqual(plain(await open(page, { line: 12 })), { ok: true });
  const tab = page.api.store.tabs[0];
  assert.equal(tab.root, "notes");
  assert.equal(tab.path, "docs/a.md");
  assert.equal(tab.line, 12);
  assert.equal(tab.name, "a.md");
});

test("a source wins over a backend with the same name, and a backend is found by its bare name", async () => {
  const page = load("example_agent");
  await open(page, { path: "b.py" });
  assert.equal(page.api.store.tabs[0].root, "notes");
  assert.deepEqual(plain(await open(page, { root: "atlas", path: "src/x.py" })), { ok: true });
  assert.equal(page.api.store.tabs[1].root, "backend:atlas");
});

test("a backend absolute path under the workdir becomes workdir-relative; one outside is refused with a reason", async () => {
  const page = load("example_agent");
  assert.deepEqual(plain(await open(page, { root: "atlas", path: "/work/src/x.py" })), { ok: true });
  assert.equal(page.api.store.tabs[0].path, "src/x.py");
  for (const folder of [false, true]) {
    const out = await open(page, { root: "atlas", path: "/outside/example", folder });
    assert.equal(out.ok, false);
    assert.equal(out.reason, "outside");
    assert.ok(out.message);
  }
  assert(!page.urls.some((url) => /\/api\/files\/(list|info).*outside/.test(url)));
});

test("a folder opens in the Explorer, with a trailing-slash-free path, and records no tab", async () => {
  const page = load("example_agent");
  assert.deepEqual(plain(await open(page, { path: "docs/", folder: true })), { ok: true });
  assert.equal(page.api.store.tabs.length, 0);
  assert.equal(listed(page).pop(), "docs");
});

test("a missing folder shows the nearest existing parent with a notice and answers `missing`", async () => {
  const page = load("example_agent");
  const out = plain(await open(page, { root: "atlas", path: "src/deep/gone/more/", folder: true }));
  assert.deepEqual(out, { ok: false, reason: "missing", message: "more no longer exists" });
  assert.deepEqual(listed(page).slice(-3), ["src/deep/gone/more", "src/deep/gone", "src/deep"]);
  assert.equal(page.notices().at(-1), out.message);
});

test("a missing file opens its parent folder and answers `missing` with the notice text", async () => {
  const page = load("example_agent");
  const out = plain(await open(page, { path: "docs/gone.md" }));
  assert.equal(out.ok, false);
  assert.equal(out.reason, "missing");
  assert.equal(out.message, "gone.md no longer exists");
  assert.equal(listed(page).pop(), "docs");
  assert.equal(page.notices().at(-1), out.message);
  assert.equal(page.api.store.tabs.length, 0);
});

test("a file link whose target is a folder shows the folder", async () => {
  const page = load("example_agent");
  assert.deepEqual(plain(await open(page, { path: "docs" })), { ok: true });
  assert.equal(listed(page).pop(), "docs");
});

test("unknown root, another agent and bad arguments", async () => {
  const page = load("example_agent");
  assert.deepEqual(plain(await open(page, { root: "ghost" })), { ok: false, reason: "root", message: "Unknown location: ghost" });
  assert.equal((await open(page, { agent: "nova" })).reason, "agent");
  assert.equal((await open(page, { agent: "" })).reason, "invalid");
  assert.equal((await open(page, { root: "" })).reason, "invalid");
  assert.equal((await page.api.openAddress(null)).reason, "invalid");
});

test("a protected path is refused with its reason and opens nothing", async () => {
  const page = load("example_agent", { protectedPath: "docs/a.md" });
  const out = plain(await open(page));
  assert.equal(out.reason, "protected");
  assert.equal(page.api.store.tabs.length, 0);
});

test("protected folders and denied browsing do not fall back or write a grant", async () => {
  const page = load("example_agent", { protectedPath: "docs/hidden" });
  assert.deepEqual(plain(await open(page, { path: "docs/hidden/", folder: true })), {
    ok: false, reason: "protected", message: "This path is protected and cannot be opened.",
  });
  assert.deepEqual(listed(page).slice(-1), ["docs/hidden"]);
  assert.deepEqual(page.notices(), []);
  const denied = load("example_agent", { declined: true });
  for (const folder of [false, true]) {
    assert.deepEqual(plain(await open(denied, { root: "atlas", path: "src/x.py", folder })), {
      ok: false, reason: "declined", message: "Browsing was not allowed.",
    });
  }
  assert(!denied.urls.some((url) => url.startsWith("/api/files/grant")));
  assert.equal(denied.api.store.tabs.length, 0);
});

test("an unreadable folder is not mistaken for a missing folder", async () => {
  const page = load("example_agent", { unreadablePath: "src/deep" });
  assert.deepEqual(plain(await open(page, { root: "atlas", path: "src/deep/", folder: true })), {
    ok: false, reason: "failed", message: "Could not open this link.",
  });
  assert.deepEqual(listed(page).slice(-1), ["src/deep"]);
  assert.deepEqual(page.notices(), []);
});

test("a split pane forwards the request to the owner and returns its answer", async () => {
  const asked = [];
  const splitView = { addressOpen: async (request) => { asked.push(request); return { ok: false, reason: "missing", message: "x no longer exists" }; } };
  const page = load("example_agent", { pane: true, splitView });
  const out = plain(await open(page, { line: 3 }));
  assert.deepEqual(out, { ok: false, reason: "missing", message: "x no longer exists" });
  assert.deepEqual(plain(asked), [{ agent: "example_agent", root: "notes", path: "docs/a.md", folder: false, line: 3 }]);
  assert.equal(page.urls.length, 0);
  assert.equal((await load("example_agent", { pane: true }).api.openAddress({ agent: "example_agent", root: "notes", path: "x" })).reason, "panel");
});

test("lineSpan finds the offsets of a line and refuses lines that do not exist", () => {
  const { lineSpan } = load("example_agent").api;
  const text = "one\ntwo\n\nfour";
  assert.deepEqual(plain(lineSpan(text, 1)), { start: 0, end: 3 });
  assert.deepEqual(plain(lineSpan(text, 2)), { start: 4, end: 7 });
  assert.deepEqual(plain(lineSpan(text, 3)), { start: 8, end: 8 });
  assert.deepEqual(plain(lineSpan(text, 4)), { start: 9, end: 13 });
  for (const bad of [0, -1, 5, 1.5, null, "2"]) assert.equal(lineSpan(text, bad), null);
  assert.equal(lineSpan("", 1), null);
  assert.equal(lineSpan("a\n", 2), null);
});

test("reopening an open file with a line keeps one tab and takes the new line; a plain open keeps the line", async () => {
  const page = load("example_agent");
  await open(page, { line: 2 });
  await open(page, { line: 9 });
  assert.equal(page.api.store.tabs.length, 1);
  assert.equal(page.api.store.tabs[0].line, 9);
  page.api.openCard({ root: "notes", path: "docs/a.md", agent: "example_agent" });
  assert.equal(page.api.store.tabs[0].line, 9);
});


const branchOpen = (page, branch = "topic", extra = {}) => page.api.openAddress({ agent: "example_agent", root: "atlas", path: "/work/src", branch, ...extra });
const historyCalls = (page) => page.urls.filter((url) => url.startsWith("/api/files/git/history?"));
const lastNode = (page, fn) => page.created.findLast(fn);

test("branch links resolve the explicit backend even when a source has the same name; grants are unchanged", async () => {
  const page = load("example_agent", { locked: true });
  assert.deepEqual(plain(await branchOpen(page, "topic@one#two", { root: "notes", path: "." })), { ok: true });
  assert.ok(page.urls.some((url) => url.startsWith("/api/files/resolve?") && url.includes("root=backend:notes&path=.")));
  assert.equal(page.urls.filter((url) => url.startsWith("/api/files/grant?")).length, 1);
  assert.match(historyCalls(page)[0], /history_branch=topic@one#two$/);
  assert.ok(lastNode(page, (n) => n.textContent === "Read-only history: topic@one#two"));
  assert.ok(!page.urls.some((u) => /checkout|fetch|\/info\?/.test(u)));
});

test("a branch-only picker row opens the same scoped History; Files or Changes clears the scope", async () => {
  const page = load("example_agent");
  assert.equal(await page.api.openGitProject("example_agent", "backend:atlas", "src"), true);
  assert.equal(historyCalls(page).length, 0);
  const original = page.api.openAddress, called = [];
  page.api.openAddress = (want) => { const result = original(want); called.push([plain(want), result]); return result; };
  lastNode(page, (n) => n.dataset.gp === "branch").listeners.get("click")();
  lastNode(page, (n) => n.className === "fp-menuitem").listeners.get("click")();
  assert.deepEqual(called[0][0], { agent: "example_agent", root: "atlas", path: "src", branch: "topic" });
  assert.ok((await called[0][1]).ok);
  for (const section of ["files", "changes"]) {
    if (section === "changes") assert.ok((await branchOpen(page)).ok);
    lastNode(page, (n) => n.dataset.gp === `section:${section}`).listeners.get("click")();
    lastNode(page, (n) => n.dataset.gp === "section:history").listeners.get("click")();
    assert.doesNotMatch(historyCalls(page).at(-1), /history_branch/);
  }
});

test("typed missing or stale branches do not fall back to HEAD; refused and outside links never read History", async () => {
  for (const historyError of ["reference_not_found", "stale_history"]) {
    const page = load("example_agent", { historyError });
    const out = await branchOpen(page);
    assert.equal(out.ok, false);
    assert.equal(out.reason, historyError);
    assert.notEqual(out.message, "raw error");
    assert.equal(historyCalls(page).length, 1);
    assert.match(historyCalls(page)[0], /history_branch=topic$/);
  }
  const denied = load("example_agent", { declined: true });
  assert.equal((await branchOpen(denied)).reason, "declined");
  assert.equal(historyCalls(denied).length, 0);
  const outside = load("example_agent");
  assert.equal((await branchOpen(outside, "topic", { path: "/outside/example" })).reason, "outside");
  assert.equal(historyCalls(outside).length, 0);
});

test("a late history result cannot claim success after another branch opens or Files takes over", async () => {
  for (const replace of ["branch", "files"]) {
    let release;
    const page = load("example_agent", { historyGate: new Promise((resolve) => { release = resolve; }) });
    const pending = branchOpen(page, "slow");
    while (!historyCalls(page).length) await new Promise(setImmediate);
    if (replace === "branch") assert.ok((await branchOpen(page)).ok);
    else lastNode(page, (n) => n.dataset.gp === "section:files").listeners.get("click")();
    release();
    assert.equal((await pending).reason, "superseded");
  }
});

test("a shared panel opens the requesting agent's branch, not the previously selected agent's", async () => {
  const page = load("example_agent");
  page.api.setShared(["example_agent", "nova"], { panes: 2, focusAgent: "example_agent" });
  assert.ok((await branchOpen(page, "topic", { agent: "nova" })).ok);
  assert.match(historyCalls(page)[0], /agent=nova/);
  assert.equal((await branchOpen(page, "topic", { agent: "other" })).reason, "agent");
});
