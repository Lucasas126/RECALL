const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");
const vm = require("node:vm");

// The pure queue helpers of app.js, loaded without the page.
const source = readFileSync(path.join(__dirname, "..", "..", "..", "src", "web", "static", "app.js"), "utf8");
const take = (name) => source.match(new RegExp(`function ${name}\\([\\s\\S]*?\\r?\\n\\}\\r?\\n`))[0];
const names = ["isComposerCommand", "sendMode", "queueSnapshot", "mergedQueueTurn", "isQueueChange", "mergeQueueDraft", "queueUrl", "queueLabel"];
const consts = source.match(/const QUEUE_ES = \{[\s\S]*?\r?\n\};/)[0] + "\n" + source.match(/const QUEUE_EN_HELP = .*;/)[0];
const context = vm.createContext({
  DREAM_COMMAND: /^\/dream(?:@\w+)?(?:\s[\s\S]*)?$/i,
  COMPACT_COMMAND: /^\/compact(?:@\w+)?(?:\s[\s\S]*)?$/i,
  USAGE_COMMAND: /^\/usage(?:@\w+)?\s*$/i,
  state: { preferences: { language: "en" } },
});
vm.runInContext(`${consts}\n${names.map(take).join("\n")}\n${names.map((n) => `this.${n} = ${n};`).join("")}`, context);
const plain = (value) => JSON.parse(JSON.stringify(value));

test("idle composer sends; busy composer stops when empty and queues text or attachments", () => {
  assert.equal(context.sendMode(false, "hi", false), "send");
  assert.equal(context.sendMode(false, "", false), "send");
  assert.equal(context.sendMode(true, "", false), "stop");
  assert.equal(context.sendMode(true, "   ", false), "stop");
  assert.equal(context.sendMode(true, "hi", false), "queue");
  assert.equal(context.sendMode(true, "", true), "queue");
});

test("the composer never offers steer", () => {
  for (const busy of [true, false]) for (const text of ["", "x"]) for (const files of [true, false]) {
    assert.notEqual(context.sendMode(busy, text, files), "steer");
  }
});

test("client slash commands are not queued while busy", () => {
  for (const command of ["/dream", "/compact now", "/usage"]) assert.equal(context.sendMode(true, command, false), "send");
  assert.equal(context.sendMode(true, "/dream", true), "queue");  // with an attachment it is a normal message
  assert.equal(context.sendMode(true, "/usage extra", false), "queue");
  assert.equal(context.sendMode(true, "/other", false), "queue");
});

test("queue responses: queued carries the list, sent means follow, GET and DELETE carry items", () => {
  const items = [{ id: "a", text: "one" }];
  assert.deepEqual(plain(context.queueSnapshot({ status: "queued", item: items[0], queue: items })), { items, follow: false });
  assert.deepEqual(plain(context.queueSnapshot({ status: "sent" })), { items: null, follow: true });
  assert.deepEqual(plain(context.queueSnapshot({ items })), { items, follow: false });
  assert.deepEqual(plain(context.queueSnapshot({ items: [] })), { items: [], follow: false });
});

test("the merged turn joins texts with a blank line and keeps attachments in order", () => {
  const turn = context.mergedQueueTurn([
    { id: "a", text: "one", attachments: [{ name: "a.png" }] },
    { id: "b", text: "", attachments: [{ name: "b.pdf" }] },
    { id: "c", text: "three" },
  ]);
  assert.equal(turn.text, "one\n\nthree");
  assert.deepEqual(plain(turn.attachments), [{ name: "a.png" }, { name: "b.pdf" }]);
  assert.deepEqual(plain(context.mergedQueueTurn([])), { text: "", attachments: [] });
});

test("a failed draft is restored in front of newer text and attachments", () => {
  const merged = context.mergeQueueDraft({ text: "old", attachments: [1] }, { text: "new", attachments: [2] });
  assert.deepEqual(plain(merged), { text: "old\n\nnew", attachments: [1, 2] });
  assert.deepEqual(plain(context.mergeQueueDraft(undefined, { text: "", attachments: [] })), { text: "", attachments: [] });
});

test("only the queue kind of a change event refreshes the queue", () => {
  assert.equal(context.isQueueChange('{"kind":"queue"}'), true);
  assert.equal(context.isQueueChange('{"kind":"chat"}'), false);
  assert.equal(context.isQueueChange(""), false);
  assert.equal(context.isQueueChange("not json"), false);
  assert.equal(context.isQueueChange("null"), false);
});

test("queue url escapes ids", () => {
  assert.equal(context.queueUrl("example_agent", "a/b"), "/api/agents/example_agent/chats/a%2Fb/queue");
});

test("labels exist in English and Spanish for every queue string", () => {
  const keys = ["Queue", "Queued", "Queue a message…", "Send the queue now", "Discard queued message", "Queue help"];
  for (const key of keys) assert.ok(context.queueLabel(key));
  context.state.preferences.language = "es";
  for (const key of keys) assert.ok(context.queueLabel(key));
  assert.equal(context.queueLabel("Queued"), "En cola");
  context.state.preferences.language = "en";
  assert.equal(context.queueLabel("Queued"), "Queued");
});
