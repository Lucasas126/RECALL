"use strict";
// Reloading with a chat to restore must not wait for the sidebar list: a slow or failed list request used to leave the
// chat unrestored. Source contracts of showApp and restoreChat.
const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");

const app = readFileSync(path.join(__dirname, "..", "..", "..", "src", "web", "static", "app.js"), "utf8");
const grab = (start, end) => app.slice(app.indexOf(start), app.indexOf(end, app.indexOf(start)));

test("the page opens the restored chat without awaiting the chat list", () => {
  const show = grab("async function showApp(user)", '$("login-form")');
  const owner = show.slice(show.indexOf("await refreshPreferences({ preloaded });"));
  assert.match(owner, /await selectAgent\(state\.preferences\.agent_id, \{ list: false \}\)/);
  assert.match(owner, /refreshChats\(\)\.catch\(\(\) => \{\}\)/, "the list loads in the background; the next poll recovers a failure");
  assert.ok(owner.indexOf("restoreChat(route)") < owner.indexOf("refreshChats()"), "the chat request goes out before the list");
  assert.ok(!/await refreshChats/.test(owner));
});

test("restoring a chat of another agent does not wait for the list either", () => {
  const restore = grab("async function restoreChat(route)", "// Keep the address bar");
  assert.match(restore, /await selectAgent\(target\.agentId, \{ list: false \}\)/);
});

test("falling back to the default agent keeps the list in the background", () => {
  const show = grab("async function showApp(user)", '$("login-form")');
  assert.match(show, /await selectAgent\(agentId, \{ list: false \}\)/);
});
