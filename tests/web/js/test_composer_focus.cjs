const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");
const vm = require("node:vm");

// restoreComposerFocus and focusComposer, loaded without a browser
const source = readFileSync(path.join(__dirname, "..", "..", "..", "src", "web", "static", "app.js"), "utf8");
const restore = source.match(/function restoreComposerFocus\([\s\S]*?\r?\n\}\r?\n/)[0];
const focus = source.match(/function focusComposer\([\s\S]*?\r?\n\}\r?\n/)[0];

function harness({ active, hasFocus = true, touch = false }) {
  const input = { focused: 0, focus() { this.focused += 1; } };
  const body = {};
  const other = {};
  const held = { input, body, other, none: null }[active];
  const context = vm.createContext({
    $: () => input,
    touchKeyboard: { matches: touch },
    document: { activeElement: held, body, hasFocus: () => hasFocus },
  });
  vm.runInContext(`${focus}\n${restore}\nthis.restoreComposerFocus = restoreComposerFocus;`, context);
  return { input, run: () => context.restoreComposerFocus() };
}

test("a reply ending in the page the user is in puts the caret back in the box", () => {
  for (const active of ["input", "body", "none"]) {
    const h = harness({ active });
    h.run();
    assert.equal(h.input.focused, 1, active);
  }
});

test("a reply ending never takes the focus from another field", () => {
  const h = harness({ active: "other" });
  h.run();
  assert.equal(h.input.focused, 0);
});

test("a reply ending in a page that is not the one in use (a split pane) never takes the focus", () => {
  const h = harness({ active: "body", hasFocus: false });
  h.run();
  assert.equal(h.input.focused, 0);
});

test("a touch screen is not given the on-screen keyboard", () => {
  const h = harness({ active: "input", touch: true });
  h.run();
  assert.equal(h.input.focused, 0);
});
