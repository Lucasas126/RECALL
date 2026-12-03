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
  const dragstart = grab(split, 'list.addEventListener("dragstart"', 'list.addEventListener("dragend"');
  assert.match(dragstart, /warmUp\(chat\.agentId, chat\.chatId\)/);
  assert.match(split, /const ready = warm\.get\(keyOfPane\(pane\)\)/);
  assert.match(split, /if \(!ready\) row\.append\(wrap\)/, "a warm frame must not be appended again (moving an iframe reloads it)");
  const drop = grab(split, 'drop.addEventListener("drop"', "// each pane learns");
  assert.ok(drop.indexOf("dropChat(") < drop.indexOf("hideDrop()"), "the drop must take the warm frames before they are cleared");
  assert.match(grab(split, "const hideDrop", "list.addEventListener"), /cool\(\)/, "a cancelled drag must remove the warm frames");
});

test("warm frames stay invisible and do not take events", () => {
  assert.match(css, /\.split-pane\.warm \{[^}]*visibility: hidden[^}]*pointer-events: none/);
  assert.match(css, /html\.split-warm:not\(\.split-on\) #split-view \{[^}]*visibility: hidden/);
});

test("a pane starts from its own address and skips the owner's work", () => {
  const show = grab(app, "async function showApp(user)", "$(\"login-form\")");
  const pane = grab(show, "if (IS_PANE) {", "await refreshPreferences();");
  assert.match(pane, /refreshPreferences\(\{ models: false \}\)/, "the chat carries its own models");
  assert.match(pane, /selectAgent\(agent, \{ list: false \}\)/, "the pane has no sidebar to fill");
  assert.ok(!/savePreferences/.test(pane), "a pane must not write the default agent");
  assert.ok(show.indexOf("requestModelProfiles()") > show.indexOf("showTab"), "the model profiles come after the chat in a pane");
  assert.match(app, /if \(!IS_PANE\) requestModelProfiles\(\)/);
  assert.match(app, /if \(!IS_PANE\) api\("\/api\/version"\)/);
});

test("selectAgent keeps filling the list by default", () => {
  assert.match(app, /async function selectAgent\(agentId, \{ list = true \} = \{\}\)/);
  assert.match(app, /if \(list\) await refreshChats\(\);/);
});
