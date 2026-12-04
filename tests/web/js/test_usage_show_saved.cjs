const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");
const vm = require("node:vm");

const source = readFileSync(path.join(__dirname, "..", "..", "..", "src", "web", "static", "app.js"), "utf8");
const code = source.slice(source.indexOf("const usageShowTimers"), source.indexOf("// ---- end usage meter settings"));

function setup(apiImpl) {
  const els = {};
  const el = (id) => (els[id] ??= {
    id, checked: false, disabled: false, textContent: "", handlers: {},
    classList: { on: false, toggle(_, force) { this.on = force; } },
    addEventListener(type, fn) { this.handlers[type] = fn; },
  });
  const timers = [];
  const context = vm.createContext({
    USAGE_SHOW_TOGGLES: [["usage-show-claude", "usage_show_claude"]],
    $: el, state: { preferences: {} }, renderUsage() {}, tr: (t) => t,
    api: apiImpl, setTimeout: (fn) => timers.push(fn) && timers.length, clearTimeout() {},
  });
  vm.runInContext(code, context);
  return { els, el, timers, context };
}

test("a saved usage toggle shows Saved, then clears it", async () => {
  const { el, timers } = setup(async () => ({ usage_show_claude: true }));
  el("usage-show-claude").checked = true;
  await el("usage-show-claude").handlers.change();
  assert.equal(el("usage-show-claude-status").textContent, "Saved");
  assert.equal(el("usage-show-claude-status").classList.on, false);
  timers.at(-1)();
  assert.equal(el("usage-show-claude-status").textContent, "");
});

test("a failed save reverts the box and shows the error", async () => {
  const { el } = setup(async () => { throw new Error("boom"); });
  el("usage-show-claude").checked = true;
  await el("usage-show-claude").handlers.change();
  assert.equal(el("usage-show-claude").checked, false);
  assert.equal(el("usage-show-claude-status").textContent, "boom");
  assert.equal(el("usage-show-claude-status").classList.on, true);
});
