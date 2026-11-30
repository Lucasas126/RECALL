const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");
const vm = require("node:vm");

const source = readFileSync(path.join(__dirname, "..", "..", "..", "src", "web", "static", "app.js"), "utf8");
const row = source.match(/function platformModelRow\([\s\S]*?\r?\n\}\r?\n/)[0];
const titles = source.match(/const PLATFORM_MODEL_TITLES = \{[\s\S]*?\r?\n\};/)[0];
const context = vm.createContext({});
vm.runInContext(`${titles}\n${row}\nthis.platformModelRow = platformModelRow;`, context);
const plain = (value) => JSON.parse(JSON.stringify(value));
const tr = (text) => text;

test("a platform entry shows its owner, billing and the variable name", () => {
  const result = plain(context.platformModelRow({
    id: "chat_naming", model: "openai/gpt-4o-mini", owner: "platform", billing: "platform_secret", key_variable: "PLATFORM_KEY",
    personal_profiles_can_change: true, setting: "chat_naming.model",
  }, tr));
  assert.equal(result.title, "Chat naming");
  assert.equal(result.owner, "Platform (settings.yaml)");
  assert.equal(result.billing, "Platform secret");
  assert.equal(result.key, "PLATFORM_KEY");
  assert.match(result.profiles, /^Yes/);
});

test("a user-owned entry has no platform key and cannot be changed by profiles", () => {
  const result = plain(context.platformModelRow({
    id: "speech_to_text", model: "openai/whisper-large-v3-turbo", owner: "user", billing: "user_key", key_variable: null,
    personal_profiles_can_change: false, setting: "models.stt",
  }, tr));
  assert.equal(result.owner, "User");
  assert.equal(result.key, "none (no platform key)");
  assert.equal(result.profiles, "No");
});

test("the panel and its tab are only shown to administrators", () => {
  assert.match(source, /const platform = name === "platform" && isAdministrator\(state\.user\);/);
  assert.match(source, /\$\("settings-tab-platform"\)\.hidden = !isAdministrator\(state\.user\);/);
  assert.match(source, /\$\("platform-admin"\)\.hidden = !platform;/);
});
