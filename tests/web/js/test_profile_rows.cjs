const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");
const vm = require("node:vm");

const source = readFileSync(path.join(__dirname, "..", "..", "..", "src", "web", "static", "app.js"), "utf8");
const grab = (name) => source.match(new RegExp(`function ${name}\\([\\s\\S]*?\\r?\\n\\}\\r?\\n`))[0];
const names = ["profileSetOwn", "profileRowMode", "profileRowValue", "profileSetRowValue", "profileSetRowMode", "profileRowHint", "profileDeleteBlock", "profileModelIssue", "profilePayload"];
const context = vm.createContext({
  state: { preferences: { language: "en" } }, PROVIDER_NAMES: { openrouter: "OpenRouter" },
  profileOwnedAgents: () => [],
});
const text = source.match(/const PROFILE_ROLES = \{[\s\S]*?\r?\n\};/)[0] + source.match(/const PROFILE_TEXT = \{[\s\S]*?\r?\n\};/)[0];
vm.runInContext(`${text}\n${grab("profileText")}\n${grab("profileRoleName")}\n${names.map(grab).join("\n")}\n${names.map((n) => `this.${n}=${n};`).join("")}this.profileText=profileText;`, context);
const plain = (value) => JSON.parse(JSON.stringify(value));

const config = () => ({
  active: "a", follow: ["chat"], follow_agents: [], fixed: { worker_medium: "openrouter:w" }, fixed_agents: {},
  supported_roles: ["chat", "worker_medium", "title"], effective: { title: "openrouter:t", worker_medium: "openrouter:w" },
  profiles: [{ id: "a", name: "A", models: { chat: "openrouter:a" }, agents: {} }, { id: "b", name: "B", models: { chat: "openrouter:b" }, agents: {} }],
});

test("a per-profile row reads and writes the edited profile, a shared row the shared value", () => {
  const c = config();
  assert.equal(context.profileRowMode(c, "models", "chat"), "profile");
  assert.equal(context.profileRowMode(c, "models", "worker_medium"), "same");
  assert.equal(context.profileRowValue(c, c.profiles[1], "models", "chat"), "openrouter:b");
  assert.equal(context.profileRowValue(c, c.profiles[1], "models", "worker_medium"), "openrouter:w");
  context.profileSetRowValue(c, c.profiles[1], "models", "chat", "openrouter:x");
  context.profileSetRowValue(c, c.profiles[1], "models", "worker_medium", "openrouter:y");
  assert.equal(c.profiles[1].models.chat, "openrouter:x");
  assert.equal(c.profiles[0].models.chat, "openrouter:a");
  assert.equal(c.fixed.worker_medium, "openrouter:y");
  context.profileSetRowValue(c, c.profiles[1], "models", "worker_medium", "");
  assert.equal(Object.hasOwn(c.fixed, "worker_medium"), false);
});

test("switching a row to per profile copies the shown model into every profile; back takes the edited profile's", () => {
  const c = config();
  context.profileSetRowMode(c, c.profiles[0], "models", "worker_medium", "profile");
  assert.deepEqual(plain(c.follow), ["chat", "worker_medium"]);
  assert.equal(c.profiles[0].models.worker_medium, "openrouter:w");
  assert.equal(c.profiles[1].models.worker_medium, "openrouter:w");
  c.profiles[1].models.worker_medium = "openrouter:other";
  context.profileSetRowMode(c, c.profiles[1], "models", "worker_medium", "same");
  assert.deepEqual(plain(c.follow), ["chat"]);
  assert.equal(c.fixed.worker_medium, "openrouter:other");
});

test("an empty shared row hints at the effective model, an agent row at the application default", () => {
  const c = config();
  assert.equal(context.profileRowHint(c, "models", "title", ""), "Currently: openrouter:t");
  assert.equal(context.profileRowHint(c, "models", "title", "openrouter:z"), "");
  assert.equal(context.profileRowHint(c, "models", "compaction", ""), "Application default");
  assert.equal(context.profileRowHint(c, "agents", "x", ""), "Application default");
});

test("the delete action is blocked for the only profile and for the active one", () => {
  const c = config();
  assert.equal(context.profileDeleteBlock(c, "a"), "removeActive");
  assert.equal(context.profileDeleteBlock(c, "b"), "");
  assert.equal(context.profileDeleteBlock({ ...c, profiles: [c.profiles[0]] }, "a"), "removeOnly");
});

test("validation checks per-profile and shared models, and the payload carries the shared maps", () => {
  const c = config();
  assert.equal(context.profileModelIssue(c, c.profiles), "");
  c.fixed.title = "nonsense";
  assert.match(context.profileModelIssue(c, c.profiles), /provider:model for Chat title/);
  delete c.profiles[1].models.chat;
  c.fixed = {};
  assert.match(context.profileModelIssue(c, c.profiles), /Set a model for Chat \(default LLM model\) in profile B/);
  assert.deepEqual(Object.keys(plain(context.profilePayload(c))).sort(), ["active", "fixed", "fixed_agents", "follow", "follow_agents", "profiles"]);
});

test("the worker roles are three rows under the chat group, in both languages", () => {
  assert.match(source, /\["groupChat", \["chat", "worker_low", "worker_medium", "worker_high"\]\]/);
  assert.equal(context.profileRoleName("worker_low"), "Worker: low complexity");
  assert.equal(context.profileRoleName("worker_high"), "Worker: high complexity");
  assert.equal(context.profileRoleName("worker"), "worker");
});
