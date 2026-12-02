// What the header offers for a chat an @mention opened; runs the real helper from app.js.
const assert = require("assert");
const fs = require("fs");
const path = require("path");

const src = fs.readFileSync(path.join(__dirname, "..", "..", "..", "src", "web", "static", "app.js"), "utf8");
const start = src.indexOf("// ---- linked chat");
const end = src.indexOf("// ---- end linked chat");
assert(start > 0 && end > start, "linked chat block not found in app.js");
const { linkedView } = new Function(src.slice(start, end) + "; return { linkedView };")();

assert.deepStrictEqual(linkedView(null), { linked: null, canMakeVisible: false });
assert.deepStrictEqual(linkedView({ id: "c", hidden: false }), { linked: null, canMakeVisible: false });
const from = { agent_id: "nova", agent_name: "Nova", chat_id: "c1", exists: true };
assert.deepStrictEqual(linkedView({ hidden: true, linked_from: from }), { linked: { name: "Nova", exists: true }, canMakeVisible: true });
assert.deepStrictEqual(linkedView({ hidden: false, linked_from: from }), { linked: { name: "Nova", exists: true }, canMakeVisible: false }, "visible: still linked, nothing to show");
assert.deepStrictEqual(linkedView({ hidden: false, linked_from: { ...from, exists: false, agent_name: "" } }), { linked: { name: "nova", exists: false }, canMakeVisible: false });
console.log("ok");
