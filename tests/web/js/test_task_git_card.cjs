const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");
const vm = require("node:vm");

// The Git line of a task card: the pure state (taskGitState) and the drawing and wiring (paintTaskGit, taskGitLoad, taskGitOpen)
// run against fake nodes and a fake api.
const source = readFileSync(path.join(__dirname, "..", "..", "..", "src", "web", "static", "app.js"), "utf8");
const pure = source.slice(source.indexOf("// ---- task cards: pure helpers"), source.indexOf("// ---- end task cards"));
const dom = source.slice(source.indexOf("function taskGitScope"), source.indexOf("function refreshTaskCards"));
const plain = (value) => JSON.parse(JSON.stringify(value));

function node() {
  return { hidden: false, textContent: "", title: "", disabled: false, classList: { toggle() {} }, setAttribute() {}, removeAttribute() {}, html: "", innerHTML: "", replaceChildren() { this.html = ""; this.text = ""; }, insertAdjacentHTML(_, h) { this.html += h; }, append(t) { this.text = (this.text || "") + t; } };
}

function load({ answer } = {}) {
  const calls = [];
  const opened = [];
  const errors = [];
  const taskRecords = new Map();
  const ICONS = { gitBranch: "<svg id=branch></svg>", lock: "<svg id=lock></svg>" };
  const context = vm.createContext({
    ICONS, taskRecords, taskCards: new Set(), state: { agentId: "example_agent", chatId: "c" }, console,
    tr: (template, values = {}) => template.replace(/\{(\w+)\}/g, (_, k) => values[k]),
    taskUrl: (id, suffix = "") => `/api/tasks/${id}${suffix}`,
    api: async (url) => { calls.push(url); return answer(url); },
    refreshTaskCard: (card) => context.paintTaskGit(card, { running: taskRecords.get(card._taskId)?.status === "running" }),
    showTaskError: (_, err) => errors.push(err.message),
    FilePanel: { openGitProjectOutcome: async (...args) => { opened.push(args); return { ok: true }; } },
  });
  context.globalThis = context;
  vm.runInContext(`${pure}\n${dom}\nObject.assign(this, { taskGitState, paintTaskGit, taskGitLoad, taskGitOpen, taskGitToggle, taskGitInvalidateAll, taskGitReason, taskGitBusy });`, context);
  const parts = Object.fromEntries(["gitLine", "gitIcon", "gitText", "gitSha", "gitBadge", "gitExtra", "gitNote", "gitOpen"].map((k) => [k, node()]));
  const card = { _parts: parts, _taskId: "t1", isConnected: true, open: true, _running: false };
  context.taskCards.add(card);
  return { context, card, parts, calls, opened, errors, taskRecords };
}

const ok = { state: "ok", origin: "observed", backend: "atlas", project: "proj", branch: "main", worktree: null, commit_short: "0123abcd", extra_folders: [] };

test("states of the pure view", () => {
  const { context } = load();
  assert.equal(context.taskGitState(null, true), null);
  assert.equal(plain(context.taskGitState({ state: "pending" }, false)).canOpen, false);
  assert.equal(plain(context.taskGitState({ state: "protected" }, false)).refused, "Protected folder");
  assert.equal(plain(context.taskGitState({ state: "no_access" }, false)).refused, "No access to this folder");
  assert.equal(plain(context.taskGitState({ state: "not_git" }, false)).refused, "Not a Git project");
  const view = plain(context.taskGitState(ok, true));
  assert.deepEqual([view.canOpen, view.project, view.branch, view.sha, view.note], [true, "proj", "main", "0123abcd", true]);
});

test("an ok project: line, mono SHA, neutral badge, no chip, note only while running", () => {
  const { context, card, parts, taskRecords } = load();
  taskRecords.set("t1", { id: "t1", git: ok });
  context.paintTaskGit(card, { running: true });
  assert.equal(parts.gitLine.hidden, false);
  assert.equal(parts.gitText.textContent, "proj on main");
  assert.deepEqual([parts.gitSha.textContent, parts.gitBadge.hidden, parts.gitExtra.hidden], ["0123abcd", false, true]);
  assert.equal(parts.gitNote.hidden, false);
  assert.equal(parts.gitOpen.disabled, false);
  assert.ok(parts.gitOpen.html.includes("branch"));
  context.paintTaskGit(card, { running: false });
  assert.equal(parts.gitNote.hidden, true);
  assert.equal(parts.gitOpen.title, "Uncommitted changes in the folder may include other work.");
});

test("a worktree and the chip of the other folders, listed in its title", () => {
  const { context, card, parts, taskRecords } = load();
  const extra = [{ backend: "atlas", project: "other" }, { backend: "atlas", project: "third" }];
  taskRecords.set("t1", { id: "t1", git: { ...ok, branch: "feat/example", worktree: "wt", extra_folders: extra } });
  context.paintTaskGit(card, { running: false });
  assert.equal(parts.gitText.textContent, "proj, worktree wt");
  assert.equal(parts.gitExtra.hidden, false);
  assert.equal(parts.gitExtra.textContent, "Also used: 2 folders");
  assert.equal(parts.gitExtra.title, "atlas: other\natlas: third");
  taskRecords.set("t1", { id: "t1", git: { ...ok, extra_folders: extra.slice(0, 1) } });
  context.paintTaskGit(card, { running: false });
  assert.equal(parts.gitExtra.textContent, "Also used: 1 folder");
});

test("refused folders: lock, short reason, button disabled, no badge or sha", () => {
  for (const [state, reason] of [["no_access", "No access to this folder"], ["protected", "Protected folder"], ["not_git", "Not a Git project"]]) {
    const { context, card, parts, taskRecords, calls } = load();
    taskRecords.set("t1", { id: "t1", git: { state, origin: "observed", backend: "atlas", extra_folders: [] } });
    context.paintTaskGit(card, { running: true });
    assert.equal(parts.gitText.textContent, reason);
    assert.equal(parts.gitOpen.disabled, true);
    assert.ok(parts.gitOpen.html.includes("lock"));
    assert.deepEqual([parts.gitBadge.hidden, parts.gitSha.hidden, parts.gitNote.hidden], [true, true, true]);
    assert.equal(calls.length, 0);
  }
});

test("no Git data hides everything and asks nothing", () => {
  const { context, card, parts, taskRecords, calls } = load();
  taskRecords.set("t1", { id: "t1", git: null });
  context.paintTaskGit(card, { running: true });
  assert.deepEqual([parts.gitLine.hidden, parts.gitOpen.hidden, calls.length], [true, true, 0]);
});

test("pending reads the project once, and a repaint or poll does not read again", async () => {
  const resolved = { id: "t1", git: ok, parent: { agent_id: "example_agent" } };
  const { context, card, parts, taskRecords, calls } = load({ answer: async () => resolved });
  taskRecords.set("t1", { id: "t1", git: { state: "pending", origin: "observed", backend: "atlas", extra_folders: [] } });
  context.paintTaskGit(card, { running: true });
  assert.equal(parts.gitText.textContent, "Looking for the project…");
  assert.equal(parts.gitOpen.disabled, true);
  context.paintTaskGit(card, { running: true });
  context.paintTaskGit(card, { running: true });
  await new Promise((r) => setTimeout(r, 5));
  assert.deepEqual(calls, ["/api/tasks/t1/git"]);
  assert.equal(parts.gitText.textContent, "proj on main");
});

test("a late answer for another task is dropped", async () => {
  let release;
  const { context, card, parts, taskRecords } = load({ answer: () => new Promise((r) => { release = r; }) });
  taskRecords.set("t1", { id: "t1", git: { state: "pending", origin: "observed", backend: "atlas", extra_folders: [] } });
  context.paintTaskGit(card, { running: false });
  card._taskId = "t2";
  release({ id: "t1", git: ok });
  await new Promise((r) => setTimeout(r, 5));
  assert.equal(parts.gitText.textContent, "Looking for the project…");
});

test("the button refreshes once and opens the project for the parent agent", async () => {
  const resolved = { id: "t1", git: ok };
  const { context, card, taskRecords, calls, opened } = load({ answer: async () => resolved });
  taskRecords.set("t1", { id: "t1", git: ok, parent: { agent_id: "example_agent", chat_id: "c" } });
  await context.taskGitOpen(card, {});
  assert.deepEqual(calls, ["/api/tasks/t1/git?refresh=true"]);
  assert.deepEqual(plain(opened), [["example_agent", "backend:atlas", "proj", { section: "changes" }]]);
});

test("the button opens nothing when the refreshed answer is refused, and says so when the viewer cannot show it", async () => {
  const first = load({ answer: async () => ({ id: "t1", git: { state: "protected", backend: "atlas", extra_folders: [] } }) });
  first.taskRecords.set("t1", { id: "t1", git: ok, parent: { agent_id: "example_agent" } });
  await first.context.taskGitOpen(first.card, {});
  assert.equal(first.opened.length, 0);
  const second = load({ answer: async () => ({ id: "t1", git: ok }) });
  second.taskRecords.set("t1", { id: "t1", git: ok, parent: { agent_id: "example_agent" } });
  second.context.FilePanel.openGitProjectOutcome = async () => ({ ok: false, reason: "root" });
  await second.context.taskGitOpen(second.card, {});
  assert.deepEqual(second.errors, ["This agent has no access to the folder of the project."]);
});

const pendingGit = (folders, extra = {}) => ({ state: "pending", origin: "observed", backend: "atlas", extra_folders: [], pending: true, folders, ...extra });
const settle = () => new Promise((r) => setTimeout(r, 5));

test("a new folder after a refused one asks again once, with no repeat for the same set", async () => {
  const answers = [{ id: "t1", git: { state: "not_git", origin: "observed", backend: "atlas", extra_folders: [], pending: false, folders: 2 } }];
  const { context, card, parts, taskRecords, calls } = load({ answer: async () => answers[0] });
  taskRecords.set("t1", { id: "t1", git: pendingGit(1) });
  context.paintTaskGit(card, { running: true });
  await settle();
  assert.equal(calls.length, 1);
  assert.equal(parts.gitText.textContent, "Not a Git project");
  taskRecords.set("t1", { id: "t1", git: pendingGit(3, { state: "not_git" }) });   // a poll brings a changed set, still unresolved
  context.paintTaskGit(card, { running: true });
  context.paintTaskGit(card, { running: true });
  await settle();
  assert.equal(calls.length, 2, "once per changed observation set");
});

test("a pending folder beside a resolved project keeps the project and asks once", async () => {
  const resolved = { id: "t1", git: { ...ok, pending: false, folders: 2 } };
  const { context, card, parts, taskRecords, calls } = load({ answer: async () => resolved });
  taskRecords.set("t1", { id: "t1", git: { ...ok, pending: true, folders: 2 } });
  context.paintTaskGit(card, { running: true });
  assert.equal(parts.gitText.textContent, "proj on main");
  assert.equal(parts.gitOpen.disabled, false);
  context.paintTaskGit(card, { running: true });
  await settle();
  assert.deepEqual(calls, ["/api/tasks/t1/git"]);
});

test("a failed read shows a visible error, does not retry by itself and the button retries", async () => {
  let fail = true;
  const { context, card, parts, taskRecords, calls, errors } = load({ answer: async () => { if (fail) throw new Error("timed out"); return { id: "t1", git: { ...ok, pending: false, folders: 1 } }; } });
  taskRecords.set("t1", { id: "t1", git: pendingGit(1) });
  const unhandled = [];
  const onRejection = (e) => unhandled.push(e);
  process.on("unhandledRejection", onRejection);
  context.paintTaskGit(card, { running: false });
  await settle();
  for (let i = 0; i < 5; i += 1) context.paintTaskGit(card, { running: false });   // polls repaint the card
  await settle();
  process.off("unhandledRejection", onRejection);
  assert.equal(unhandled.length, 0);
  assert.equal(calls.length, 1, "no retry storm");
  assert.equal(parts.gitText.textContent, "Could not read the Git project");
  assert.equal(parts.gitOpen.disabled, false);
  assert.ok(parts.gitOpen.text.includes("Try again"));
  fail = false;
  await context.taskGitOpen(card, {});
  assert.equal(calls.length, 2);
  assert.equal(parts.gitText.textContent, "proj on main");
  assert.equal(errors.length, 0);
});

test("a refused project is not opened by the button and the answer names no folder", async () => {
  const { context, card, taskRecords, opened } = load({ answer: async () => ({ id: "t1", git: { state: "protected", backend: "atlas", extra_folders: [], pending: false, folders: 1 } }) });
  taskRecords.set("t1", { id: "t1", git: ok, parent: { agent_id: "example_agent" } });
  await context.taskGitOpen(card, {});
  assert.equal(opened.length, 0);
});

const listedPending = (folders) => ({ id: "t1", git: { state: "pending", origin: "observed", extra_folders: [], pending: true, folders } });
const detailFor = (git) => ({ id: "t1", git: { ...git, pending: false, folders: 1 } });

test("the authorized detail stays on the card and a poll replacing the record does not leak or reread it", async () => {
  const { context, card, parts, taskRecords, calls } = load({ answer: async () => detailFor(ok) });
  taskRecords.set("t1", listedPending(1));
  context.paintTaskGit(card, { running: false });
  await settle();
  assert.equal(parts.gitText.textContent, "proj on main");
  assert.deepEqual(plain(taskRecords.get("t1").git).state, "pending", "the shared record never holds the detail");
  taskRecords.set("t1", listedPending(1));   // a poll replaces the whole record
  context.paintTaskGit(card, { running: false });
  await settle();
  assert.equal(parts.gitText.textContent, "proj on main");
  assert.equal(calls.length, 1);
});

test("a collapsed or hidden card never reads and forgets its detail", async () => {
  const { context, card, parts, taskRecords, calls } = load({ answer: async () => detailFor(ok) });
  card.open = false;
  taskRecords.set("t1", listedPending(1));
  context.paintTaskGit(card, { running: false });
  await settle();
  assert.equal(calls.length, 0);
  card.open = true;
  context.taskGitToggle(card);
  await settle();
  assert.equal(calls.length, 1);
  assert.equal(parts.gitText.textContent, "proj on main");
  card.open = false;
  context.taskGitToggle(card);
  assert.equal(parts.gitText.textContent, "Looking for the project…");
  assert.equal(card._gitDetail, null);
  card.open = true;
  context.taskGitToggle(card);   // reopen revalidates
  await settle();
  assert.equal(calls.length, 2);
});

test("a changed count while open reads once and drops the old detail at once", async () => {
  const { context, card, parts, taskRecords, calls } = load({ answer: async () => detailFor(ok) });
  taskRecords.set("t1", listedPending(1));
  context.paintTaskGit(card, { running: false });
  await settle();
  taskRecords.set("t1", listedPending(2));
  context.paintTaskGit(card, { running: false });
  assert.equal(card._gitDetail, null);
  assert.equal(parts.gitText.textContent, "Looking for the project…");
  context.paintTaskGit(card, { running: false });
  await settle();
  assert.equal(calls.length, 2);
});

test("a task or agent change clears the detail and a stale answer is dropped", async () => {
  const releases = [];
  const { context, card, parts, taskRecords } = load({ answer: () => new Promise((r) => { releases.push(r); }) });
  taskRecords.set("t1", listedPending(1));
  context.paintTaskGit(card, { running: false });
  context.state.agentId = "other_agent";
  context.paintTaskGit(card, { running: false });   // scope changed: clears and asks again for the new scope
  releases[0](detailFor(ok));
  await settle();
  assert.notEqual(parts.gitText.textContent, "proj on main", "the first answer belongs to the old scope");
});

test("a denied or failed read and a lost grant clear the detail", async () => {
  let fail = false;
  const { context, card, parts, taskRecords } = load({ answer: async () => { if (fail) { const e = new Error("denied"); e.status = 403; throw e; } return detailFor(ok); } });
  taskRecords.set("t1", listedPending(1));
  context.paintTaskGit(card, { running: false });
  await settle();
  assert.equal(parts.gitText.textContent, "proj on main");
  fail = true;
  await assert.rejects(context.taskGitLoad(card, true));
  assert.equal(card._gitDetail, null);
  assert.equal(parts.gitText.textContent, "Could not read the Git project");
  fail = false;
  await context.taskGitLoad(card, true);
  assert.equal(card._gitDetail.state, "ok");
  context.taskGitInvalidateAll();   // grant lost: cards forget, then ask once as listed again
  assert.equal(card._gitDetail, null);
});

test("a moved deciding signal (rev) asks again for the same folder count, once", async () => {
  const { context, card, parts, taskRecords, calls } = load({ answer: async () => ({ id: "t1", git: { ...ok, pending: false, folders: 2, rev: 1 } }) });
  taskRecords.set("t1", { id: "t1", git: pendingGit(2, { rev: 1 }) });
  context.paintTaskGit(card, { running: true });
  context.paintTaskGit(card, { running: true });
  await settle();
  assert.equal(calls.length, 1);
  taskRecords.set("t1", { id: "t1", git: pendingGit(2, { rev: 1 }) });   // same folders, same revision: no new read
  context.paintTaskGit(card, { running: true });
  await settle();
  assert.equal(calls.length, 1);
  taskRecords.set("t1", { id: "t1", git: pendingGit(2, { rev: 2 }) });   // the edit moved to another project
  context.paintTaskGit(card, { running: true });
  await settle();
  assert.equal(calls.length, 2);
  assert.equal(parts.gitText.textContent, "proj on main");
});

test("every refusal reason has its own actionable text, never the generic rejection", () => {
  const { context } = load();
  const reasons = ["agent", "root", "project", "hidden", "panel", "timeout", "failed", "invalid"];
  const texts = reasons.map((reason) => context.taskGitReason(reason));
  assert.equal(new Set(texts).size, reasons.length);
  for (const text of texts) assert.notEqual(text, "The Git viewer cannot show this project here.");
  assert.equal(context.taskGitReason("something new"), context.taskGitReason("failed"));
});

test("busy state: aria-busy, disabled, spinner class, restored after", () => {
  const { context } = load();
  const attrs = {};
  const button = { disabled: false, classList: { toggle(c, on) { attrs[c] = on; } }, setAttribute(k, v) { attrs[k] = v; }, removeAttribute(k) { delete attrs[k]; } };
  context.taskGitBusy(button, true);
  assert.deepEqual([button.disabled, attrs["aria-busy"], attrs.busy], [true, "true", true]);
  context.taskGitBusy(button, false);
  assert.deepEqual([button.disabled, attrs["aria-busy"], attrs.busy], [false, undefined, false]);
});

test("a second click while the first opening runs does nothing, and the button is restored", async () => {
  let release;
  const gate = new Promise((r) => { release = r; });
  const { context, card, parts, taskRecords, calls, opened } = load({ answer: async () => { await gate; return { id: "t1", git: ok }; } });
  taskRecords.set("t1", { id: "t1", git: ok, parent: { agent_id: "example_agent" } });
  const attrs = {};
  parts.gitOpen.classList = { toggle(c, on) { attrs[c] = on; } };
  parts.gitOpen.setAttribute = (k, v) => { attrs[k] = v; };
  parts.gitOpen.removeAttribute = (k) => { delete attrs[k]; };
  const first = context.taskGitOpen(card, {});
  assert.equal(attrs["aria-busy"], "true");
  await context.taskGitOpen(card, {});
  assert.equal(calls.length, 1);
  release();
  await first;
  assert.equal(opened.length, 1);
  assert.equal(attrs["aria-busy"], undefined);
  assert.equal(card._gitOpening, false);
});

test("a failing viewer shows its reason and frees the button", async () => {
  const { context, card, taskRecords, errors } = load({ answer: async () => ({ id: "t1", git: ok }) });
  taskRecords.set("t1", { id: "t1", git: ok, parent: { agent_id: "example_agent" } });
  context.FilePanel.openGitProjectOutcome = async () => ({ ok: false, reason: "timeout" });
  await context.taskGitOpen(card, {});
  assert.deepEqual(errors, ["The Git viewer did not answer. Try again."]);
  assert.equal(card._gitOpening, false);
});

test("after the click completes the running warning stays and the error stays shown", async () => {
  const { context, card, parts, taskRecords, errors } = load({ answer: async () => ({ id: "t1", git: ok }) });
  taskRecords.set("t1", { id: "t1", status: "running", git: ok, parent: { agent_id: "example_agent" } });
  context.paintTaskGit(card, { running: true });
  assert.equal(parts.gitNote.hidden, false);
  context.FilePanel.openGitProjectOutcome = async () => ({ ok: false, reason: "root" });
  await context.taskGitOpen(card, {});
  assert.equal(parts.gitNote.hidden, false, "the note of a running task is not hidden by the repaint");
  assert.equal(errors.length, 1);
  assert.equal(parts.gitOpen.disabled, false);
});
