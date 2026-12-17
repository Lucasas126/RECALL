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

test("sizes and kinds", () => {
  assert.equal(cards.formatBytes(0), "");
  assert.equal(cards.formatBytes(900), "900 B");
  assert.equal(cards.formatBytes(2048), "2 KB");
  assert.equal(cards.formatBytes(3 * 1024 * 1024), "3.0 MB");
  assert.equal(cards.fileKind("a.PDF"), "pdf");
  assert.equal(cards.fileKind("x", "application/pdf"), "pdf");
  assert.equal(cards.fileKind("sales.csv"), "table");
  assert.equal(cards.fileKind("a.zip"), "archive");
  assert.equal(cards.fileKind("a.py"), "code");
  assert.equal(cards.fileKind("notes.md"), "text");
  assert.equal(cards.fileKind("README"), "file");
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

test("display order: pictures, video, audio, documents, data; largest first; stable; the list is not reordered", () => {
  const list = [
    { modality: "document", name: "small.pdf", size: 10 },
    { modality: "audio", name: "a.webm", size: 5 },
    { modality: "image", name: "small.png", size: 1 },
    { modality: "document", name: "big.pdf", size: 900 },
    { modality: "image", name: "big.png", size: 50 },
    { modality: "data", name: "d.csv" },
    { modality: "document", name: "same1.txt", size: 10 },
  ];
  const copy = JSON.stringify(list);
  assert.deepEqual(cards.displayOrder(list).map((i) => list[i].name), ["big.png", "small.png", "a.webm", "big.pdf", "small.pdf", "same1.txt", "d.csv"]);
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
