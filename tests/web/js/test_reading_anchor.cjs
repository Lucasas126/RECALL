const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");
const vm = require("node:vm");

// The reading anchor (one mechanism for a turn's steps folding, a pane added or removed, and resizes), loaded without a browser.
const source = readFileSync(path.join(__dirname, "..", "..", "..", "src", "web", "static", "app.js"), "utf8");
const grab = (name) => source.match(new RegExp(`function ${name}\\([\\s\\S]*?\\r?\\n\\}\\r?\\n`))[0];
const names = ["nearBottom", "pickAnchor", "anchorShift", "anchorCandidates", "captureAnchor", "restoreAnchor"];
const context = vm.createContext({ readingAnchor: null });
vm.runInContext(`${names.map(grab).join("\n")}\n${names.map((n) => `this.${n} = ${n};`).join("")}`, context);

// a scroll box whose messages stack from y = 0; `heights` can change between capture and restore
function chat(heights, scrollTop, clientHeight = 500) {
  const items = heights.map((h, i) => ({
    id: i, isConnected: true, height: h,
    getBoundingClientRect() { const top = items.slice(0, i).reduce((s, e) => s + e.height, 0) - box.scrollTop + 100; return { top, bottom: top + this.height }; },
  }));
  const box = {
    scrollTop, clientHeight,
    get scrollHeight() { return items.reduce((s, e) => s + e.height, 0); },
    getBoundingClientRect: () => ({ top: 100, bottom: 100 + clientHeight }),
    querySelectorAll: () => items,
  };
  return { box, items };
}

test("the anchor is the first element reaching into the view", () => {
  assert.equal(context.pickAnchor([{ top: 0, bottom: 90 }, { top: 90, bottom: 200 }], 100), 1);
  assert.equal(context.pickAnchor([{ top: 0, bottom: 0 }, { top: 0, bottom: 50 }], 0), 1);  // hidden ones are skipped
  assert.equal(context.pickAnchor([], 0), -1);
});

test("the shift puts the element back at its offset", () => {
  assert.equal(context.anchorShift(180, 100, 60), 20);
  assert.equal(context.anchorShift(100, 100, 100), -100);
});

test("a reader at the bottom has no anchor and stays pinned", () => {
  const { box } = chat([300, 300, 300], 400);  // 900 - 400 - 500 = 0
  assert.equal(context.captureAnchor(box), null);
});

test("content shrinking above the reader does not move what they read", () => {
  const { box, items } = chat([400, 400, 400, 400, 400], 500);
  const anchor = context.captureAnchor(box);
  assert.equal(items.indexOf(anchor.el), 1);
  items[0].height = 100;  // steps folded above the view
  context.restoreAnchor(box, anchor);
  const y = items[1].getBoundingClientRect().top - box.getBoundingClientRect().top;
  assert.equal(y, anchor.offset);
  assert.equal(box.scrollTop, 200);
});

test("a reflow (taller messages after the pane narrowed) keeps the same element in place", () => {
  const { box, items } = chat([400, 400, 400, 400, 400], 650);
  const anchor = context.captureAnchor(box);
  for (const item of items) item.height *= 1.5;
  context.restoreAnchor(box, anchor);
  const y = items[anchor.el.id].getBoundingClientRect().top - box.getBoundingClientRect().top;
  assert.equal(y, anchor.offset);
});

test("after a redraw the element is found again by its place from the end", () => {
  const { box, items } = chat([400, 400, 400, 400, 400], 500);
  const anchor = context.captureAnchor(box);
  const redrawn = chat([100, 400, 400, 400, 400], 500);  // the same chat, drawn anew, first message folded
  items.forEach((e) => { e.isConnected = false; });
  context.restoreAnchor(redrawn.box, anchor);
  const y = redrawn.items[1].getBoundingClientRect().top - redrawn.box.getBoundingClientRect().top;
  assert.equal(y, anchor.offset);
});
