// A finished reply must not trigger redundant reads: the preferences are read before a send only when stale, the
// reply's stored state rides on `done`, and the page's own running reply does not poll the chat summary.
const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");
const vm = require("node:vm");

const source = readFileSync(path.join(__dirname, "..", "..", "..", "src", "web", "static", "app.js"), "utf8");
const take = (name) => source.match(new RegExp(`function ${name}\\([\\s\\S]*?\\r?\\n\\}\\r?\\n`))[0];
const context = vm.createContext({ PREFERENCES_FRESH_MS: 120000 });
vm.runInContext(`${take("preferencesFresh")}; this.preferencesFresh = preferencesFresh;`, context);

test("preferences read on load or save are fresh for a while, never when missing or old", () => {
  const prefs = { language: "en" };
  assert.equal(context.preferencesFresh(prefs, 1000, 1000 + 5000), true);
  assert.equal(context.preferencesFresh(prefs, 1000, 1000 + 120000), false);
  assert.equal(context.preferencesFresh(null, 1000, 2000), false);
  assert.equal(context.preferencesFresh(prefs, 0, 2000), false);
});

test("the send path skips the read only through preferencesFresh", () => {
  assert.match(source, /if \(!preferencesFresh\(state\.preferences, state\.preferencesAt, Date\.now\(\)\)\) await refreshPreferences\(\);\s+if \(!sameSession\(request\)\)/);
  assert.match(source, /state\.preferences = preferences;\s+state\.preferencesAt = Date\.now\(\);/);
});

test("done keeps the stored state and a finished own reply marks its turns as seen", () => {
  assert.match(source, /request\.done = true;\s+request\.stored = payload\?\.stored \?\? null;/);
  const finish = source.slice(source.indexOf("// first, so a change notice for our own turns"));
  assert.match(finish.slice(0, 1200), /matched && request\.stored && !request\.stored\.chat\.active && isCurrent\(request\)\) \{\s+rememberLiveSummary\(/);
  assert.ok(finish.indexOf("syncEditIndexes(request)") < finish.indexOf("await refreshChats()"), "marked before the list reloads");
});

test("the summary poll leaves the chat alone while this page's own reply runs", () => {
  const check = source.slice(source.indexOf("async function liveSyncCheck"));
  const guard = check.indexOf("if (isGenerating(agentId, chatId)) return;");
  assert.ok(guard > 0 && guard < check.indexOf("api(chatsUrl(`/${chatId}?limit=1`))"));
});
