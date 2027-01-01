const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");
const vm = require("node:vm");

// The file panel keeps its open/closed state when the page enters or leaves the split view. The panel script runs
// against a tiny fake DOM (every element accepts any call) and a fake storage.
const source = readFileSync(path.join(__dirname, "..", "..", "..", "src", "web", "static", "filepanel.js"), "utf8");

const classListOf = (classes) => ({ contains: (c) => classes.has(c), toggle: (c, on) => { if (on === undefined ? !classes.has(c) : on) classes.add(c); else classes.delete(c); return classes.has(c); }, add: (c) => classes.add(c), remove: (c) => classes.delete(c) });

function fakeElement(classes, tag) {
  const target = { hidden: true, dataset: {}, style: { removeProperty() {}, setProperty() {} }, children: [], classList: classListOf(classes) };
  Object.assign(target, {
    tag, attrs: {}, listeners: {},
    append(...nodes) { this.children.push(...nodes.flatMap((node) => node.tag === "fragment" ? node.children : [node])); },
    replaceChildren(...nodes) { this.children = []; this.append(...nodes); },
    setAttribute(name, value) { this.attrs[name] = value; },
    addEventListener(type, cb) { this.listeners[type] = cb; },
  });
  return new Proxy(target, {
    get(obj, key) {
      if (key in obj) return obj[key];
      if (key === "querySelector") return () => fakeElement(new Set());
      if (key === "querySelectorAll") return () => [];
      if (key === "getBoundingClientRect") return () => ({ width: 300, height: 100, left: 0, top: 0 });
      if (key === "then" || typeof key === "symbol") return undefined;
      return () => fakeElement(new Set());
    },
    set(obj, key, value) { obj[key] = value; return true; },
  });
}

function load({ stored = {}, narrow = false, fetch = () => Promise.reject(new Error("offline")), tr } = {}) {
  const classes = new Set();
  const root = fakeElement(classes);
  const elements = new Map();
  const document = {
    readyState: "complete",
    documentElement: root,
    getElementById: (id) => { if (!elements.has(id)) elements.set(id, fakeElement(new Set())); return elements.get(id); },
    createElement: (tag) => fakeElement(new Set(), tag),
    createDocumentFragment: () => fakeElement(new Set(), "fragment"),
    createElementNS: () => fakeElement(new Set()),
    createTextNode: () => fakeElement(new Set()),
    querySelector: () => fakeElement(new Set()),
    querySelectorAll: () => [],
    addEventListener() {},
  };
  const data = { ...stored };
  const storage = { getItem: (k) => (k in data ? data[k] : null), setItem: (k, v) => { data[k] = String(v); } };
  const window = { localStorage: storage, sessionStorage: { getItem: () => null, setItem() {} }, matchMedia: () => ({ matches: narrow }), addEventListener() {}, confirm: () => true };
  const context = vm.createContext({ document, window, console, URLSearchParams, fetch, tr, getComputedStyle: () => ({ getPropertyValue: () => "400" }), module: { exports: {} } });
  context.globalThis = context;
  vm.runInContext(source, context);
  return { api: context.module.exports, isOpen: () => classes.has("filepanel-open"), data, elements };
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


test("the localized JavaScript notice only accompanies HTML frames and is replaced on refresh", async () => {
  const requests = [];
  const page = load({
    tr: (key) => key === "JavaScript is disabled in this preview." ? "JavaScript está desactivado en esta vista previa." : key,
    fetch: async (url) => {
      const { pathname, searchParams } = new URL(url, "https://example.test");
      requests.push(pathname);
      assert.equal(pathname, "/api/files/info");
      return { ok: true, json: async () => ({ kind: searchParams.get("path").endsWith(".htm") ? "html" : "image" }) };
    },
  });
  const flush = () => new Promise(setImmediate);
  for (const [file, kind] of [["demo.htm", "html"], ["demo.png", "image"]]) {
    const tab = page.api.openCard({ agent: "example_agent", root: "notes", path: file, name: file });
    await flush();
    const panel = page.elements.get("fp-body").children.find((node) => node.id === `fp-panel-${tab.id}`);
    const [header, body] = panel.children;
    if (kind === "image") {
      assert.deepEqual(body.children.map((node) => node.className), ["fp-image"]);
      continue;
    }
    function checkPreview() {
      assert.equal(body.children.length, 2, body.children.map((node) => String(node.textContent)).join(" | "));
      const [notice, frame] = body.children;
      assert.equal(notice.className, "fp-html-notice");
      assert.equal(notice.textContent, "JavaScript está desactivado en esta vista previa.");
      assert.equal(frame.tag, "iframe");
      assert.equal(frame.attrs.sandbox, "");
      assert.equal(frame.referrerPolicy, "no-referrer");
      assert.match(frame.src, /^\/api\/files\/content\?/);
      return frame;
    }
    const initial = checkPreview();
    header.children[1].children.find((node) => node.title === "Refresh").listeners.click();
    await flush();
    assert.notEqual(checkPreview(), initial);
  }
  assert.deepEqual(requests, Array(3).fill("/api/files/info"));
});
