"use strict";
// The split view opens a pane fast: its frame loads while the chat is still being dragged, and the pane page skips what the
// page that owns the layout already does. Source contracts (the behaviour itself was measured in a real browser).
const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");

const dir = path.join(__dirname, "..", "..", "..", "src", "web", "static");
const app = readFileSync(path.join(dir, "app.js"), "utf8");
const split = readFileSync(path.join(dir, "splitview.js"), "utf8");
const css = readFileSync(path.join(dir, "style.css"), "utf8");
const grab = (source, start, end) => source.slice(source.indexOf(start), source.indexOf(end, source.indexOf(start)));

test("a dragged chat loads in a warm frame that the drop adopts instead of moving", () => {
  const dragstart = grab(split, "function startDrag(", "list.addEventListener(\"dragend\"");
  assert.match(dragstart, /warmUp\(payload\.agentId, payload\.chatId\)/);
  assert.match(split, /const ready = warm\.take\(keyOfPane\(pane\)\)/);
  assert.match(split, /if \(!ready\) row\.append\(wrap\)/, "a warm frame must not be appended again (moving an iframe reloads it)");
  const drop = grab(split, 'drop.addEventListener("drop"', "// each pane learns");
  assert.ok(drop.indexOf("dropChat(") < drop.indexOf("hideDrop()"), "the drop must take the warm frames before they are cleared");
  assert.match(grab(split, "const hideDrop", "list.addEventListener"), /cool\(\)/, "a cancelled drag must remove the warm frames");
});

test("warm frames stay invisible and do not take events", () => {
  assert.match(css, /\.split-pane\.warm \{[^}]*visibility: hidden[^}]*pointer-events: none/);
  assert.match(css, /html\.split-warm:not\(\.split-on\) #split-view(?:,[^{]*)? \{[^}]*visibility: hidden/);
});

test("a pane starts from its own address and skips the owner's work", () => {
  const show = grab(app, "async function showApp(user)", "$(\"login-form\")");
  const pane = grab(show, "if (IS_PANE) {", "await refreshPreferences({ preloaded });");
  assert.match(pane, /refreshPreferences\(\{ models: false, preloaded \}\)/, "the chat carries its own models");
  assert.match(pane, /selectAgent\(agent, \{ list: false \}\)/, "the pane has no sidebar to fill");
  assert.ok(!/savePreferences/.test(pane), "a pane must not write the default agent");
  assert.ok(pane.indexOf("requestModelProfiles()") > pane.indexOf("restoreChat(route)"), "the model profiles come after the chat in a pane");
  assert.ok(!/refreshSubscriptionUsage|refreshChats/.test(pane), "a pane asks for no usage and no list");
  assert.match(app, /if \(!IS_PANE\) api\("\/api\/version"\)/);
});

test("selectAgent keeps filling the list by default", () => {
  assert.match(app, /async function selectAgent\(agentId, \{ list = true \} = \{\}\)/);
  assert.match(app, /if \(list\) await refreshChats\(\);/);
});

test("the drop hints go away whenever the drag ends, is cancelled, leaves the window or returns to the sidebar", () => {
  const body = grab(split, "const hideDrop", "const carries");
  assert.match(body, /document\.addEventListener\("dragend"[^\n]*hideDrop\(\)/, "a dragend anywhere clears the overlay");
  assert.match(body, /document\.addEventListener\("drop"[^\n]*hideDrop\(\)/, "a drop anywhere (even on an invalid target) clears it");
  assert.match(body, /document\.addEventListener\("dragleave"[\s\S]*?relatedTarget === null[\s\S]*?hideDrop\(\)/, "leaving the window clears it");
  assert.match(body, /document\.addEventListener\("dragenter"[\s\S]*?sidebar\.contains\(event\.target\)[\s\S]*?drop\.hidden = true/, "back over the sidebar hides the overlay");
  assert.match(body, /drop\.hidden = false; \}/, "entering the overlay again shows it");
});

test("a file dropped on the chat keeps its own drag handling", () => {
  assert.match(app, /window\.addEventListener\("dragend", clear\)/);
  assert.match(grab(split, "const carries", "// each pane learns"), /if \(!carries\(event\)\) return;/, "the overlay ignores drags that carry files");
});
