const assert = require("node:assert/strict");
const path = require("node:path");
const { test } = require("node:test");

const D = require(path.join(__dirname, "..", "..", "..", "src", "web", "static", "dashboard.js"));

// fake clock and timers: advance(ms) fires due timers in order
function clock() {
  let now = 1000, next = 1;
  const timers = new Map();
  return {
    now: () => now,
    setTimer: (fn, ms) => { const id = next++; timers.set(id, { fn, at: now + ms }); return id; },
    clearTimer: (id) => timers.delete(id),
    get pending() { return timers.size; },
    async advance(ms) {
      const end = now + ms;
      for (;;) {
        const due = [...timers].filter(([, t]) => t.at <= end).sort((a, b) => a[1].at - b[1].at)[0];
        if (!due) break;
        timers.delete(due[0]);
        now = due[1].at;
        due[1].fn();
        await settle();
      }
      now = end;
    },
  };
}
const settle = async () => { for (let i = 0; i < 6; i += 1) await Promise.resolve(); };

function setup({ intervalMs = 10000, slow = false } = {}) {
  const c = clock();
  const log = [];
  const gates = [];
  const state = { visible: true, fail: false };
  const refresher = D.createRefresher({
    run: (kind, signal) => {
      log.push({ kind, signal });
      if (state.fail) return Promise.reject(new Error("boom"));
      if (!slow) return Promise.resolve();
      return new Promise((resolve) => gates.push(resolve));
    },
    onError: (error) => log.push({ error: error.message }),
    isVisible: () => state.visible, intervalMs, ...c,
  });
  const runs = () => log.filter((entry) => entry.kind).length;
  return { c, log, gates, state, refresher, runs };
}

test("a tick follows the interval after the first load, never earlier", async () => {
  const t = setup();
  t.refresher.open();
  await t.refresher.start("switch");
  assert.equal(t.runs(), 1);
  await t.c.advance(9999);
  assert.equal(t.runs(), 1);
  await t.c.advance(1);
  assert.equal(t.runs(), 2);
  assert.equal(t.log[1].kind, "auto");
  await t.c.advance(10000);
  assert.equal(t.runs(), 3);
});

test("manual interval arms nothing", async () => {
  const t = setup({ intervalMs: 0 });
  t.refresher.open();
  await t.refresher.start("switch");
  assert.equal(t.c.pending, 0);
  await t.c.advance(3600000);
  assert.equal(t.runs(), 1);
});

test("a slow load never overlaps a tick and the next one counts from its end", async () => {
  const t = setup({ slow: true });
  t.refresher.open();
  const first = t.refresher.start("switch");
  await t.c.advance(60000);
  assert.equal(t.runs(), 1, "no tick while the load is in flight");
  t.gates[0]();
  await first;
  await t.c.advance(9999);
  assert.equal(t.runs(), 1);
  await t.c.advance(1);
  assert.equal(t.runs(), 2);
});

test("a manual load aborts the one in flight and resets the timer", async () => {
  const t = setup({ slow: true });
  t.refresher.open();
  const first = t.refresher.start("switch");
  const second = t.refresher.start("same");
  assert.equal(t.log[0].signal.aborted, true);
  assert.equal(t.log[1].signal.aborted, false);
  t.gates[0]();
  await first;
  assert.equal(t.refresher.running, true, "the obsolete load does not end the newer one");
  t.gates[1]();
  await second;
  await t.c.advance(10000);
  assert.equal(t.runs(), 3);
});

test("a hidden tab stops the timer and aborts the load; coming back runs once when overdue", async () => {
  const t = setup();
  t.refresher.open();
  await t.refresher.start("switch");
  t.state.visible = false;
  t.refresher.sync();
  assert.equal(t.c.pending, 0);
  await t.c.advance(600000);
  assert.equal(t.runs(), 1, "no request while hidden");
  t.state.visible = true;
  t.refresher.sync();
  await settle();
  assert.equal(t.runs(), 2, "one catch-up, not one per missed interval");
  assert.equal(t.log[1].kind, "auto");
  t.refresher.sync();
  assert.equal(t.runs(), 2);
});

test("coming back before the interval has passed only re-arms the timer", async () => {
  const t = setup();
  t.refresher.open();
  await t.refresher.start("switch");
  await t.c.advance(3000);
  t.state.visible = false; t.refresher.sync();
  t.state.visible = true; t.refresher.sync();
  await settle();
  assert.equal(t.runs(), 1);
  await t.c.advance(7000);
  assert.equal(t.runs(), 2);
});

test("a load interrupted by hiding is aborted and repeated once on return", async () => {
  const t = setup({ slow: true });
  t.refresher.open();
  t.refresher.start("switch");
  t.state.visible = false;
  t.refresher.sync();
  assert.equal(t.log[0].signal.aborted, true);
  assert.equal(t.refresher.running, false);
  t.gates[0]();
  await settle();
  t.state.visible = true;
  t.refresher.sync();
  assert.equal(t.runs(), 2);
  assert.equal(t.log[1].kind, "switch", "the interrupted load keeps its kind");
  t.refresher.sync();
  assert.equal(t.runs(), 2);
});

test("closing clears the timer, aborts the load and nothing runs until it is opened and started", async () => {
  const t = setup({ slow: true });
  t.refresher.open();
  t.refresher.start("switch");
  t.refresher.close();
  assert.equal(t.log[0].signal.aborted, true);
  t.state.visible = false; t.refresher.sync(); t.state.visible = true; t.refresher.sync();
  await t.c.advance(100000);
  assert.equal(t.runs(), 1);
  t.refresher.open();
  t.refresher.start("switch");
  assert.equal(t.runs(), 2);
});

test("an error ends the load, is reported and the timer keeps going", async () => {
  const t = setup();
  t.refresher.open();
  t.state.fail = true;
  await t.refresher.start("switch");
  assert.ok(t.log.some((entry) => entry.error === "boom"));
  await t.c.advance(10000);
  assert.equal(t.runs(), 2);
});

test("changing the interval re-arms from now and manual cancels the timer", async () => {
  const t = setup({ intervalMs: 60000 });
  t.refresher.open();
  await t.refresher.start("switch");
  await t.c.advance(30000);
  t.refresher.setInterval(10000);
  await t.c.advance(9999);
  assert.equal(t.runs(), 1);
  await t.c.advance(1);
  assert.equal(t.runs(), 2);
  t.refresher.setInterval(0);
  assert.equal(t.c.pending, 0);
});

test("the conditional cache is bounded and drops the least recently used URL", async () => {
  const cache = new Map();
  const conditional = async (url, etag) => (etag ? { status: 304, etag } : { status: 200, etag: `"${url}"`, body: url });
  for (let i = 0; i < 5; i += 1) await D.cachedJson(cache, `/u${i}`, conditional, undefined, 3);
  assert.deepEqual([...cache.keys()], ["/u2", "/u3", "/u4"]);
  await D.cachedJson(cache, "/u2", conditional, undefined, 3);   // a 304 refreshes its position
  await D.cachedJson(cache, "/u5", conditional, undefined, 3);
  assert.deepEqual([...cache.keys()], ["/u4", "/u2", "/u5"]);
  assert.ok(D.CACHE_LIMIT >= 8 && D.CACHE_LIMIT <= 64);
});

test("the choices are manual, 10 s, 30 s, 1 min, 5 min, 15 min, 30 min, 1 h with 5 min as default", () => {
  assert.deepEqual(D.AUTO_CHOICES.map(([ms]) => ms), [0, 10000, 30000, 60000, 300000, 900000, 1800000, 3600000]);
  assert.equal(D.AUTO_DEFAULT, 300000);
});
