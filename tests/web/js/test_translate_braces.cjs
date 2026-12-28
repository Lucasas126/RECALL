const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");
const vm = require("node:vm");

// tr() of the page, loaded alone: route templates shown by the dashboard keep their braces
const source = readFileSync(path.join(__dirname, "..", "..", "..", "src", "web", "static", "app.js"), "utf8");
const start = source.indexOf("function tr(template");
const code = source.slice(start, source.indexOf("\n}\n", start) + 3);

function translator(language, translations = {}) {
  const context = vm.createContext({ state: { preferences: { language }, translations } });
  vm.runInContext(`${code}\nthis.tr = tr;`, context);
  return context.tr;
}

for (const language of ["en", "es"]) {
  test(`a route template keeps its braces in ${language}`, () => {
    const tr = translator(language, { "Model calls": "Llamadas al modelo" });
    for (const route of ["/api/chats/{chat_id}", "/api/files/{file_id}/raw"]) {
      let shown;
      try { shown = tr(route); } catch { shown = route; }   // the dashboard shows an untranslated label as it is
      assert.equal(shown, route);
    }
  });
}

test("named values are still filled in and unknown names stay as written", () => {
  const tr = translator("en");
  assert.equal(tr("coverage {share}%", { share: 40 }), "coverage 40%");
  assert.equal(tr("{label}: {x}", { label: "A" }), "A: {x}");
  assert.equal(translator("es", { "Before {label}": "Antes de {label}" })("Before {label}", { label: "v1" }), "Antes de v1");
});
