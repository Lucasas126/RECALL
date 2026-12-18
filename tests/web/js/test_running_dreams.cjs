const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");
const vm = require("node:vm");

// the pure helpers of the footer's dream indicator (loaded without the DOM)
const source = readFileSync(path.join(__dirname, "..", "..", "..", "src", "web", "static", "app.js"), "utf8");
const code = source.match(/function parseDreams[\s\S]*?\nlet dreamsKey/)[0].replace(/\nlet dreamsKey$/, "").replace(/\nconst dreamsShowHidden = .*\n/, "\n");
const context = vm.createContext({ tr: (text, values = {}) => text.replace(/\{(\w+)\}/g, (_, key) => values[key]) });
vm.runInContext(`${code}\nthis.api = { parseDreams, dreamSessionHash, dreamRemaining, listedDreams, dreamSummary, dreamRowText };`, context);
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

test("every dream-capable agent is listed, hidden ones only on request or while dreaming", () => {
  const list = (items, show) => Array.from(context.api.listedDreams(items, show)).map((item) => item.agent_id);
  const items = [
    { agent_id: "atlas", hidden: false, running: null }, { agent_id: "scribe", hidden: true, running: null },
    { agent_id: "nova", hidden: true, running: { session_id: "s1" } },
  ];
  assert.deepEqual(list(items, false), ["atlas", "nova"]);   // a running hidden dream is always listed
  assert.deepEqual(list(items, true), ["atlas", "scribe", "nova"]);
  assert.deepEqual(list([], false), []);
  const mixed = [{ agent_id: "scribe", hidden: true }, { agent_id: "atlas", hidden: false }, { agent_id: "nova", hidden: true, running: {} }, { agent_id: "sage", hidden: false }];
  assert.deepEqual(list(mixed, true), ["atlas", "sage", "scribe", "nova"]);   // visible agents first, the hidden group last
  assert.deepEqual(list(mixed, false), ["atlas", "sage", "nova"]);   // a dreaming hidden agent stays, in the hidden group at the end
});

test("the summary counts listed agents only and reads the same in the popover and the wide label", () => {
  const sum = (items) => context.api.dreamSummary(items, NOW);
  assert.equal(sum([]), "Dreams");
  assert.equal(sum([{ agent_name: "Atlas", running: null, trigger: "chats", left: 4 }]), "Atlas: 4 chats left");
  assert.equal(sum([{ agent_name: "Atlas", running: null, trigger: null }]), "Dreams");
  assert.equal(sum([{ agent_name: "Atlas", running: {} }, { agent_name: "Nova", running: null }]), "Dreaming: Atlas");
  assert.equal(sum([{ agent_name: "A", running: {} }, { agent_name: "B", running: {} }]), "2 dreaming");
});

test("a row says what is left, 'manual' without a trigger, and how many chats wait for review", () => {
  const row = (item) => context.api.dreamRowText(item, NOW);
  assert.equal(row({ trigger: "chats", left: 3, pending: 5 }), "3 chats left \u00b7 5 to review");
  assert.equal(row({ trigger: null, pending: 0 }), "manual \u00b7 0 to review");
  assert.equal(row({ trigger: "hours", next_run: at(180) }), "in 3 h \u00b7 0 to review");
  assert.equal(row({ running: { cancelling: false }, pending: 4 }), "Dreaming\u2026");
  assert.equal(row({ running: { cancelling: true }, pending: 4 }), "Stopping the dream\u2026");
});

test("narrow screens collapse the indicator to the moon; the choice of hidden agents is a user preference", () => {
  const fs = require("node:fs"), path = require("node:path");
  const dir = path.join(__dirname, "..", "..", "..", "src", "web", "static");
  const app = fs.readFileSync(path.join(dir, "app.js"), "utf8"), css = fs.readFileSync(path.join(dir, "style.css"), "utf8"), html = fs.readFileSync(path.join(dir, "index.html"), "utf8");
  assert.match(app, /insertAdjacentHTML\("afterbegin", ICONS\.moon\)/);
  assert.match(css, /@media \(max-width: 520px\) \{[^@]*#dream-running-label \{ display: none; \}/);
  assert.match(css, /#dream-running #dream-running-toggle \{ min-height: 21px; padding: 3px 10px; margin: -11px -4px; border: solid transparent; border-width: 11px 4px; background-clip: padding-box;/);   // 21px like its neighbours, 41px hit area
  assert.match(html, /<span id="dream-running-icon"[^>]*><i id="dream-running-dot"/);   // the dot sits on the moon
  const block = app.slice(app.indexOf("function renderRunningDreams"), app.indexOf("async function startRunningDream"));
  assert.match(block, /holder\.hidden = items\.length === 0/);   // the moon stays while some agent can dream, even when none is listed
  assert.match(block, /icon-btn dream-running-hidden/);
  assert.match(block, /if \(firstHidden >= 0\) rows\.splice\(firstHidden, 0, element\("div", \{ className: "dream-running-sep", role: "separator", textContent: tr\("Hidden"\)/);   // no hidden row listed: no separator
  assert.match(css, /\.dream-running-sep::before, \.dream-running-sep::after \{ content: ""; flex: 1; height: 1px;/);
  assert.match(css, /\.dream-running-icon \.icon \{ width: 13px; height: 13px; \}/);   // the glyph is as big as the approval icon, the hit area stays 40px
  assert.doesNotMatch(css, /\.dream-running-dot \{ position: absolute/);   // the dot sits beside the moon, not over its corner
  assert.match(block, /showHidden \? ICONS\.eye : ICONS\.eyeOff/);   // the icon of the side panel's hidden toggle
  assert.match(block, /dreams_show_hidden: next/);
  assert.match(block, /\$\{showHidden \? "Hide" : "Show"\} hidden agents/);
});

test("the dreams, usage and context popovers use the approval menu's text font, the buttons keep theirs", () => {
  const css = readFileSync(path.join(__dirname, "..", "..", "..", "src", "web", "static", "style.css"), "utf8");
  assert.match(css, /#approval-mode-menu \{[^}]*font-family: var\(--sans, inherit\);/);
  assert.match(css, /\n#dream-running-body, #claude-usage-body, #context-usage-body \{ font-family: var\(--sans, inherit\); \}/);
  assert.match(css, /#dream-running \{[^}]*font: 12px\/1\.3 var\(--mono\);/);
  assert.match(css, /#claude-usage \{[^}]*font: 12px\/1\.3 var\(--mono\);/);
});

test("the usage popover fits its content without wrapping and stays compact", () => {
  const css = readFileSync(path.join(__dirname, "..", "..", "..", "src", "web", "static", "style.css"), "utf8");
  const body = css.match(/#claude-usage-body \{[^}]*\}/)[0];
  assert.match(body, /width: max-content;/);
  assert.match(body, /white-space: nowrap;/);
  assert.match(body, /max-width: min\(340px, /);
  assert.match(body, /padding: 8px 10px;/);
  assert.doesNotMatch(css, /overflow-wrap: anywhere/.test(css.match(/#usage-profile-controls \{[^}]*\}/)[0]) ? /^$/ : /^\b$/);   // labels truncate, they do not break mid-word
  assert.match(css, /\.usage-account \{[^}]*text-overflow: ellipsis;/);
});
