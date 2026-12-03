const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");

const S = require(path.join(__dirname, "..", "..", "..", "src", "web", "static", "settings-search.js"));
const KW = S.KEYWORDS;

// A small fake DOM: enough of Element for collectDocuments().
function el(tagName, props = {}, children = []) {
  const node = {
    tagName, children, hidden: false, dataset: {}, textContent: "", attrs: {}, ...props,
    getAttribute(name) { return this.attrs[name] ?? null; },
  };
  node.textContent = props.text ?? children.map((c) => c.textContent).join(" ");
  return node;
}
const doc = (label, extra = {}) => ({ key: extra.key ?? label, kind: "field", label, hint: "", group: "", tab: "", keywords: "", ...extra });
const top = (query, docs, n = 1) => S.search(S.buildIndex(docs), query).slice(0, n).map((r) => r.doc.label);

const ES = [
  doc("Notificaciones", { key: "n", hint: "Avisos de sonido al terminar", group: "General" }),
  doc("Temperatura", { key: "t", hint: "Aleatoriedad de las respuestas" }),
  doc("Idioma", { key: "i", hint: "Idioma de la aplicación" }),
  doc("Tema", { key: "th", hint: "Claro u oscuro", keywords: "dark light oscuro claro apariencia" }),
  doc("Límite de memoria", { key: "m", hint: "Caracteres máximos" }),
];
const EN = [
  doc("Notifications", { key: "n", hint: "Play a sound when a reply ends" }),
  doc("Temperature", { key: "t", hint: "Randomness of replies" }),
  doc("Language", { key: "l", hint: "Language of the application" }),
  doc("Delegation", { key: "d", hint: "Hand tasks to workers" }),
  doc("Reasoning effort", { key: "r", hint: "How long the model thinks" }),
  doc("Compact long chats", { key: "c", hint: "Summarise older messages" }),
];

test("tokenize lowercases, strips accents and splits on non-alphanumerics", () => {
  assert.deepEqual(S.tokenize("Límite de MEMORIA (SOUL.md)"), ["limite", "de", "memoria", "soul", "md"]);
  assert.equal(S.fold("Ñandú Çá"), "nandu ca");
  assert.deepEqual(S.tokenize("  ,, "), []);
});

test("accents do not matter in either direction", () => {
  assert.deepEqual(top("limite", ES), ["Límite de memoria"]);
  assert.deepEqual(top("aplicacion", ES), ["Idioma"]);
  assert.deepEqual(top("límite", ES), ["Límite de memoria"]);
});

test("light stemming and prefixes: notif finds notifications", () => {
  assert.deepEqual(top("notif", EN), ["Notifications"]);
  assert.deepEqual(top("notification", EN), ["Notifications"]);
  assert.deepEqual(top("task", EN), ["Delegation"]);       // tasks -> task, in the hint
  assert.deepEqual(top("notificacion", ES), ["Notificaciones"]);
});

test("BM25: a label hit outranks a hint hit, and rarer words count more", () => {
  const docs = [doc("Quiet hours", { key: "a", hint: "Silences the sound" }), doc("Sound", { key: "b", hint: "Pick one" }), doc("Volume", { key: "c", hint: "The sound level of the sound effects" })];
  const ranked = S.search(S.buildIndex(docs), "sound").map((r) => r.doc.key);
  assert.equal(ranked[0], "b");
  assert.ok(ranked.indexOf("a") !== -1 && ranked.indexOf("c") !== -1);
  const more = [doc("Alpha beta", { key: "x" }), doc("Alpha", { key: "y" }), doc("Beta gamma", { key: "z" })];
  assert.equal(S.search(S.buildIndex(more), "alpha beta")[0].doc.key, "x");
});

test("typos in Spanish still find the setting", () => {
  assert.deepEqual(top("notifcaciones", ES), ["Notificaciones"]);   // a dropped letter
  assert.deepEqual(top("tempratura", ES), ["Temperatura"]);
  assert.deepEqual(top("idoma", ES), ["Idioma"]);
  assert.deepEqual(top("limtie", ES), ["Límite de memoria"]);       // a transposition
  assert.deepEqual(top("memroia", ES), ["Límite de memoria"]);
});

test("typos in English still find the setting", () => {
  assert.deepEqual(top("notfications", EN), ["Notifications"]);
  assert.deepEqual(top("temprature", EN), ["Temperature"]);
  assert.deepEqual(top("langauge", EN), ["Language"]);
  assert.deepEqual(top("delegtion", EN), ["Delegation"]);
  assert.deepEqual(top("reasonning", EN), ["Reasoning effort"]);
});

test("edit distance is Damerau-Levenshtein and the limit depends on the length", () => {
  assert.equal(S.editDistance("ab", "ba", 2), 1);
  assert.equal(S.editDistance("kitten", "sitting", 5), 3);
  assert.equal(S.editDistance("abcdef", "uvwxyz", 2), 3);   // gave up past the limit
  assert.equal(S.matchQuality("cat", "cat", "dog", "dog", true).quality, 0);
  assert.equal(S.matchQuality("tmep", "tmep", "temp", "temp", false).fuzzy, true);   // one transposition
  assert.ok(S.matchQuality("tmep", "tmep", "temp", "temp", false).quality > 0);
  assert.equal(S.matchQuality("ab", "ab", "ac", "ac", false).quality, 0);               // no fuzzy for 1-2 characters
  assert.equal(S.matchQuality("abcd", "abcd", "xbxd", "xbxd", false).quality, 0);       // 2 edits on a 4 letter word: too many
  assert.ok(S.matchQuality("abcdefgh", "abcdefgh", "abcdxxgh", "abcdxxgh", false).quality > 0);   // 2 edits on a long word: ok
});

test("exact and prefix matches outrank fuzzy ones", () => {
  const docs = [doc("Temperature", { key: "far" }), doc("Template", { key: "near" }), doc("Temper", { key: "exact" })];
  const ranked = S.search(S.buildIndex(docs), "temper").map((r) => r.doc.key);
  assert.equal(ranked[0], "exact");
  // a fuzzy label hit never beats an exact hit in a lower-weight field
  const mixed = [doc("Notificaciones", { key: "fuzzy" }), doc("Sonido", { key: "exact", hint: "notifcaciones" })];
  assert.equal(S.search(S.buildIndex(mixed), "notifcaciones")[0].doc.key, "exact");
  const results = S.search(S.buildIndex(EN), "langauge");
  assert.equal(results[0].exact, 0);
});

test("a fuzzy match does not outrank one that matches more words exactly", () => {
  const docs = [doc("Reasoning effort", { key: "both", hint: "tokens" }), doc("Reasonin", { key: "typo" })];
  assert.equal(S.search(S.buildIndex(docs), "reasoning effort")[0].doc.key, "both");
});

test("synonyms and keywords in English and Spanish", () => {
  const docs = [
    doc("Approval mode", { key: "a", keywords: "permission ask permiso preguntar" }),
    doc("Theme", { key: "t", keywords: KW["settings-theme"] }),
    doc("Compact long chats", { key: "c", keywords: KW["agent-compaction-enabled"] }),
  ];
  assert.deepEqual(top("oscuro", docs), ["Theme"]);
  assert.deepEqual(top("dark", docs), ["Theme"]);
  assert.deepEqual(top("permiso", docs), ["Approval mode"]);
  assert.deepEqual(top("resumir contexto", docs), ["Compact long chats"]);
  assert.deepEqual(top("summarize", docs), ["Compact long chats"]);
  assert.deepEqual(top("oscro", docs), ["Theme"]);   // a typo in a keyword
});

test("the label outweighs a keyword, which outweighs the hint", () => {
  const docs = [doc("Other", { key: "hint", hint: "uses the proxy" }), doc("Other", { key: "kw", keywords: "proxy" }), doc("Proxy", { key: "label" })];
  assert.deepEqual(S.search(S.buildIndex(docs), "proxy").map((r) => r.doc.key), ["label", "kw", "hint"]);
});

test("short queries: 1-2 characters match only by prefix, never fuzzily", () => {
  const docs = [doc("Theme", { key: "t" }), doc("Language", { key: "l" })];
  assert.deepEqual(top("th", docs), ["Theme"]);
  assert.deepEqual(S.search(S.buildIndex(docs), "zz"), []);
  assert.deepEqual(S.search(S.buildIndex(docs), ""), []);
  assert.deepEqual(S.search(S.buildIndex([]), "theme"), []);
});

test("the result list is capped", () => {
  const docs = Array.from({ length: 20 }, (_, i) => doc(`Setting ${i}`, { key: `s${i}` }));
  assert.equal(S.search(S.buildIndex(docs), "setting").length, 8);
  assert.equal(S.search(S.buildIndex(docs), "setting", { limit: 3 }).length, 3);
});

test("highlight marks the matched words, accents ignored", () => {
  assert.deepEqual(S.highlight("Límite de memoria", "limite"), [{ text: "Límite", hit: true }, { text: " de memoria", hit: false }]);
  assert.deepEqual(S.highlight("Notificaciones", "notifcaciones"), [{ text: "Notificaciones", hit: true }]);
  assert.deepEqual(S.highlight("Theme", "zzz"), [{ text: "Theme", hit: false }]);
});

test("collectDocuments skips hidden fields and hidden containers, and reads translated text", () => {
  const label = (id, text) => el("LABEL", { attrs: { for: id }, text });
  const input = (id, props = {}) => el("INPUT", { id, attrs: { type: "text" }, ...props });
  const hint = el("P", { id: "visible-hint", text: "Un texto de ayuda" });
  const secret = input("secret", { hidden: true });
  const adminBox = el("DIV", { id: "admin-only", hidden: true }, [label("admin-field", "Admin field"), input("admin-field")]);
  const group = el("DETAILS", { dataset: { group: "general-x" }, attrs: { "data-group": "general-x" } }, [
    el("SUMMARY", { text: "Apariencia" }),
    el("DIV", {}, [label("visible", "Notificaciones"), input("visible"), hint, secret, adminBox, input("file-one", { attrs: { type: "file" } })]),
  ]);
  const section = el("SECTION", { id: "settings-section-general" }, [group]);
  const hiddenSection = el("SECTION", { id: "settings-section-users", hidden: true }, [el("INPUT", { id: "user-field", attrs: { type: "text" } })]);
  const root = el("DIALOG", {}, [section, hiddenSection]);
  const nodes = { "visible-hint": hint };
  const docs = S.collectDocuments(root, {
    containers: { "settings-section-general": { title: "General", available: true }, "settings-section-users": { title: "Usuarios", available: false } },
    byId: (id) => nodes[id] ?? null,
    keywords: { visible: "alerts avisos" },
  });
  const fields = docs.filter((d) => d.kind === "field");
  assert.deepEqual(fields.map((d) => d.id), ["visible"]);
  assert.equal(fields[0].label, "Notificaciones");
  assert.equal(fields[0].group, "Apariencia");
  assert.equal(fields[0].tab, "General");
  assert.equal(fields[0].keywords, "alerts avisos");
  assert.ok(docs.some((d) => d.kind === "group" && d.label === "Apariencia"));
  assert.ok(!docs.some((d) => /admin|secret|user-field/i.test(d.id)));
});

test("every entry of the keyword map has terms", () => {
  for (const [key, words] of Object.entries(KW)) assert.ok(S.tokenize(words).length >= 3, key);
  for (const id of ["settings-assoc-max", "agent-delegation-tokens", "agent-compaction-trigger", "settings-stt-language", "agent-terminal-timeout", "settings-approval-mode"]) {
    assert.ok(S.tokenize(KW[id]).length >= 6, id);
  }
});

test("every settings input in index.html has keywords or is listed as intentionally without", () => {
  const html = readFileSync(path.join(__dirname, "..", "..", "..", "src", "web", "static", "index.html"), "utf8");
  const regions = [
    html.slice(html.indexOf('<div id="agent-editor"'), html.indexOf('<section id="file-panel"')),
    html.slice(html.indexOf('<dialog id="settings-dialog"'), html.indexOf("</dialog>", html.indexOf('<dialog id="settings-dialog"'))),
  ];
  const ids = [];
  for (const region of regions) {
    for (const match of region.matchAll(/<(input|select|textarea)\b[^>]*?\bid="([^"]+)"[^>]*>/g)) {
      if (/type="(file|hidden)"/.test(match[0])) continue;
      ids.push(match[2]);
    }
  }
  assert.ok(ids.length > 80, `found only ${ids.length} inputs`);
  const missing = ids.filter((id) => !KW[id] && !S.NO_KEYWORDS.has(id));
  assert.deepEqual(missing, [], "add keywords for these inputs in settings-search.js (or list them in NO_KEYWORDS)");
  const stale = [...S.NO_KEYWORDS].filter((id) => KW[id]);
  assert.deepEqual(stale, [], "listed as without keywords but has an entry");
  const unknown = Object.keys(KW).filter((key) => !key.startsWith("group:") && !key.startsWith("settings-tab-") && !key.startsWith("agent-tab-") && !ids.includes(key));
  assert.deepEqual(unknown, [], "keywords for an id that no longer exists in index.html");
  for (const key of Object.keys(KW).filter((k) => k.startsWith("group:"))) assert.ok(html.includes(`data-group="${key.slice(6)}"`), key);
});

// ---- realistic index: the real index.html, read with a small tag scanner (English texts, real ids and groups) ----
function realDocs() {
  const html = readFileSync(path.join(__dirname, "..", "..", "..", "src", "web", "static", "index.html"), "utf8");
  const text = (id) => {
    const m = html.match(new RegExp(`id="${id}"[^>]*>([^<]*)<`));
    return m ? m[1].replace(/&amp;/g, "&").trim() : "";
  };
  const tabs = { "agent-panel-basic": "basic", "agent-panel-tools": "tools", "agent-panel-mcp": "mcp", "agent-panel-folders": "folders", "agent-panel-soul": "soul", "dream-form": "dream" };
  const sections = { "settings-section-general": "general", "settings-section-models": "models", "settings-section-chats": "chats", "settings-section-telegram": "telegram", connections: "connections", "providers-section": "providers", "users-admin": "users" };
  const docs = [];
  let tab = "";
  let group = "";
  const start = html.indexOf('<div id="agent-editor"');
  const scan = html.slice(start, html.indexOf('<section id="file-panel"')) + html.slice(html.indexOf('<dialog id="settings-dialog"'));
  for (const m of scan.matchAll(/<(div|form|section|details|input|select|textarea)\b([^>]*)>/g)) {
    const attrs = m[2];
    const id = (attrs.match(/\bid="([^"]+)"/) ?? [])[1] ?? "";
    if (m[1] === "details") {
      const dg = (attrs.match(/data-group="([^"]+)"/) ?? [])[1];
      if (!dg) continue;
      const summary = scan.slice(m.index, m.index + 600).match(/<summary[^>]*><span id="([^"]+)">([^<]*)</);
      group = summary[2].replace(/&amp;/g, "&");
      docs.push({ key: `group:${dg}`, kind: "group", label: group, tab, group: "", hint: "", keywords: KW[`group:${dg}`] ?? "" });
    } else if (["div", "form", "section"].includes(m[1])) {
      const known = tabs[id] ?? sections[id];
      if (known) {
        tab = text(tabs[id] ? `agent-tab-${known}` : `settings-tab-${known}-text`) || known;
        group = "";
        docs.push({ key: tabs[id] ? `agent-tab-${known}` : `settings-tab-${known}`, kind: "tab", label: tab, tab: "", group: "", hint: "", keywords: KW[tabs[id] ? `agent-tab-${known}` : `settings-tab-${known}`] ?? "" });
      }
    } else if (id && !/type="(file|hidden)"/.test(attrs)) {
      const label = text(`${id}-label`);
      if (label) docs.push({ key: id, kind: "field", label, hint: text(`${id}-hint`), group, tab, keywords: KW[id] ?? "" });
    }
  }
  return docs;
}
const REAL = realDocs();
const AGENT = (d) => d.key.startsWith("agent-") || d.key.startsWith("dream-") || d.key.startsWith("group:agent-") || d.key.startsWith("group:dream-") || d.key === "soul-content";
const topKeys = (query, docs, n = 5) => S.search(S.buildIndex(docs), query, { limit: n }).map((r) => r.doc.key);

test("the real index has enough documents and the expected groups", () => {
  assert.ok(REAL.length > 120, `${REAL.length}`);
  assert.ok(REAL.some((d) => d.key === "group:agent-delegation" && d.label === "Delegation"));
  assert.ok(REAL.some((d) => d.key === "agent-terminal-timeout" && d.group === "Terminal"));
});

test("a typo in a group title puts the group and its settings first", () => {
  const agent = REAL.filter(AGENT);
  const delegation = topKeys("delegtion", agent, 8);
  assert.equal(delegation[0], "group:agent-delegation");
  assert.ok(delegation.slice(0, 2).every((k) => /delegation/.test(k)), delegation.join());   // the group, then its settings
  assert.ok(delegation.includes("agent-delegation-timeout"), delegation.join());   // "Time limit per task" is a Delegation setting, not an unrelated one
  const terminal = topKeys("terminal timout", agent, 8);
  assert.deepEqual(terminal.slice(0, 2), ["group:agent-terminal", "agent-terminal-timeout"]);
});

test("typos on setting names in the real index", () => {
  const agent = REAL.filter(AGENT);
  assert.equal(topKeys("notifcaciones", agent, 3)[0], "dream-notify");
  assert.ok(topKeys("compactacion", agent, 5).slice(0, 5).every((k) => /compaction|agent-behavior/.test(k)), topKeys("compactacion", agent, 5).join());
  const approvals = topKeys("aprobacoin", REAL.filter((d) => !AGENT(d)), 4);
  assert.ok(approvals.slice(0, 3).includes("group:chats-approvals"), approvals.join());
  assert.ok(approvals.every((k) => /approv|tab-chats|reviewer/.test(k)), approvals.join());
  assert.equal(topKeys("thinkng", REAL.filter((d) => !AGENT(d)), 1)[0], "settings-thinking");
});

test("notifcaciones finds nothing in the settings dialog (the setting is only in the agent editor)", () => {
  assert.deepEqual(topKeys("notifcaciones", REAL.filter((d) => !AGENT(d)), 3), []);
});

test("an exact word still outranks a fuzzy group-title match", () => {
  const docs = [...REAL.filter(AGENT), { key: "x", kind: "field", label: "Delegtion helper", hint: "", group: "Other", tab: "Basic", keywords: "" }];
  assert.equal(topKeys("delegtion", docs, 1)[0], "x");
});
