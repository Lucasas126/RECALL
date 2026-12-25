const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");
const vm = require("node:vm");

// appearance.js run against a fake document: the custom accent colour is derived per theme and kept readable
const source = readFileSync(path.join(__dirname, "..", "..", "..", "src", "web", "static", "appearance.js"), "utf8");
const css = readFileSync(path.join(__dirname, "..", "..", "..", "src", "web", "static", "style.css"), "utf8");

function load({ theme, accent, colour } = {}) {
  const store = { ...(accent ? { "recall.accent": accent } : {}), ...(colour ? { "recall.accentColor": colour } : {}) };
  const properties = {};
  const root = {
    dataset: theme ? { theme } : {},
    style: { setProperty: (name, value) => { properties[name] = value; }, removeProperty: (name) => { delete properties[name]; } },
  };
  const listeners = {};
  const context = vm.createContext({
    document: { documentElement: root, addEventListener: (name, fn) => { listeners[name] = fn; } },
    localStorage: { getItem: (key) => store[key] ?? null, setItem: (key, value) => { store[key] = value; } },
    matchMedia: () => ({ matches: false, addEventListener() {} }),
    MutationObserver: class { observe() {} },
  });
  vm.runInContext(source, context);
  return { root, properties, store, listeners, context };
}

const channel = (v) => { const c = v / 255; return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4; };
const luminance = (hex) => { const [r, g, b] = [1, 3, 5].map((i) => channel(parseInt(hex.slice(i, i + 2), 16))); return 0.2126 * r + 0.7152 * g + 0.0722 * b; };
const contrast = (a, b) => { const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x); return (hi + 0.05) / (lo + 0.05); };
const SURFACES = { dark: ["#010911", "#0b131b", "#151d24"], light: ["#fafaf8", "#ffffff", "#ebebe6"] };

test("the surfaces the maths uses are the ones of the stylesheet", () => {
  for (const hex of [...SURFACES.dark, ...SURFACES.light]) assert.ok(css.toLowerCase().includes(hex), hex);
});

test("a custom colour is applied as inline variables and every pair stays at least AA in both themes", () => {
  for (const theme of ["dark", "light"]) {
    for (const colour of ["#ff6b9d", "#000000", "#ffffff", "#ffee00", "#0000ff", "#808080", "#12ab56", "#7a7a7a", "#3d3dff"]) {
      const { root, properties } = load({ theme, accent: "custom", colour });
      assert.equal(root.dataset.accent, "custom");
      for (const surface of SURFACES[theme]) assert.ok(contrast(properties["--accent"], surface) >= 4.5, `${colour} ${theme} accent on ${surface}`);
      assert.ok(contrast(properties["--on-accent"], properties["--accent"]) >= 4.5, `${colour} ${theme} button`);
      assert.ok(contrast(properties["--accent"], properties["--accent-soft"]) >= 3, `${colour} ${theme} on soft`);
    }
  }
});

test("a colour that already reads well is kept as it is", () => {
  assert.equal(load({ theme: "dark", accent: "custom", colour: "#ff6b9d" }).properties["--accent"], "#ff6b9d");
  assert.equal(load({ theme: "light", accent: "custom", colour: "#b0205e" }).properties["--accent"], "#b0205e");
});

test("a dark colour is lightened on the dark theme, a light one darkened on the light theme", () => {
  assert.notEqual(load({ theme: "dark", accent: "custom", colour: "#101040" }).properties["--accent"], "#101040");
  assert.notEqual(load({ theme: "light", accent: "custom", colour: "#ffee00" }).properties["--accent"], "#ffee00");
});

test("a named swatch sets no inline variables, a bad stored colour falls back, an unknown accent is pink", () => {
  assert.deepEqual(Object.keys(load({ accent: "blue" }).properties), []);
  assert.equal(load({ accent: "blue" }).root.dataset.accent, "blue");
  assert.equal(load({ theme: "dark", accent: "custom", colour: "javascript:1" }).properties["--accent"], "#ff6b9d");
  assert.equal(load({ accent: "nope" }).root.dataset.accent, "pink");
  assert.equal(load({}).root.dataset.accent, "pink");
});

// ---- the picker panel, with a fake DOM
function loadPanel({ theme = "dark", accent, colour } = {}) {
  const store = { ...(accent ? { "recall.accent": accent } : {}), ...(colour ? { "recall.accentColor": colour } : {}) };
  const properties = {};
  const root = { dataset: { theme }, style: { setProperty: (n, v) => { properties[n] = v; }, removeProperty: (n) => { delete properties[n]; } } };
  const make = (extra = {}) => {
    const handlers = {};
    const style = {};
    return Object.assign({
      handlers, style: { setProperty: (n, v) => { style[n] = v; }, values: style, set background(v) { style.background = v; } },
      addEventListener: (name, fn) => { handlers[name] = fn; }, setAttribute() {}, focus() {}, hidden: true, value: "", textContent: "",
      getBoundingClientRect: () => ({ left: 0, top: 0, width: 200, height: 100 }), setPointerCapture() {},
    }, extra);
  };
  const ids = ["appearance-accent-color", "accent-panel", "accent-sv", "accent-sv-thumb", "accent-hue", "accent-hex", "accent-preview", "accent-note", "appearance-accent-custom"];
  const els = Object.fromEntries(ids.map((id) => [id, make()]));
  const radios = ["pink", "custom"].map((value) => make({ value, checked: false, type: "radio" }));
  let ready;
  const context = vm.createContext({
    document: { documentElement: root, addEventListener: (name, fn) => { ready = fn; }, getElementById: (id) => els[id], querySelectorAll: () => radios },
    localStorage: { getItem: (k) => store[k] ?? null, setItem: (k, v) => { store[k] = v; } },
    matchMedia: () => ({ matches: false, addEventListener() {} }), MutationObserver: class { observe() {} },
  });
  vm.runInContext(source, context);
  ready();
  return { els, radios, root, properties, store };
}

test("typing a hex colour applies it, stores it and selects the custom swatch", () => {
  const { els, radios, root, store, properties } = loadPanel();
  els["accent-hex"].value = "00ff88";
  els["accent-hex"].handlers.input();
  assert.equal(root.dataset.accent, "custom");
  assert.equal(store["recall.accentColor"], "#00ff88");
  assert.equal(store["recall.accent"], "custom");
  assert.equal(properties["--accent"], "#00ff88");
  assert.equal(radios.find((r) => r.value === "custom").checked, true);
  els["accent-hex"].value = "zzz";            // an invalid value changes nothing
  els["accent-hex"].handlers.input();
  assert.equal(store["recall.accentColor"], "#00ff88");
});

test("the hue slider keeps saturation and brightness, and the square sets them", () => {
  const { els, store } = loadPanel({ accent: "custom", colour: "#ff0000" });
  els["accent-hue"].value = "120";
  els["accent-hue"].handlers.input();
  assert.equal(store["recall.accentColor"], "#00ff00");
  els["accent-sv"].handlers.pointerdown({ clientX: 100, clientY: 50, pointerId: 1 });   // centre: s 0.5, v 0.5
  assert.equal(store["recall.accentColor"], "#408040");
  els["accent-sv"].handlers.pointermove({ clientX: 200, clientY: 0 });                  // top right: full colour
  assert.equal(store["recall.accentColor"], "#00ff00");
  els["accent-sv"].handlers.pointerup({});
  els["accent-sv"].handlers.pointermove({ clientX: 0, clientY: 100 });                  // not dragging any more
  assert.equal(store["recall.accentColor"], "#00ff00");
});

test("arrow keys move the point, the button opens the panel and Escape closes it", () => {
  const { els, store } = loadPanel({ accent: "custom", colour: "#ff0000" });
  els["accent-sv"].handlers.keydown({ key: "ArrowLeft", shiftKey: true, preventDefault() {} });
  assert.equal(store["recall.accentColor"], "#ff1919");
  els["appearance-accent-color"].handlers.click();
  assert.equal(els["accent-panel"].hidden, false);
  els["accent-panel"].handlers.keydown({ key: "Escape" });
  assert.equal(els["accent-panel"].hidden, true);
});

test("a colour that needed adjusting says so", () => {
  const { els } = loadPanel({ theme: "dark", accent: "custom", colour: "#101040" });
  assert.match(els["accent-note"].textContent, /readable/);
  assert.equal(loadPanel({ theme: "dark", accent: "custom", colour: "#ff6b9d" }).els["accent-note"].textContent, "");
});

test("recallAppearance applies the server's accent, keeps a local copy and reports user changes", () => {
  const ctx = load({ accent: "blue" });
  const { root, store, properties } = ctx;
  const api = ctx.context.recallAppearance;
  assert.equal(JSON.stringify(api.snapshot()), JSON.stringify({ accent: "blue", accent_color: null, background_dark: null, background_light: null }));
  api.apply({ accent: "custom", accent_color: "#12AB56" });
  assert.equal(root.dataset.accent, "custom");
  assert.equal(store["recall.accent"], "custom");
  assert.equal(store["recall.accentColor"], "#12ab56");
  assert.ok(properties["--accent"]);
  api.apply({ accent: "nonsense", accent_color: "red" });   // invalid values are ignored
  assert.equal(root.dataset.accent, "custom");
  api.apply({ accent: "orange" });
  assert.equal(root.dataset.accent, "orange");
  assert.equal(properties["--accent"], undefined);
});

test("a stored gold accent is applied as orange and reported as orange", () => {
  const { root, store, context } = load({ theme: "dark", accent: "gold" });
  assert.equal(root.dataset.accent, "orange");
  assert.equal(context.recallAppearance.snapshot().accent, "orange");
  context.recallAppearance.apply({ accent: "gold" });
  assert.equal(store["recall.accent"], "orange");
});

test("the dark theme's own colours are the ones derived from the Deep navy preset", () => {
  const preset = loadBgStore({ theme: "dark" }).api.presets.find((p) => p.name === "Deep navy");
  assert.equal(preset.color, "#010911");
  const { properties } = loadBgStore({ theme: "dark", dark: preset.color });
  const dark = css.slice(css.indexOf(":root {\n  color-scheme: dark;"));
  for (const name of ["--bg", "--panel", "--raised", "--side", "--code-bg", "--line", "--line-strong"]) {
    assert.ok(dark.includes(`${name}: ${properties[name]};`), name);
  }
});

// ---- custom background colour
const BG_KEYS = ["--bg", "--panel", "--raised", "--side", "--code-bg", "--line", "--line-strong", "--text", "--muted"];
function loadBgStore({ theme, dark, light, themeStore, systemLight = false } = {}) {
  const store = { ...(dark ? { "recall.bgDark": dark } : {}), ...(light ? { "recall.bgLight": light } : {}), ...(themeStore ? { theme: themeStore } : {}) };
  const properties = {};
  let observed = () => {};
  const root = { dataset: theme ? { theme } : {}, style: { setProperty: (n, v) => { properties[n] = v; }, removeProperty: (n) => { delete properties[n]; } } };
  const context = vm.createContext({
    document: { documentElement: root, addEventListener() {} },
    localStorage: { getItem: (k) => store[k] ?? null, setItem: (k, v) => { store[k] = v; }, removeItem: (k) => { delete store[k]; } },
    matchMedia: () => ({ matches: systemLight, addEventListener() {} }), MutationObserver: class { constructor(fn) { observed = fn; } observe() {} },
  });
  vm.runInContext(source, context);
  // what the page does on the toggle: change data-theme (the observer then fires)
  const setTheme = (value) => { if (value) root.dataset.theme = value; else delete root.dataset.theme; observed(); };
  return { root, properties, store, api: context.recallAppearance, setTheme };
}

test("no background set: no inline surface variables and the theme is untouched", () => {
  const { root, properties } = loadBgStore({ theme: "light" });
  assert.deepEqual(Object.keys(properties), []);
  assert.equal(root.dataset.theme, "light");
  assert.equal(root.dataset.bg, undefined);
});

test("a dark slot applies on the dark theme with light text and a readable derived surface set, without touching the theme", () => {
  const { root, properties } = loadBgStore({ theme: "dark", dark: "#1a2b3c" });
  assert.equal(root.dataset.theme, "dark");
  assert.equal(root.dataset.bg, "dark");
  for (const key of BG_KEYS) assert.match(properties[key], /^#[0-9a-f]{6}$/, key);
  assert.equal(properties["--bg"], "#1a2b3c");
  for (const surface of ["--bg", "--panel", "--raised", "--side"]) {
    assert.ok(contrast(properties["--text"], properties[surface]) >= 7, `text on ${surface}`);
    assert.ok(contrast(properties["--muted"], properties[surface]) >= 4.5, `muted on ${surface}`);
  }
});

test("a light slot applies on the light theme with dark text, even on a mid colour", () => {
  for (const light of ["#f5e6c8", "#ffffff", "#d9e8ff", "#cccccc"]) {
    const { root, properties } = loadBgStore({ theme: "light", light });
    assert.equal(root.dataset.theme, "light");
    for (const surface of ["--bg", "--panel", "--raised", "--side"]) {
      assert.ok(contrast(properties["--text"], properties[surface]) >= 7, `${light} text on ${surface}`);
      assert.ok(contrast(properties["--muted"], properties[surface]) >= 4.5, `${light} muted on ${surface}`);
    }
  }
});

test("the toggle switches between the slots: each theme applies its own, an unset slot is the theme's default", () => {
  const { root, properties, setTheme } = loadBgStore({ theme: "dark", dark: "#1a2b3c" });
  assert.equal(properties["--bg"], "#1a2b3c");
  setTheme("light");   // only the dark slot is set: the light theme is untouched
  assert.equal(root.dataset.theme, "light");
  assert.deepEqual(Object.keys(properties), []);
  assert.equal(root.dataset.bg, undefined);
  const both = loadBgStore({ theme: "dark", dark: "#1a2b3c", light: "#f5ecd7" });
  both.setTheme("light");
  assert.equal(both.root.dataset.theme, "light");
  assert.equal(both.properties["--bg"], "#f5ecd7");
  assert.equal(both.root.dataset.bg, "light");
  both.setTheme("dark");
  assert.equal(both.properties["--bg"], "#1a2b3c");
  const onlyLight = loadBgStore({ theme: "dark", light: "#f5ecd7" });
  assert.deepEqual(Object.keys(onlyLight.properties), []);
  onlyLight.setTheme("light");
  assert.equal(onlyLight.properties["--bg"], "#f5ecd7");
});

test("the system theme (no data-theme) picks the slot of the OS setting", () => {
  assert.equal(loadBgStore({ dark: "#1a2b3c", light: "#f5ecd7", systemLight: false }).properties["--bg"], "#1a2b3c");
  assert.equal(loadBgStore({ dark: "#1a2b3c", light: "#f5ecd7", systemLight: true }).properties["--bg"], "#f5ecd7");
  assert.deepEqual(Object.keys(loadBgStore({ dark: "#1a2b3c", systemLight: true }).properties), []);
});

test("the old single-background keys are removed on load and not read", () => {
  const store = { "recall.bgColor": "#1a2b3c", "recall.bgMode": "dark" };
  const properties = {};
  const root = { dataset: {}, style: { setProperty: (n, v) => { properties[n] = v; }, removeProperty: (n) => { delete properties[n]; } } };
  const context = vm.createContext({
    document: { documentElement: root, addEventListener() {} },
    localStorage: { getItem: (k) => store[k] ?? null, setItem: (k, v) => { store[k] = v; }, removeItem: (k) => { delete store[k]; } },
    matchMedia: () => ({ matches: false, addEventListener() {} }), MutationObserver: class { observe() {} },
  });
  vm.runInContext(source, context);
  assert.deepEqual(store, {});
  assert.deepEqual(Object.keys(properties), []);
});

test("a custom accent stays readable on the custom background", () => {
  const store = { "recall.accent": "custom", "recall.accentColor": "#ff6b9d", "recall.bgDark": "#2a0f3a" };
  const properties = {};
  const root = { dataset: {}, style: { setProperty: (n, v) => { properties[n] = v; }, removeProperty: (n) => { delete properties[n]; } } };
  const context = vm.createContext({
    document: { documentElement: root, addEventListener() {} },
    localStorage: { getItem: (k) => store[k] ?? null, setItem() {}, removeItem() {} },
    matchMedia: () => ({ matches: false, addEventListener() {} }), MutationObserver: class { observe() {} },
  });
  vm.runInContext(source, context);
  for (const surface of ["--bg", "--panel", "--raised"]) assert.ok(contrast(properties["--accent"], properties[surface]) >= 4.5, surface);
});

test("a bad stored background is ignored; apply sets, replaces and resets the slots", () => {
  assert.deepEqual(Object.keys(loadBgStore({ theme: "dark", dark: "javascript:1" }).properties), []);
  const { root, properties, store, api } = loadBgStore({ theme: "light", themeStore: "light" });
  api.apply({ background_light: "#FFF4E0" });
  assert.equal(store["recall.bgLight"], "#fff4e0");
  assert.equal(store["recall.bgDark"], undefined);
  assert.equal(root.dataset.theme, "light");
  assert.equal(properties["--bg"], "#fff4e0");
  assert.equal(JSON.stringify(api.snapshot()), JSON.stringify({ accent: null, accent_color: null, background_dark: null, background_light: "#fff4e0" }));
  api.apply({ background_dark: "#101820", background_light: "bogus" }, { background: true });   // replaced as a whole; invalid is none
  assert.equal(root.dataset.theme, "light");   // the theme is never forced
  assert.deepEqual(Object.keys(properties), []);
  assert.equal(store["recall.bgLight"], undefined);
  assert.equal(store["recall.bgDark"], "#101820");
  api.apply({ background_dark: null, background_light: null }, { background: true });
  assert.equal(root.dataset.bg, undefined);
  assert.equal(store["recall.bgDark"], undefined);
});

test("every variable the background sets is one the stylesheet defines", () => {
  for (const key of BG_KEYS) assert.ok(css.includes(`${key}:`), key);
});

test("the ten background presets are five dark and five light and each one is readable in its own theme", () => {
  const presets = loadBgStore().api.presets;
  assert.equal(presets.length, 10);
  assert.equal(presets.filter((p) => p.mode === "dark").length, 5);
  assert.equal(presets.filter((p) => p.mode === "light").length, 5);
  assert.equal(new Set(presets.map((p) => p.color)).size, 10);
  for (const { color, mode } of presets) {
    const { root, properties } = loadBgStore({ theme: mode, [mode]: color });
    assert.equal(root.dataset.theme, mode, color);
    for (const surface of ["--bg", "--panel", "--raised", "--side"]) {
      assert.ok(contrast(properties["--text"], properties[surface]) >= 7, `${color} text on ${surface}`);
      assert.ok(contrast(properties["--muted"], properties[surface]) >= 4.5, `${color} muted on ${surface}`);
    }
    assert.equal(properties["--bg"], color);
  }
});

test("the page has, for each theme, the preset box and one picker with the ids the script expects", () => {
  const html = readFileSync(path.join(__dirname, "../../../src/web/static/index.html"), "utf8");
  for (const theme of ["dark", "light"]) {
    const ids = [`background-${theme}-presets`, `appearance-background-${theme}`, ...["panel", "sv", "sv-thumb", "hue", "hex", "preview", "note", "reset", "warning"].map((part) => `background-${theme}-${part}`)];
    for (const id of ids) assert.ok(html.includes(`id="${id}"`), id);
  }
  assert.ok(!html.includes('name="background-mode"'));
});

// ---- another document of the app (a split-view pane, another tab) changes the choice: the storage event applies it here
function loadWithEvents(initial = {}) {
  const store = { ...initial };
  const properties = {};
  const root = { dataset: {}, style: { setProperty: (n, v) => { properties[n] = v; }, removeProperty: (n) => { delete properties[n]; } } };
  const events = {};
  const context = vm.createContext({
    document: { documentElement: root, addEventListener() {} },
    addEventListener: (name, fn) => { events[name] = fn; },
    localStorage: { getItem: (k) => store[k] ?? null, setItem: (k, v) => { store[k] = v; }, removeItem: (k) => { delete store[k]; } },
    matchMedia: () => ({ matches: false, addEventListener() {} }), MutationObserver: class { observe() {} },
  });
  vm.runInContext(source, context);
  return { root, properties, store, fire: (key) => events.storage({ key }) };
}

test("a background picked in another pane is applied here when the storage event arrives, and reset too", () => {
  const { root, properties, store, fire } = loadWithEvents();
  assert.equal(properties["--bg"], undefined);
  store["recall.bgDark"] = "#1b2a41";   // what the other pane wrote
  fire("recall.bgDark");
  assert.equal(properties["--bg"], "#1b2a41");
  assert.equal(root.dataset.bg, "dark");
  delete store["recall.bgDark"];
  fire("recall.bgDark");
  assert.equal(properties["--bg"], undefined);
  assert.equal(root.dataset.bg, undefined);
});

test("an accent picked in another pane is applied here, the custom colour too, and unrelated keys are ignored", () => {
  const { root, properties, store, fire } = loadWithEvents({ "recall.accent": "pink" });
  store["recall.accent"] = "blue";
  fire("recall.accent");
  assert.equal(root.dataset.accent, "blue");
  store["recall.accent"] = "custom"; store["recall.accentColor"] = "#12ab56";
  fire("recall.accentColor");
  assert.equal(root.dataset.accent, "custom");
  assert.ok(properties["--accent"]);
  store["recall.accent"] = "orange";
  fire("something.else");
  assert.equal(root.dataset.accent, "custom");
});
