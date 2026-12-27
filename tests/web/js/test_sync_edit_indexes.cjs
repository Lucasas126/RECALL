// After a reply ends, the user bubbles get their stored index so they can be edited. A stopped reply (an extra or
// missing assistant bubble) must not leave them without it. Runs the real function from app.js.
const assert = require("assert");
const fs = require("fs");
const path = require("path");

const src = fs.readFileSync(path.join(__dirname, "..", "..", "..", "src", "web", "static", "app.js"), "utf8");
const start = src.indexOf("async function syncEditIndexes(request)");
const end = src.indexOf('// 12345 -> "12.345"');
assert(start > 0 && end > start, "syncEditIndexes not found in app.js");

let lastMatched = null;
const run = async (bubbles, messages, windowed = null, { stored: carried = null, reads = [] } = {}) => {
  const set = [];
  const view = { querySelectorAll: (selector) => { assert.strictEqual(selector, ":scope > .msg.user"); return bubbles; } };
  const make = new Function(
    "api", "chatsUrl", "isCurrent", "isGenerating", "state", "setEditable", "isWakeMessage", "chatQuery",
    src.slice(start, end) + "; return syncEditIndexes;",
  );
  const sync = make(
    async () => { reads.push(1); return { messages, window: windowed }; }, (p) => p, () => true, () => false, { view },
    (el, index) => set.push([el.id, index]),
    (m) => m.source === "task" || m.source === "process",
    () => "?limit=25",
  );
  const matched = await sync({ chatId: "c", agentId: "a", stored: carried });
  lastMatched = matched;
  return set;
};

(async () => {
  const stored = [
    { index: 0, role: "user" }, { index: 1, role: "assistant" },
    { index: 2, role: "user" }, { index: 3, role: "assistant", interrupted: true },
  ];
  assert.deepStrictEqual(await run([{ id: "u0" }, { id: "u1" }], stored), [["u0", 0], ["u1", 2]]);
  // a wake turn is stored as a user message but never drawn as a user bubble
  assert.deepStrictEqual(
    await run([{ id: "u0" }], [{ index: 0, role: "user" }, { index: 1, role: "user", source: "task" }, { index: 2, role: "assistant" }]),
    [["u0", 0]],
  );
  // more stored user messages than bubbles, with nothing hidden, is a real mismatch: nothing changes
  assert.deepStrictEqual(await run([{ id: "u0" }], stored, { hidden: 0, total: 4, first_index: 0 }), []);
  // a long chat opened at its end: the window leaves out the START, so the bubbles are the last user messages and pair from the end
  const tail = [
    { index: 40, role: "user" }, { index: 41, role: "assistant" }, { index: 42, role: "user" }, { index: 43, role: "assistant" },
  ];
  assert.deepStrictEqual(await run([{ id: "u0" }, { id: "u1" }], tail, { hidden: 40, total: 44, first_index: 40 }), [["u0", 40], ["u1", 42]]);
  // fewer stored than drawn while older messages are hidden (the reply just added is not stored yet): the last ones pair
  assert.deepStrictEqual(await run([{ id: "u0" }, { id: "u1" }, { id: "u2" }], tail, { hidden: 40, total: 44, first_index: 40 }), [["u1", 40], ["u2", 42]]);
  // the end of the reply carries the stored user turns: the edit buttons get their index with no read of the chat
  const reads = [];
  const carried = { chat: { turns: 4, active: false }, messages: [{ index: 0, role: "user" }, { index: 2, role: "user" }], window: { hidden: 0, total: 4, first_index: 0 } };
  const quick = await run([{ id: "u0" }, { id: "u1" }], [], null, { stored: carried, reads });
  assert.deepStrictEqual(quick, [["u0", 0], ["u1", 2]]);
  assert.strictEqual(lastMatched, true);
  assert.strictEqual(reads.length, 0, "no GET when the reply's end carries the stored turns");
  // a stopped reply: one user bubble, one stored user turn
  assert.deepStrictEqual((await run([{ id: "u0" }], [], null, { stored: { ...carried, messages: [{ index: 0, role: "user" }] }, reads })), [["u0", 0]]);
  // a wake turn in the carried list is skipped like in a read chat
  const wake = await run([{ id: "u0" }], [], null, { stored: { ...carried, messages: [{ index: 0, role: "user", source: "task" }, { index: 1, role: "user" }] }, reads });
  assert.deepStrictEqual(wake, [["u0", 1]]);
  // someone else wrote meanwhile (more stored user turns than bubbles): no match, so live sync still reloads
  const other = await run([{ id: "u0" }], [], { hidden: 0 }, { stored: { ...carried, window: { hidden: 0, total: 4, first_index: 0 } }, reads });
  assert.deepStrictEqual(other, []);
  assert.strictEqual(lastMatched, false);
  assert.strictEqual(reads.length, 0);
  // nothing carried (an older server, a failed read): the chat is read as before
  await run([{ id: "u0" }, { id: "u1" }], stored, null, { reads });
  assert.strictEqual(reads.length, 1);
  console.log("ok");
})();
