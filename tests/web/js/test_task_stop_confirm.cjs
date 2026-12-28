const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");
const vm = require("node:vm");

// The task card buttons (icon + label) and the confirmation before Stop, run against fake nodes and a fake api.
const source = readFileSync(path.join(__dirname, "..", "..", "..", "src", "web", "static", "app.js"), "utf8");
const code = source.slice(source.indexOf("// A task button with an inline icon"), source.indexOf("async function taskSteer"));
const iconsBlock = source.slice(source.indexOf("const ICONS = {"), source.indexOf("// a split-view pane"));

function load(answer) {
  const calls = [];
  const dialogs = [];
  const box = { hidden: false };
  const context = vm.createContext({
    console, calls, dialogs,
    tr: (text) => text,
    taskUrl: (id, suffix = "") => `/api/tasks/${id}${suffix}`,
    api: async (url, options) => { calls.push([url, options?.method]); },
    confirmDialog: async (options) => { dialogs.push(options); return answer; },
    ensureTaskPolling: () => {},
    showTaskError: () => {},
  });
  vm.runInContext(`${iconsBlock}\n${code}\nObject.assign(this, { ICONS, taskButtonIcon, taskStop });`, context);
  return { context, calls, dialogs, box };
}

test("Stop asks first with a danger confirmation and does not post on cancel", async () => {
  const { context, calls, dialogs, box } = load(false);
  await context.taskStop({ _taskId: "t1" }, box);
  assert.equal(calls.length, 0);
  assert.equal(dialogs.length, 1);
  const [spec] = dialogs;
  assert.deepEqual([spec.title, spec.confirmLabel, spec.cancelLabel, spec.danger], ["Stop the task?", "Stop", "Cancel", true]);
  assert.match(spec.message, /unsaved progress/);
});

test("Stop posts once after the confirmation", async () => {
  const { context, calls, dialogs, box } = load(true);
  await context.taskStop({ _taskId: "t1" }, box);
  assert.equal(dialogs.length, 1);
  assert.deepEqual(calls, [["/api/tasks/t1/stop", "POST"]]);
});

test("taskButtonIcon puts the SVG before the text label", () => {
  const { context } = load(true);
  const node = { html: "", text: "", replaceChildren() { this.html = ""; this.text = ""; }, insertAdjacentHTML(_, h) { this.html += h; }, append(t) { this.text += t; } };
  context.taskButtonIcon(node, context.ICONS.stop, "Stop");
  assert.match(node.html, /^<svg class="icon"/);
  assert.equal(node.text, "Stop");
  assert.ok(context.ICONS.chat.includes("<svg"));
});

test("both builders (card and tray) give Stop, Steer and Open chat an icon and keep the labels", () => {
  for (const [label, name, icon] of [["Stop", "stop", "ICONS.stop"], ["Steer", "steer", "ICONS.pencil"], ["Open chat", "open", "ICONS.chat"]]) {
    const pattern = new RegExp(`const ${name} = button\\(tr\\("${label}"\\)[\\s\\S]*?, ${icon.replace(".", "\\.")}\\);`, "g");
    assert.equal((source.match(pattern) || []).length, 2, `${label} in both builders`);
  }
  assert.equal((source.match(/const button = \(text, className, handler, icon\) =>/g) || []).length, 2);
});
