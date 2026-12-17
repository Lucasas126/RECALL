const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");
const vm = require("node:vm");

// the pure helpers of the footer's dream indicator (loaded without the DOM)
const source = readFileSync(path.join(__dirname, "..", "..", "..", "src", "web", "static", "app.js"), "utf8");
const code = source.match(/function parseDreams[\s\S]*?\nlet dreamsKey/)[0].replace(/\nlet dreamsKey$/, "");
const context = vm.createContext({ tr: (text, values = {}) => text.replace(/\{(\w+)\}/g, (_, key) => values[key]) });
vm.runInContext(`${code}\nthis.api = { parseDreams, dreamSessionHash, dreamRemaining };`, context);
const plain = (value) => JSON.parse(JSON.stringify(value));
const NOW = Date.parse("2026-12-17T10:00:00+00:00");
const at = (minutes) => new Date(NOW + minutes * 60000).toISOString();

test("the response is parsed and malformed items are dropped", () => {
  const item = { agent_id: "atlas", agent_name: "Atlas", avatar: null, running: null, trigger: "chats", left: 3 };
  assert.deepEqual(plain(context.api.parseDreams([item, { agent_id: 3 }, null])), [item]);
  assert.deepEqual(plain(context.api.parseDreams([])), []);
  assert.deepEqual(plain(context.api.parseDreams("not a list")), []);
  assert.deepEqual(plain(context.api.parseDreams({ a: 1 })), []);
});

test("the session link addresses the agent's dream", () => {
  assert.equal(context.api.dreamSessionHash({ agent_id: "atlas", running: { session_id: "20261217-0400" } }), "#agents/atlas/dreams/20261217-0400");
});

test("what is left reads for every trigger", () => {
  const left = (fields) => context.api.dreamRemaining(fields, NOW);
  assert.equal(left({ trigger: "chats", left: 12 }), "12 chats left");
  assert.equal(left({ trigger: "messages", left: 0 }), "0 messages left");
  assert.equal(left({ trigger: "hours", next_run: at(-5) }), "any moment now");
  assert.equal(left({ trigger: "hours", next_run: at(25) }), "in 25 min");
  assert.equal(left({ trigger: "daily", next_run: at(180) }), "in 3 h");
  assert.equal(left({ trigger: "cron", next_run: at(60 * 24 * 5) }), "in 5 d");
  assert.equal(left({ trigger: null, next_run: null }), "");
});

test("the popover reuses the avatar renderer and the icon buttons of the automations panel", () => {
  const source = require("node:fs").readFileSync(require("node:path").join(__dirname, "..", "..", "..", "src", "web", "static", "app.js"), "utf8");
  const block = source.slice(source.indexOf("function renderRunningDreams"), source.indexOf('$("dream-running-toggle").addEventListener'));
  assert.match(block, /className: "automation-avatar"/);
  assert.match(block, /renderAvatar\(avatar, item\.avatar, item\.agent_name\)/);
  assert.equal((block.match(/icon-btn automation-action/g) || []).length, 1);   // one helper builds open, stop and start
  assert.match(block, /ICONS\.open/);
  assert.match(block, /ICONS\.stop/);
});

test("the popover is redrawn when the agent's picture style changes, so the circle setting shows at once", () => {
  const source = require("node:fs").readFileSync(require("node:path").join(__dirname, "..", "..", "..", "src", "web", "static", "app.js"), "utf8");
  const block = source.slice(source.indexOf("function renderRunningDreams"), source.indexOf('$("dream-running-toggle").addEventListener'));
  assert.match(block, /item\.avatar\?\.style \?\? ""/);   // part of the render key next to the picture version
  assert.match(block, /renderAvatar\(avatar, item\.avatar/);   // renderAvatar sets data-avatar-style="free", styled by .automation-avatar[data-avatar-style="free"]
});

test("idle rows start a dream through the Dream panel's endpoint, running rows keep open and stop, actions share one column", () => {
  const fs = require("node:fs"), path = require("node:path");
  const dir = path.join(__dirname, "..", "..", "..", "src", "web", "static");
  const source = fs.readFileSync(path.join(dir, "app.js"), "utf8"), css = fs.readFileSync(path.join(dir, "style.css"), "utf8");
  const block = source.slice(source.indexOf("function renderRunningDreams"), source.indexOf('$("dream-running-toggle").addEventListener'));
  assert.match(block, /ICONS\.play/);
  assert.match(block, /startRunningDream\(item, text\.lastChild\)/);
  assert.match(source, /\/dream\/start`, \{ method: "POST" \}/);
  for (const answer of ["started", "started_nothing_pending", "already_running"]) assert.match(source.slice(source.indexOf("async function startRunningDream")), new RegExp(answer));
  assert.match(css, /\.dream-running-actions \{[^}]*width: 74px/);
  assert.match(css, /#dream-running-body \{[^}]*width: max-content[^}]*max-height: min\(60vh, 420px\); overflow-y: auto/);
  assert.match(css, /@media \(pointer: coarse\) \{ \.dream-running-row \{ min-height: 44px; \} \.dream-running-actions \{ width: 90px; \} \.dream-running-row \.icon-btn \{ width: 44px; height: 44px; \} \}/);
});
