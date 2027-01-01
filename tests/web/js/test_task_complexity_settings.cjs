const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { test } = require("node:test");
const vm = require("node:vm");
const path = require("node:path");

const dir = path.join(__dirname, "../../../src/web/static");
const source = readFileSync(path.join(dir, "app.js"), "utf8");

test("the editor labels the checkbox and round-trips it independently of the preview", () => {
  const html = readFileSync(path.join(dir, "index.html"), "utf8");
  assert.match(html, /<label[^>]*><input id="agent-use-task-complexity" type="checkbox" aria-describedby="agent-task-complexity-hint">/);
  assert.match(source, /\$\("agent-use-task-complexity"\)\.checked = config\.use_task_complexity === true/);
  assert.match(source, /use_task_complexity: \$\("agent-use-task-complexity"\)\.checked/);
  assert.match(source, /\["agent-use-task-complexity-label", "Use task complexity to select the model"\]/);
});

test("only the latest request renders read-only tier hints; turning off hides them", async () => {
  const checkbox = { checked: true };
  const box = { hidden: true, textContent: "" };
  const state = { session: {}, agentForm: { originalId: "first" } };
  const requests = [];
  const context = {
    state, $: (id) => id === "agent-use-task-complexity" ? checkbox : box,
    api: (url) => new Promise((resolve) => requests.push({ url, resolve })),
    tr: (key) => key, profileRoleName: (role) => role,
  };
  const code = source.match(/let taskComplexityPreviewRequest[\s\S]*?\n\}/)[0];
  vm.runInNewContext(`${code}\nthis.preview = refreshTaskComplexityPreview;`, context);
  const first = context.preview();
  state.agentForm.originalId = "second";
  const second = context.preview();
  assert.match(requests[1].url, /agent_id=second/);
  requests[1].resolve({ low: "small", medium: "normal", high: "large" });
  await second;
  requests[0].resolve({ low: "stale" });
  await first;
  assert.equal(box.hidden, false);
  assert.equal(box.textContent, "worker_low: small · worker_medium: normal · worker_high: large");
  checkbox.checked = false;
  await context.preview();
  assert.equal(box.hidden, true);
  assert.equal(requests.length, 2);
});
