// A long pasted text becomes a text file attachment; Ctrl+Shift+V pastes it as text. Runs the real functions and the
// real paste handler from app.js against a tiny DOM stand-in.
const assert = require("assert");
const fs = require("fs");
const path = require("path");

const src = fs.readFileSync(path.join(__dirname, "..", "..", "..", "src", "web", "static", "app.js"), "utf8");
const start = src.indexOf("// \"2026-01-31-12-00-00\"");
const end = src.indexOf("// Dragging files onto the chat attaches them");
assert(start > 0 && end > start, "paste block not found in app.js");

const listeners = {};
const elements = {
  input: { addEventListener: (type, fn) => { listeners[type] = fn; } },
  attach: { disabled: false },
};
const $ = (id) => elements[id];
const added = [];
const state = { preferences: { defaults: { paste_as_file_chars: { default: 5000 }, paste_as_file_lines: { default: 50 } } } };
const api = new Function("File", "$", "state", "addFiles", "Date",
  src.slice(start, end) + "; return { pasteLimits, isLongPaste, pastedTextFile };")(File, $, state, (files) => added.push(...files), Date);
const { pasteLimits, isLongPaste, pastedTextFile } = api;

const limits = pasteLimits(state.preferences, state.preferences.defaults);
assert.deepStrictEqual({ ...limits }, { chars: 5000, lines: 50 }, "defaults when the user chose nothing");
assert.deepStrictEqual({ ...pasteLimits({ paste_as_file_chars: 0, paste_as_file_lines: 20 }, state.preferences.defaults) }, { chars: 0, lines: 20 }, "0 turns a limit off");
assert.deepStrictEqual({ ...pasteLimits(null, null) }, { chars: 0, lines: 0 }, "no preferences loaded: nothing is converted");

assert(!isLongPaste("", limits));
assert(!isLongPaste("x".repeat(5000), limits), "exactly the limit stays text");
assert(isLongPaste("x".repeat(5001), limits));
assert(!isLongPaste("a\n".repeat(50), limits), "50 lines with a final break stay text");
assert(isLongPaste("a\n".repeat(51), limits));
assert(isLongPaste("a\r\n".repeat(60), limits), "Windows line breaks count once");
assert(!isLongPaste("x".repeat(9000), { chars: 0, lines: 50 }), "characters off");
assert(isLongPaste("a\n".repeat(60), { chars: 0, lines: 50 }));
assert(!isLongPaste("x\n".repeat(900), { chars: 0, lines: 0 }), "both off: never converted");

const file = pastedTextFile({ getData: () => "x".repeat(6000) }, limits);
assert(/^pasted-\d{4}-\d{2}-\d{2}-\d{2}-\d{2}-\d{2}\.txt$/.test(file.name));
assert.strictEqual(file.type, "text/plain");
assert.strictEqual(file.size, 6000);
assert.strictEqual(pastedTextFile({ getData: () => "short" }, limits), null);
assert.strictEqual(pastedTextFile(null, limits), null);

// the real handler
const paste = (text, files = []) => {
  const event = { prevented: false, preventDefault() { this.prevented = true; }, clipboardData: {
    getData: (type) => (type === "text/plain" ? text : ""), items: files.map((f) => ({ kind: "file", getAsFile: () => f })) } };
  listeners.paste(event);
  return event;
};
const long = "x".repeat(6000);

let event = paste(long);
assert(event.prevented, "a long paste is taken over");
assert.strictEqual(added.length, 1);
assert.strictEqual(added[0].name.endsWith(".txt"), true);

added.length = 0;
event = paste("short text");
assert(!event.prevented && !added.length, "short text pastes normally");

listeners.keydown({ ctrlKey: true, metaKey: false, shiftKey: true, key: "V" });
event = paste(long);
assert(!event.prevented && !added.length, "Ctrl+Shift+V pastes the text as it is");
event = paste(long);
assert(event.prevented && added.length === 1, "only that one paste is plain");

added.length = 0;
listeners.keydown({ ctrlKey: false, metaKey: true, shiftKey: true, key: "v" });
event = paste(long);
assert(!event.prevented && !added.length, "Cmd+Shift+V too");

listeners.keydown({ ctrlKey: true, metaKey: false, shiftKey: false, key: "v" });
event = paste(long);
assert(event.prevented && added.length === 1, "plain Ctrl+V converts");

added.length = 0;
elements.attach.disabled = true;
event = paste(long);
assert(!event.prevented && !added.length, "no chat open or attach disabled: normal text paste");
elements.attach.disabled = false;

state.preferences.paste_as_file_chars = 0;
state.preferences.paste_as_file_lines = 0;
event = paste(long);
assert(!event.prevented && !added.length, "feature off: normal paste");
state.preferences.paste_as_file_chars = null;
state.preferences.paste_as_file_lines = null;

// files in the clipboard keep priority
const shot = new File(["x"], "image.png", { type: "image/png" });
event = paste("", [shot]);
assert(event.prevented && added.length === 1 && /^pasted-.*\.png$/.test(added[0].name));
console.log("ok");
