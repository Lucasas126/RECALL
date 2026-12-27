// The usage meter in the split strip must sit at the window's right edge, not at the single-chat column's.
const test = require("node:test");
const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const path = require("node:path");

const css = readFileSync(path.join(__dirname, "..", "..", "..", "src", "web", "static", "style.css"), "utf8");

test("the split footer pads with a fixed edge, not the centred --gutter of the single column", () => {
  const rule = css.match(/^#split-footer \{[^}]*\}/m);
  assert.ok(rule, "#split-footer rule exists");
  assert.match(rule[0], /justify-content:\s*flex-end/);
  assert.doesNotMatch(rule[0], /var\(--gutter\)/);
  assert.match(rule[0], /padding:\s*2px 16px/);
});

test("the dreams indicator is one global block: it moves to the split footer next to the usage meter and back", () => {
  const split = readFileSync(path.join(__dirname, "..", "..", "..", "src", "web", "static", "splitview.js"), "utf8");
  assert.match(split, /footer\.prepend\(dreamBox\)/);
  assert.match(split, /underComposer\.prepend\(dreamBox\)/);
  assert.match(css, /^#split-footer #dream-running \{ margin-right: auto; \}/m);
  // alone in the single-chat strip it must not push the approval mode to the middle
  assert.doesNotMatch(css.match(/^#dream-running \{[^}]*\}/m)[0], /margin-(left|right):\s*auto/);
});

test("sidebar footer icon buttons stay circular while they shrink, with no special case for the automations button", () => {
  const rule = (css.match(/\.sidebar-footer > \.icon-btn\s*\{([^}]*)\}/) || [])[1] || "";
  assert.match(rule, /aspect-ratio:\s*1\s*\/\s*1/);
  assert.match(rule, /height:\s*auto/);
  assert.match(rule, /flex:\s*0 1 36px/);
  assert.match(rule, /min-width:\s*30px/);
  assert.doesNotMatch(css, /#tasks-open\[aria-haspopup\]/);
  assert.match(css, /@container \(max-width: 205px\)\s*\{\s*#user-avatar\s*\{\s*display:\s*none/);
});
