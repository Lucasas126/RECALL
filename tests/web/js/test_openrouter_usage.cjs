const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");
const vm = require("node:vm");

const source = readFileSync(path.join(__dirname, "..", "..", "..", "src", "web", "static", "app.js"), "utf8");
const pick = (re) => source.match(re)[0];
const code = [
  pick(/const OPENROUTER_LEVEL_DEFAULTS = [^\n]*\n/), pick(/function openRouterThresholds\([\s\S]*?\r?\n\}\r?\n/),
  pick(/function openRouterLevel\([\s\S]*?\r?\n\}\r?\n/), pick(/function openRouterMoney\([\s\S]*?\r?\n\}\r?\n/),
  pick(/function visibleOpenRouterReport\([\s\S]*?\r?\n\}\r?\n/), pick(/function openRouterBalance\([\s\S]*?\r?\n\}\r?\n/),
].join("\n");
const context = vm.createContext({});
vm.runInContext(`${code}\nthis.level = openRouterLevel; this.thresholds = openRouterThresholds; this.money = openRouterMoney; this.visible = visibleOpenRouterReport; this.balance = openRouterBalance;`, context);

test("dollar mode is the default: red below 5, orange below 20", () => {
  assert.deepEqual({ ...context.thresholds(null) }, { mode: "dollars", red: 5, orange: 20 });
  assert.equal(context.level(19.69, 43.8, null), "high");
  assert.equal(context.level(20, 80, null), "ok");
  assert.equal(context.level(4.99, 99, null), "crit");
  assert.equal(context.level(5, 99, null), "high");
});

test("percent mode colours by the remaining percent: red below 10, orange below 30", () => {
  const saved = { mode: "percent" };
  assert.equal(context.level(1000, 9.9, saved), "crit");
  assert.equal(context.level(0.5, 29, saved), "high");
  assert.equal(context.level(0.5, 30, saved), "ok");
});

test("saved thresholds win; bad values fall back to the mode's defaults", () => {
  assert.equal(context.level(8, 50, { mode: "dollars", red_below: 10, orange_below: 30 }), "crit");
  assert.deepEqual({ ...context.thresholds({ mode: "percent", red_below: -3, orange_below: "x" }) }, { mode: "percent", red: 10, orange: 30 });
  assert.equal(context.level(NaN, NaN, null), "ok");
});

test("the section shows only for an OpenRouter model with data", () => {
  const report = { available: true, credits_total: 45, credits_remaining: 19.69, remaining_percent: 43.8 };
  assert.equal(context.visible(report, "openrouter"), report);
  assert.equal(context.visible(report, "claude_subscription"), null);
  assert.equal(context.visible({ available: false, reason: "no_key" }, "openrouter"), null);
  assert.equal(context.visible(null, "openrouter"), null);
});

test("money has two decimals and the balance falls back to the key limit", () => {
  assert.equal(context.money(19.686), "$19.69");
  assert.equal(context.money(45), "$45.00");
  const keyOnly = { credits_total: null, credits_remaining: null, key_limit: 10, key_limit_remaining: 2.5 };
  assert.deepEqual({ ...context.balance(keyOnly) }, { left: 2.5, total: 10, percent: 25 });
  assert.equal(context.balance({ credits_total: null, key_limit: null }), null);
});

test("the collapsed button shows the OpenRouter dot alone, the subscription dots alone, or both with a separator", () => {
  const vm2 = require("node:vm");
  const ctx = vm2.createContext({ tr: (text, values = {}) => text.replace(/\{(\w+)\}/g, (_, k) => values[k]) });
  const src = [pick(/const OPENROUTER_LEVEL_DEFAULTS = [^\n]*\n/), pick(/function openRouterThresholds\([\s\S]*?\r?\n\}\r?\n/),
    pick(/function openRouterLevel\([\s\S]*?\r?\n\}\r?\n/), pick(/function openRouterMoney\([\s\S]*?\r?\n\}\r?\n/),
    pick(/function openRouterBalance\([\s\S]*?\r?\n\}\r?\n/), pick(/function usageDotsVisibility\([\s\S]*?\r?\n\}\r?\n/),
    pick(/function openRouterDot\([\s\S]*?\r?\n\}\r?\n/)].join("\n");
  vm2.runInContext(`${src}\nthis.vis = usageDotsVisibility; this.dot = openRouterDot;`, ctx);
  const sub = [{ windows: [] }], router = { available: true };
  assert.deepEqual({ ...ctx.vis([], router) }, { visible: true, subscriptions: false, openrouter: true, separator: false });
  assert.deepEqual({ ...ctx.vis(sub, null) }, { visible: true, subscriptions: true, openrouter: false, separator: false });
  assert.deepEqual({ ...ctx.vis(sub, router) }, { visible: true, subscriptions: true, openrouter: true, separator: true });
  assert.equal(ctx.vis([], null).visible, false);
  const report = { credits_total: 45, credits_remaining: 3.8, remaining_percent: 8.4 };
  assert.deepEqual({ ...ctx.dot(report, null) }, { level: "crit", title: "OpenRouter: $3.80 left" });
  assert.equal(ctx.dot({ ...report, credits_remaining: 30, remaining_percent: 66 }, null).level, "ok");
  assert.equal(ctx.dot({ credits_total: null }, null).level, "ok");
});
