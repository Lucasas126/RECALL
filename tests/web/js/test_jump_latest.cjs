const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");
const vm = require("node:vm");

const dir = path.join(__dirname, "..", "..", "..", "src", "web", "static");
const source = readFileSync(path.join(dir, "app.js"), "utf8");
const css = readFileSync(path.join(dir, "style.css"), "utf8");
const code = source.match(/\/\/ ---- settings helpers[\s\S]*?\/\/ ---- end settings helpers/)[0];
const context = vm.createContext({});
vm.runInContext(`${code}\nthis.api = { isVisibleReplyText, jumpLatestView };`, context);
const api = context.api;

test("only visible reply text counts", () => {
  assert.equal(api.isVisibleReplyText("hello"), true);
  assert.equal(api.isVisibleReplyText("  \n"), false);
  assert.equal(api.isVisibleReplyText(""), false);
  assert.equal(api.isVisibleReplyText(null), false);
  assert.equal(api.isVisibleReplyText([{ type: "text", text: "hi" }]), true);
  assert.equal(api.isVisibleReplyText([{ type: "text", text: " " }, { type: "image_url" }]), false);
});

test("the button is fresh only above the bottom with a flagged reply, and returning clears the flag", () => {
  assert.deepEqual({ ...api.jumpLatestView(false, true) }, { hidden: false, fresh: true, flagged: true });
  assert.deepEqual({ ...api.jumpLatestView(false, false) }, { hidden: false, fresh: false, flagged: false });
  assert.deepEqual({ ...api.jumpLatestView(true, true) }, { hidden: true, fresh: false, flagged: false });
});

test("the flag is set only by visible text events of the open chat while reading above the bottom", () => {
  assert.match(source, /if \(!isCurrent\(request\) \|\| stuckToBottom \|\| !isVisibleReplyText\(chunk\)\) return;/);
  assert.match(source, /else if \(event === "text"\) \{ reply\.text\(payload\); noteReplyBelow\(request, payload\); \}/);
  assert.equal((source.match(/noteReplyBelow\(/g) || []).length, 2);  // definition + the text event only
});

test("a forced scroll (chat change, send, click) resets the flag; a redraw above the bottom does not", () => {
  assert.match(source, /if \(force\) \{ stuckToBottom = true; newReplyBelow = false; \}/);
  const render = source.match(/function renderMessages[\s\S]*?\n}\n/)[0];
  assert.doesNotMatch(render, /newReplyBelow/);
});

test("the button is neutral by default and takes the accent only when fresh", () => {
  const base = css.match(/^#jump-latest \{[^}]*\}/m)[0];
  assert.match(base, /border: 1px solid var\(--line\)/);
  assert.match(base, /background: var\(--panel\)/);
  assert.match(base, /color: var\(--muted\)/);
  assert.doesNotMatch(base, /--accent/);
  assert.match(css, /^#jump-latest\.fresh \{[^}]*var\(--accent\)/m);
});
