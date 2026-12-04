// A recording transcribed as soon as it stops: what its pending attachment adds to the message. Runs the real code from app.js.
const assert = require("assert");
const fs = require("fs");
const path = require("path");

const src = fs.readFileSync(path.join(__dirname, "..", "..", "..", "src", "web", "static", "app.js"), "utf8");
const start = src.indexOf("// ---- early transcription");
const end = src.indexOf("// ---- end early transcription");
assert(start > 0 && end > start, "early transcription block not found in app.js");
const { earlyTranscriptionFields, wireAttachment, earlyPollDelay, EARLY_POLL_LIMIT } = new Function(
  src.slice(start, end) + "; return { earlyTranscriptionFields, wireAttachment, earlyPollDelay, EARLY_POLL_LIMIT };")();

const base = { modality: "audio", name: "voice-2s.webm", mime_type: "audio/webm", format: "webm", data_url: "data:audio/webm;base64,AAAA" };

// off, never started or refused: the attachment is sent exactly as before
assert.deepStrictEqual(wireAttachment({ ...base, size: 3, file: {} }), base);
assert.deepStrictEqual(earlyTranscriptionFields(undefined), {});
assert.deepStrictEqual(earlyTranscriptionFields({ status: "pending", id: null }), {});
// still running: the id only, the server waits for it
assert.deepStrictEqual(earlyTranscriptionFields({ status: "pending", id: "abcdefgh12" }), { transcript_id: "abcdefgh12" });
// failed: nothing, the server transcribes on send
assert.deepStrictEqual(earlyTranscriptionFields({ status: "failed", id: "abcdefgh12" }), {});
// heard (and maybe corrected): the id and the text as the person left it
assert.deepStrictEqual(earlyTranscriptionFields({ status: "done", id: "abcdefgh12", text: " fixed text " }), { transcript_id: "abcdefgh12", transcript: "fixed text" });
// the person cleared the box: the id only, so the server uses what it heard
assert.deepStrictEqual(earlyTranscriptionFields({ status: "done", id: "abcdefgh12", text: "  " }), { transcript_id: "abcdefgh12" });
// browser-only fields never reach the server
const wire = wireAttachment({ ...base, size: 3, file: {}, early: { status: "done", id: "abcdefgh12", text: "hi", controller: {} } });
assert.deepStrictEqual(wire, { ...base, transcript_id: "abcdefgh12", transcript: "hi" });

assert.strictEqual(earlyPollDelay(0), 700);
assert.strictEqual(earlyPollDelay(40), 3000);
assert(EARLY_POLL_LIMIT > 10);

// wiring: started on record stop only with the setting on, removal cancels, sending uses the wire form
assert(src.includes('state.preferences?.early_voice_transcription === true && state.agentId) void startEarlyTranscription(attachment, file, state.agentId)'));
assert(src.includes("cancelEarlyTranscription(attachment);\n      state.attachments.splice(index, 1);"));
assert(src.includes("attachments: attachments.map(wireAttachment)"));
assert(src.includes("attachments: files.map(wireAttachment)"));
console.log("ok");
