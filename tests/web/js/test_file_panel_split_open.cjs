const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");
const vm = require("node:vm");

// The file panel keeps its open/closed state when the page enters or leaves the split view. The panel script runs
// against a tiny fake DOM (every element accepts any call) and a fake storage.
const source = readFileSync(path.join(__dirname, "..", "..", "..", "src", "web", "static", "filepanel.js"), "utf8");

const classListOf = (classes) => ({ contains: (c) => classes.has(c), toggle: (c, on) => { if (on === undefined ? !classes.has(c) : on) classes.add(c); else classes.delete(c); return classes.has(c); }, add: (c) => classes.add(c), remove: (c) => classes.delete(c) });

function fakeElement(classes) {
  const target = { hidden: true, dataset: {}, style: { removeProperty() {}, setProperty() {} }, children: [], classList: classListOf(classes) };
  return new Proxy(target, {
    get(obj, key) {
      if (key in obj) return obj[key];
      if (key === "querySelector") return () => fakeElement(new Set());
      if (key === "querySelectorAll") return () => [];
      if (key === "getBoundingClientRect") return () => ({ width: 300, height: 100, left: 0, top: 0 });
      if (typeof key === "symbol") return undefined;
      return () => fakeElement(new Set());
    },
    set(obj, key, value) { obj[key] = value; return true; },
  });
}

function load({ stored = {}, narrow = false } = {}) {
  const classes = new Set();
  const root = fakeElement(classes);
  const elements = new Map();
  const document = {
    readyState: "complete",
    documentElement: root,
    getElementById: (id) => { if (!elements.has(id)) elements.set(id, fakeElement(new Set())); return elements.get(id); },
    createElement: () => fakeElement(new Set()),
    createElementNS: () => fakeElement(new Set()),
    createTextNode: () => fakeElement(new Set()),
    querySelector: () => fakeElement(new Set()),
    querySelectorAll: () => [],
    addEventListener() {},
  };
  const data = { ...stored };
  const storage = { getItem: (k) => (k in data ? data[k] : null), setItem: (k, v) => { data[k] = String(v); } };
  const window = { localStorage: storage, sessionStorage: { getItem: () => null, setItem() {} }, matchMedia: () => ({ matches: narrow }), addEventListener() {}, confirm: () => true };
  const context = vm.createContext({ document, window, console, fetch: () => Promise.reject(new Error("offline")), getComputedStyle: () => ({ getPropertyValue: () => "400" }), module: { exports: {} } });
  context.globalThis = context;
  vm.runInContext(source, context);
  return { api: context.module.exports, isOpen: () => classes.has("filepanel-open"), data };
}

const split = (api) => api.setShared(["example_agent", "nova"], { panes: 2, focusAgent: "nova" });
const single = (api) => api.setShared([]);

test("open panel stays open entering and leaving the split view, whatever the stored keys say", () => {
  const page = load({ stored: { filePanelOpen: "1" } });
  assert.equal(page.isOpen(), true);
  page.api.setOpen(true);                       // single-chat choice
  split(page.api);
  assert.equal(page.isOpen(), true);
  single(page.api);
  assert.equal(page.isOpen(), true);
});

test("open panel stays open when the split key is empty or stale", () => {
  const page = load({ stored: { filePanelOpen: "1", filePanelSharedOpen: "0" } });
  assert.equal(page.isOpen(), true);
  split(page.api);
  assert.equal(page.isOpen(), true);
  page.api.setOpen(true);
  single(page.api);
  assert.equal(page.isOpen(), true);
});

test("closed panel stays closed across both switches, even if the other key says open", () => {
  const page = load({ stored: { filePanelOpen: "0", filePanelSharedOpen: "1" } });
  assert.equal(page.isOpen(), false);
  split(page.api);
  assert.equal(page.isOpen(), false);
  single(page.api);
  assert.equal(page.isOpen(), false);
});

test("a reload after a switch restores what the user saw", () => {
  const page = load({ stored: { filePanelOpen: "1" } });
  split(page.api);
  assert.equal(page.data.filePanelSharedOpen, "1");
  assert.equal(page.data.filePanelOpen, "1");
});

test("narrow screens do not force the panel open and keep the wide choice", () => {
  const page = load({ stored: { filePanelOpen: "1", filePanelSharedOpen: "1" }, narrow: true });
  assert.equal(page.isOpen(), false);
  split(page.api);
  assert.equal(page.isOpen(), false);
  assert.equal(page.data.filePanelSharedOpen, "1");
});

test("the explorer re-renders keep the keyboard focus on the Git control that had it", () => {
  const src = readFileSync(path.join(__dirname, "..", "..", "..", "src", "web", "static", "filepanel.js"), "utf8");
  const start = src.search(/function renderExplorer\(/);   // whatever its parameters are
  assert.ok(start >= 0, "renderExplorer is defined");
  const end = src.indexOf("filesBody.replaceChildren(...nodes)", start);
  assert.ok(end > start, "renderExplorer draws with filesBody.replaceChildren");
  const body = src.slice(start, end);
  assert.match(body, /document\.activeElement/, "renderExplorer must remember the focused data-gp control before it redraws");
});
