const assert = require("node:assert/strict");
const path = require("node:path");
const { test } = require("node:test");

const D = require(path.join(__dirname, "..", "..", "..", "src", "web", "static", "dashboard.js"));

// a DOM just big enough for mount(): elements keep children, text and listeners
class Node {
  constructor(tag = "div") { this.tag = tag; this.children = []; this.listeners = {}; this.hidden = false; this.dataset = {}; this.attrs = {}; this.scrollTop = 0; this.textContent = ""; this.value = ""; this.className = ""; this.classList = { toggle() {}, add() {}, remove() {} }; }
  append(...items) { for (const item of items) if (item && typeof item === "object") this.children.push(item); }
  replaceChildren(...items) { this.children = []; this.append(...items); }
  addEventListener(type, fn) { (this.listeners[type] ||= []).push(fn); }
  fire(type, event = {}) { for (const fn of this.listeners[type] || []) fn({ target: this, ...event }); }
  setAttribute(name, value) { this.attrs[name] = value; }
  removeAttribute(name) { delete this.attrs[name]; }
  contains(other) { return other === this || this.children.some((child) => child.contains?.(other)); }
  closest() { return new Node(); }
  querySelector() { return null; }
  querySelectorAll() { return []; }
  set innerHTML(value) { this.html = value; }
}

function harness({ autoMs } = {}) {
  const nodes = new Map();
  const $ = (id) => { if (!nodes.has(id)) nodes.set(id, new Node()); return nodes.get(id); };
  const docListeners = {};
  const doc = { hidden: false, activeElement: null, getSelection: () => null, createElement: (tag) => new Node(tag), createElementNS: (ns, tag) => new Node(tag), addEventListener: (type, fn) => { (docListeners[type] ||= []).push(fn); } };
  global.document = doc;
  const winListeners = {};
  const oldAdd = globalThis.addEventListener;
  globalThis.addEventListener = (type, fn) => { (winListeners[type] ||= []).push(fn); };
  $("dashboard-view").hidden = true;
  const requests = [];
  const pending = [];
  const clockState = { now: 1000, timers: new Map(), next: 1 };
  const timers = {
    now: () => clockState.now,
    setTimer: (fn, ms) => { const id = clockState.next++; clockState.timers.set(id, { fn, at: clockState.now + ms }); return id; },
    clearTimer: (id) => clockState.timers.delete(id),
  };
  const control = { fail: false, body: null };
  const body = (url) => (control.body ? control.body(url) : { kpis: [], charts: [], tables: [], url });
  const respond = (url, etag, signal) => new Promise((resolve, reject) => {
    requests.push(url);
    if (control.fail) { pending.push(() => reject(new Error("server down"))); return; }
    signal?.addEventListener?.("abort", () => reject(new Error("aborted")));
    pending.push(() => resolve(etag ? { status: 304, etag } : { status: 200, etag: `"e${requests.length}"`, body: body(url) }));
  });
  let usersCalls = 0;
  const aborts = [];
  const holdUsers = { on: false, release: null };
  const dash = D.mount({
    $, tr: (text) => text, sanitizeSvg: (svg) => svg, theme: () => "light", timers,
    conditional: respond,
    users: (signal) => { usersCalls += 1; aborts.push(signal); return new Promise((resolve, reject) => { signal.addEventListener("abort", () => reject(new Error("aborted"))); if (!holdUsers.on) resolve([{ id: "user-a", name: "User A" }]); else holdUsers.release = () => resolve([{ id: "user-a", name: "User A" }]); }); },
  });
  const flush = async () => { for (let i = 0; i < 10; i += 1) await Promise.resolve(); };
  const answer = async () => { while (pending.length) pending.shift()(); await flush(); };
  const tick = async (ms) => {
    const end = clockState.now + ms;
    for (;;) {
      const due = [...clockState.timers].filter(([, t]) => t.at <= end).sort((a, b) => a[1].at - b[1].at)[0];
      if (!due) break;
      clockState.timers.delete(due[0]); clockState.now = due[1].at; due[1].fn(); await flush();
    }
    clockState.now = end;
  };
  const emit = (target, type) => { for (const fn of target[type] || []) fn({}); };
  return { control, aborts, holdUsers, $, dash, doc, requests, answer, flush, tick, usersCalls: () => usersCalls, docListeners, winListeners, clockState, restore: () => { delete global.document; globalThis.addEventListener = oldAdd; }, emit };
}

// a Tokens body the way the server sends it: only the chosen variant of each pair, plus the histogram that marks the cache section
function tokensBody(url) {
  const model = /variant=model/.test(url);
  const ids = ["tokens_area", model ? "tokens_provider_model" : "tokens_provider", "tokens_io", "tokens_share", "tokens_unknown",
    model ? "cache_retention_model" : "cache_retention_provider", "cache_retention_histogram", model ? "cache_reuse_model" : "cache_reuse_provider"];
  return { kpis: [], tables: [], url, charts: ids.map((id) => ({ spec: { id, title: id, series: [], markers: [], empty_reason: "none" }, svg: "<svg></svg>" })) };
}

function toggleButtons(h) {
  const find = (node) => (node.tag === "button" && node.attrs && "aria-pressed" in node.attrs ? [node] : (node.children || []).flatMap(find));
  return find(h.$("dashboard-body"));
}

test("the Provider / Model toggle asks the server for the other variant, once, and keeps the choice on later ticks", async () => {
  const h = harness();
  h.control.body = tokensBody;
  h.dash.show();
  h.$("dashboard-nav").children.find((b) => b.dataset.section === "tokens").fire("click");
  await h.answer();
  assert.match(h.requests.at(-1), /dashboard\/tokens\?.*variant=provider/);
  let [provider, model] = toggleButtons(h);
  assert.equal(provider.attrs["aria-pressed"], "true");
  const before = h.requests.length;
  provider.fire("click");
  await h.answer();
  assert.equal(h.requests.length, before, "the active variant is not requested again");
  model.fire("click");
  assert.equal(model.attrs["aria-pressed"], "true");
  assert.equal(provider.attrs["aria-pressed"], "false");
  await h.answer();
  assert.equal(h.requests.length, before + 1);
  assert.match(h.requests.at(-1), /variant=model/);
  [provider, model] = toggleButtons(h);
  assert.equal(model.attrs["aria-pressed"], "true", "painted from the model variant");
  await h.tick(60000);
  await h.answer();
  assert.match(h.requests.at(-1), /variant=model/, "the auto refresh keeps the chosen variant");
  assert.equal(h.requests.filter((u) => /dashboard\/tokens/.test(u)).every((u) => /variant=/.test(u)), true);
  h.restore();
});

test("the other sections never send a variant", async () => {
  const h = harness();
  h.dash.show();
  await h.answer();
  assert.doesNotMatch(h.requests[0], /variant/);
  h.restore();
});

test("opening loads the section once, the users once and arms the 1 minute timer", async () => {
  const h = harness();
  h.dash.show();
  await h.answer();
  assert.equal(h.requests.length, 1);
  assert.equal(h.usersCalls(), 1);
  await h.tick(59000);
  assert.equal(h.requests.length, 1);
  await h.tick(1000);
  assert.equal(h.requests.length, 2);
  assert.match(h.requests[1], /^\/api\/admin\/dashboard\/overview/);
  h.restore();
});

test("a language change while the dashboard is closed fetches nothing", async () => {
  const h = harness();
  h.dash.relabel();
  await h.flush();
  assert.equal(h.usersCalls(), 0);
  assert.equal(h.requests.length, 0);
  h.restore();
});

test("the network section and its ticks never ask for users; going back does", async () => {
  const h = harness();
  h.dash.show();
  await h.answer();
  h.dash.hide();
  h.dash.show();
  h.$("dashboard-nav").children.length;   // sections are drawn by paintNav
  const buttons = h.$("dashboard-nav").children;
  const network = buttons.find((b) => b.dataset.section === "network");
  network.fire("click");
  await h.answer();
  const before = h.usersCalls();
  await h.tick(60000);
  await h.answer();
  await h.tick(60000);
  await h.answer();
  assert.equal(h.usersCalls(), before, "ticks on the network section fetch no users");
  assert.ok(h.requests.filter((u) => u.includes("/network")).length >= 3);
  h.restore();
});

test("hidden tab: no request; visible again: one catch-up; closing: nothing more", async () => {
  const h = harness();
  h.dash.show();
  await h.answer();
  h.doc.hidden = true; h.emit(h.docListeners, "visibilitychange");
  await h.tick(3600000);
  assert.equal(h.requests.length, 1);
  h.doc.hidden = false; h.emit(h.docListeners, "visibilitychange");
  await h.answer();
  assert.equal(h.requests.length, 2);
  h.dash.hide();
  await h.tick(3600000);
  assert.equal(h.requests.length, 2);
  h.dash.show();
  await h.answer();
  assert.equal(h.requests.length, 3, "reopening loads once");
  h.restore();
});

test("pagehide pauses and pageshow resumes", async () => {
  const h = harness();
  h.dash.show();
  await h.answer();
  h.emit(h.winListeners, "pagehide");
  await h.tick(3600000);
  assert.equal(h.requests.length, 1);
  h.emit(h.winListeners, "pageshow");
  await h.answer();
  assert.equal(h.requests.length, 2);
  h.restore();
});

test("the selector: manual stops ticks, a choice re-arms, and it survives a section switch", async () => {
  const h = harness();
  h.dash.show();
  await h.answer();
  const auto = h.$("dashboard-auto");
  assert.equal(auto.children.length, 8);
  assert.equal(auto.children.filter((o) => o.selected).length, 1);
  assert.equal(auto.children.find((o) => o.selected).value, "60000");
  auto.fire("change", { target: { value: "0" } });
  await h.tick(7200000);
  assert.equal(h.requests.length, 1);
  auto.fire("change", { target: { value: "10000" } });
  const nav = h.$("dashboard-nav").children;
  nav.find((b) => b.dataset.section === "tokens").fire("click");
  await h.answer();
  assert.equal(h.requests.length, 2);
  await h.tick(10000);
  await h.answer();
  assert.equal(h.requests.length, 3);
  assert.match(h.requests[2], /dashboard\/tokens/);
  h.restore();
});

test("manual refresh and filter changes reset the timer and abort the load in flight", async () => {
  const h = harness();
  h.dash.show();
  await h.answer();
  await h.tick(40000);
  h.$("dashboard-refresh").fire("click");
  await h.answer();
  assert.equal(h.requests.length, 2);
  await h.tick(59000);
  assert.equal(h.requests.length, 2, "the countdown restarted at the manual load");
  h.$("dashboard-range").fire("change", { target: { value: "7d" } });
  h.$("dashboard-range").fire("change", { target: { value: "90d" } });
  await h.answer();
  assert.equal(h.requests.length, 4);
  assert.match(h.requests[3], /range=90d/);
  h.restore();
});

test("an unchanged answer is not painted again", async () => {
  const h = harness();
  h.dash.show();
  await h.answer();
  const body = h.$("dashboard-body");
  const first = body.children[body.children.length - 1];
  await h.tick(60000);
  await h.answer();
  assert.equal(body.children[body.children.length - 1], first, "the same nodes stay in place");
  h.restore();
});

test("a failed tick shows its error and the next tick still runs", async () => {
  const h = harness();
  h.dash.show();
  await h.answer();
  h.control.fail = true;
  await h.tick(60000);
  await h.answer();
  assert.equal(h.$("dashboard-error").textContent, "server down");
  h.control.fail = false;
  await h.tick(60000);
  await h.answer();
  assert.equal(h.requests.length, 3);
  assert.equal(h.$("dashboard-error").textContent, "");
  h.restore();
});

test("reopening on the network section fetches no users; leaving it does", async () => {
  const h = harness();
  h.dash.show();
  await h.answer();
  h.$("dashboard-nav").children.find((b) => b.dataset.section === "network").fire("click");
  await h.answer();
  h.dash.hide();
  const before = h.usersCalls();
  h.dash.show();
  await h.answer();
  assert.equal(h.usersCalls(), before);
  h.$("dashboard-nav").children.find((b) => b.dataset.section === "errors").fire("click");
  await h.answer();
  assert.equal(h.usersCalls(), before + 1);
  h.restore();
});

test("closing aborts a slow request without reporting an error", async () => {
  const h = harness();
  h.dash.show();
  h.dash.hide();
  await h.answer();
  assert.equal(h.$("dashboard-error").textContent, "");
  h.restore();
});

test("hiding the page aborts the users request and returning asks again once", async () => {
  const h = harness();
  h.holdUsers.on = true;
  h.dash.show();
  await h.answer();
  assert.equal(h.usersCalls(), 1);
  h.doc.hidden = true; h.emit(h.docListeners, "visibilitychange");
  assert.equal(h.aborts[0].aborted, true);
  h.holdUsers.on = false;
  h.doc.hidden = false; h.emit(h.docListeners, "visibilitychange");
  await h.answer();
  assert.equal(h.usersCalls(), 2);
  h.emit(h.docListeners, "visibilitychange");
  assert.equal(h.usersCalls(), 2, "loaded users are not asked again");
  h.restore();
});

test("pagehide aborts the users request", async () => {
  const h = harness();
  h.holdUsers.on = true;
  h.dash.show();
  h.emit(h.winListeners, "pagehide");
  assert.equal(h.aborts[0].aborted, true);
  h.restore();
});

test("opening or relabelling while hidden requests nothing until the page is visible", async () => {
  const h = harness();
  h.doc.hidden = true;
  h.dash.show();
  h.dash.relabel();
  await h.answer();
  assert.equal(h.requests.length, 0);
  assert.equal(h.usersCalls(), 0);
  await h.tick(3600000);
  assert.equal(h.requests.length, 0);
  h.doc.hidden = false; h.emit(h.docListeners, "visibilitychange");
  await h.answer();
  assert.equal(h.requests.length, 1);
  assert.equal(h.usersCalls(), 1);
  await h.tick(60000);
  assert.equal(h.requests.length, 2);
  h.restore();
});
