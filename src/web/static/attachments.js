// Attachment cards of the web UI: the audio player (play button, waveform, seek, duration, speed), the audio duration and
// waveform reader, the hover preview of a picture, and the small pure helpers (clock, sizes, file kinds). Loaded before
// app.js; it touches the page only when a card is built. Text comes in as arguments so app.js can translate it, and the
// decoding dependencies can be replaced so the Node tests run everything without a browser.
"use strict";

(function (root) {
  const BARS = 44;                          // waveform bars
  const SPEEDS = [1, 1.5, 2];
  const SEEK_STEP = 5;                      // seconds per arrow key
  const DECODE_MAX_BYTES = 12 * 1024 * 1024;  // a larger file is not decoded: no waveform, duration by seeking
  const SEEK_PROBE_MS = 4000;
  const MIN_BAR = 0.1;                      // the shortest waveform bar
  const panel = () => root.FilePanel || require("./filepanel.js");  // the file explorer's helpers (loaded before this file)

  // ------------------------------------------------------------------ pure helpers
  function formatClock(seconds) {
    if (!Number.isFinite(seconds) || seconds < 0) return "0:00";
    const total = Math.round(seconds);
    const h = Math.floor(total / 3600), m = Math.floor((total % 3600) / 60), s = total % 60;
    const pad = (n) => String(n).padStart(2, "0");
    return h ? `${h}:${pad(m)}:${pad(s)}` : `${m}:${pad(s)}`;
  }

  // The recorder names a voice note after its length (voice-42s.webm): that is a recording, and the name is only a hint
  // of its duration until the file is read.
  function voiceNoteSeconds(name) {
    const match = /^voice-(\d+)s\.[a-z0-9]+$/i.exec(String(name ?? ""));
    return match ? Number(match[1]) : null;
  }

  // The look of a file card, from the explorer's guess (FilePanel.guessKind): pdf, table, archive, code or text; "file" for a
  // name with no extension. The explorer's binary kind (archives, office files, media) shows the archive glyph, as it does there.
  const TABLE_EXT = /\.(xlsx?|ods|parquet|tsv)$/i;
  const GLYPH_OF_KIND = { pdf: "pdf", csv: "table", binary: "archive", code: "code", html: "code", text: "text", markdown: "text" };
  function fileKind(name, mime = "") {
    if (mime === "application/pdf") return "pdf";
    if (!/\.[^.]+$/.test(String(name ?? ""))) return "file";
    if (TABLE_EXT.test(name)) return "table";
    return GLYPH_OF_KIND[panel().guessKind(name)] || "file";
  }

  // `bars` heights between 0.08 and 1 from the samples of one channel: the largest absolute value of each slice, scaled so
  // the loudest slice is full height.
  function computePeaks(samples, bars = BARS) {
    const peaks = new Array(bars).fill(0);
    const size = samples.length / bars;
    if (!(size > 0)) return peaks.fill(MIN_BAR);
    for (let i = 0; i < bars; i++) {
      const from = Math.floor(i * size), to = Math.max(from + 1, Math.floor((i + 1) * size));
      let peak = 0;
      for (let j = from; j < to && j < samples.length; j++) peak = Math.max(peak, Math.abs(samples[j]));
      peaks[i] = peak;
    }
    const loudest = Math.max(...peaks);
    return peaks.map((p) => (loudest > 0 ? Math.max(MIN_BAR, Math.sqrt(p / loudest)) : MIN_BAR));
  }

  // The order cards are shown in: the order they were added or sent, oldest first (left, then down). Returns the indexes of
  // `attachments`; the list itself is never reordered.
  function displayOrder(attachments) {
    return attachments.map((a, i) => i);
  }

  // ------------------------------------------------------------------ duration and waveform
  // MediaRecorder files carry no duration in their header: a player shows 0:00 or Infinity. The length is read by decoding
  // the audio (which also gives the waveform), or, for a file too large to decode, by seeking far past the end. Cached by
  // source so a chat that draws the same file again does not read it twice.
  const infoCache = new Map();
  const CACHE_MAX = 200;
  // The cache key: the URL itself, or for a data URL (the composer, megabytes long) its length and a hash of evenly spaced
  // characters, so the cache never holds the file's text.
  function cacheKey(src) {
    if (!src.startsWith("data:")) return src;
    let hash = 2166136261;
    const step = Math.max(1, Math.floor(src.length / 4096));
    for (let i = 0; i < src.length; i += step) hash = Math.imul(hash ^ src.charCodeAt(i), 16777619) >>> 0;
    return `data:${src.length}:${hash}`;
  }

  function defaultDeps() {
    return {
      async fetchBytes(src, limit) {
        const response = await fetch(src);
        const declared = Number(response.headers.get("content-length"));
        if (declared > limit) return null;
        const bytes = await response.arrayBuffer();
        return bytes.byteLength > limit ? null : bytes;
      },
      async decode(bytes) {
        const Context = root.AudioContext || root.webkitAudioContext;
        const context = new Context();
        try { return await context.decodeAudioData(bytes); } finally { context.close?.(); }
      },
      probeDuration(src) {
        return new Promise((resolve) => {
          const media = new Audio();
          let done = false;
          const finish = (value) => { if (done) return; done = true; clearTimeout(timer); media.removeAttribute("src"); media.load(); resolve(value); };
          const timer = setTimeout(() => finish(null), SEEK_PROBE_MS);
          media.preload = "metadata";
          media.addEventListener("error", () => finish(null));
          media.addEventListener("durationchange", () => { if (Number.isFinite(media.duration) && media.duration > 0) finish(media.duration); });
          media.addEventListener("loadedmetadata", () => { if (!Number.isFinite(media.duration)) media.currentTime = 1e101; });
          media.src = src;
        });
      },
    };
  }

  // `{ duration, peaks }`; either is null when it could not be read. Never throws: an unreadable file simply has no length.
  function audioInfo(src, deps = defaultDeps()) {
    const key = cacheKey(src);
    if (!infoCache.has(key)) {
      if (infoCache.size >= CACHE_MAX) infoCache.delete(infoCache.keys().next().value);  // the oldest goes: the cache cannot grow with the page
      infoCache.set(key, (async () => {
        try {
          const bytes = await deps.fetchBytes(src, DECODE_MAX_BYTES);
          if (bytes) {
            const buffer = await deps.decode(bytes);
            return { duration: buffer.duration, peaks: computePeaks(buffer.getChannelData(0), BARS) };
          }
        } catch { /* not decodable here: fall through to the seek probe */ }
        try { return { duration: await deps.probeDuration(src), peaks: null }; } catch { return { duration: null, peaks: null }; }
      })());
    }
    return infoCache.get(key);
  }

  // ------------------------------------------------------------------ the player
  // Every player whose sound is running, not just the last: a card rebuilt by a redraw leaves its old one playing unseen, and
  // starting another must stop all of them. One sound at a time.
  const sounding = new Set();
  function stopAllAudio() { [...sounding].forEach((p) => p.pause()); }
  // a card removed from the page (a recording deleted from the composer) must not keep playing
  function stopDetachedAudio() { [...sounding].forEach((p) => { if (p.element.isConnected === false) p.pause(); }); }

  function svg(path) {
    const node = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    node.setAttribute("class", "icon"); node.setAttribute("viewBox", "0 0 24 24"); node.setAttribute("aria-hidden", "true");
    node.innerHTML = path;
    return node;
  }
  // the triangle's centre of mass sits on the middle of the button (its bounding box would look pushed to the right)
  const PLAY_PATH = '<path d="M8.7 5v14l10-7z"/>';
  const PAUSE_PATH = '<path d="M7.5 5h3.2v14H7.5zM13.3 5h3.2v14h-3.2z"/>';

  // labels: { play, pause, seek, speed, title }; title is the text under the wave (the name, or "Voice note"), `duration`
  // the length already known (measured while recording), `voice` whether to append the clock to the title.
  function buildAudioPlayer({ src, labels, title, voice = false, duration = null, deps = null }) {
    const hint = voice ? voiceNoteSeconds(title) : null;
    let length = duration ?? null;
    let wanted = 0, peaks = null, filled = -1, shownPlaying = null, speedIndex = 0, audio = null, pendingSeek = null, frame = 0, dragging = false;

    const root_ = document.createElement("div");
    root_.className = "audio-player";
    root_.setAttribute("role", "group");

    const play = document.createElement("button");
    play.type = "button"; play.className = "ap-play";
    const wave = document.createElement("div");
    wave.className = "ap-wave"; wave.tabIndex = 0;
    wave.setAttribute("role", "slider"); wave.setAttribute("aria-label", labels.seek); wave.setAttribute("aria-valuemin", "0");
    const bars = Array.from({ length: BARS }, () => document.createElement("i"));
    wave.append(...bars);
    const caption = document.createElement("span");
    caption.className = "ap-title";
    const time = document.createElement("span");
    time.className = "ap-time";
    const speed = document.createElement("button");
    speed.type = "button"; speed.className = "ap-speed";
    // one slim row; an uploaded file also shows its name above it (a voice note is already named by the recorder)
    root_.append(play, wave, time, speed);
    if (!voice) { root_.classList.add("named"); root_.prepend(caption); }

    const total = () => length ?? hint ?? (audio && Number.isFinite(audio.duration) ? audio.duration : null);
    const current = () => (audio ? audio.currentTime : pendingSeek ?? 0);
    const flat = Array.from({ length: BARS }, (_, i) => 0.25 + 0.2 * Math.abs(Math.sin(i * 0.9)));  // before the waveform is read
    function paintBars() {
      const heights = peaks || flat;
      bars.forEach((bar, i) => { bar.style.height = `${Math.round(heights[i] * 100)}%`; });
    }
    function paint() {
      const span = total();
      const at = current();
      const fraction = span ? Math.min(1, at / span) : 0;
      const on = Math.round(fraction * BARS);
      if (on !== filled) { bars.forEach((bar, i) => bar.classList.toggle("on", i < on)); filled = on; }
      time.textContent = `${formatClock(at)} / ${formatClock(span)}`;
      caption.textContent = title;
      wave.setAttribute("aria-valuemax", String(Math.round(span || 0)));
      wave.setAttribute("aria-valuenow", String(Math.round(at)));
      wave.setAttribute("aria-valuetext", `${formatClock(at)} / ${formatClock(span)}`);
      root_.setAttribute("aria-label", voice ? `${labels.title} ${formatClock(span)}` : title);
      root_.title = voice ? labels.title : title;
      const isPlaying = !!audio && !audio.paused;
      // Rebuilt only when the state changes: replacing the icon on every frame while playing swallowed a click that lasts
      // longer than one frame (the node under the pointer was gone before the button was released), so pause did nothing.
      if (shownPlaying !== isPlaying) {
        shownPlaying = isPlaying;
        play.setAttribute("aria-label", isPlaying ? labels.pause : labels.play);
        play.replaceChildren(svg(isPlaying ? PAUSE_PATH : PLAY_PATH));
      }
      const speedText = `${SPEEDS[speedIndex]}x`;
      if (speed.textContent !== speedText) {
        speed.textContent = speedText;
        speed.setAttribute("aria-label", `${labels.speed}: ${speedText}`);
      }
    }
    function tick() { paint(); frame = audio && !audio.paused ? requestAnimationFrame(tick) : 0; }

    let resolving = false;  // asking the browser for the real length of a recording
    const resolvingNow = () => resolving;
    function ensureAudio() {
      if (audio) return audio;
      audio = new Audio();
      audio.preload = "metadata";
      audio.src = src;
      audio.playbackRate = SPEEDS[speedIndex];
      // A recording has no length in its header (duration Infinity) and the browser treats it as unseekable: setting
      // currentTime snaps back to 0, so a click on the wave did nothing. Seeking far past the end makes it work out the real
      // length; once it is known, the wanted position is applied.
      const applySeek = () => {
        if (pendingSeek !== null) { audio.currentTime = pendingSeek; pendingSeek = null; }
        if (length === null && Number.isFinite(audio.duration)) { length = audio.duration; }
        paint();
      };
      audio.addEventListener("loadedmetadata", () => {
        if (audio.duration !== Infinity) { applySeek(); return; }
        resolving = true;
        wanted = pendingSeek ?? 0; pendingSeek = null;
        audio.currentTime = 1e101;
      });
      audio.addEventListener("durationchange", () => {
        if (!resolving || !Number.isFinite(audio.duration)) return;
        resolving = false;
        pendingSeek = wanted;
        applySeek();
      });
      audio.addEventListener("play", () => { [...sounding].forEach((other) => { if (other !== api) other.pause(); }); sounding.add(api); tick(); });
      audio.addEventListener("pause", () => { sounding.delete(api); paint(); });
      audio.addEventListener("ended", () => { sounding.delete(api); audio.currentTime = 0; paint(); });
      audio.addEventListener("timeupdate", () => { if (audio.paused) paint(); });
      audio.addEventListener("error", () => { time.textContent = "!"; });
      return audio;
    }
    function seekTo(seconds) {
      const span = total();
      const at = Math.max(0, span ? Math.min(span, seconds) : seconds);
      if (audio && audio.readyState >= 1 && audio.duration !== Infinity && !resolvingNow()) audio.currentTime = at; else { pendingSeek = at; wanted = at; ensureAudio(); }
      paint();
    }
    const api = {
      element: root_,
      pause() { audio?.pause(); },
      toggle() {
        const media = ensureAudio();
        if (media.paused) media.play().catch(() => paint()); else media.pause();
      },
      seek: seekTo,
      setDuration(seconds) { if (Number.isFinite(seconds) && seconds > 0) { length = seconds; paint(); } },
      setPeaks(values) { peaks = values; paintBars(); },
    };

    play.addEventListener("click", () => api.toggle());
    speed.addEventListener("click", () => {
      speedIndex = (speedIndex + 1) % SPEEDS.length;
      if (audio) audio.playbackRate = SPEEDS[speedIndex];
      paint();
    });
    const fromPointer = (event) => {
      const box = wave.getBoundingClientRect();
      return Math.min(1, Math.max(0, (event.clientX - box.left) / (box.width || 1))) * (total() || 0);
    };
    wave.addEventListener("pointerdown", (event) => {
      dragging = true; wave.setPointerCapture?.(event.pointerId); seekTo(fromPointer(event));
    });
    wave.addEventListener("pointermove", (event) => { if (dragging) seekTo(fromPointer(event)); });
    const release = (event) => { dragging = false; wave.releasePointerCapture?.(event.pointerId); };
    wave.addEventListener("pointerup", release);
    wave.addEventListener("pointercancel", release);
    wave.addEventListener("keydown", (event) => {
      if (event.key === "ArrowRight") seekTo(current() + SEEK_STEP);
      else if (event.key === "ArrowLeft") seekTo(current() - SEEK_STEP);
      else if (event.key === "Home") seekTo(0);
      else if (event.key === "End") seekTo(total() || 0);
      else if (event.key === " " || event.key === "Enter") api.toggle();
      else return;
      event.preventDefault();
    });

    paintBars();
    paint();
    // Read the length and the waveform when the card comes near the screen, not for every card of a long chat at once.
    const load = () => {
      audioInfo(src, deps || undefined).then((info) => {
        if (length === null && info.duration) { length = info.duration; }
        if (length !== null && info.duration && duration === null) length = info.duration;
        if (info.peaks) api.setPeaks(info.peaks);
        paint();
      });
    };
    if (typeof IntersectionObserver === "function") {
      const watcher = new IntersectionObserver((entries) => {
        if (entries.some((entry) => entry.isIntersecting)) { watcher.disconnect(); load(); }
      }, { rootMargin: "200px" });
      watcher.observe(root_);
    } else load();
    return api;
  }

  // ------------------------------------------------------------------ picture preview
  // A larger picture beside the thumbnail while the pointer rests on it (or it has the keyboard focus). One floating box for
  // the whole page, so a scrolling row of cards cannot clip it.
  let preview = null;
  function showPreview(anchor, src, name) {
    if (!preview) {
      preview = document.createElement("div");
      preview.className = "image-preview";
      preview.setAttribute("role", "tooltip");
      preview.append(document.createElement("img"));
      document.body.append(preview);
    }
    const img = preview.firstChild;
    img.src = src; img.alt = name || "";
    preview.hidden = false;
    const box = anchor.getBoundingClientRect();
    const width = Math.min(320, window.innerWidth - 16);
    preview.style.maxWidth = `${width}px`;
    const left = Math.min(Math.max(8, box.left), window.innerWidth - width - 8);
    preview.style.left = `${left}px`;
    const room = box.top;  // above the thumbnail: the composer sits at the bottom of the page
    preview.style.top = room > 200 ? "" : `${box.bottom + 8}px`;
    preview.style.bottom = room > 200 ? `${window.innerHeight - box.top + 8}px` : "";
  }
  function hidePreview() { if (preview) preview.hidden = true; }
  function attachPreview(anchor, src, name) {
    anchor.addEventListener("pointerenter", (event) => { if (event.pointerType !== "touch") showPreview(anchor, src, name); });
    anchor.addEventListener("pointerleave", hidePreview);
    anchor.addEventListener("focus", () => { if (anchor.matches(":focus-visible")) showPreview(anchor, src, name); });   // a tap focuses too (and the viewer gives the focus back on closing): only the keyboard shows it
    anchor.addEventListener("blur", hidePreview);
    anchor.addEventListener("click", hidePreview);
  }

  const api = { BARS, SPEEDS, formatClock, voiceNoteSeconds, fileKind, computePeaks, displayOrder, stopAllAudio, stopDetachedAudio, audioInfo, buildAudioPlayer, attachPreview, cacheKey, _clearCache: () => infoCache.clear() };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.AttachmentCards = api;
})(typeof globalThis !== "undefined" ? globalThis : this);
