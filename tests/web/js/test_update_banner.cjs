const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");
const vm = require("node:vm");

// the new-version banner logic of app.js, loaded without the DOM
const source = readFileSync(path.join(__dirname, "..", "..", "..", "src", "web", "static", "app.js"), "utf8");
const take = (name) => source.match(new RegExp(`(?:async )?function ${name}\\([\\s\\S]*?\\r?\\n\\}\\r?\\n`))[0];

function elements() {
  const make = () => ({ hidden: true, disabled: false, textContent: "", attrs: {}, setAttribute(k, v) { this.attrs[k] = v; } });
  return { "update-banner": make(), "update-banner-text": make(), "update-reload": make(), "update-dismiss": make() };
}

function load({ controller = {} } = {}) {
  const els = elements();
  const listeners = {};
  const reloads = [];
  const context = vm.createContext({
    UPDATE_CHECK_INTERVAL_MS: 300000,
    $: (id) => els[id],
    tr: (text) => text,
    navigator: { serviceWorker: { controller, addEventListener: (name, fn) => { listeners[name] = fn; } } },
    location: { reload: () => reloads.push(1) },
    document: { addEventListener() {}, visibilityState: "visible", currentScript: { src: "http://x/static/app.js?v=0.1-abc" } },
    window: { addEventListener() {} },
    setTimeout, clearTimeout, URL,
    MessageChannel: class {
      constructor() { this.port1 = {}; this.port2 = { channel: this }; }
    },
  });
  vm.runInContext(
    ["updateCheckDue", "showUpdateBanner", "pageStamp", "workerVersion", "offerUpdate", "watchForUpdates"].map(take).join("\n")
      + "\nObject.assign(this, { updateCheckDue, showUpdateBanner, pageStamp, workerVersion, offerUpdate, watchForUpdates });",
    context,
  );
  return { context, els, listeners, reloads };
}

test("a check is due the first time and then at most once per interval", () => {
  const { context } = load();
  assert.equal(context.updateCheckDue(1000, null), true);
  assert.equal(context.updateCheckDue(1000 + 299999, 1000), false);
  assert.equal(context.updateCheckDue(1000 + 300000, 1000), true);
});

test("the banner shows the message, Reload asks the waiting worker to take over and reloads once it does", () => {
  const { context, els, listeners, reloads } = load();
  const messages = [];
  const worker = { postMessage: (message) => messages.push(message) };
  context.showUpdateBanner(worker);
  assert.equal(els["update-banner"].hidden, false);
  assert.equal(els["update-banner-text"].textContent, "A new version of RECALL is available.");
  els["update-reload"].onclick();
  assert.equal(JSON.stringify(messages), JSON.stringify([{ type: "SKIP_WAITING" }]));
  assert.equal(reloads.length, 0);   // only after the new worker took control
  listeners.controllerchange();
  assert.equal(reloads.length, 1);
});

test("dismiss hides the banner without touching the worker", () => {
  const { context, els } = load();
  const messages = [];
  context.showUpdateBanner({ postMessage: (m) => messages.push(m) });
  els["update-dismiss"].onclick();
  assert.equal(els["update-banner"].hidden, true);
  assert.equal(messages.length, 0);
});

// a worker double: answers GET_VERSION with `version` (or never, when null) and records the other messages
function fakeWorker(version) {
  const messages = [];
  return {
    messages,
    postMessage(message, ports) {
      if (message.type === "GET_VERSION") {
        if (version !== null) setImmediate(() => ports[0].channel.port1.onmessage({ data: { version } }));
      } else messages.push(message);
    },
  };
}
const registration = (waiting) => ({ waiting, addEventListener() {} });

test("the page stamp is the ?v= of its own script URL", () => {
  assert.equal(load().context.pageStamp(), "0.1-abc");
});

test("a waiting worker of the page's own version takes over silently: no banner, no reload", async () => {
  const { context, els, reloads } = load();
  const worker = fakeWorker("0.1-abc");
  await context.offerUpdate(worker, "0.1-abc");
  assert.equal(els["update-banner"].hidden, true);
  assert.equal(JSON.stringify(worker.messages), JSON.stringify([{ type: "SKIP_WAITING" }]));
  assert.equal(reloads.length, 0);
});

test("a waiting worker of another version shows the banner and does not take over", async () => {
  const { context, els } = load();
  const worker = fakeWorker("0.2-def");
  await context.offerUpdate(worker, "0.1-abc");
  assert.equal(els["update-banner"].hidden, false);
  assert.equal(worker.messages.length, 0);
});

test("a worker that does not answer keeps the banner", async () => {
  const { context, els } = load();
  const worker = fakeWorker(null);
  const original = context.workerVersion;
  context.workerVersion = (w) => original(w, 10);
  await context.offerUpdate(worker, "0.1-abc");
  assert.equal(els["update-banner"].hidden, false);
  assert.equal(worker.messages.length, 0);
});

test("without a controller (first install) nothing is offered", async () => {
  const { context, els } = load({ controller: null });
  await context.offerUpdate(fakeWorker("0.2-def"), "0.1-abc");
  assert.equal(els["update-banner"].hidden, true);
});

test("a controllerchange to a worker of the page's version hides the banner", async () => {
  const { context, els, listeners } = load({ controller: fakeWorker("0.1-abc") });
  els["update-banner"].hidden = false;
  context.watchForUpdates(registration(null), "0.1-abc");
  await listeners.controllerchange();
  assert.equal(els["update-banner"].hidden, true);
});
