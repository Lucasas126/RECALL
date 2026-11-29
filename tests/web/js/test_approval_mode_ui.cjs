const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");
const vm = require("node:vm");

const source = readFileSync(path.join(__dirname, "..", "..", "..", "src", "web", "static", "app.js"), "utf8");
const modes = source.match(/const APPROVAL_MODES = \[[\s\S]*?\r?\n\];/)[0];
const summary = source.match(/function approvalModeSummary\([\s\S]*?\r?\n\}\r?\n/)[0];
const icons = source.match(/const ICONS = \{[\s\S]*?\r?\n\};/)[0];
const iconOf = source.match(/function approvalModeIcon\([\s\S]*?\r?\n\}\r?\n/)[0];
const context = vm.createContext({});
vm.runInContext(`${icons}\n${modes}\n${iconOf}\n${summary}\nthis.ICONS = ICONS; this.approvalModeIcon = approvalModeIcon; this.APPROVAL_MODES = APPROVAL_MODES; this.approvalModeSummary = approvalModeSummary;`, context);
const tr = (text) => text;

test("the selector offers the four modes in order", () => {
  assert.deepEqual([...context.APPROVAL_MODES.map((m) => m.id)], ["manual", "normal", "smart", "unrestricted"]);
  for (const mode of context.APPROVAL_MODES) assert.ok(mode.hint.length > 10);
});

test("no chat open shows a neutral label", () => {
  assert.deepEqual({ ...context.approvalModeSummary(null, tr) }, { label: "Approval", source: "" });
});

test("the effective mode is shown and its source named", () => {
  const own = context.approvalModeSummary({ override: "smart", default: "normal", effective: "smart" }, tr);
  assert.equal(own.label, "Smart");
  assert.equal(own.source, "Chat setting");
  const inherited = context.approvalModeSummary({ override: null, default: "manual", effective: "manual" }, tr);
  assert.equal(inherited.label, "Manual");
  assert.equal(inherited.source, "User default");
});

test("Unrestricted is confirmed before the request, in the selector and in the settings", () => {
  assert.match(source, /if \(mode === "unrestricted" && !\(await confirmUnrestricted\(\)\)\) return;/);
  assert.match(source, /select\.value === "unrestricted" && select\.dataset\.last !== "unrestricted" && !\(await confirmUnrestricted\(\)\)/);
});

test("the approval card flags an action denied by a rule", () => {
  assert.match(source, /approval\.denied_by_rule/);
  assert.match(source, /Denied by your rules - asking because this chat is Unrestricted/);
});

test("each mode has its own icon: padlock, shield, brain, warning triangle", () => {
  const icons = context.APPROVAL_MODES.map((m) => m.icon);
  assert.deepEqual([...icons], ["lock", "shield", "brain", "warning"]);
  assert.equal(new Set(context.APPROVAL_MODES.map((m) => context.approvalModeIcon(m.id))).size, 4);
  for (const mode of context.APPROVAL_MODES) assert.match(context.approvalModeIcon(mode.id), /^<svg class="icon" viewBox="0 0 24 24" aria-hidden="true"/);
});

test("with no chat the button shows the neutral shield", () => {
  assert.equal(context.approvalModeIcon(undefined), context.ICONS.shield);
});

test("the menu marks the user's default mode, whichever mode the chat has", () => {
  assert.match(source, /if \(mode\?\.default === item\.id\) title\.append\(element\("span", \{ className: "approval-mode-tag"/);
});
