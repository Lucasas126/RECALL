// The chat title in the header: it must stay visible in a compact header (CSS rules) and slide when too wide (measureChatTitle).
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const dir = path.join(__dirname, "..", "..", "..", "src", "web", "static");
const css = fs.readFileSync(path.join(dir, "style.css"), "utf8");
const source = fs.readFileSync(path.join(dir, "app.js"), "utf8");

test("nothing hides the title wrap by window or panel width any more", () => {
  const hides = css.split("\n").filter((line) => /#chat-title-wrap\s*\{\s*display:\s*none/.test(line));
  assert.deepEqual(hides, []);
  assert.doesNotMatch(css, /@container main \(max-width: 560px\)\s*\{\s*#chat-title-wrap/);
});

test("a compact panel shows the title on one line like a split view pane", () => {
  const block = css.match(/@container main \(max-width: 700px\)\s*\{\s*#chat-title-wrap[\s\S]*?\n\}/);
  assert.ok(block, "compact title block missing");
  assert.match(block[0], /#chat-title-text\s*\{[^}]*white-space:\s*nowrap/);
  assert.match(block[0], /#chat-title-text\.scrolling\s*\{[^}]*input-hint-marquee/);
  assert.match(css, /html\.pane #chat-title-text\.scrolling\s*\{[^}]*input-hint-marquee/);   // the same animation as the panes
});

function load(whiteSpace, textWidth, boxWidth, reduced = false) {
  const m = source.match(/function measureChatTitle\(\) \{[\s\S]*?\n\}\n/);
  const hs = source.match(/function hintShift\([\s\S]*?\n}\n/);
  const hd = source.match(/function hintDuration\([\s\S]*?\n}\n/);
  assert.ok(m && hs && hd);
  const classes = new Set();
  const props = {};
  const text = {
    scrollWidth: textWidth, clientWidth: boxWidth,
    classList: { add: (c) => classes.add(c), remove: (c) => classes.delete(c), contains: (c) => classes.has(c) },
    style: { setProperty: (k, v) => { props[k] = v; }, getPropertyValue: (k) => props[k] ?? "" },
  };
  const context = vm.createContext({
    $: () => text, matchMedia: () => ({ matches: reduced }), getComputedStyle: () => ({ whiteSpace }),
  });
  vm.runInContext(`${hs[0]}\n${hd[0]}\n${m[0]}\nthis.measure = measureChatTitle;`, context);
  return { measure: context.measure, classes, props };
}

test("a title wider than its room slides in a compact (one line) header, not only in a pane", () => {
  const t = load("nowrap", 400, 150);
  t.measure();
  assert.ok(t.classes.has("scrolling"));
  assert.equal(t.props["--hint-shift"], "250px");
});

test("a title that fits does not slide, and the class is dropped when room appears", () => {
  const t = load("nowrap", 100, 150);
  t.classes.add("scrolling");
  t.measure();
  assert.ok(!t.classes.has("scrolling"));
});

test("the wide header (title wraps on two lines) never slides", () => {
  const t = load("normal", 400, 150);
  t.measure();
  assert.ok(!t.classes.has("scrolling"));
});

test("reduced motion shows an ellipsis, no slide", () => {
  const t = load("nowrap", 400, 150, true);
  t.measure();
  assert.ok(!t.classes.has("scrolling"));
});
