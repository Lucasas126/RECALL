const test = require("node:test");
const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const path = require("node:path");

const css = readFileSync(path.join(__dirname, "..", "..", "..", "src", "web", "static", "style.css"), "utf8");

test("every chat shown in a column gets a visible selected look, the focused one a full bar", () => {
  assert.match(css, /#chat-list li\.in-pane \{ background: var\(--accent-soft\)/);
  assert.match(css, /#chat-list li\.in-pane::before/);
  assert.match(css, /#chat-list li\.pane-focus::before \{[^}]*background: var\(--accent\)/);
});
