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

test("an editable entry reports its override and the settings.yaml default", () => {
  const overridden = plain(context.platformModelRow({
    id: "chat_naming", model: "openai:a", default_model: "openai:b", override: "openai:a", editable: true, owner: "platform", billing: "platform_secret",
  }, tr));
  assert.equal(overridden.editable, true);
  assert.equal(overridden.overridden, true);
  assert.equal(overridden.defaultModel, "openai:b");
  const plainEntry = plain(context.platformModelRow({ id: "embeddings", model: "m", override: null, editable: false, owner: "platform", billing: "platform_secret" }, tr));
  assert.equal(plainEntry.editable, false);
  assert.equal(plainEntry.overridden, false);
});

test("the platform sub-section is only reachable by administrators", () => {
  const fn = source.match(/function showModelsPane\([\s\S]*?\r?\n\}\r?\n/)[0];
  const make = (admin) => {
    const nodes = {};
    const node = (id) => (nodes[id] ??= { id, hidden: false, attrs: {}, setAttribute(k, v) { this.attrs[k] = v; } });
    const ctx = vm.createContext({
      $: node, isAdministrator: (user) => user?.max_level === "admin", state: { user: { max_level: admin ? "admin" : "user" } },
      loadPlatformModels() { ctx.loaded = true; }, loaded: false,
    });
    vm.runInContext(`let modelsPane = "profiles";\n${fn}\nthis.showModelsPane = showModelsPane;`, ctx);
    return { ctx, node };
  };
  const user = make(false);
  user.ctx.showModelsPane("platform");
  assert.equal(user.node("models-switch-platform").hidden, true);
  assert.equal(user.node("platform-admin").hidden, true);
  assert.equal(user.node("models-pane-profiles").hidden, false);
  assert.equal(user.ctx.loaded, false);
  const admin = make(true);
  admin.ctx.showModelsPane("platform");
  assert.equal(admin.node("models-switch-platform").hidden, false);
  assert.equal(admin.node("platform-admin").hidden, false);
  assert.equal(admin.node("models-pane-profiles").hidden, true);
  assert.equal(admin.node("models-switch-platform").attrs["aria-pressed"], "true");
  assert.equal(admin.ctx.loaded, true);
});

test("the old platform tab is gone and overrides are saved with PUT", () => {
  assert.doesNotMatch(source, /settings-tab-platform/);
  assert.match(source, /method: "PUT", body: JSON\.stringify\(\{ overrides: \{ \[id\]: value \} \}\)/);
});
