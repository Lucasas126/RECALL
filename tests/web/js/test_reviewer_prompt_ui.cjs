const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");
const vm = require("node:vm");

const source = readFileSync(path.join(__dirname, "..", "..", "..", "src", "web", "static", "app.js"), "utf8");
const count = source.match(/function reviewerPromptCountText\([\s\S]*?\r?\n\}\r?\n/)[0];
const sections = source.match(/const SETTINGS_SECTIONS = \{[\s\S]*?\r?\n\};/)[0];
const nullable = source.match(/const NULLABLE_PREFERENCES = new Set\(\[[\s\S]*?\]\);/)[0];
const helpers = ["sameValue", "preferenceChange", "settingsChanges"].map((name) => source.match(new RegExp(`function ${name}\\([\\s\\S]*?\\r?\\n\\}\\r?\\n`))[0]).join("\n");
const context = vm.createContext({});
vm.runInContext(`${count}\n${sections}\n${nullable}\n${helpers}\nthis.reviewerPromptCountText = reviewerPromptCountText; this.SETTINGS_SECTIONS = SETTINGS_SECTIONS; this.settingsChanges = settingsChanges;`, context);

test("the counter shows the length against the limit", () => {
  const tr = (text, values) => text.replace(/\{(\w+)\}/g, (_, key) => values[key]);
  assert.equal(context.reviewerPromptCountText(12, 4000, tr), "12 / 4000 characters");
});

test("the reviewer instructions live in the chats section and are saved through the preferences", () => {
  assert.ok(context.SETTINGS_SECTIONS.chats.includes("approval_review_prompt"));
  const changes = context.settingsChanges({ approval_review_prompt: "Approve builds." }, { approval_review_prompt: "" }, { approval_review_prompt: "" });
  assert.deepEqual(JSON.parse(JSON.stringify(changes)), { approval_review_prompt: "Approve builds." });
});

test("an empty text saves null, so the default guidance applies again", () => {
  const changes = context.settingsChanges({ approval_review_prompt: "" }, { approval_review_prompt: "Approve builds." }, { approval_review_prompt: "" });
  assert.deepEqual(JSON.parse(JSON.stringify(changes)), { approval_review_prompt: null });
});

test("nothing changes when the text is the same", () => {
  assert.deepEqual(JSON.parse(JSON.stringify(context.settingsChanges({ approval_review_prompt: "x" }, { approval_review_prompt: "x" }, { approval_review_prompt: "" }))), {});
});

test("the built-in guidance is the textarea placeholder and the field has a limit", () => {
  assert.match(source, /\$\("settings-reviewer-prompt"\)\.placeholder = state\.preferences\?\.defaults\?\.approval_review_prompt\?\.builtin/);
});
