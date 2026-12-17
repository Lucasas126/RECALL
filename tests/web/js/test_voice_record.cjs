// Voice recordings are named after their length, and a touch held long enough is push-to-talk. Runs the real code from app.js.
const assert = require("assert");
const fs = require("fs");
const path = require("path");

const src = fs.readFileSync(path.join(__dirname, "..", "..", "..", "src", "web", "static", "app.js"), "utf8");
const start = src.indexOf("// ---- audio formats");
const end = src.indexOf("// ---- end audio formats");
assert(start > 0 && end > start, "audio formats block not found in app.js");
const { voiceFileName, isVoiceHold, VOICE_HOLD_MS } = new Function(
  src.slice(start, end) + "; return { voiceFileName, isVoiceHold, VOICE_HOLD_MS };")();

assert.strictEqual(voiceFileName("webm", 42000), "voice-42s.webm");
assert.strictEqual(voiceFileName("m4a", 1400), "voice-1s.m4a");
assert.strictEqual(voiceFileName("webm", 200), "voice-1s.webm");
assert.strictEqual(VOICE_HOLD_MS, 500);
assert.strictEqual(isVoiceHold(499), false);
assert.strictEqual(isVoiceHold(500), true);
// pending audio attachments get a player
assert(src.includes("audioPlayerFor(attachment, attachment.data_url)"), "pending audio must have a player");
