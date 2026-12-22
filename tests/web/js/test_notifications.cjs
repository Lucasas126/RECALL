const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");
const vm = require("node:vm");

// the pure notification helpers, loaded without the DOM
const source = readFileSync(path.join(__dirname, "..", "..", "..", "src", "web", "static", "app.js"), "utf8");
const code = source.slice(source.indexOf("// ---- notifications: pure helpers"), source.indexOf("// ---- end notifications: pure helpers"));
const context = vm.createContext({});
vm.runInContext(`${code}\nObject.assign(this, { notifySupported, notifyBellOn, notifyBellClick, notifyShouldShow, notifyContent, notifyChatChanges, notifySoundPlan, notifySoundIsDuplicate, NOTIFY_SOUNDS, notifyAudioPlayer });`, context);
const plain = (value) => JSON.parse(JSON.stringify(value));
const base = { kind: "reply", bell: true, supported: true, permission: "granted", hidden: true, focused: false };

test("support is detected from the window", () => {
  assert.equal(context.notifySupported({ Notification: function () {} }), true);
  assert.equal(context.notifySupported({}), false);
  assert.equal(context.notifySupported(undefined), false);
});

test("the bell is on only with the stored choice, the permission and support", () => {
  assert.equal(context.notifyBellOn("on", "granted", true), true);
  assert.equal(context.notifyBellOn(null, "granted", true), false);
  assert.equal(context.notifyBellOn("off", "granted", true), false);
  assert.equal(context.notifyBellOn("on", "denied", true), false);
  assert.equal(context.notifyBellOn("on", "granted", false), false);
});

test("a click asks, explains the block, or toggles", () => {
  assert.equal(context.notifyBellClick("default", false), "request");
  assert.equal(context.notifyBellClick("denied", false), "denied");
  assert.equal(context.notifyBellClick("granted", false), "on");
  assert.equal(context.notifyBellClick("granted", true), "off");
});

test("it shows only for the three triggers, when allowed and away", () => {
  for (const kind of ["reply", "approval", "automation"]) assert.equal(context.notifyShouldShow({ ...base, kind }), true);
  assert.equal(context.notifyShouldShow({ ...base, kind: "other" }), false);
  assert.equal(context.notifyShouldShow({ ...base, bell: false }), false);
  assert.equal(context.notifyShouldShow({ ...base, permission: "default" }), false);
  assert.equal(context.notifyShouldShow({ ...base, supported: false }), false);
  assert.equal(context.notifyShouldShow({ ...base, hidden: false, focused: true }), false);  // looking at the app
  assert.equal(context.notifyShouldShow({ ...base, hidden: false, focused: false }), true);  // visible but another window has focus
  assert.equal(context.notifyShouldShow({ ...base, hidden: true, focused: true }), true);
});

test("the text is generic, with the title only, and tagged per chat", () => {
  const tr = (text) => `T:${text}`;
  assert.deepEqual(plain(context.notifyContent("reply", "My chat", tr, "a1", "c1")), {
    title: "T:Reply ready", body: "My chat", tag: "chat:a1:c1", data: { kind: "reply", agent_id: "a1", id: "c1" },
  });
  assert.equal(context.notifyContent("approval", "My chat", tr, "a1", "c1").tag, "chat:a1:c1");
  assert.equal(context.notifyContent("automation", "Daily", tr, "", "x9").tag, "automation:x9");
  assert.equal(context.notifyContent("automation", "Daily", tr, "", "x9").title, "T:Automation finished");
  assert.equal(context.notifyContent("reply", "My chat", tr, "a1", "c1", "Atlas").title, "Atlas · T:Reply ready");
  assert.equal(context.notifyContent("reply", "My chat", tr, "a1", "c1", "Atlas").body, "My chat");
});

test("chat changes: nothing on the first look, then replies and approvals once", () => {
  const chat = (extra) => ({ agent_id: "a", id: "c", title: "T", unread: false, pending_approvals: 0, ...extra });
  const first = context.notifyChatChanges(null, [chat({ unread: true })]);
  assert.deepEqual(plain(first.events), []);
  const quiet = context.notifyChatChanges(plain(first.next), [chat({ unread: true })]);
  assert.deepEqual(plain(quiet.events), []);
  const reply = context.notifyChatChanges({ "a/c": { unread: false, approvals: 0 } }, [chat({ unread: true })]);
  assert.deepEqual(plain(reply.events), [{ kind: "reply", agent_id: "a", id: "c", title: "T" }]);
  const approval = context.notifyChatChanges({ "a/c": { unread: false, approvals: 0 } }, [chat({ pending_approvals: 1 })]);
  assert.deepEqual(plain(approval.events).map((e) => e.kind), ["approval"]);
  const quietHidden = context.notifyChatChanges({ "a/c": { unread: false, approvals: 0 } }, [chat({ unread: true, hidden: true })]);
  assert.deepEqual(plain(quietHidden.events), []);  // a hidden chat (an automation report) never notifies
  const fresh = context.notifyChatChanges({}, [chat({ unread: true })]);
  assert.equal(fresh.events.length, 0);  // a chat that just entered the list is not news
});

const soundBase = { kind: "reply", sound: true, here: false, hidden: false, focused: true };

test("the sound is off unless chosen, and unknown triggers are silent", () => {
  assert.equal(context.notifySoundPlan({ ...soundBase, sound: false }), null);
  assert.equal(context.notifySoundPlan({ ...soundBase, kind: "other" }), null);
});

test("the sound does not need the browser permission or the bell", () => {
  // the plan has no notion of permission: it only looks at the preference, the trigger and what the user sees
  assert.equal(context.notifySoundPlan(soundBase), "away");
  assert.equal(context.notifySoundPlan({ ...soundBase, kind: "approval" }), "away");
  assert.equal(context.notifySoundPlan({ ...soundBase, kind: "automation" }), "away");
});

test("the soft sound is only for the open chat in view", () => {
  assert.equal(context.notifySoundPlan({ ...soundBase, here: true }), "here");
  assert.equal(context.notifySoundPlan({ ...soundBase, here: true, hidden: true }), "away");
  assert.equal(context.notifySoundPlan({ ...soundBase, here: true, focused: false }), "away");
});

test("both sounds are plain parameter objects, the second shorter and quieter", () => {
  const { away, here } = plain(context.NOTIFY_SOUNDS);
  assert.deepEqual(Object.keys(away).sort(), Object.keys(here).sort());
  assert.ok(here.ms < away.ms && here.gain < away.gain);
  assert.ok(away.from > away.to && away.gain <= 0.15 && away.ms <= 150);
});

test("the chat list stays silent for a reply the stream already sounded, even when the window has no focus", () => {
  const open = { kind: "reply", here: true, hidden: false, fromStream: false };
  assert.equal(context.notifySoundIsDuplicate(open), true);
  assert.equal(context.notifySoundIsDuplicate({ ...open, fromStream: true }), false);
  assert.equal(context.notifySoundIsDuplicate({ ...open, here: false }), false);
  assert.equal(context.notifySoundIsDuplicate({ ...open, hidden: true }), false);
  assert.equal(context.notifySoundIsDuplicate({ ...open, kind: "approval" }), false);
});

// ---- the audio player: one context, suspended when idle, resumed before a sound with a lead-in
function fakeAudio({ startState = "suspended", resumeFails = false } = {}) {
  const made = [];
  class FakeCtx {
    constructor() { this.state = startState; this.currentTime = 10; this.calls = []; this.oscs = []; this.destination = {}; made.push(this); }
    async resume() { this.calls.push("resume"); if (resumeFails) throw new Error("no gesture"); this.state = "running"; }
    async suspend() { this.calls.push("suspend"); this.state = "suspended"; }
    async close() { this.calls.push("close"); this.state = "closed"; }
    createGain() { const p = { setValueAtTime() {}, linearRampToValueAtTime() {}, exponentialRampToValueAtTime() {} }; return { gain: p, connect: (n) => n, disconnect() {} }; }
    createOscillator() {
      const ctx = this;
      const osc = { frequency: { setValueAtTime() {}, exponentialRampToValueAtTime() {} }, connect: (n) => n, disconnect() {}, start(t) { osc.startAt = t; }, stop() {} };
      ctx.oscs.push(osc);
      return osc;
    }
  }
  const timers = new Map();
  let nextId = 1;
  const player = (extra = {}) => context.notifyAudioPlayer({
    getCtor: () => FakeCtx, sounds: context.NOTIFY_SOUNDS,
    setTimer: (fn, ms) => { timers.set(nextId, { fn, ms }); return nextId++; },
    clearTimer: (id) => timers.delete(id), ...extra,
  });
  const fire = () => { const [id, t] = [...timers.entries()].pop(); timers.delete(id); t.fn(); };
  return { made, timers, player, fire };
}
const settle = () => new Promise((resolve) => setImmediate(resolve));

test("a sound resumes the context and starts 100 ms later", async () => {
  const env = fakeAudio();
  const p = env.player();
  p.unlock();
  await p.play("away");
  const ctx = env.made[0];
  assert.equal(ctx.state, "running");
  assert.equal(ctx.oscs.length, 1);
  assert.ok(Math.abs(ctx.oscs[0].startAt - 10.1) < 1e-9);
});

test("the context is suspended 30 s after the last sound ends, and each sound restarts the wait", async () => {
  const env = fakeAudio();
  const p = env.player();
  p.unlock();
  await p.play("away");
  const ctx = env.made[0];
  ctx.oscs[0].onended();
  assert.equal([...env.timers.values()].at(-1).ms, 30000);
  env.fire();
  await settle();
  assert.equal(ctx.state, "suspended");
  assert.deepEqual(ctx.calls.filter((c) => c === "suspend").length, 1);
  await p.play("here");   // resumes again, same context
  assert.equal(env.made.length, 1);
  assert.equal(ctx.state, "running");
  assert.equal(ctx.oscs.length, 2);
});

test("a sound still playing is not cut by the idle timer", async () => {
  const env = fakeAudio();
  const p = env.player();
  p.unlock();
  await p.play("away");
  env.fire();   // the safety timer fires before onended
  await settle();
  assert.equal(env.made[0].state, "running");
});

test("two sounds 500 ms apart both play, in order, even while resuming", async () => {
  const env = fakeAudio();
  const p = env.player();
  p.unlock();
  p.play("away");
  p.play("here");
  await p.play("here").then(() => settle());
  assert.equal(env.made[0].oscs.length, 3);
  assert.equal(env.made[0].calls.filter((c) => c === "resume").length >= 1, true);
});

test("a hidden page suspends an idle context and a reply sound there still plays", async () => {
  const env = fakeAudio();
  const p = env.player();
  p.unlock();
  await p.play("away");
  env.made[0].oscs[0].onended();
  p.suspend();   // visibilitychange to hidden
  await settle();
  assert.equal(env.made[0].state, "suspended");
  await p.play("away");   // the reply ends in the hidden page
  assert.equal(env.made[0].state, "running");
  assert.equal(env.made[0].oscs.length, 2);
});

test("suspend is skipped while a sound plays", async () => {
  const env = fakeAudio();
  const p = env.player();
  p.unlock();
  await p.play("away");
  p.suspend();
  await settle();
  assert.equal(env.made[0].state, "running");
});

test("nothing is created until unlock, and a pane never creates a context", async () => {
  const env = fakeAudio();
  const p = env.player();
  await p.play("away");   // no context, no sound, no error
  assert.equal(env.made.length, 0);
  const pane = env.player({ disabled: () => true });
  assert.equal(pane.unlock(), null);
  await pane.play("away");
  assert.equal(env.made.length, 0);
});

test("turning the switch off closes the context and a later unlock makes a new one", async () => {
  const env = fakeAudio();
  const p = env.player();
  p.unlock();
  await p.play("away");
  p.close();
  assert.deepEqual(env.made[0].calls.at(-1), "close");
  assert.equal(p.context, null);
  assert.equal(env.timers.size, 0);
  p.unlock();
  assert.equal(env.made.length, 2);
});

test("a refused resume stays silent without error", async () => {
  const env = fakeAudio({ resumeFails: true });
  const p = env.player();
  p.unlock();
  await p.play("away");
  assert.equal(env.made[0].oscs.length, 0);
});
