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

test("the ring is stored and shown per chat, history restores it, Escape and outside press close the popover", () => {
  assert.match(source, /state\.contexts\.set\(chatKey\(request\.agentId, request\.chatId\), payload\)/);
  assert.match(source, /state\.contexts\.get\(chatKey\(state\.agentId, state\.chatId\)\)/);
  assert.match(source, /m\.usage_data \|\|/);
  assert.match(source, /event\.key === "Escape" && !\$\("context-usage-body"\)\.hidden/);
  assert.match(source, /closeOnOutsidePress\(\$\("context-usage"\), \(\) => !\$\("context-usage-body"\)\.hidden, \(\) => setContextOpen\(false\)\)/);
  assert.match(source, /\$\("context-usage-toggle"\)\.setAttribute\("aria-expanded", String\(open\)\)/);
});

// closeOnOutsidePress run against a fake document and window: what counts as outside, inside and not open.
function outsidePressHarness() {
  const listeners = { document: {}, window: {} };
  const fake = {
    document: { activeElement: null, addEventListener: (type, fn, capture) => { listeners.document[type] = { fn, capture }; } },
    window: { addEventListener: (type, fn) => { listeners.window[type] = fn; } },
    setTimeout: (fn) => fn(),
  };
  fake.window.parent = fake.window;
  const sandbox = vm.createContext(fake);
  vm.runInContext(`${grab("onFocusLeavesDocument")}\n${grab("closeOnOutsidePress")}\nthis.closeOnOutsidePress = closeOnOutsidePress;`, sandbox);
  const box = { contains: (node) => node === inner };
  const inner = { name: "inner" };
  const outer = { name: "outer" };
  let open = true;
  let closed = 0;
  sandbox.closeOnOutsidePress(box, () => open, () => { closed += 1; });
  return {
    press: (event) => listeners.document.pointerdown.fn(event),
    capture: () => listeners.document.pointerdown.capture,
    blur: () => listeners.window.blur(),
    fake, box, inner, outer, closed: () => closed, setOpen: (value) => { open = value; },
  };
}

test("a press outside the popover closes it, a press inside or on the box itself does not", () => {
  const h = outsidePressHarness();
  assert.equal(h.capture(), true, "listens in the capture phase");
  h.press({ target: h.inner, composedPath: () => [h.inner, h.box] });
  h.press({ target: h.box, composedPath: () => [h.box] });
  h.press({ target: h.inner });  // no composedPath: falls back to contains
  assert.equal(h.closed(), 0);
  h.press({ target: h.outer, composedPath: () => [h.outer] });
  assert.equal(h.closed(), 1);
  h.press({ target: h.outer });
  assert.equal(h.closed(), 2);
});

test("a press whose target was re-rendered away still counts through the composed path", () => {
  const h = outsidePressHarness();
  const detached = { name: "detached" };
  h.press({ target: detached, composedPath: () => [detached, h.box] });
  assert.equal(h.closed(), 0);
});

test("a closed popover ignores presses and blur", () => {
  const h = outsidePressHarness();
  h.setOpen(false);
  h.press({ target: h.outer, composedPath: () => [h.outer] });
  h.fake.document.activeElement = { tagName: "IFRAME" };
  h.blur();
  assert.equal(h.closed(), 0);
});

test("focus moving into an iframe closes the popover, other focus does not", () => {
  const h = outsidePressHarness();
  h.fake.document.activeElement = { tagName: "BUTTON" };
  h.blur();
  assert.equal(h.closed(), 0);
  h.fake.document.activeElement = { tagName: "IFRAME" };
  h.blur();
  assert.equal(h.closed(), 1);
});

test("the three floating panels use the shared outside-press helper", () => {
  for (const id of ["dream-running", "claude-usage", "context-usage", "approval-mode"]) {
    assert.match(source, new RegExp(`closeOnOutsidePress\\(\\$\\("${id}"\\)`));
  }
  assert.match(source, /closeOnOutsidePress\(box, isOpen, \(\) => setOpen\(false, false\)\)/);
  assert.match(source, /closeOnOutsidePress\(\{ contains: \(node\) => \$\("notify-menu"\)/);
});

test("the compaction switch and its row keep their size and layout against the global button rules", () => {
  const css = readFileSync(path.join(__dirname, "..", "..", "..", "src", "web", "static", "style.css"), "utf8");
  const rule = (sel) => (css.match(new RegExp(`(?:^|\\n)${sel.replace(/[.#>\[\]"=*]/g, "\\$&")}\\s*\\{([^}]*)\\}`)) || [])[1] || "";
  const sw = rule("#compaction-auto.compaction-switch");
  for (const re of [/min-height:\s*0/, /padding:\s*3px/, /align-items:\s*center/, /width:\s*38px/, /height:\s*22px/]) assert.match(sw, re);
  assert.match(rule(".compaction-switch::after"), /flex:\s*none;[^}]*width:\s*16px;\s*height:\s*16px/);
  assert.match(rule(".context-section.compaction-controls"), /gap:\s*12px/);
  assert.match(rule(".compaction-auto"), /display:\s*grid;\s*grid-template-columns:\s*1fr auto;\s*gap:\s*4px 10px/);
  assert.match(rule(".compaction-auto > div"), /display:\s*contents/);
  assert.match(rule(".compaction-auto .compaction-trigger"), /grid-column:\s*1 \/ -1/);
  assert.match(rule(".compaction-auto > #compaction-auto"), /grid-column:\s*2;\s*grid-row:\s*1 \/ 3;\s*align-self:\s*center/);
  assert.match(css, /@media \(max-width: 520px\) \{ #context-usage-body \{ right: 0; width: auto; max-width: none; padding: 14px; \} \}/);
});
