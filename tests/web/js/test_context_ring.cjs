const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");
const vm = require("node:vm");

const source = readFileSync(path.join(__dirname, "..", "..", "..", "src", "web", "static", "app.js"), "utf8");
const grab = (name) => source.match(new RegExp(`function ${name}\\([\\s\\S]*?\\r?\\n\\}\\r?\\n`))[0];
const context = vm.createContext({});
vm.runInContext(
  `const CONTEXT_RING_LENGTH = 2 * Math.PI * 9;\n${["contextFraction", "contextLevel", "contextPercent", "contextLabel", "formatSeconds"].map(grab).join("\n")}
   this.fraction = contextFraction; this.level = contextLevel; this.percent = contextPercent; this.label = contextLabel; this.seconds = formatSeconds;`,
  context,
);

test("the ring fills with tokens over the window", () => {
  assert.equal(context.fraction({ context_tokens: 50_000, max_context: 200_000 }), 0.25);
  assert.equal(context.fraction({ context_tokens: 300_000, max_context: 200_000 }), 1);
});

test("a small but non-empty context keeps a visible arc of 3%", () => {
  assert.equal(context.fraction({ context_tokens: 10, max_context: 1_000_000 }), 0.03);
});

test("unknown window or no tokens draws an empty ring", () => {
  assert.equal(context.fraction({ context_tokens: 500, max_context: null }), 0);
  assert.equal(context.fraction({ context_tokens: 0, max_context: 100 }), 0);
  assert.equal(context.fraction(null), 0);
  assert.equal(context.percent({ context_tokens: 500, max_context: null }), null);
});

test("colors: neutral below 60%, amber up to 85%, red above", () => {
  const at = (share) => context.level({ context_tokens: share, max_context: 100 });
  assert.equal(at(59), "ok");
  assert.equal(at(60), "warn");
  assert.equal(at(85), "warn");
  assert.equal(at(86), "crit");
  assert.equal(context.level({ context_tokens: 5, max_context: null }), "ok");
});

test("percent keeps one decimal; seconds are short", () => {
  assert.equal(context.percent({ context_tokens: 1234, max_context: 10_000 }), 12.3);
  assert.equal(context.seconds(1.234), "1.2 s");
  assert.equal(context.seconds(42.4), "42 s");
});

test("the label is a whole percent, <1% for a sliver, ? without a window, empty without a report", () => {
  const at = (tokens, max = 1000) => context.label({ context_tokens: tokens, max_context: max });
  assert.equal(at(412), "41%");
  assert.equal(at(4), "<1%");
  assert.equal(at(0), "0%");
  assert.equal(at(500, null), "?");
  assert.equal(at(1040), "104%");
  assert.equal(context.level({ context_tokens: 1040, max_context: 1000 }), "crit");
  assert.equal(context.label(null), "");
});

test("the ring is stored and shown per chat, history restores it, Escape and outside click close the popover", () => {
  assert.match(source, /state\.contexts\.set\(chatKey\(request\.agentId, request\.chatId\), payload\)/);
  assert.match(source, /state\.contexts\.get\(chatKey\(state\.agentId, state\.chatId\)\)/);
  assert.match(source, /m\.usage_data \|\|/);
  assert.match(source, /event\.key === "Escape" && !\$\("context-usage-body"\)\.hidden/);
  assert.match(source, /!\$\("context-usage"\)\.contains\(event\.target\)/);
  assert.match(source, /\$\("context-usage-toggle"\)\.setAttribute\("aria-expanded", String\(open\)\)/);
});
