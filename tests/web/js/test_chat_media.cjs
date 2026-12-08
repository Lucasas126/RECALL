// A turn's media entry is played from its inline data_url (older transcripts) or from the chat's media route (`ref`). Runs the real code from app.js.
const assert = require("assert");
const fs = require("fs");
const path = require("path");

const src = fs.readFileSync(path.join(__dirname, "..", "..", "..", "src", "web", "static", "app.js"), "utf8");
const start = src.indexOf("// ---- chat media");
const end = src.indexOf("// ---- end chat media");
assert(start > 0 && end > start, "chat media block not found in app.js");
const { mediaSource } = new Function("state", src.slice(start, end) + "; return { mediaSource };")({ agentId: "nova", chatId: "c1" });

assert.strictEqual(mediaSource({ data_url: "data:audio/wav;base64,AAAA", ref: "x.wav" }), "data:audio/wav;base64,AAAA");
assert.strictEqual(mediaSource({ ref: "0123abcd.wav" }), "/api/agents/nova/chats/c1/media/0123abcd.wav");
assert.strictEqual(mediaSource({ ref: "0123abcd.wav" }, "a b", "c/2"), "/api/agents/a%20b/chats/c%2F2/media/0123abcd.wav");
assert.strictEqual(mediaSource({ name: "data file" }), "");
assert.strictEqual(mediaSource({ ref: "x.png" }, null, null), "");
console.log("ok");
