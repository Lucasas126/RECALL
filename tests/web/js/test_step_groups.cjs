const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");
const vm = require("node:vm");

// the auto-fold helpers, loaded without the DOM
const source = readFileSync(path.join(__dirname, "..", "..", "..", "src", "web", "static", "app.js"), "utf8");
const runs = source.match(/function stepGroupRuns\([\s\S]*?\r?\n\}\r?\n/)[0];
const label = source.match(/function stepGroupLabel\([\s\S]*?\r?\n\}\r?\n/)[0];
const summary = source.match(/function stepGroupSummary\([\s\S]*?\r?\n\}\r?\n/)[0];
const placement = source.match(/function stepGroupPlacement\([\s\S]*?\r?\n\}\r?\n/)[0];
const toClose = source.match(/function stepGroupsToClose\([\s\S]*?\r?\n\}\r?\n/)[0];
const context = vm.createContext({});
vm.runInContext(`${runs}\n${label}\n${summary}\n${placement}\n${toClose}\nthis.stepGroupsToClose = stepGroupsToClose; this.stepGroupRuns = stepGroupRuns; this.stepGroupLabel = stepGroupLabel; this.stepGroupSummary = stepGroupSummary; this.stepGroupPlacement = stepGroupPlacement;`, context);
const S = (count = 1) => ({ step: true, count });
const T = { step: false };
const groups = (items) => JSON.parse(JSON.stringify(context.stepGroupRuns(items)));

test("one contiguous run of steps becomes one group", () => {
  assert.deepEqual(groups([S(), S(), S()]), [{ from: 0, to: 3, count: 3 }]);
});

test("text splits the runs and stays outside", () => {
  assert.deepEqual(groups([S(), S(), T, S(), T]), [{ from: 0, to: 2, count: 2 }, { from: 3, to: 4, count: 1 }]);
});

test("approval cards join the run but do not count as steps; a run of only cards is left alone", () => {
  assert.deepEqual(groups([S(), S(0), S()]), [{ from: 0, to: 3, count: 2 }]);
  assert.deepEqual(groups([S(0), T, S()]), [{ from: 2, to: 3, count: 1 }]);
});

test("no steps, no groups", () => {
  assert.deepEqual(groups([T, T]), []);
  assert.deepEqual(groups([]), []);
});

test("label is singular or plural", () => {
  const tr = (text, values) => text.replace("{count}", values.count);
  assert.equal(context.stepGroupLabel(1, tr), "Reasoning and tools · 1 step");
  assert.equal(context.stepGroupLabel(5, tr), "Reasoning and tools · 5 steps");
});

test("the live count adds the counted steps; a group of only a card still shows", () => {
  const sum = (items) => JSON.parse(JSON.stringify(context.stepGroupSummary(items)));
  assert.deepEqual(sum([{ count: 1 }, { count: 0, card: true }, { count: 1 }]), { count: 2, visible: true });
  assert.deepEqual(sum([{ count: 0, card: true }]), { count: 0, visible: true });
  assert.deepEqual(sum([{ count: 0 }]), { count: 0, visible: false });
});

test("a step joins the group right before the text, else opens a new one", () => {
  assert.equal(context.stepGroupPlacement(true), "join");
  assert.equal(context.stepGroupPlacement(false), "create");
  assert.equal(context.stepGroupPlacement(undefined), "create");
});

const R = (top, bottom) => ({ top, bottom });
const decide = (rects, atBottom) => JSON.parse(JSON.stringify(context.stepGroupsToClose(rects, 100, 600, atBottom)));

test("at the bottom every group closes; those above the view count for the scroll", () => {
  assert.deepEqual(decide([R(-300, -100), R(200, 300)], true), { close: [0, 1], above: [0] });
});

test("away from the bottom a group touching the view (even partly) stays open", () => {
  assert.deepEqual(decide([R(0, 150), R(550, 800), R(900, 1000)], false), { close: [2], above: [] });
});

test("groups wholly above the view close and are reported; below need nothing", () => {
  assert.deepEqual(decide([R(-500, -50), R(100, 100), R(700, 900)], false), { close: [0, 1, 2], above: [0, 1] });
  assert.deepEqual(decide([R(-500, 100)], false), { close: [0], above: [0] });
});
