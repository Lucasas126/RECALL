const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");

const root = path.join(__dirname, "..", "..", "..", "src", "web", "static");
const app = readFileSync(path.join(root, "app.js"), "utf8");
const css = readFileSync(path.join(root, "style.css"), "utf8");

// No DOM here: this only guards that the step shows the stored result whole, in the usual compact block, which scrolls.
test("the result of a tool step is drawn whole, in a block that scrolls", () => {
  const draw = app.slice(app.indexOf("const argsText = actionArgsText(action);"), app.indexOf('item.dataset.tool = action.name;'));
  assert.match(draw, /String\(action\.result \?\? ""\)/);
  assert.doesNotMatch(draw, /slice\(|substring\(|substr\(/);
  assert.match(draw, /action-result/);
  assert.match(css, /details\.action pre \{[^}]*max-height: var\(--tool-block-max\);[^}]*overflow: auto/);
  assert.doesNotMatch(css, /\.action-result pre \{[^}]*max-height/);  // a long result scrolls in the usual compact block
});
