// onFocusLeavesDocument: when a floating panel must close because focus left this document.
const test = require("node:test");
const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const source = readFileSync(path.join(__dirname, "..", "..", "..", "src", "web", "static", "app.js"), "utf8");
const fn = source.match(/function onFocusLeavesDocument\([\s\S]*?\r?\n\}\r?\n/)[0];

function harness({ activeTag = "BODY", pane = false, parentFocus = false, parentThrows = false } = {}) {
  let blur;
  const win = { addEventListener: (type, f) => { if (type === "blur") blur = f; } };
  win.parent = win;
  if (pane) {
    win.parent = {
      get document() {
        if (parentThrows) throw new Error("cross-origin");
        return { hasFocus: () => parentFocus };
      },
    };
  }
  const queue = [];
  const sandbox = vm.createContext({ window: win, document: { activeElement: { tagName: activeTag } }, setTimeout: (f) => queue.push(f) });
  vm.runInContext(`${fn}\nthis.onFocusLeavesDocument = onFocusLeavesDocument;`, sandbox);
  let called = 0;
  sandbox.onFocusLeavesDocument(() => { called += 1; });
  return { fire: () => { blur(); queue.splice(0).forEach((f) => f()); return called; }, queue };
}

test("the check is deferred so the new focus target is settled", () => {
  const h = harness({ activeTag: "IFRAME" });
  // blur() alone queues work and does not call back yet
  assert.equal(h.queue.length, 0);
  assert.equal(h.fire(), 1);
});

test("a single chat closes only when focus moved into an iframe of this document", () => {
  assert.equal(harness({ activeTag: "BODY" }).fire(), 0);
  assert.equal(harness({ activeTag: "IFRAME" }).fire(), 1);
});

test("a split pane closes when the owner page or a sibling pane took focus", () => {
  assert.equal(harness({ pane: true, parentFocus: true }).fire(), 1);
});

test("a split pane stays open when the user switched app or tab", () => {
  assert.equal(harness({ pane: true, parentFocus: false }).fire(), 0);
});

test("an unreachable parent document is treated as no focus move", () => {
  assert.equal(harness({ pane: true, parentThrows: true }).fire(), 0);
});
