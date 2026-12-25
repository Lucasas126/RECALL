const assert = require("node:assert/strict");
const path = require("node:path");
const { test } = require("node:test");

// The saved Git projects of the explorer: state machine, stale answers and the view model (no DOM).
const gp = require(path.join(__dirname, "..", "..", "..", "src", "web", "static", "gitprojects.js"));
const fp = require(path.join(__dirname, "..", "..", "..", "src", "web", "static", "filepanel.js"));

const deferred = () => { let resolve, reject; const promise = new Promise((a, b) => { resolve = a; reject = b; }); return { promise, resolve, reject }; };
const fail = (status, error, code) => Object.assign(new Error(error), { status, code: error, reason: code });
const project = (extra = {}) => ({
  root: "backend:orion", path: "app", head: { state: "branch", branch: "main", commit: "a".repeat(40) },
  branches: [{ name: "main", commit: "a".repeat(40), current: true, worktree: "app" }, { name: "topic", commit: "b".repeat(40), current: false, worktree: null }],
  worktrees: [{ path: "app", head: "a".repeat(40), branch: "main", state: "branch", current: true, locked: false }], hidden_worktrees: 0, truncated: false, ...extra,
});

function make(client) {
  const changes = [];
  const ctl = gp.createGitProjects({ client, onChange: (s) => changes.push(s.pins.status) });
  ctl.reset("example_agent");
  return { ctl, changes };
}

test("the saved list loads from the pins route only and keeps the order", async () => {
  const calls = [];
  const { ctl } = make({ gitPins: async (a) => { calls.push(["pins", a]); return { pins: [{ root: "backend:orion", path: "b", granted: false }, { root: "backend:orion", path: "a", granted: true }], hidden: 2 }; },
    gitProject: async () => { calls.push(["project"]); } });
  await ctl.loadPins();
  assert.deepEqual(calls, [["pins", "example_agent"]]);
  assert.deepEqual(ctl.state.pins.list.map((p) => p.path), ["b", "a"]);
  assert.equal(ctl.state.pins.hidden, 2);
  assert.equal(ctl.state.pins.status, "ready");
});

test("a failed list is an error state, and an older failure never replaces a newer list", async () => {
  const first = deferred();
  let n = 0;
  const { ctl } = make({ gitPins: () => (++n === 1 ? first.promise : Promise.resolve({ pins: [{ root: "backend:orion", path: "x", granted: true }], hidden: 0 })) });
  const slow = ctl.loadPins();
  await ctl.loadPins();
  first.reject(fail(500, "boom"));
  await slow;
  assert.equal(ctl.state.pins.status, "ready");
  assert.equal(ctl.state.pins.list.length, 1);
  const bad = make({ gitPins: async () => { throw new TypeError("network"); } });
  await bad.ctl.loadPins();
  assert.equal(bad.ctl.state.pins.status, "error");
  assert.equal(bad.ctl.state.pins.error.kind, "offline");
});

test("an answer for another agent is dropped after reset", async () => {
  const late = deferred();
  const { ctl } = make({ gitPins: () => late.promise, gitProject: () => late.promise });
  const a = ctl.loadPins();
  const b = ctl.open("backend:orion", "app");
  ctl.reset("nova");
  late.resolve({ pins: [{ root: "backend:orion", path: "x", granted: true }], hidden: 0, ...project() });
  await Promise.all([a, b]);
  assert.equal(ctl.state.agent, "nova");
  assert.equal(ctl.state.pins.list.length, 0);
  assert.equal(ctl.state.active, null);
  assert.equal(ctl.state.attempt, null);
});

test("opening a project: loading, then the project; the client gets the agent, backend and folder", async () => {
  const seen = [];
  const reply = deferred();
  const { ctl } = make({ gitProject: (...args) => { seen.push(args); return reply.promise; } });
  const run = ctl.open("backend:orion", "./app/");
  assert.equal(ctl.state.attempt.status, "loading");
  reply.resolve(project());
  await run;
  assert.deepEqual(seen, [["example_agent", "backend:orion", "app"]]);
  assert.equal(ctl.state.attempt, null);
  assert.equal(ctl.state.active.path, "app");
});

test("only the latest open counts; a slow older answer cannot replace it", async () => {
  const slow = deferred();
  let n = 0;
  const { ctl } = make({ gitProject: (a, r, p) => (++n === 1 ? slow.promise : Promise.resolve(project({ path: p, head: { state: "branch", branch: "fresh", commit: "c".repeat(40) } }))) });
  const first = ctl.open("backend:orion", "old");
  await ctl.open("backend:orion", "new");
  slow.resolve(project());
  await first;
  assert.equal(ctl.state.active.path, "new");
  assert.equal(ctl.state.active.project.head.branch, "fresh");
});

test("a refused open keeps the project on screen and names the reason; nothing is retried", async () => {
  let calls = 0;
  const answers = [project(), null];
  const { ctl } = make({ gitProject: async () => { calls++; const a = answers.shift(); if (a) return a; throw fail(403, "approval_required", "declined"); } });
  await ctl.open("backend:orion", "app");
  const result = await ctl.open("backend:orion", "app");
  assert.equal(result, null);
  assert.equal(calls, 2);
  assert.equal(ctl.state.attempt.status, "error");
  assert.equal(ctl.state.attempt.error.kind, "denied");
  assert.ok(ctl.state.active, "the shown project is not replaced by a failure");
});

test("errors: each code has its own kind; unknown ones keep the server text", () => {
  const kinds = {
    git_unavailable: "unavailable", not_git_repository: "not_git", not_project_root: "not_root", unsupported_layout: "unsupported",
    outside_authorized_folder: "forbidden", protected_path: "forbidden", not_found: "missing", git_pins_full: "full", declined: "denied",
  };
  for (const [code, kind] of Object.entries(kinds)) assert.equal(gp.describeError({ status: 400, message: "x", reason: code }).kind, kind, code);
  assert.equal(gp.describeError({ status: 500, message: "disk" }).message, "disk");
  assert.equal(gp.describeError(new TypeError("x")).kind, "offline");
});

test("navigating away drops a pending open and a project the folder is not part of", async () => {
  const reply = deferred();
  const { ctl } = make({ gitProject: () => reply.promise });
  const run = ctl.open("backend:orion", "app");
  ctl.navigated("backend:orion", "elsewhere");
  reply.resolve(project());
  await run;
  assert.equal(ctl.state.active, null);
  const again = make({ gitProject: async () => project() });
  await again.ctl.open("backend:orion", "app");
  again.ctl.navigated("backend:orion", "app/src/deep");
  assert.ok(again.ctl.state.active);
  again.ctl.navigated("backend:orion", "apple");
  assert.equal(again.ctl.state.active, null);
  assert.equal(gp.within({ root: "backend:orion", path: "" }, "backend:orion", "any/thing"), true);
  assert.equal(gp.within({ root: "backend:orion", path: "app" }, "backend:other", "app"), false);
});

test("save reloads the list; a refused save leaves it and says why; remove works offline", async () => {
  const log = [];
  let pins = [];
  const { ctl } = make({
    addGitPin: async (a, r, p) => { log.push(["add", r, p]); if (p === "full") throw fail(409, "too many saved projects", "git_pins_full"); pins = [{ root: r, path: p, granted: true }]; return { created: true }; },
    gitPins: async () => ({ pins, hidden: 0 }),
    removeGitPin: async (a, r, p) => { log.push(["remove", r, p]); if (p === "down") throw new TypeError("offline"); return { removed: true }; },
  });
  await ctl.save("backend:orion", "app");
  assert.equal(ctl.state.pins.list.length, 1);
  await ctl.save("backend:orion", "full");
  assert.equal(ctl.state.notice.kind, "full");
  assert.equal(ctl.state.pins.list.length, 1);
  assert.equal(await ctl.remove("backend:orion", "down"), false);
  assert.equal(ctl.state.notice.kind, "offline");
  assert.equal(ctl.state.pins.list.length, 1, "a failed removal keeps the shortcut");
  assert.equal(await ctl.remove("backend:orion", "app"), true);
  assert.equal(ctl.state.pins.list.length, 0);
  assert.equal(ctl.state.notice, null);
  assert.equal(log.length, 4);
});

test("view: hidden for a plain folder with no projects; offers actions on a usable backend folder", () => {
  const { ctl } = make({});
  const source = { root: "uploads", path: "a", rootInfo: { id: "uploads", kind: "source", open: true, granted: true } };
  assert.equal(gp.view(ctl.state, source).visible, false);
  const locked = { root: "backend:orion", path: "", rootInfo: { kind: "backend", open: false, granted: false } };
  assert.equal(gp.view(ctl.state, locked).visible, false);
  const ok = { root: "backend:orion", path: "app", rootInfo: { kind: "backend", open: false, granted: true } };
  const v = gp.view(ctl.state, ok);
  assert.equal(v.visible, true);
  assert.deepEqual(v.actions.map((a) => a.id), ["show", "save-here"]);
});

test("view: saved rows keep order, mark a locked backend and the folder on screen; unpin replaces save", async () => {
  const { ctl } = make({ gitPins: async () => ({ pins: [{ root: "backend:orion", path: "b/app", granted: false }, { root: "backend:orion", path: "", granted: true }], hidden: 1 }) });
  await ctl.loadPins();
  const place = { root: "backend:orion", path: "b/app", rootInfo: { kind: "backend", open: false, granted: true } };
  const v = gp.view(ctl.state, place);
  assert.deepEqual(v.pins.map((p) => [p.name, p.locked, p.here]), [["app", true, true], ["Project folder", false, false]]);
  assert.match(v.hiddenNote, /^1 saved projects/);
  assert.deepEqual(v.actions.map((a) => a.id), ["show", "remove-here"]);
});

test("view: branches and worktrees; a branch without worktree is informational and never opens", async () => {
  const { ctl } = make({ gitProject: async () => project({ hidden_worktrees: 2, truncated: true, worktrees: [
    { path: "app", head: "a".repeat(40), branch: "main", state: "branch", current: true, locked: false },
    { path: "../wt", head: "d".repeat(40), branch: null, state: "detached", current: false, locked: true },
    { path: "bare", head: null, branch: null, state: "bare", current: false, locked: false }] }) });
  await ctl.open("backend:orion", "app");
  const v = gp.view(ctl.state, { root: "backend:orion", path: "app/src", rootInfo: { kind: "backend", open: true, granted: true } });
  assert.equal(v.branch.label, "main");
  const { worktrees, branches, notes } = v.branch.choices;
  assert.deepEqual(worktrees.map((w) => [w.label, w.open, w.current, w.locked]), [["main", true, true, false], ["Detached at ddddddd", true, false, true], ["Bare repository", false, false, false]]);
  assert.deepEqual(branches.map((b) => [b.label, b.open]), [["topic", false]]);
  assert.equal(branches[0].detail, undefined, "no repeated subtitle per row");
  assert.match(v.branch.choices.explanation, /cannot be shown yet/, "one explanation for the whole section");
  assert.equal(notes.length, 2);
  assert.deepEqual(v.actions.map((a) => a.id), ["show", "save-here"], "inside the project: still can re-show it from another folder");
  const outside = gp.view(ctl.state, { root: "backend:orion", path: "other", rootInfo: { kind: "backend", open: true, granted: true } });
  assert.equal(outside.branch, null, "the project's branches are never shown for a folder outside it");
});

test("headLabel: branch, detached and unborn", () => {
  assert.equal(gp.headLabel({ state: "branch", branch: "main" }), "main");
  assert.equal(gp.headLabel({ state: "detached", commit: "0123456789" }), "Detached at 0123456");
  assert.equal(gp.headLabel({ state: "unborn", branch: "main" }), "main (no commits yet)");
});

test("the files client: pins GET, project GET, POST with a JSON body, DELETE with a query; the reason code survives", async () => {
  const calls = [];
  const fetchFn = async (url, options = {}) => {
    calls.push([options.method || "GET", url, options.body]);
    if (url.includes("git/project")) return { ok: false, status: 400, json: async () => ({ error: "not a git repository", code: "not_git_repository" }) };
    return { ok: true, status: 200, json: async () => ({}) };
  };
  const client = fp.createFilesClient({ fetchFn, confirm: async () => true });
  await client.gitPins("example_agent");
  await client.addGitPin("example_agent", "backend:orion", "app");
  await client.removeGitPin("example_agent", "backend:orion", "app");
  await assert.rejects(client.gitProject("example_agent", "backend:orion", "app"), (e) => e.reason === "not_git_repository" && gp.describeError(e).kind === "not_git");
  assert.deepEqual(calls.map((c) => c.slice(0, 2)), [
    ["GET", "/api/files/git/pins?agent=example_agent"],
    ["POST", "/api/files/git/pins?agent=example_agent"],
    ["DELETE", "/api/files/git/pins?agent=example_agent&root=backend%3Aorion&path=app"],
    ["GET", "/api/files/git/project?agent=example_agent&root=backend%3Aorion&path=app"],
  ]);
  assert.equal(calls[1][2], JSON.stringify({ root: "backend:orion", path: "app" }));
});

test("the project route asks for the session approval once and retries; the pins list never does", async () => {
  const calls = [];
  let granted = false;
  const fetchFn = async (url, options = {}) => {
    calls.push(`${options.method || "GET"} ${url.split("?")[0]}`);
    if (url.startsWith("/api/files/grant")) { granted = true; return { ok: true, status: 200, json: async () => ({ ok: true }) }; }
    if (url.includes("git/project") && !granted) return { ok: false, status: 403, json: async () => ({ error: "approval_required", backend: "orion" }) };
    return { ok: true, status: 200, json: async () => ({ head: {} }) };
  };
  let asked = 0;
  const client = fp.createFilesClient({ fetchFn, confirm: async () => { asked++; return true; } });
  await client.gitPins("example_agent");
  assert.equal(asked, 0);
  await client.gitProject("example_agent", "backend:orion", "");
  assert.equal(asked, 1);
  assert.deepEqual(calls, ["GET /api/files/git/pins", "GET /api/files/git/project", "POST /api/files/grant", "GET /api/files/git/project"]);
});

test("history: a worktree switch is one folder stop; Back leaves a preview tab first, then the previous folder", () => {
  const folder = (p) => ({ kind: "loc", root: "backend:orion", path: p });
  let h = fp.historyNew();
  h = fp.historyPush(h, folder("app"));
  h = fp.historyPush(h, folder("../wt"));          // the worktree switch
  h = fp.historyPush(h, { kind: "tab", id: "t1" });  // a file preview
  let step = fp.historyStep(h, -1);
  assert.deepEqual(step.stop, folder("../wt"), "first Back leaves the preview, same folder");
  step = fp.historyStep(step.history, -1);
  assert.deepEqual(step.stop, folder("app"), "second Back returns to the previous project folder");
  assert.equal(fp.historyStep(step.history, -1), null);
});

test("no explanation when every branch has a worktree", () => {
  const c = gp.branchChoices(project({ branches: [{ name: "main", commit: "a".repeat(40), current: true, worktree: "app" }] }));
  assert.equal(c.explanation, "");
  assert.equal(c.branches.length, 0);
});
