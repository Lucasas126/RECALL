const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");
const vm = require("node:vm");

// api.openGitProject(agent, root, path): the hook the task card uses to show a Git project in the files panel.
const source = readFileSync(path.join(__dirname, "..", "..", "..", "src", "web", "static", "filepanel.js"), "utf8");

function fakeElement() {
  const target = { hidden: true, dataset: {}, style: { removeProperty() {}, setProperty() {} }, children: [], classList: { contains: () => false, toggle() {}, add() {}, remove() {} } };
  return new Proxy(target, {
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
}

function load(agentId, { fail = false, hold = null, pane = false, splitView = undefined } = {}) {
  const elements = new Map();
  const document = {
    readyState: "complete", documentElement: pane ? Object.assign(fakeElement(), { classList: { contains: (c) => c === "pane", toggle() {}, add() {}, remove() {} } }) : fakeElement(),
    getElementById: (id) => { if (!elements.has(id)) elements.set(id, fakeElement()); return elements.get(id); },
    createElement: () => fakeElement(), createElementNS: () => fakeElement(), createTextNode: () => fakeElement(),
    querySelector: () => fakeElement(), querySelectorAll: () => [], addEventListener() {},
  };
  const urls = [];
  const storage = { getItem: () => null, setItem() {} };
  const window = { localStorage: storage, sessionStorage: { getItem: () => null, setItem() {} }, matchMedia: () => ({ matches: false }), addEventListener() {}, confirm: () => true };
  const answer = (url) => {
    const body = url.startsWith("/api/files/roots") ? { roots: [{ id: "backend:atlas", label: "atlas", kind: "backend", open: true, granted: true }] }
      : url.startsWith("/api/files/git/project") ? { root: "backend:atlas", path: "proj", head: { state: "branch", branch: "main", commit: "a".repeat(40) }, branches: [], worktrees: [], hidden_worktrees: 0, truncated: false }
        : { root: "backend:atlas", path: "proj", entries: [], truncated: false };
    return Promise.resolve({ ok: true, status: 200, headers: { get: () => null }, json: () => Promise.resolve(body) });
  };
  const fetch = (url) => {
    urls.push(String(url));
    if (fail && String(url).startsWith("/api/files/git/project")) return Promise.resolve({ ok: false, status: 403, headers: { get: () => null }, json: () => Promise.resolve({ detail: "no" }) });
    if (hold && String(url).startsWith("/api/files/git/project") && decodeURIComponent(url).includes(hold.path)) return hold.gate.then(() => answer(String(url)));
    return answer(String(url));
  };
  const context = vm.createContext({ document, window, console, fetch, getComputedStyle: () => ({ getPropertyValue: () => "400" }), module: { exports: {} }, SplitView: splitView, state: { agentId }, URLSearchParams, encodeURIComponent });
  context.globalThis = context;
  const projects = readFileSync(path.join(__dirname, "..", "..", "..", "src", "web", "static", "gitprojects.js"), "utf8");
  const lib = (name) => readFileSync(path.join(__dirname, "..", "..", "..", "src", "web", "static", name), "utf8");
  context.module = undefined;
  vm.runInContext(projects, vm.createContext(context));
  for (const name of ["gitchanges.js", "gitchangesview.js"]) vm.runInContext(lib(name), context);
  context.module = { exports: {} };
  vm.runInContext(source, context);
  return { api: context.module.exports, urls };
}

test("it opens the project of the agent on screen: roots, a fresh discovery, then the folder", async () => {
  const page = load("example_agent");
  const ok = await page.api.openGitProject("example_agent", "backend:atlas", "proj");

  assert.equal(ok, true);
  const calls = page.urls.map((u) => decodeURIComponent(u));
  assert.ok(calls.some((u) => u.startsWith("/api/files/roots") && u.includes("agent=example_agent")));
  assert.ok(calls.some((u) => u.startsWith("/api/files/git/project") && u.includes("root=backend:atlas") && u.includes("path=proj")));
  assert.ok(calls.some((u) => u.startsWith("/api/files/list") && u.includes("path=proj")));
});

test("another agent, an unknown root or missing arguments open nothing", async () => {
  const page = load("example_agent");
  assert.equal(await page.api.openGitProject("nova", "backend:atlas", "proj"), false);
  assert.equal(await page.api.openGitProject("example_agent", "backend:other", "proj"), false);
  assert.equal(await page.api.openGitProject("", "backend:atlas", "proj"), false);
  assert.equal(page.urls.some((u) => u.includes("/git/project")), false);
});

const decoded = (page) => page.urls.map((u) => decodeURIComponent(u));

test("the task Git button lands on the local Changes of the project: one status read after the discovery", async () => {
  const page = load("example_agent");
  assert.equal(await page.api.openGitProject("example_agent", "backend:atlas", "proj", { section: "changes" }), true);
  const calls = decoded(page);
  const status = calls.filter((u) => u.startsWith("/api/files/git/status"));
  assert.equal(status.length, 1);
  assert.ok(status[0].includes("path=proj") && status[0].includes("agent=example_agent"));
  assert.ok(calls.findIndex((u) => u.startsWith("/api/files/git/project")) < calls.findIndex((u) => u.startsWith("/api/files/git/status")));
  assert.equal(calls.some((u) => u.includes("git/compare") || u.includes("git/log")), false);
});

test("an ordinary open of a project stays on Files and reads no status", async () => {
  const page = load("example_agent");
  assert.equal(await page.api.openGitProject("example_agent", "backend:atlas", "proj"), true);
  assert.equal(decoded(page).some((u) => u.startsWith("/api/files/git/status")), false);
});

test("a failed discovery returns false, shows no folder and reads no status", async () => {
  const page = load("example_agent", { fail: true });
  assert.equal(await page.api.openGitProject("example_agent", "backend:atlas", "proj", { section: "changes" }), false);
  const calls = decoded(page);
  assert.equal(calls.some((u) => u.startsWith("/api/files/list") && u.includes("path=proj")), false);
  assert.equal(calls.some((u) => u.startsWith("/api/files/git/status")), false);
});

test("a stale discovery does not switch to Changes after another project was opened", async () => {
  let release;
  const gate = new Promise((resolve) => { release = resolve; });
  const page = load("example_agent", { hold: { path: "old", gate } });
  const first = page.api.openGitProject("example_agent", "backend:atlas", "old", { section: "changes" });
  await new Promise((resolve) => setTimeout(resolve, 5));
  assert.equal(await page.api.openGitProject("example_agent", "backend:atlas", "proj", { section: "changes" }), true);
  release();
  assert.equal(await first, false);
  const status = decoded(page).filter((u) => u.startsWith("/api/files/git/status"));
  assert.equal(status.length, 1);
  assert.ok(status[0].includes("path=proj"));
});

test("outcome reasons: wrong agent, unknown root and a standalone page keep working", async () => {
  const page = load("example_agent");
  assert.deepEqual({ ...(await page.api.openGitProjectOutcome("example_agent", "backend:atlas", "proj", { section: "changes" })) }, { ok: true });
  assert.deepEqual({ ...(await page.api.openGitProjectOutcome("nova", "backend:atlas", "proj")) }, { ok: false, reason: "agent" });
  assert.deepEqual({ ...(await page.api.openGitProjectOutcome("example_agent", "backend:other", "proj")) }, { ok: false, reason: "root" });
  assert.deepEqual({ ...(await page.api.openGitProjectOutcome("", "backend:atlas", "proj")) }, { ok: false, reason: "invalid" });
});

test("a split pane forwards the project to the owner and returns its answer", async () => {
  const asked = [];
  const splitView = { gitOpen: async (request) => { asked.push(request); return { ok: true }; } };
  const page = load("example_agent", { pane: true, splitView });
  assert.equal(await page.api.openGitProject("example_agent", "backend:atlas", "proj", { section: "changes" }), true);
  assert.deepEqual(JSON.parse(JSON.stringify(asked)), [{ agent: "example_agent", root: "backend:atlas", path: "proj", section: "changes" }]);
  assert.equal(page.urls.length, 0, "the pane reads nothing itself");
  const refused = load("example_agent", { pane: true, splitView: { gitOpen: async () => ({ ok: false, reason: "timeout" }) } });
  assert.deepEqual({ ...(await refused.api.openGitProjectOutcome("example_agent", "backend:atlas", "proj")) }, { ok: false, reason: "timeout" });
  assert.equal(await refused.api.openGitProject("example_agent", "backend:atlas", "proj"), false);
  const none = load("example_agent", { pane: true });
  assert.deepEqual({ ...(await none.api.openGitProjectOutcome("example_agent", "backend:atlas", "proj")) }, { ok: false, reason: "panel" });
  assert.deepEqual({ ...(await page.api.openGitProjectOutcome("", "backend:atlas", "proj")) }, { ok: false, reason: "invalid" });
});
