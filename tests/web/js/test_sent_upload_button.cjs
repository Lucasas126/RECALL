// A message just sent gets the "open in the file panel" button when the server reports the stored copies.
const assert = require("assert");
const fs = require("fs");
const path = require("path");

const src = fs.readFileSync(path.join(__dirname, "..", "..", "..", "src", "web", "static", "app.js"), "utf8");
assert(src.includes('event === "uploads"'), "the uploads event must be handled");
assert(src.includes("storedUploads(uploads)"), "the message view must add buttons to drawn attachments");
const start = src.indexOf("  function addStoredButtons(");
const end = src.indexOf("\n  }\n", start) + 5;
assert(start > 0 && end > start, "addStoredButtons not found");

function item(modality) {
  const children = [];
  return { _attachment: { modality }, children, querySelector: () => children[0] || null, append: (c) => children.push(c) };
}
const state = { chatId: "c1" };
const globalThis_ = { FilePanel: { attachmentButton: (a, chat) => ({ name: a.name, file: a.file, chat }) } };
const addStoredButtons = new Function("state", "globalThis", src.slice(start, end) + "; return addStoredButtons;")(state, globalThis_);

// two images and one recording, in send order: the n-th of a kind gets the n-th stored file of that kind
const items = [item("image"), item("audio"), item("image")];
const uploads = [
  { name: "a.png", file: "1-a.png", modality: "image" },
  { name: "v.webm", file: "2-v.webm", modality: "audio" },
  { name: "b.png", file: "3-b.png", modality: "image" },
];
addStoredButtons(items, items.map((i) => i._attachment), uploads);
assert.strictEqual(items[0].children[0].file, "1-a.png");
assert.strictEqual(items[1].children[0].file, "2-v.webm");
assert.strictEqual(items[2].children[0].file, "3-b.png");
assert.strictEqual(items[2].children[0].chat, "c1");
// no stored copy: no button
const lone = [item("document")];
addStoredButtons(lone, [lone[0]._attachment], uploads);
assert.strictEqual(lone[0].children.length, 0);
console.log("ok");
