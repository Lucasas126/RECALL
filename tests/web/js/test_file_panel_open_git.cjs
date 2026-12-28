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

function load(agentId) {
  const elements = new Map();
  const document = {
    readyState: "complete", documentElement: fakeElement(),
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
  const fetch = (url) => { urls.push(String(url)); return answer(String(url)); };
  const context = vm.createContext({ document, window, console, fetch, getComputedStyle: () => ({ getPropertyValue: () => "400" }), module: { exports: {} }, state: { agentId }, URLSearchParams, encodeURIComponent });
  context.globalThis = context;
  const projects = readFileSync(path.join(__dirname, "..", "..", "..", "src", "web", "static", "gitprojects.js"), "utf8");
  vm.runInContext(projects, vm.createContext(Object.assign(context, { module: undefined })));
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
