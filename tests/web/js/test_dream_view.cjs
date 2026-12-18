const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");
const vm = require("node:vm");

// the pure helpers of the dream session view (app.js), loaded without the DOM
const source = readFileSync(path.join(__dirname, "..", "..", "..", "src", "web", "static", "app.js"), "utf8");
const code = source.match(/\/\/ The dream session view helpers[\s\S]*?\/\/ ---- end dream view helpers/)[0];
const context = vm.createContext({});
vm.runInContext(`${code}
this.api = { classifyDreamTool, dreamChangeLines, dreamCounts, dreamCountsFromFiles, dreamToolSummary, dreamFirstLine,
  dreamPathKind, dreamPathLabel, dreamChangeIndex, groupDreamChanges, dreamErrors, dreamLineStats };`, context);
const api = context.api;
const plain = (value) => JSON.parse(JSON.stringify(value));

test("memory calls are MEMORY or USER changes, one op per edit", () => {
  const add = plain(api.classifyDreamTool("memory", { target: "memory", action: "add", content: "Likes tea." }));
  assert.equal(add.kind, "memory");
  assert.equal(add.path, "agent:memories/MEMORY.md");
  assert.deepEqual(add.ops, [{ op: "added", before: null, after: "Likes tea." }]);
  const patch = plain(api.classifyDreamTool("memory", { target: "user", action: "patch", old_text: "a", content: "b" }));
  assert.equal(patch.kind, "user");
  assert.deepEqual(patch.ops, [{ op: "edited", before: "a", after: "b" }]);
  const batch = plain(api.classifyDreamTool("memory", { target: "memory", operations: [
    { action: "remove", old_text: "x" }, { action: "add", content: "y" }] }));
  assert.deepEqual(batch.ops.map((item) => item.op), ["removed", "added"]);
  assert.equal(api.classifyDreamTool("memory", { target: "other", action: "add" }), null);
  assert.equal(api.classifyDreamTool("memory", { target: "memory" }), null);
});

test("SOUL and skill calls", () => {
  assert.equal(api.classifyDreamTool("soul_edit", { action: "patch", old_string: "a", new_string: "b" }).kind, "soul");
  assert.equal(api.classifyDreamTool("soul_edit", { action: "replace", content: "all" }).ops[0].op, "replaced");
  assert.equal(api.classifyDreamTool("soul_edit", { action: "nope" }), null);
  const create = plain(api.classifyDreamTool("skill_manage", { action: "create", name: "weekly", content: "# W" }));
  assert.equal(create.kind, "skill");
  assert.equal(create.path, "agent:skills/weekly/SKILL.md");
  assert.equal(create.ops[0].op, "created");
  assert.equal(api.classifyDreamTool("skill_manage", { action: "delete", name: "old" }).ops[0].op, "deleted");
  const file = plain(api.classifyDreamTool("skill_manage", { action: "write_file", name: "s", file_path: "notes.md", file_content: "x" }));
  assert.equal(file.target, "s/notes.md");
  assert.equal(api.classifyDreamTool("skill_manage", { action: "create" }), null);
});

test("only mind palace paths count as note changes", () => {
  const edit = plain(api.classifyDreamTool("edit", { memory_path: "mind_palace:trips/jan.md", old_string: "TBD", new_string: "12 Jan" }));
  assert.equal(edit.kind, "note");
  assert.equal(edit.target, "trips/jan.md");
  assert.deepEqual(edit.ops, [{ op: "edited", before: "TBD", after: "12 Jan" }]);
  assert.equal(api.classifyDreamTool("write", { memory_path: "mind_palace:a.md", content: "x" }).ops[0].op, "written");
  assert.equal(api.classifyDreamTool("append", { memory_path: "mind_palace:a.md", content: "x" }).ops[0].op, "appended");
  const move = plain(api.classifyDreamTool("move", { memory_path: "mind_palace:a.md", new_path: "mind_palace:b.md" }));
  assert.deepEqual(move.ops, [{ op: "moved", before: "a.md", after: "b.md" }]);
  assert.equal(api.classifyDreamTool("delete", { memory_path: "mind_palace:a.md" }).ops[0].op, "deleted");
  assert.equal(api.classifyDreamTool("write", { memory_path: "notes:a.md", content: "x" }), null);
  assert.equal(api.classifyDreamTool("write", {}), null);
});

test("reading and bookkeeping tools are not changes", () => {
  for (const name of ["dream_pending", "dream_read_chat", "dream_mark_reviewed", "dream_finish", "read", "search"]) {
    assert.equal(api.classifyDreamTool(name, { chat_id: "c1", memory_path: "mind_palace:a.md" }), null, name);
  }
  assert.equal(api.classifyDreamTool("memory", null), null);
});

test("change lines: removed text as -, written text as +", () => {
  const change = api.classifyDreamTool("edit", { memory_path: "mind_palace:a.md", old_string: "one\ntwo", new_string: "three" });
  assert.deepEqual(plain(api.dreamChangeLines(change)[0].lines), [
    { sign: "-", text: "one" }, { sign: "-", text: "two" }, { sign: "+", text: "three" }]);
  const gone = api.classifyDreamTool("delete", { memory_path: "mind_palace:a.md" });
  assert.deepEqual(plain(api.dreamChangeLines(gone)[0].lines), [{ sign: "-", text: "a.md" }]);
});

test("counters come from the trace and skip failed calls", () => {
  const call = (id, name, args) => ({ type: "tool_call", id, name, arguments: args });
  const events = [
    call("1", "memory", { target: "memory", operations: [{ action: "add", content: "a" }, { action: "add", content: "b" }] }),
    call("2", "memory", { target: "user", action: "add", content: "c" }),
    call("3", "soul_edit", { action: "patch", old_string: "a", new_string: "b" }),
    call("4", "skill_manage", { action: "create", name: "s", content: "x" }),
    call("5", "write", { memory_path: "mind_palace:a.md", content: "x" }),
    call("6", "write", { memory_path: "mind_palace:b.md", content: "x" }),
    call("7", "dream_read_chat", { chat_id: "c" }),
    { type: "tool_result", id: "6", error: true, result: "error: changed" },
  ];
  assert.deepEqual(plain(api.dreamCounts(events)), { memory: 3, skills: 1, soul: 1, notes: 1, errors: 1 });
  assert.deepEqual(plain(api.dreamCounts([])), { memory: 0, skills: 0, soul: 0, notes: 0, errors: 0 });
  assert.deepEqual(plain(api.dreamCounts(undefined)), { memory: 0, skills: 0, soul: 0, notes: 0, errors: 0 });
});

test("list counters come from the changed files", () => {
  const files = [{ path: "agent:memories/MEMORY.md" }, { path: "agent:memories/USER.md" }, { path: "agent:SOUL.md" },
    { path: "agent:skills/a/SKILL.md" }, { path: "agent:skills/a/notes.md" }, { path: "mind_palace:x.md" }];
  assert.deepEqual(plain(api.dreamCountsFromFiles(files, 2)), { memory: 2, skills: 1, soul: 1, notes: 1, errors: 2 });
  assert.deepEqual(plain(api.dreamCountsFromFiles(undefined)), { memory: 0, skills: 0, soul: 0, notes: 0, errors: 0 });
});

test("one-line summaries", () => {
  assert.equal(api.dreamToolSummary("dream_read_chat", { chat_id: "c1", max_turns: 10 }), "c1");
  assert.equal(api.dreamToolSummary("write", { memory_path: "mind_palace:a.md", content: "x" }), "mind_palace:a.md");
  assert.equal(api.dreamToolSummary("dream_pending", {}), "");
  assert.equal(api.dreamFirstLine("## Reviewed 3 chats\n\nmore"), "Reviewed 3 chats");
  assert.equal(api.dreamFirstLine("**Done.** And more"), "Done. And more");
  assert.equal(api.dreamFirstLine(null), "");
});

test("the change index lists successful calls per edit, then files no call explains", () => {
  const events = [
    { type: "tool_call", id: "1", step: 2, name: "memory", arguments: { target: "user", operations: [{ action: "add", content: "a" }, { action: "remove", old_text: "b" }] } },
    { type: "tool_result", id: "1", step: 2, error: false, result: "ok" },
    { type: "tool_call", id: "2", step: 3, name: "move", arguments: { memory_path: "mind_palace:a.md", new_path: "mind_palace:b.md" } },
    { type: "tool_result", id: "2", step: 3, error: false, result: "ok" },
    { type: "tool_call", id: "3", step: 4, name: "soul_edit", arguments: { action: "replace", content: "new" } },
    { type: "tool_result", id: "3", step: 4, error: true, result: "error: nope" },
  ];
  const summary = { files_changed: [{ path: "agent:memories/USER.md", change: "modified" }, { path: "mind_palace:b.md", change: "created" },
    { path: "agent:skills/old/SKILL.md", change: "deleted" }] };
  const changes = plain(api.dreamChangeIndex(events, summary));
  assert.deepEqual(changes.map((item) => [item.kind, item.op, item.step, item.target]), [
    ["user", "added", 2, "USER.md"], ["user", "removed", 2, "USER.md"], ["note", "moved", 3, "a.md \u2192 b.md"], ["skill", "deleted", null, "old"]]);
  assert.deepEqual(plain(api.groupDreamChanges(changes)).map((group) => [group.kind, group.items.length]), [["user", 2], ["skill", 1], ["note", 1]]);
  assert.deepEqual(plain(api.dreamChangeIndex(undefined, undefined)), []);
});

test("paths map to kinds and labels; failures are listed with their step", () => {
  assert.deepEqual(["agent:SOUL.md", "agent:memories/MEMORY.md", "agent:memories/USER.md", "agent:skills/s/SKILL.md", "mind_palace:x.md", "other:y"].map(api.dreamPathKind),
    ["soul", "memory", "user", "skill", "note", "other"]);
  assert.equal(api.dreamPathLabel("agent:skills/weekly/SKILL.md"), "weekly");
  assert.equal(api.dreamPathLabel("agent:skills/weekly/notes.md"), "weekly/notes.md");
  assert.equal(api.dreamPathLabel("mind_palace:trips/jan.md"), "trips/jan.md");
  const events = [{ type: "tool_call", id: "1", step: 5, name: "edit" }, { type: "tool_result", id: "1", step: 5, error: true, result: "error: no match\nmore" },
    { type: "error", step: 6, message: "boom" }];
  assert.deepEqual(plain(api.dreamErrors(events)), [{ step: 5, name: "edit", message: "no match" }, { step: 6, name: "", message: "boom" }]);
  assert.deepEqual(plain(api.dreamLineStats([{ sign: "+" }, { sign: "+" }, { sign: "-" }, { sign: " " }])), { add: 2, del: 1 });
});
