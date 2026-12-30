const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");
const vm = require("node:vm");

const source = readFileSync(path.join(__dirname, "..", "..", "..", "src", "web", "static", "app.js"), "utf8");
const fn = source.match(/function lastUsageReport\([\s\S]*?\r?\n\}\r?\n/)[0];
const header = source.match(/function usageHeader\([\s\S]*?\r?\n\}\r?\n/)[0];
const providers = source.match(/function usageProviders\([\s\S]*?\r?\n\}\r?\n/)[0];
const summary = source.match(/function usageSummary\([\s\S]*?\r?\n\}\r?\n/)[0];
const visible = source.match(/function visibleUsageReports\([\s\S]*?\r?\n\}\r?\n/)[0];
const context = vm.createContext({ tr: (text) => text });
vm.runInContext(`${source.match(/const USAGE_BRANDS[\s\S]*?\r?\n\}\r?\n/)[0]}\n${fn}\n${header}\n${providers}\n${summary}\n${visible}\nthis.visibleUsageReports = visibleUsageReports; this.usageSummary = usageSummary; this.lastUsageReport = lastUsageReport; this.usageHeader = usageHeader; this.usageProviders = usageProviders; this.usageBrand = usageBrand;`, context);

test("a chat gets its own last known report, never another chat's", () => {
  const usages = new Map([["a\u0000one", "report one"]]);
  assert.equal(context.lastUsageReport(usages, "a\u0000one"), "report one");
  assert.equal(context.lastUsageReport(usages, "a\u0000two"), null);
});

test("no chat open means no report", () => {
  assert.equal(context.lastUsageReport(new Map([["k", "r"]]), null), null);
});

test("the usage header names the subscription, the account and the plan, leaving out what is missing", () => {
  const full = { label: "Claude subscription", account_email: "user@example.com", plan: "pro" };
  assert.equal(context.usageHeader(full), "Claude subscription · user@example.com · Pro");
  assert.equal(context.usageHeader({ label: "Claude subscription" }), "Claude subscription");
  assert.equal(context.usageHeader({ windows: [] }), "");
});

test("only an available report with windows is listed as a provider", () => {
  const report = { available: true, windows: [{ key: "week", percent: 1 }] };
  assert.equal(context.usageProviders(report).length, 1);
  assert.equal(context.usageProviders({ available: false, reason: "expired" }).length, 0);
  assert.equal(context.usageProviders(null).length, 0);
});

test("the summary dots show the highest usage per window and name the providers", () => {
  const claude = { label: "Claude subscription", windows: [{ key: "session", percent: 10 }, { key: "week", percent: 40 }] };
  const gpt = { label: "ChatGPT subscription", windows: [{ key: "session", percent: 30 }] };
  const both = context.usageSummary([claude, gpt]);
  assert.equal(both.session.percent, 30);
  assert.deepEqual([...both.session.names], ["ChatGPT subscription"]);
  assert.deepEqual([...both.week.names], ["Claude subscription"]);
  const single = context.usageSummary([gpt]);
  assert.equal(single.week, undefined);
  const tie = context.usageSummary([{ label: "A", windows: [{ key: "week", percent: 0 }] }, { label: "B", windows: [{ key: "week", percent: 0 }] }]);
  assert.deepEqual([...tie.week.names], ["A", "B"]);
});

test("a malformed windows field is not a provider", () => {
  assert.equal(context.usageProviders({ available: true, windows: "x" }).length, 0);
});


test("a subscription model only shows its own quota, never the other provider's", () => {
  const claude = { available: true, windows: [{ key: "week", percent: 90 }] };
  const gpt = { available: true, windows: [{ key: "week", percent: 10 }] };
  const reports = { claude_subscription: claude, chatgpt_subscription: gpt };
  assert.equal(context.visibleUsageReports(reports, "chatgpt_subscription")[0], gpt);
  assert.equal(context.visibleUsageReports(reports, "claude_subscription")[0], claude);
  assert.equal(context.visibleUsageReports(reports, "openrouter").length, 2);
  assert.equal(context.visibleUsageReports({ ...reports, chatgpt_subscription: null }, "chatgpt_subscription").length, 0);
});

const quickOptions = source.match(/function profileQuickOptions\([\s\S]*?\r?\n\}\r?\n/)[0];
vm.runInContext(quickOptions, context);

const profileChoices = [{ id: "claude", name: "Claude" }, { id: "chatgpt", name: "ChatGPT" }];
const quickIds = (profiles, active) => Array.from(context.profileQuickOptions({ profiles, active }), ({ id }) => id);

test("one profile has no quick switch", () => {
  assert.deepEqual(quickIds([profileChoices[0]], "claude"), []);
});

test("two profiles offer a direct switch to the other one and no off action", () => {
  assert.deepEqual(quickIds(profileChoices, "claude"), ["chatgpt"]);
  assert.deepEqual(quickIds(profileChoices, "chatgpt"), ["claude"]);
});

test("three or more profiles are all listed, without an off action", () => {
  const profiles = [...profileChoices, { id: "third", name: "Third" }];
  assert.deepEqual(quickIds(profiles, "third"), ["claude", "chatgpt", "third"]);
});

test("the usage meter names the two subscriptions by company, with one shared helper", () => {
  const brand = source.match(/const USAGE_BRANDS[\s\S]*?\r?\n\}\r?\n/)[0];
  const ctx = vm.createContext({});
  vm.runInContext(`${brand}\nthis.usageBrand = usageBrand;`, ctx);
  assert.deepEqual({ ...ctx.usageBrand("claude_subscription") }, { tag: "ANT", name: "Anthropic" });
  assert.deepEqual({ ...ctx.usageBrand("chatgpt_subscription") }, { tag: "OAI", name: "OpenAI" });
  assert.equal(context.usageHeader({ provider: "chatgpt_subscription", label: "ChatGPT subscription", plan: "plus" }), "OpenAI · Plus");
  assert.deepEqual({ ...ctx.usageBrand("other_provider") }, { tag: "", name: "" });
  assert.equal(context.usageHeader({ provider: "other_provider", label: "Example plan" }), "Example plan");
  assert.ok(!/"CLA"|"GPT"/.test(source));
});
