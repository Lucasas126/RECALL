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
