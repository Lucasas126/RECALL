// attachments.js: clock, sizes, file kinds, waveform peaks, and the reliable duration of a recording (decode, else seek
// probe, cached). Runs without a browser: the decoding steps are passed in.
const assert = require("node:assert/strict");
const path = require("node:path");
const { test } = require("node:test");

const cards = require(path.join(__dirname, "..", "..", "..", "src", "web", "static", "attachments.js"));

test("the clock never shows NaN or Infinity", () => {
  assert.equal(cards.formatClock(5), "0:05");
  assert.equal(cards.formatClock(65.4), "1:05");
  assert.equal(cards.formatClock(3725), "1:02:05");
  for (const bad of [NaN, Infinity, -1, undefined, null]) assert.equal(cards.formatClock(bad), "0:00");
});

test("a voice note is the recorder's name; an uploaded file is not", () => {
  assert.equal(cards.voiceNoteSeconds("voice-12s.webm"), 12);
  assert.equal(cards.voiceNoteSeconds("voice-1s.mp4"), 1);
  assert.equal(cards.voiceNoteSeconds("interview.webm"), null);
  assert.equal(cards.voiceNoteSeconds("my-voice-12s.webm"), null);
});

test("kinds", () => {
  assert.equal(cards.fileKind("a.PDF"), "pdf");
  assert.equal(cards.fileKind("x", "application/pdf"), "pdf");
  assert.equal(cards.fileKind("sales.csv"), "table");
  assert.equal(cards.fileKind("a.zip"), "archive");
  assert.equal(cards.fileKind("a.py"), "code");
  assert.equal(cards.fileKind("notes.md"), "text");
  assert.equal(cards.fileKind("README"), "file");
  assert.equal(cards.fileKind("book.xlsx"), "table");
  assert.equal(cards.fileKind("page.html"), "code");
});

test("peaks: fixed count, loudest slice is full height, silence is a flat minimum", () => {
  const samples = new Float32Array(4400);
  samples[2200] = -0.5;
  const peaks = cards.computePeaks(samples, cards.BARS);
  assert.equal(peaks.length, cards.BARS);
  assert.equal(Math.max(...peaks), 1);
  assert.equal(peaks.filter((p) => p === 1).length, 1);
  assert.ok(cards.computePeaks(new Float32Array(100)).every((p) => p === 0.1));
  assert.ok(cards.computePeaks(new Float32Array(0)).every((p) => p === 0.1));
});

test("duration comes from decoding; the result is cached by source", async () => {
  cards._clearCache();
  let fetches = 0;
  const deps = {
    fetchBytes: async () => { fetches++; return new ArrayBuffer(8); },
    decode: async () => ({ duration: 7.5, getChannelData: () => new Float32Array([0.1, 0.9, 0.2, 0.3]) }),
    probeDuration: async () => { throw new Error("not needed"); },
  };
  const first = await cards.audioInfo("blob:a", deps);
  assert.equal(first.duration, 7.5);
  assert.equal(first.peaks.length, cards.BARS);
  await cards.audioInfo("blob:a", deps);
  assert.equal(fetches, 1);
});

test("a file too large to decode, or one that cannot be decoded, falls back to the seek probe, without a waveform", async () => {
  cards._clearCache();
  const probe = async () => 42;
  const large = await cards.audioInfo("blob:big", { fetchBytes: async () => null, decode: async () => { throw new Error("no"); }, probeDuration: probe });
  assert.deepEqual(large, { duration: 42, peaks: null });
  const broken = await cards.audioInfo("blob:bad", { fetchBytes: async () => new ArrayBuffer(1), decode: async () => { throw new Error("bad data"); }, probeDuration: probe });
  assert.deepEqual(broken, { duration: 42, peaks: null });
});

test("a file that cannot be read at all has no length and no error", async () => {
  cards._clearCache();
  const none = await cards.audioInfo("blob:none", { fetchBytes: async () => { throw new Error("offline"); }, decode: async () => {}, probeDuration: async () => { throw new Error("x"); } });
  assert.deepEqual(none, { duration: null, peaks: null });
});

test("display order is the order the cards were added or sent, whatever their kind or size", () => {
  const list = [
    { modality: "document", name: "small.pdf", size: 10 },
    { modality: "audio", name: "a.webm", size: 5 },
    { modality: "image", name: "small.png", size: 1 },
    { modality: "audio", name: "b.webm", size: 900 },
  ];
  const copy = JSON.stringify(list);
  assert.deepEqual(cards.displayOrder(list).map((i) => list[i].name), ["small.pdf", "a.webm", "small.png", "b.webm"]);
  assert.equal(JSON.stringify(list), copy);
});

// A tiny DOM stand-in: enough for the player to be built and driven.
function fakeDom() {
  class Node {
    constructor(tag) { this.tag = tag; this.children = []; this.style = {}; this.attrs = {}; this.listeners = {}; this.classList = { toggle() {}, add() {} }; this.textContent = ""; this.replaced = 0; }
    append(...c) { this.children.push(...c); }
    prepend(...c) { this.children.unshift(...c); }
    replaceChildren(...c) { this.children = c; this.replaced++; }
    setAttribute(k, v) { this.attrs[k] = v; }
    addEventListener(t, f) { (this.listeners[t] ||= []).push(f); }
    getBoundingClientRect() { return { left: 0, width: 100 }; }
    set innerHTML(v) {}
  }
  global.document = { createElement: (t) => new Node(t), createElementNS: (_, t) => new Node(t) };
  const audios = [];
  global.Audio = class extends Node {
    constructor() { super("audio"); this.paused = true; this.currentTime = 0; this.duration = NaN; this.readyState = 0; audios.push(this); }
    play() { this.paused = false; (this.listeners.play || []).forEach((f) => f()); return Promise.resolve(); }
    pause() { this.paused = true; (this.listeners.pause || []).forEach((f) => f()); }
  };
  global.requestAnimationFrame = () => 1;
  return audios;
}

test("pause stops playback and the play button is not rebuilt while the state is unchanged", () => {
  const audios = fakeDom();
  const player = cards.buildAudioPlayer({ src: "blob:p", title: "x.webm", duration: 10, labels: { title: "x.webm", play: "Play", pause: "Pause", seek: "Seek", speed: "Speed" }, deps: { fetchBytes: async () => null, decode: async () => {}, probeDuration: async () => null } });
  const play = player.element.children.find((c) => c.tag === "button" && c.className === "ap-play");
  const click = () => play.listeners.click.forEach((f) => f());
  click();
  assert.equal(audios[0].paused, false);
  assert.equal(play.attrs["aria-label"], "Pause");
  const rebuilt = play.replaced;
  for (let i = 0; i < 5; i++) audios[0].listeners.timeupdate?.forEach((f) => f());  // frames while playing
  player.setDuration(10);
  assert.equal(play.replaced, rebuilt, "the icon must not be replaced on every frame: a click spanning frames would be lost");
  click();
  assert.equal(audios[0].paused, true);
  assert.equal(play.attrs["aria-label"], "Play");
  click();
  assert.equal(audios[0].paused, false, "play works again after a pause");
});

function player(extra = {}, shared = null) {
  const audios = shared || fakeDom();
  const labels = { title: "x.webm", play: "Play", pause: "Pause", seek: "Seek", speed: "Speed" };
  const built = cards.buildAudioPlayer({ src: "blob:q", title: "x.webm", duration: 10, labels, deps: { fetchBytes: async () => null, decode: async () => {}, probeDuration: async () => null }, ...extra });
  const part = (cls) => built.element.children.find((c) => c.className === cls);
  return { built, audios, part, fire: (node, type, event = {}) => node.listeners[type].forEach((f) => f(event)) };
}

test("speed cycles 1x, 1.5x, 2x and back, and reaches the audio element", () => {
  const { built, audios, part, fire } = player();
  const speed = part("ap-speed");
  assert.equal(speed.textContent, "1x");
  built.toggle();
  const seen = [];
  for (let i = 0; i < 4; i++) { fire(speed, "click"); seen.push(speed.textContent + "/" + audios[0].playbackRate); }
  assert.deepEqual(seen, ["1.5x/1.5", "2x/2", "1x/1", "1.5x/1.5"]);
  assert.equal(speed.attrs["aria-label"], "Speed: 1.5x");
});

test("seeking before the file is loaded is kept and applied on load; after, it moves the audio", () => {
  const { built, audios, part, fire } = player();
  built.seek(4);
  assert.equal(audios[0].currentTime, 0);  // not loaded yet: remembered
  audios[0].readyState = 1;
  fire(audios[0], "loadedmetadata");
  assert.equal(audios[0].currentTime, 4);
  built.seek(99);
  assert.equal(audios[0].currentTime, 10, "never past the end");
  built.seek(-3);
  assert.equal(audios[0].currentTime, 0);
  const wave = part("ap-wave");
  fire(wave, "keydown", { key: "ArrowRight", preventDefault() {} });
  assert.equal(audios[0].currentTime, 5);
  fire(wave, "keydown", { key: "End", preventDefault() {} });
  assert.equal(audios[0].currentTime, 10);
  fire(wave, "keydown", { key: "Home", preventDefault() {} });
  assert.equal(audios[0].currentTime, 0);
});

test("a click on the wave seeks to that fraction of the length", () => {
  const { audios, part, fire, built } = player();
  built.seek(0);
  audios[0].readyState = 1;
  fire(part("ap-wave"), "pointerdown", { clientX: 25, pointerId: 1 });
  assert.equal(audios[0].currentTime, 2.5);
});

test("the clock shows the length given, or the one in a voice note's name, before anything is read", () => {
  assert.equal(player().part("ap-time").textContent, "0:00 / 0:10");
  const voice = player({ title: "voice-42s.webm", voice: true, duration: null });
  assert.equal(voice.part("ap-time").textContent, "0:00 / 0:42");
  voice.built.setDuration(50);
  assert.equal(voice.part("ap-time").textContent, "0:00 / 0:50");
});

test("only one player plays at a time", () => {
  const first = player();
  const second = player({}, first.audios);
  first.built.toggle();
  second.built.toggle();
  assert.equal(first.audios[0].paused, true, "starting the second pauses the first");
  assert.equal(first.audios[1].paused, false);
  second.built.toggle();
  assert.equal(first.audios[1].paused, true);
});

test("the info cache key never holds a data URL and the cache is bounded", async () => {
  cards._clearCache();
  const big = "data:audio/webm;base64," + "A".repeat(2_000_000);
  assert.ok(cards.cacheKey(big).length < 40);
  assert.equal(cards.cacheKey("/api/x/media/a.webm"), "/api/x/media/a.webm");
  assert.notEqual(cards.cacheKey(big), cards.cacheKey(big + "B"));
  const deps = { fetchBytes: async () => null, decode: async () => {}, probeDuration: async () => 1 };
  for (let i = 0; i < 260; i++) await cards.audioInfo(`/m/${i}.webm`, deps);
  let probes = 0;
  await cards.audioInfo("/m/0.webm", { ...deps, probeDuration: async () => { probes++; return 1; } });
  assert.equal(probes, 1, "the oldest entries were evicted");
});

test("a sent audio card keeps the player wide enough for the waveform", () => {
  // 0.12.0 set min-width: 0 here and the wave shrank to 48px, so its 44 bars lost the small ones; the floor is 280px,
  // capped by the card itself so a phone does not overflow
  const css = require("node:fs").readFileSync(path.join(__dirname, "..", "..", "..", "src", "web", "static", "filepanel.css"), "utf8");
  const rule = css.split("\n").find((line) => line.startsWith(".attachment-audio.file-card > .audio-player"));
  assert.ok(rule, "rule missing");
  assert.match(rule, /min-width:\s*min\(280px,\s*100%\)/);
});

test("starting a second player stops every other one, even one whose card was redrawn", () => {
  const audios = fakeDom();
  const labels = { title: "x", play: "Play", pause: "Pause", seek: "Seek", speed: "Speed" };
  const deps = { fetchBytes: async () => null, decode: async () => {}, probeDuration: async () => null };
  const make = (src) => cards.buildAudioPlayer({ src, title: "x.webm", duration: 10, labels, deps });
  const a1 = make("blob:a"), a2 = make("blob:a"), b = make("blob:b");  // a2 is the redrawn copy of a1
  const click = (p) => p.element.children.find((c) => c.className === "ap-play").listeners.click.forEach((f) => f());
  click(a1); click(a2);
  assert.equal(audios.filter((x) => !x.paused).length, 1, "the first copy stopped when the second started");
  click(b);
  assert.equal(audios.filter((x) => !x.paused).length, 1, "only b sounds");
  cards.stopAllAudio();
  assert.equal(audios.filter((x) => !x.paused).length, 0, "stopAllAudio silences everything (recording starts)");
});

test("a card taken out of the page stops sounding", () => {
  const audios = fakeDom();
  const labels = { title: "x", play: "Play", pause: "Pause", seek: "Seek", speed: "Speed" };
  const p = cards.buildAudioPlayer({ src: "blob:z", title: "x.webm", duration: 10, labels, deps: { fetchBytes: async () => null, decode: async () => {}, probeDuration: async () => null } });
  p.element.isConnected = true;
  p.element.children.find((c) => c.className === "ap-play").listeners.click.forEach((f) => f());
  cards.stopDetachedAudio();
  assert.equal(audios[0].paused, false, "still on the page: keeps playing");
  p.element.isConnected = false;
  cards.stopDetachedAudio();
  assert.equal(audios[0].paused, true);
});

test("a click on the wave of a recording without a length lands where it was made", () => {
  const audios = fakeDom();
  const labels = { title: "x", play: "Play", pause: "Pause", seek: "Seek", speed: "Speed" };
  const p = cards.buildAudioPlayer({ src: "blob:r", title: "x.webm", duration: 10, labels, deps: { fetchBytes: async () => null, decode: async () => {}, probeDuration: async () => null } });
  const wave = p.element.children.find((c) => c.className === "ap-wave");
  wave.listeners.pointerdown.forEach((f) => f({ clientX: 50, pointerId: 1 }));  // half of a 100px wave, 10 s known: 5 s
  const media = audios[0];
  media.duration = Infinity; media.readyState = 1;
  media.listeners.loadedmetadata.forEach((f) => f());
  assert.equal(media.currentTime, 1e101, "the browser is asked to find the real end");
  media.currentTime = 12; media.duration = 12;  // what the browser does
  media.listeners.durationchange.forEach((f) => f());
  assert.equal(media.currentTime, 5, "then it goes to the clicked point");
});
