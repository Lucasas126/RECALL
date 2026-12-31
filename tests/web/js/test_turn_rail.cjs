const assert = require("node:assert/strict");
const path = require("node:path");
const { test } = require("node:test");

const R = require(path.join(__dirname, "..", "..", "..", "src", "web", "static", "turnrail.js"));

test("the rail shows only from three turns", () => {
  assert.equal(R.shouldShow(0), false);
  assert.equal(R.shouldShow(2), false);
  assert.equal(R.shouldShow(3), true);
  assert.deepEqual(R.layout(2, 500).groups, []);
});

test("mark length starts at the minimum, grows with size and never passes the cap", () => {
  assert.equal(R.markLength(0), R.MIN_MARK_PX);
  assert.equal(R.markLength(-5), R.MIN_MARK_PX);
  assert.equal(R.markLength(NaN), R.MIN_MARK_PX);
  let last = 0;
  for (const size of [0, 10, 50, 100, 300, 800, 2000, 10000, 1e6, 1e12, Infinity]) {
    const len = R.markLength(size);
    assert.ok(len >= last, `monotonic at ${size}`);
    assert.ok(len <= R.MAX_MARK_PX, `capped at ${size}`);
    last = len;
  }
  assert.equal(R.markLength(1e9), R.MAX_MARK_PX);
  assert.ok(R.markLength(400) > R.markLength(100));
});

test("short, medium and long turns get clearly different marks", () => {
  assert.ok(R.markLength(400) - R.markLength(40) >= 3 - 1e-9 || R.markLength(3000) - R.markLength(40) >= 3);
  assert.ok(R.markLength(3000) - R.markLength(40) >= 3, "spread between a tiny and a long turn");
  assert.equal(R.markLength(40), 3);
  assert.equal(R.markLength(3000), 8);
  assert.equal(R.markLength(1e7), 8, "a huge turn stays at the cap");
  const short = R.markLength(150), medium = R.markLength(600), long = R.markLength(1800);
  assert.ok(short < medium && medium < long);
  assert.ok(medium - short >= 1 && long - medium >= 1);
});

test("turn sizes run from one start to the next and the last to the end", () => {
  assert.deepEqual(R.turnSizes([0, 100, 350], 400), [100, 250, 50]);
  assert.deepEqual(R.turnSizes([], 400), []);
});

test("each turn gets its own mark while they fit", () => {
  const { groups, pitch, track } = R.layout(10, 400);
  assert.equal(groups.length, 10);
  assert.deepEqual(groups[3], { from: 3, to: 3 });
  assert.equal(pitch, R.MAX_PITCH_PX);
  assert.equal(track, 100);
});

test("too many turns are grouped: marks keep the minimum pitch, cover every turn once, in order", () => {
  for (const [count, height] of [[100, 200], [1000, 333], [37, 120], [7, 12], [500, 320]]) {
    const { groups, pitch, track } = R.layout(count, height);
    assert.ok(pitch >= R.MIN_PITCH_PX, `${count}/${height} pitch`);
    assert.ok(track <= height + 1e-9, `${count}/${height} track fits`);
    assert.equal(groups.length, Math.min(count, Math.floor(height / R.MIN_PITCH_PX)));
    assert.equal(groups[0].from, 0);
    assert.equal(groups.at(-1).to, count - 1);
    for (let i = 1; i < groups.length; i++) assert.equal(groups[i].from, groups[i - 1].to + 1);
    const sizes = groups.map((g) => g.to - g.from + 1);
    assert.ok(Math.max(...sizes) - Math.min(...sizes) <= 1, "even groups");
    assert.ok(sizes.every((s) => s >= 1));
  }
  assert.deepEqual(R.layout(100, 200).groups[0], { from: 0, to: 1 });
});

test("a rail with no height draws nothing", () => {
  assert.deepEqual(R.layout(50, 3), { groups: [], pitch: 0, track: 0 });
  assert.deepEqual(R.layout(50, 0).groups, []);
});

test("a grouped mark takes the largest turn of its group", () => {
  const groups = [{ from: 0, to: 1 }, { from: 2, to: 2 }];
  assert.deepEqual(R.groupSizes([5, 90, 7], groups), [90, 7]);
  assert.equal(R.groupOfTurn(groups, 1), 0);
  assert.equal(R.groupOfTurn(groups, 2), 1);
  assert.equal(R.groupOfTurn(groups, 9), -1);
});

test("a point of the rail maps to a turn, clamped to the ends", () => {
  assert.equal(R.turnAtY(0, 100, 10), 0);
  assert.equal(R.turnAtY(55, 100, 10), 5);
  assert.equal(R.turnAtY(-20, 100, 10), 0);
  assert.equal(R.turnAtY(500, 100, 10), 9);
  assert.equal(R.turnAtY(5, 0, 10), -1);
  const { groups, track } = R.layout(10, 400);
  for (let g = 0; g < groups.length; g++) assert.equal(R.turnAtY((g + 0.5) * (track / groups.length), track, 10), g);
});

test("the current turn is the last one started above the reference line, the last at the end", () => {
  const tops = [0, 300, 700, 1200];
  assert.equal(R.currentTurn(tops, 0, false), 0);
  assert.equal(R.currentTurn(tops, 288, false), 1);   // 12 px reference line
  assert.equal(R.currentTurn(tops, 200, false), 0);
  assert.equal(R.currentTurn(tops, 5000, false), 3);
  assert.equal(R.currentTurn(tops, 100, true), 3);
  assert.equal(R.currentTurn([], 0, false), -1);
  assert.equal(R.currentTurn([50], 0, false), 0);     // before the first turn: still the first
});

test("[ and ] step to the neighbour and stop at the ends", () => {
  assert.equal(R.stepTurn(3, -1, 10), 2);
  assert.equal(R.stepTurn(3, 1, 10), 4);
  assert.equal(R.stepTurn(0, -1, 10), 0);
  assert.equal(R.stepTurn(9, 1, 10), 9);
  assert.equal(R.stepTurn(-1, 1, 10), 0);
  assert.equal(R.stepTurn(-1, -1, 10), 9);
  assert.equal(R.stepTurn(0, 1, 0), -1);
});

test("the card text is one line of at most 80 characters", () => {
  assert.equal(R.tipText("  hello\n\n  world  "), "hello world");
  assert.equal(R.tipText(null), "");
  const long = R.tipText("x".repeat(500));
  assert.equal(long, `${"x".repeat(80)}...`);
  assert.equal(R.tipText("y".repeat(80)), "y".repeat(80));
});

test("shortcut keys are ignored while typing", () => {
  assert.equal(R.isTypingTarget({ tagName: "TEXTAREA" }), true);
  assert.equal(R.isTypingTarget({ tagName: "input" }), true);
  assert.equal(R.isTypingTarget({ tagName: "DIV", isContentEditable: true }), true);
  assert.equal(R.isTypingTarget({ tagName: "BUTTON" }), false);
  assert.equal(R.isTypingTarget(null), false);
});

test("a touch drag is relative to the starting turn, one turn per step, up earlier and down later", () => {
  const step = R.dragStep(20, 200);
  assert.equal(step, 10);
  assert.equal(R.dragTurn(5, 0, step, 20), 5);
  assert.equal(R.dragTurn(5, 25, step, 20), 7);
  assert.equal(R.dragTurn(5, -25, step, 20), 3);
  assert.equal(R.dragTurn(5, 9.9, step, 20), 5);
  assert.equal(R.dragTurn(5, -9.9, step, 20), 5);
});

test("a touch drag stops at the first and last turn and reverses at once", () => {
  const step = 10;
  assert.equal(R.dragTurn(2, -500, step, 20), 0);
  assert.equal(R.dragTurn(17, 500, step, 20), 19);
  // the result depends on the total travel, so going back from far past the end gives the turn at the new travel
  assert.equal(R.dragTurn(17, 30, step, 20), 19);
  assert.equal(R.dragTurn(17, 10, step, 20), 18);
  assert.equal(R.dragTurn(0, 0, step, 0), -1);
});

test("the drag step follows the rail pitch within limits and a small travel is a tap", () => {
  assert.equal(R.dragStep(100, 200), 3);
  assert.equal(R.dragStep(3, 30), 10);
  assert.equal(R.dragStep(2, 500), R.DRAG_MAX_STEP_PX);
  assert.equal(R.dragStep(0, 0), R.DRAG_MAX_STEP_PX);
  assert.equal(R.dragStarted(R.TAP_SLOP_PX - 1), false);
  assert.equal(R.dragStarted(-R.TAP_SLOP_PX), true);
});

test("a drag past either end moves its origin there, so reversing takes one step", () => {
  const step = 10;
  const drag = (start, ys, count) => {   // finger positions in order, first one is the touch down
    let origin = ys[0];
    let turn = start;
    for (const y of ys.slice(1)) ({ turn, originY: origin } = R.dragAt(start, origin, y, step, count));
    return turn;
  };
  // top end: 5 turns up wanted 5, finger goes 400 px further up (large overshoot), then back down one step
  assert.equal(drag(5, [500, 450, 50, -350, -350 + step], 20), 1);
  assert.equal(drag(5, [500, 50, -350, -350 + 2 * step], 20), 2);
  // repeated moves at the boundary keep the origin there
  assert.equal(drag(5, [500, 0, -10, -20, -30, -30 + step], 20), 1);
  // bottom end
  assert.equal(drag(14, [500, 550, 950, 1350, 1350 - step], 20), 18);
  assert.equal(drag(14, [500, 1000, 1010, 1020, 1020 - step], 20), 18);
  // inside the range the origin does not move
  assert.deepEqual(R.dragAt(5, 100, 130, step, 20), { turn: 8, originY: 100 });
  // the first and last turn are still reached, not passed
  assert.equal(R.dragAt(5, 100, -2000, step, 20).turn, 0);
  assert.equal(R.dragAt(14, 100, 5000, step, 20).turn, 19);
});

// A tiny stand-in for a user bubble: a `.body` text and other children that are not message text.
function fakeBubble(bodies, others = []) {
  return { querySelectorAll: (selector) => { assert.equal(selector, ":scope > .body"); return bodies.map((textContent) => ({ textContent })); }, others };
}

test("the card reads only the message text, never players, durations, speeds or edit controls", () => {
  const bubble = fakeBubble(["Please check the budget"], ["Voice note 0:05", "0:00 / 0:05", "1x", "Edit"]);
  assert.equal(R.turnText(bubble), "Please check the budget");
});

test("typed numbers, times and mixed messages are kept", () => {
  assert.equal(R.turnText(fakeBubble(["Meet at 10:30, 2x per day, 1.5x speed, 0:05"])), "Meet at 10:30, 2x per day, 1.5x speed, 0:05");
  assert.equal(R.turnText(fakeBubble(["first part", "heard text of the recording"])), "first part heard text of the recording");
  assert.equal(R.turnText(fakeBubble(["  multi\n\nline   text  "])), "multi line text");
});

test("the card keeps the 80 character cut", () => {
  assert.equal(R.turnText(fakeBubble(["z".repeat(200)])), `${"z".repeat(80)}...`);
});

test("a turn without text uses the page fallback when there is one, otherwise stays empty", () => {
  const bubble = fakeBubble([]);
  assert.equal(R.turnText(bubble, () => "voice message"), "voice message");
  assert.equal(R.turnText(bubble), "");
  assert.equal(R.turnText(fakeBubble(["  "]), () => "voice message"), "voice message");
  assert.equal(R.turnText(fakeBubble(["typed"]), () => "voice message"), "typed");
  assert.equal(R.turnText(null), "");
  assert.equal(R.turnText(fakeBubble(["[AUDIO] Audio transcription:\n"]), () => "Voice note"), "Voice note");
  assert.equal(R.turnText(fakeBubble(["note\n[AUDIO] Audio transcription:\nheard"])), "note heard");
});

// a DOM just big enough for mount(): enough to drive the rail pointer gesture
function railHarness({ pointerType = "mouse" } = {}) {
  const classes = (set) => ({ add: (c) => set.add(c), remove: (c) => set.delete(c), toggle: (c, on) => (on ? set.add(c) : set.delete(c)), contains: (c) => set.has(c) });
  class El {
    constructor(tag) { this.tag = tag; this.children = []; this.listeners = {}; this.dataset = {}; this.style = { setProperty() {} }; this.set = new Set(); this.classList = classes(this.set); this.offsetHeight = 0; this.clientHeight = 400; this.clientWidth = 0; this.offsetWidth = 0; this.scrollTop = 0; this.scrollHeight = 0; }
    append(...c) { this.children.push(...c); }
    replaceChildren(...c) { this.children = c; }
    setAttribute() {}
    addEventListener(t, fn) { (this.listeners[t] ||= []).push(fn); }
    fire(t, e = {}) { for (const fn of this.listeners[t] || []) fn({ target: this, ...e }); }
    getBoundingClientRect() { return { top: 0, height: 400 }; }
    setPointerCapture() {}
    scrollTo() {}
    querySelectorAll() { return []; }
  }
  const doc = { createElement: (t) => new El(t), addEventListener() {}, querySelector: () => null, activeElement: null };
  const wrap = new El("div"); wrap.ownerDocument = doc;
  const box = new El("div");
  const cleared = [];
  const winListeners = {};
  const fakeRoot = { requestAnimationFrame: () => 0, getSelection: () => ({ removeAllRanges: () => cleared.push(1) }), addEventListener: (t, fn) => { (winListeners[t] ||= []).push(fn); } };
  const src = require("node:fs").readFileSync(path.join(__dirname, "..", "..", "..", "src", "web", "static", "turnrail.js"), "utf8");
  const factory = new Function("root", src.replace(/^[\s\S]*?\(function \(root\) \{/, "").replace(/\}\)\(typeof globalThis[\s\S]*$/, "").replace(/if \(typeof module[\s\S]*$/, "") + "\n return api;");
  const api = factory(fakeRoot);
  const handle = api.mount({ wrap, box, labels: { nav: () => "nav", mark: () => "mark", media: () => "" } });
  const nav = wrap.children[0];
  return { wrap, nav, cleared, winListeners, handle, down: (id = 1) => nav.fire("pointerdown", { pointerId: id, isPrimary: true, pointerType, button: 0, clientY: 100, target: { closest: () => null } }) };
}

test("a mouse press on the rail stops text selection until the gesture ends", () => {
  for (const end of ["pointerup", "pointercancel", "lostpointercapture"]) {
    const h = railHarness();
    h.down();
    assert.equal(h.wrap.classList.contains("rail-dragging"), true);
    assert.equal(h.cleared.length, 1, "an earlier selection is cleared");
    h.nav.fire(end, { pointerId: 1, pointerType: "mouse" });
    assert.equal(h.wrap.classList.contains("rail-dragging"), false, end);
  }
});

test("a window blur ends a mouse hold on the rail", () => {
  const h = railHarness();
  h.down();
  for (const fn of h.winListeners.blur) fn({});
  assert.equal(h.wrap.classList.contains("rail-dragging"), false);
});

test("a touch press on the rail does not touch text selection", () => {
  const h = railHarness({ pointerType: "touch" });
  h.down();
  assert.equal(h.wrap.classList.contains("rail-dragging"), false);
  assert.equal(h.cleared.length, 0);
});
