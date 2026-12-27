const assert = require("node:assert/strict");
const path = require("node:path");
const { test } = require("node:test");

// Background refresh of the local Git status: lifecycle, single flight, validators, stale answers (no DOM, fake client and timers).
const dir = path.join(__dirname, "..", "..", "..", "src", "web", "static");
const gc = require(path.join(dir, "gitchanges.js"));
const { createStatusRefresh } = require(path.join(dir, "gitstatusrefresh.js"));
const fp = require(path.join(dir, "filepanel.js"));

const deferred = () => { let resolve, reject; const promise = new Promise((a, b) => { resolve = a; reject = b; }); return { promise, resolve, reject }; };
const entry = (p) => ({ path: p, kind: "changed", staged: null, unstaged: "modified", orig_path: null, is_dir: false, conflict: null });
const status = (...names) => ({ root: "backend:orion", path: "app", head: { state: "branch", branch: "main", commit: "a".repeat(40) }, upstream: null, ahead: null, behind: null, entries: names.map(entry), partial: false, exclusions: [] });
const flush = async () => { for (let i = 0; i < 10; i++) await Promise.resolve(); };

function setup({ initial = status("a.py") } = {}) {
  const log = { explicit: [], cond: [], pending: [] };
  const client = {
    gitStatus: async () => { log.explicit.push(1); return initial; },
    gitCompare: async () => { throw new Error("no compare on a timer"); },
    gitStatusConditional: (agent, rootId, p, opts) => {
      const d = deferred();
      log.cond.push({ agent, rootId, p, opts });
      log.pending.push(d);
      opts.signal?.addEventListener("abort", () => d.reject(Object.assign(new Error("aborted"), { name: "AbortError" })));
      return d.promise;
    },
  };
  const timers = { list: [], set(fn, ms) { const id = this.list.length + 1; this.list.push({ id, fn, ms, live: true }); return id; }, clear(id) { const t = this.list.find((x) => x.id === id); if (t) t.live = false; } };
  timers.fire = () => { const t = timers.list.filter((x) => x.live).pop(); assert.ok(t, "a timer is waiting"); t.live = false; t.fn(); };
  timers.live = () => timers.list.filter((x) => x.live).length;
  let refresh;
  const draws = [];
  const changes = gc.createGitChanges({ client, onChange: (s) => { draws.push(s.status); refresh?.notify(); } });
  const fileStates = [];
  refresh = createStatusRefresh({ client, changes, timers, onFileState: (v) => fileStates.push(v) });
  changes.reset("example_agent");
  return { client, timers, changes, refresh, log, draws, fileStates };
}
const open = async (s) => { await s.changes.load("backend:orion", "app"); s.refresh.setView({ visible: true, open: true }); };
const answer = async (s, i, value) => { s.log.pending[i].resolve(value); await flush(); };
const same = (data, validator = 'W/"v1"', fileState = null) => ({ notModified: true, data: null, validator, fileState });
const changed = (data, validator = 'W/"v2"', fileState = null) => ({ notModified: false, data, validator, fileState });

test("opening a visible section reads at once, then every 3 s; hidden or closed stops everything", async () => {
  const s = setup();
  await open(s);
  assert.equal(s.log.cond.length, 1, "immediate read on resume");
  await answer(s, 0, changed(status("a.py")));
  assert.equal(s.timers.list.at(-1).ms, 3000);
  s.refresh.setView({ visible: false });
  assert.equal(s.timers.live(), 0);
  s.refresh.setView({ visible: true });
  assert.equal(s.log.cond.length, 2, "visible again reads at once");
  s.refresh.setView({ open: false });
  assert.equal(s.log.pending.length, 2);
  assert.equal(s.timers.live(), 0);
  assert.equal(s.log.cond[1].opts.signal.aborted, true, "the running read is cancelled");
});

test("single flight: a tick while a read runs does nothing; the next one is scheduled after it ends", async () => {
  const s = setup();
  await open(s);
  await s.refresh.tick();
  assert.equal(s.log.cond.length, 1);
  await answer(s, 0, changed(status("a.py")));
  assert.equal(s.timers.live(), 1);
});

test("a 304 is not touched: no redraw, the validator is sent next, the file state is reported even then", async () => {
  const s = setup();
  s.refresh.setTarget({ file: "a.py", kind: "unstaged" });
  await open(s);
  await answer(s, 0, changed(status("a.py"), 'W/"v1"', "s1"));
  const draws = s.draws.length;
  s.timers.fire();
  assert.equal(s.log.cond[1].opts.validator, 'W/"v1"');
  await answer(s, 1, same(null, 'W/"v1"', "s2"));
  assert.equal(s.draws.length, draws, "no redraw");
  assert.deepEqual(s.fileStates, ["s1", "s2"]);
  assert.equal(s.changes.state.status, "ready");
});

test("an identical 200 changes nothing; a different one replaces the data and keeps folds and groups", async () => {
  const s = setup();
  await open(s);
  s.changes.toggleGroup("staged"); s.changes.toggleFolder("src");
  await answer(s, 0, changed(status("a.py")));
  let draws = s.draws.length;
  s.timers.fire();
  await answer(s, 1, changed(status("a.py"), 'W/"v1"'));
  assert.equal(s.draws.length, draws);
  s.timers.fire();
  await answer(s, 2, changed(status("a.py", "b.py"), 'W/"v3"'));
  assert.equal(s.changes.state.data.entries.length, 2);
  assert.equal(s.changes.state.status, "ready", "never a loading spinner");
  assert.ok(s.changes.state.foldedGroups.has("staged") && s.changes.state.folded.has("src"));
  s.timers.fire();
  assert.equal(s.log.cond[3].opts.validator, 'W/"v3"');
});

test("the validator is not sent after an explicit read replaced the snapshot or after an error", async () => {
  const s = setup();
  await open(s);
  await answer(s, 0, changed(status("a.py")));
  await s.changes.load("backend:orion", "app");   // manual refresh
  s.timers.fire();
  assert.equal(s.log.cond[1].opts.validator, null);
  s.log.pending[1].reject(Object.assign(new Error("x"), { status: 502 }));
  await flush();
  s.timers.fire();
  assert.equal(s.log.cond[2].opts.validator, null, "no validator after an error");
});

test("an explicit read cancels the running refresh: no parallel poll, the late answer is dropped", async () => {
  const s = setup();
  await open(s);
  const manual = s.changes.load("backend:orion", "app");
  assert.equal(s.log.cond[0].opts.signal.aborted, true);
  await manual;
  await flush();
  s.log.pending[0].resolve(changed(status("late.py")));
  await flush();
  assert.deepEqual(s.changes.state.data.entries.map((e) => e.path), ["a.py"]);
  assert.equal(s.log.cond.length, 1, "no new read before the interval");
  assert.equal(s.timers.live(), 1, "the wait starts after the explicit answer");
});

test("another agent or project drops the running read and its answer; the validator is forgotten", async () => {
  const s = setup();
  await open(s);
  await answer(s, 0, changed(status("a.py")));
  s.timers.fire();
  s.changes.reset("nova");
  assert.equal(s.log.cond[1].opts.signal.aborted, true);
  s.log.pending[1].resolve(changed(status("x.py")));
  await flush();
  assert.equal(s.changes.state.data, null);
  assert.equal(s.refresh.state.validator, null);
  assert.equal(s.timers.live(), 0);
});

test("a revoked or refused access (4xx) stops the refresh and keeps the data; an explicit read resumes it", async () => {
  const s = setup();
  await open(s);
  s.log.pending[0].reject(Object.assign(new Error("approval_required"), { status: 403, code: "approval_required" }));
  await flush();
  assert.equal(s.refresh.state.phase, "stopped");
  assert.equal(s.timers.live(), 0);
  assert.equal(s.changes.state.status, "ready");
  s.refresh.setView({ visible: false }); s.refresh.setView({ visible: true });
  assert.equal(s.log.cond.length, 1, "still stopped");
  await s.changes.load("backend:orion", "app");
  assert.equal(s.refresh.state.phase, "waiting");
});

test("a transient failure keeps the data and tries again later", async () => {
  const s = setup();
  await open(s);
  s.log.pending[0].reject(new TypeError("network"));
  await flush();
  assert.equal(s.refresh.state.phase, "waiting");
  assert.equal(s.changes.state.status, "ready");
});

test("the file target rides on the same read; nothing else is fetched on the timer", async () => {
  const s = setup();
  s.refresh.setTarget({ file: "a.py", kind: "unstaged" });
  await open(s);
  assert.equal(s.log.cond[0].opts.file, "a.py");
  assert.equal(s.log.cond[0].opts.kind, "unstaged");
  await answer(s, 0, changed(status("a.py")));
  s.refresh.setTarget(null);
  s.timers.fire();
  assert.equal(s.log.cond[1].opts.file, undefined);
});

test("dispose stops everything", async () => {
  const s = setup();
  await open(s);
  s.refresh.dispose();
  assert.equal(s.timers.live(), 0);
  assert.equal(s.log.cond[0].opts.signal.aborted, true);
});

test("the client: If-None-Match, 304 without JSON, ETag and file state headers, no approval dialog, abort signal", async () => {
  const calls = [];
  let asked = 0;
  const headers = (h) => ({ get: (k) => h[k] ?? null });
  const replies = [
    { ok: false, status: 304, headers: headers({ ETag: 'W/"v1"', "X-Git-File-State": "s1" }), json: async () => { throw new Error("no body"); } },
    { ok: true, status: 200, headers: headers({ ETag: 'W/"v2"' }), json: async () => ({ entries: [] }) },
    { ok: false, status: 403, headers: headers({}), json: async () => ({ error: "approval_required", backend: "orion" }) },
  ];
  const fetchFn = async (url, init = {}) => { calls.push([url, init]); return replies.shift(); };
  const client = fp.createFilesClient({ fetchFn, confirm: async () => { asked++; return true; } });
  const ctl = new AbortController();
  const a = await client.gitStatusConditional("example_agent", "backend:orion", "app", { validator: 'W/"v1"', file: "a.py", kind: "net", signal: ctl.signal });
  assert.deepEqual(a, { notModified: true, data: null, validator: 'W/"v1"', fileState: "s1" });
  assert.equal(calls[0][0], "/api/files/git/status?agent=example_agent&root=backend%3Aorion&path=app&file=a.py&kind=net");
  assert.equal(calls[0][1].headers["If-None-Match"], 'W/"v1"');
  assert.equal(calls[0][1].signal, ctl.signal);
  const b = await client.gitStatusConditional("example_agent", "backend:orion", "app");
  assert.deepEqual(b, { notModified: false, data: { entries: [] }, validator: 'W/"v2"', fileState: null });
  assert.equal(calls[1][1].headers, undefined);
  await assert.rejects(client.gitStatusConditional("example_agent", "backend:orion", "app"), (e) => e.status === 403);
  assert.equal(asked, 0);
  assert.equal(calls.length, 3, "no retry");
});

test("the answer of a read asked for file A is never assigned to B, also after A then B then A", async () => {
  const s = setup();
  s.refresh.setTarget({ file: "a.py", kind: "unstaged" });
  await open(s);
  s.refresh.setTarget({ file: "b.py", kind: "unstaged" });
  assert.equal(s.log.cond[0].opts.signal.aborted, true, "the read for A is dropped");
  assert.equal(s.log.cond[1].opts.file, "b.py", "B is asked at once");
  s.refresh.setTarget({ file: "a.py", kind: "unstaged" });
  assert.equal(s.log.cond[2].opts.file, "a.py");
  s.log.pending[0].resolve(changed(status("a.py"), 'W/"v1"', "state-of-first-A"));
  s.log.pending[1].resolve(changed(status("a.py"), 'W/"v1"', "state-of-B"));
  await flush();
  assert.deepEqual(s.fileStates, []);
  await answer(s, 2, changed(status("a.py"), 'W/"v1"', "state-of-A"));
  assert.deepEqual(s.fileStates, ["state-of-A"]);
});

test("a target change clears the old file state; the same target again changes nothing", async () => {
  const s = setup();
  s.refresh.setTarget({ file: "a.py", kind: "net" });
  await open(s);
  await answer(s, 0, changed(status("a.py"), 'W/"v1"', "s1"));
  assert.equal(s.refresh.state.fileState, "s1");
  s.refresh.setTarget({ file: "a.py", kind: "net" });
  assert.equal(s.refresh.state.fileState, "s1");
  assert.equal(s.timers.live(), 1);
  assert.equal(s.log.cond.length, 1);
  s.refresh.setTarget({ file: "a.py", kind: "staged" });
  assert.equal(s.refresh.state.fileState, null);
  assert.equal(s.log.cond.length, 2);
});

test("a failed read drops the validator and the snapshot", async () => {
  const s = setup();
  await open(s);
  await answer(s, 0, changed(status("a.py"), 'W/"v1"'));
  s.timers.fire();
  s.log.pending[1].reject(new TypeError("network"));
  await flush();
  assert.equal(s.refresh.state.validator, null);
  s.timers.fire();
  assert.equal(s.log.cond[2].opts.validator, null);
});

test("the real helper leaves a missing file and kind out of the URL", async () => {
  const urls = [];
  const fetchFn = async (url) => { urls.push(url); return { ok: true, status: 200, headers: { get: () => null }, json: async () => ({}) }; };
  const client = fp.createFilesClient({ fetchFn, confirm: async () => true });
  await client.gitStatusConditional("example_agent", "backend:orion", "app", { file: undefined, kind: undefined });
  assert.equal(urls[0], "/api/files/git/status?agent=example_agent&root=backend%3Aorion&path=app");
});

test("repeating the same view does not read again; becoming visible while an explicit read runs waits for its answer", async () => {
  const s = setup();
  await open(s);
  s.refresh.setView({ visible: true, open: true });
  assert.equal(s.log.cond.length, 1);
  const s2 = setup();
  s2.refresh.setView({ visible: true, open: true });
  const manual = s2.changes.load("backend:orion", "app");
  await manual;
  await flush();
  s2.refresh.setView({ visible: true, open: true });
  assert.equal(s2.log.cond.length, 0, "no read right after the explicit answer");
  assert.equal(s2.timers.live(), 1, "3 s wait");
});

test("only a background refresh is announced as one; explicit reads and resets are not", async () => {
  const infos = [];
  const client = { gitStatus: async () => status("a.py") };
  const ctl = gc.createGitChanges({ client, onChange: (s, info) => infos.push(info?.background === true) });
  ctl.reset("example_agent");
  await ctl.load("backend:orion", "app");
  const from = { agent: ctl.state.agent, key: ctl.state.key, data: ctl.state.data };
  infos.length = 0;
  assert.equal(ctl.applyRefresh(status("a.py"), from), false);
  assert.deepEqual(infos, [], "identical answer: nothing is emitted");
  assert.equal(ctl.applyRefresh(status("a.py", "b.py"), from), true);
  assert.deepEqual(infos, [true]);
  infos.length = 0;
  ctl.toggleGroup("staged");
  assert.deepEqual(infos, [false]);
});
