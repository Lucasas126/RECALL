// Reusable viewer for the diff of ONE file (the answer of GET /api/files/git/diff). prepare() turns the answer into a plain model
// (rows, notices, a state for answers without lines); createDiffViewer() draws that model as a unified view in bounded chunks and
// can be cancelled or destroyed. Every text goes in with textContent or setAttribute, never as markup. Gaps are drawn only where
// the hunks skip lines and are plain text: nothing here can show lines the answer did not carry. The caller passes its element
// and translation helpers (and, in tests, a scheduler); the module holds no global state.
"use strict";

(function (root) {
  const KINDS = { context: "ctx", added: "add", deleted: "del" };
  const SIGN = { context: "", added: "+", deleted: "\u2212" };
  const DEFAULT_CHUNK = 400;
  const INTRALINE_MAX_CHARS = 400;   // a longer line (either side) is not compared
  const INTRALINE_MAX_TOKENS = 200;  // words, symbols and single spaces of one side
  const EMPHASIS_MAX_SPANS = 30000;  // emphasis spans of a whole file, both sides counted; past it pairs are drawn without emphasis
  const INTRALINE_MAX_CELLS = 6000;  // size of the table of what is left once the common start and end are cut off
  const SPLIT_MIN_WIDTH = 640;   // of the PANEL that holds the viewer, not of the window

  const HIGHLIGHT_MAX_CHARS = 200000;   // per hunk and side: a longer text is drawn plain
  // Only languages of the bundled highlight.js build; anything else is drawn plain.
  const LANGUAGES = { py: "python", js: "javascript", mjs: "javascript", cjs: "javascript", jsx: "javascript", ts: "typescript", tsx: "typescript",
    json: "json", jsonl: "json", sh: "bash", bash: "bash", zsh: "bash", yml: "yaml", yaml: "yaml", html: "xml", htm: "xml", xml: "xml", svg: "xml",
    css: "css", sql: "sql", md: "markdown", diff: "diff", patch: "diff", toml: "ini", ini: "ini", cfg: "ini", conf: "ini" };
  function languageOf(file) {
    const name = String(file ?? "").split("/").pop().toLowerCase();
    if (name === "dockerfile") return "dockerfile";
    const dot = name.lastIndexOf(".");
    return dot > 0 || (dot === 0 && name.length > 1) ? LANGUAGES[name.slice(dot + 1)] || null : null;
  }

  // ---- syntax highlighting ----
  // highlight.js returns a string of markup. It is never put in the page: this reads it with a strict reader that accepts only
  // <span class="..."> with plain class names, </span>, the five entities highlight.js writes and text, and gives back runs of
  // text with the classes they sit in. Anything else, or text that is not exactly the input, means "no highlighting".
  const TOKEN = /<span class="([\w -]+)">|<\/span>|&(amp|lt|gt|quot|#x27);|[^<&]+/y;
  const ENTITY = { amp: "&", lt: "<", gt: ">", quot: '"', "#x27": "'" };
  function parseMarkup(html) {
    const out = [], stack = [];
    TOKEN.lastIndex = 0;
    while (TOKEN.lastIndex < html.length) {
      const at = TOKEN.lastIndex, m = TOKEN.exec(html);
      if (!m || m.index !== at) return null;
      if (m[1] !== undefined) { if (m[1].split(" ").some((c) => !/^[\w-]+$/.test(c))) return null; stack.push(m[1]); }
      else if (m[0] === "</span>") { if (!stack.length) return null; stack.pop(); }
      else out.push({ text: m[2] ? ENTITY[m[2]] : m[0], stack: stack.slice() });
    }
    return stack.length ? null : out;
  }

  // The lines of one side of a hunk as runs [{text, stack}] per line, or null (no language, too long, highlight.js failed or its
  // answer does not match the text). The lines are highlighted together, so a comment or string that spans lines stays whole.
  function highlightLines(hljs, language, lines) {
    if (!hljs || !language || !lines.length || typeof hljs.highlight !== "function") return null;
    const text = lines.join("\n");
    if (text.length > HIGHLIGHT_MAX_CHARS) return null;
    let html;
    try {
      if (typeof hljs.getLanguage === "function" && !hljs.getLanguage(language)) return null;
      html = hljs.highlight(text, { language, ignoreIllegals: true }).value;
    } catch (e) { return null; }
    const runs = typeof html === "string" ? parseMarkup(html) : null;
    if (!runs || runs.map((r) => r.text).join("") !== text) return null;
    const out = [[]];
    for (const r of runs) {
      const parts = r.text.split("\n");
      parts.forEach((part, i) => {
        if (i) out.push([]);
        if (part) out[out.length - 1].push({ text: part, stack: r.stack });
      });
    }
    return out.length === lines.length ? out : null;
  }

  // The part of the runs of a line between two character offsets, as pieces [{text, stack}].
  function sliceRuns(runs, from, to) {
    const out = [];
    let pos = 0;
    for (const r of runs) {
      const a = Math.max(from, pos), b = Math.min(to, pos + r.text.length);
      if (a < b) out.push({ text: r.text.slice(a - pos, b - pos), stack: r.stack });
      pos += r.text.length;
    }
    return out;
  }

  const bad = (what) => { throw new Error(`invalid diff: ${what}`); };
  const isNo = (v) => v === null || (Number.isInteger(v) && v >= 0);

  // The model of one answer. State is "lines" or the reason there are none to show.
  function prepare(answer) {
    if (!answer || typeof answer !== "object") bad("the answer is not an object");
    const diff = answer.diff;
    if (diff != null && (typeof diff !== "object" || !Array.isArray(diff.hunks))) bad("diff hunks must be an array");
    const oldMode = answer.old_mode || null, newMode = answer.new_mode || null;
    const modeChanged = Boolean(oldMode && newMode && oldMode !== newMode);
    const renamed = answer.change === "R" && Boolean(answer.old_path);
    const model = { state: "lines", rows: [], notices: [], digits: 1, lines: 0, additions: diff?.additions ?? null, deletions: diff?.deletions ?? null,
      oldPath: renamed ? answer.old_path : null, oldMode, newMode, blocks: 0 };
    const notices = () => {
      if (renamed) model.notices.push({ kind: "rename", oldPath: answer.old_path });
      if (modeChanged) model.notices.push({ kind: "mode", from: oldMode, to: newMode });
    };
    if (!answer.changed || diff == null) { model.state = "unchanged"; return model; }
    if (diff.binary) { model.state = "binary"; return model; }
    if (diff.submodule) { model.state = "submodule"; return model; }
    if (!diff.hunks.length) {
      if (renamed) { model.state = "rename"; if (modeChanged) model.notices.push({ kind: "mode", from: oldMode, to: newMode }); }
      else model.state = modeChanged ? "mode" : (answer.change === "A" || answer.change === "D") ? "empty" : "nocontent";
      return model;
    }
    notices();
    let prevEnd = 0, digits = 1;
    model.hunks = [];
    for (const h of diff.hunks) {
      if (!Number.isInteger(h.old_start) || !Number.isInteger(h.old_count) || !Array.isArray(h.lines)) bad("hunk");
      // an empty old side (count 0) is positioned AFTER old_start; otherwise old_start is the first old line
      const first = h.old_count === 0 ? h.old_start + 1 : h.old_start;
      const hidden = first - prevEnd - 1;
      if (hidden < 0) bad("hunks overlap");
      if (hidden > 0) model.rows.push({ type: "gap", hidden, section: h.section || "" });
      prevEnd = h.old_count === 0 ? h.old_start : h.old_start + h.old_count - 1;
      const side = { old: [], new: [], runs: null };   // the text of each side of the hunk, highlighted together on demand
      model.hunks.push(side);
      for (const l of h.lines) {
        if (!(l.kind in KINDS) || typeof l.text !== "string" || !isNo(l.old_no) || !isNo(l.new_no)) bad("line");
        digits = Math.max(digits, String(l.old_no ?? 0).length, String(l.new_no ?? 0).length);
        const row = { type: "line", kind: l.kind, text: l.text, oldNo: l.old_no, newNo: l.new_no, noEol: l.ending === "none", side, at: 0 };
        if (l.kind === "deleted") { row.at = side.old.length; side.old.push(l.text); }
        else if (l.kind === "added") { row.at = side.new.length; side.new.push(l.text); }
        else { row.at = side.new.length; side.old.push(l.text); side.new.push(l.text); }
        model.rows.push(row);
        model.lines++;
      }
    }
    model.digits = digits;
    model.language = languageOf(answer.file);
    pairRuns(model.rows);
    model.blocks = numberBlocks(model.rows);
    return model;
  }

  // Split rows: a run of deletions followed by a run of additions is paired line by line, the longer run leaves blanks on the other
  // side; a context line sits on both sides. Never pairs across a context line, a gap or a hunk (gaps and hunks end a run).
  function splitRows(rows) {
    const out = [];
    let dels = [], adds = [];
    const side = (r) => (r ? { kind: r.kind, text: r.text, no: r.kind === "added" ? r.newNo : r.oldNo, noEol: r.noEol, src: r } : null);
    const flush = () => {
      for (let i = 0; i < Math.max(dels.length, adds.length); i++) out.push({ type: "pair", left: side(dels[i]), right: side(adds[i]) });
      dels = []; adds = [];
    };
    for (const r of rows) {
      if (r.type === "gap") { flush(); out.push(r); continue; }
      if (r.kind === "deleted") { if (adds.length) flush(); dels.push(r); continue; }
      if (r.kind === "added") { adds.push(r); continue; }
      flush();
      out.push({ type: "pair", left: side(r), right: { ...side(r), no: r.newNo } });
    }
    flush();
    return out;
  }

  // ---- intraline emphasis ----
  // Tokens: a run of letters, marks, digits and underscore is one word; every other character (each space too) is one token, so an
  // indentation change shows as exactly the characters that differ. Iterating by code point keeps surrogate pairs whole.
  const WORD = /^[\p{L}\p{M}\p{N}_]$/u;
  function tokens(text) {
    const out = [];
    let word = "";
    for (const ch of text) {
      if (WORD.test(ch)) { word += ch; continue; }
      if (word) { out.push(word); word = ""; }
      out.push(ch);
    }
    if (word) out.push(word);
    return out;
  }
  const isSpace = (tok) => /^\s$/u.test(tok);
  const segments = (toks, changedAt) => {
    const out = [];
    toks.forEach((tok, i) => {
      const flag = changedAt[i];
      if (out.length && out[out.length - 1].changed === flag) out[out.length - 1].text += tok;
      else out.push({ text: tok, changed: flag });
    });
    return out;
  };

  // The old and the new text as segments {text, changed}, or null when there is nothing worth showing: equal, too long,
  // too different, or one side empty. Every character stays in exactly one segment.
  function intraline(oldText, newText) {
    if (oldText === newText || !oldText || !newText) return null;
    if (oldText.length > INTRALINE_MAX_CHARS || newText.length > INTRALINE_MAX_CHARS) return null;
    const a = tokens(oldText), b = tokens(newText);
    if (a.length > INTRALINE_MAX_TOKENS || b.length > INTRALINE_MAX_TOKENS) return null;
    let head = 0;
    while (head < a.length && head < b.length && a[head] === b[head]) head++;
    let tail = 0;
    while (tail < a.length - head && tail < b.length - head && a[a.length - 1 - tail] === b[b.length - 1 - tail]) tail++;
    const am = a.slice(head, a.length - tail), bm = b.slice(head, b.length - tail);
    if ((am.length + 1) * (bm.length + 1) > INTRALINE_MAX_CELLS) return null;
    const w = bm.length + 1, lcs = new Uint16Array((am.length + 1) * w);
    for (let i = am.length - 1; i >= 0; i--) for (let j = bm.length - 1; j >= 0; j--) {
      lcs[i * w + j] = am[i] === bm[j] ? lcs[(i + 1) * w + j + 1] + 1 : Math.max(lcs[(i + 1) * w + j], lcs[i * w + j + 1]);
    }
    const ca = a.map(() => false), cb = b.map(() => false);
    let i = 0, j = 0, kept = 0;
    while (i < am.length && j < bm.length) {
      if (am[i] === bm[j]) { if (!isSpace(am[i])) kept += am[i].length; i++; j++; }
      else if (lcs[(i + 1) * w + j] >= lcs[i * w + j + 1]) { ca[head + i] = true; i++; }
      else { cb[head + j] = true; j++; }
    }
    for (; i < am.length; i++) ca[head + i] = true;
    for (; j < bm.length; j++) cb[head + j] = true;
    for (let k = 0; k < head; k++) if (!isSpace(a[k])) kept += a[k].length;
    for (let k = 0; k < tail; k++) if (!isSpace(a[a.length - 1 - k])) kept += a[a.length - 1 - k].length;
    const size = (t) => t.reduce((n, x) => n + (isSpace(x) ? 0 : x.length), 0);
    if (kept < 0.3 * Math.max(size(a), size(b), 1)) return null;   // mostly different: the whole line is the change
    return { old: segments(a, ca), new: segments(b, cb) };
  }

  // A block is a run of added and deleted lines with no context line or gap inside; rows get its number in `block`.
  function numberBlocks(rows) {
    let n = 0, open = false;
    for (const r of rows) {
      if (r.type === "gap" || r.kind === "context") { open = false; continue; }
      if (!open) { n++; open = true; }
      r.block = n - 1;
    }
    return n;
  }

  // Pairs, inside one run of deleted lines followed by added lines, the i-th deleted with the i-th added (as the split view does).
  function pairRuns(rows) {
    let dels = [], adds = [];
    const flush = () => {
      for (let i = 0; i < Math.min(dels.length, adds.length); i++) { dels[i].mate = adds[i]; adds[i].mate = dels[i]; }
      dels = []; adds = [];
    };
    for (const r of rows) {
      if (r.type === "gap") flush();
      else if (r.kind === "deleted") { if (adds.length) flush(); dels.push(r); }
      else if (r.kind === "added") adds.push(r);
      else flush();
    }
    flush();
  }

  const visible = (text) => text.replace(/\r/g, "\u240d");   // a CR that is part of the line shows as a symbol

  function createDiffViewer({ el, t, schedule, cancel, chunk = DEFAULT_CHUNK, ResizeObserver: RO = globalThis.ResizeObserver, hljs = globalThis.hljs, onNavigate, onChange }) {
    if (typeof el !== "function" || typeof t !== "function") throw new Error("createDiffViewer needs el and t");
    const later = schedule || ((fn) => setTimeout(fn, 0));
    const unlater = cancel || ((id) => clearTimeout(id));
    const rootEl = el("div", "dv");
    rootEl.setAttribute("role", "region");
    rootEl.setAttribute("tabindex", "0");
    rootEl.setAttribute("aria-label", t("File diff"));
    const state = { status: "idle", drawn: 0, total: 0, block: -1, blocks: 0, blocksDrawn: 0, emphasisLimited: false };
    const posEl = el("div", "dv-pos");   // read out by screen readers; the caller can show the same text from onNavigate
    posEl.setAttribute("role", "status");
    posEl.setAttribute("aria-live", "polite");
    let nav = { cells: new Map(), spans: 0, limited: false }, keep = null;   // the cells of each block drawn so far; the scroll to put back after a redraw
    let token = 0, pending = null, run = null, current = null, panelWidth = null, wanted = "unified", observer = null;
    state.layout = "unified";
    state.wanted = "unified";
    state.wrap = false;
    state.splitAvailable = false;   // the panel is wide enough for the before / after view (what the caller may offer)
    let userWrap = null;   // null: follow the layout drawn (split wraps, unified does not); true/false: the caller chose
    const announce = () => { if (onChange && state.status !== "destroyed") onChange(state); };
    const applyWrap = () => { state.wrap = userWrap ?? state.layout === "split"; mark("dv-wrap", state.wrap); announce(); };
    const effective = () => (wanted === "split" && panelWidth != null && panelWidth >= SPLIT_MIN_WIDTH ? "split" : "unified");
    const mark = (cls, on) => {
      const has = rootEl.className.split(" ").includes(cls);
      if (on && !has) rootEl.className = `${rootEl.className} ${cls}`;
      else if (!on && has) rootEl.className = rootEl.className.split(" ").filter((c) => c !== cls).join(" ");
    };

    // Activation is separate from the life of a run: a viewer that is not active (its tab is hidden) keeps the run, its progress and
    // its DOM, but queues no drawing. `wake` numbers the queued step, so a callback of an earlier queueing can never draw again.
    let active = true, wake = 0, saved = null;
    state.active = true;
    const queue = () => { const w = ++wake; const mine = run.mine; pending = later(() => step(mine, w)); };
    const stop = () => { token++; wake++; if (pending != null) { unlater(pending); pending = null; } run = null; };
    const gapText = (r) => {
      const base = t(r.hidden === 1 ? "1 unchanged line" : "{n} unchanged lines", { n: r.hidden });
      return r.section ? `${base} \u00b7 ${r.section}` : base;
    };
    const noticeText = (n) => (n.kind === "rename" ? t("Renamed from {old}", { old: n.oldPath }) : t("Mode changed from {from} to {to}", { from: n.from, to: n.to }));
    const stateText = (m) => ({
      unchanged: () => t("No changes"),
      binary: () => t("Binary file: no text diff"),
      submodule: () => t("Submodule: no text diff"),
      rename: () => t("Renamed from {old} without content changes", { old: m.oldPath }),
      mode: () => t("Mode changed from {from} to {to}", { from: m.oldMode, to: m.newMode }),
      empty: () => t("The file is empty"),
      nocontent: () => t("No content changes"),
    })[m.state]();

    // `again` ({ block, top, left }): a reload of the same diff keeps the reader's position as the content is drawn again.
    function show(answer, again = null) {
      if (state.status === "destroyed") throw new Error("the diff viewer is destroyed");
      const m = prepare(answer);   // before stopping: an invalid answer must not interrupt the render in progress
      return start(m, again ? { block: again.block ?? -1, top: again.top || 0, left: again.left || 0, set: null } : null);
    }

    function start(m, again = null) {
      stop();
      current = m;
      nav = { cells: new Map(), spans: 0, limited: false };
      keep = again;
      state.emphasisLimited = false;
      state.block = again && again.block < m.blocks ? again.block : -1;
      state.blocks = m.blocks;
      state.blocksDrawn = 0;
      posEl.textContent = state.block >= 0 ? position() : "";
      if (!again) { rootEl.scrollTop = 0; rootEl.scrollLeft = 0; }
      state.layout = effective();
      mark("dv-split", state.layout === "split");
      applyWrap();
      const kids = m.notices.map((n) => el("div", "dv-notice", noticeText(n)));
      rootEl.style.setProperty("--dv-digits", String(m.digits));
      if (m.state !== "lines") {
        const s = el("div", "dv-state", stateText(m));
        s.setAttribute("role", "status");
        rootEl.replaceChildren(...kids, s);
        Object.assign(state, { status: "done", drawn: 0, total: 0 });
        return m;
      }
      const body = el("div", "dv-body");   // one grid per chunk inside it: the body gives every grid the same width
      const status = el("div", "dv-status");
      status.setAttribute("role", "status");
      rootEl.replaceChildren(...kids, posEl, body, status);
      const mine = ++token;
      run = { mine, m, body, status, at: 0, rows: state.layout === "split" ? splitRows(m.rows) : m.rows };
      Object.assign(state, { status: "drawing", drawn: 0, total: m.lines });
      status.textContent = t("Showing {n} of {total} lines…", { n: 0, total: m.lines });
      if (active) queue();   // inactive: the run waits for setActive(true)
      return m;
    }

    // The highlighted runs of a row, or null: each side of a hunk is highlighted once, the first time one of its lines is drawn.
    function runsOf(r) {
      if (!r.side || !current || !current.language) return null;
      const side = r.side;
      if (!side.runs) side.runs = { old: highlightLines(hljs, current.language, side.old), new: highlightLines(hljs, current.language, side.new) };
      const lines = r.kind === "deleted" ? side.runs.old : side.runs.new;
      return lines ? lines[r.at] : null;
    }

    // Puts pieces [{text, stack}] into `into` as nested spans that carry only the class names of highlight.js and text nodes.
    function appendPieces(into, pieces) {
      const open = [{ cls: "", node: into }];
      for (const p of pieces) {
        let k = 1;
        while (k < open.length && k <= p.stack.length && open[k].cls === p.stack[k - 1]) k++;
        open.length = k;
        for (; k <= p.stack.length; k++) {
          const node = el("span", p.stack[k - 1]);
          open[k - 1].node.append(node);
          open.push({ cls: p.stack[k - 1], node });
        }
        open[open.length - 1].node.append(visible(p.text));
      }
    }

    // The code cell of one line: plain text, or text nodes and small spans when it has a mate whose text differs inside the line
    // or the file has a language. The text is the same in every case.
    function codeCell(cls, r) {
      const cell = el("span", cls);
      const runs = runsOf(r);
      if (r.mate && r.pair === undefined) {   // computed once for the pair, read by both sides
        const deleted = r.kind === "deleted";
        const got = intraline(deleted ? r.text : r.mate.text, deleted ? r.mate.text : r.text);
        r.pair = got ? (deleted ? got.old : got.new) : null;
        r.mate.pair = got ? (deleted ? got.new : got.old) : null;
      }
      const segs = r.mate && r.pair ? budgeted(r) : null;
      if (!runs && !segs) { cell.textContent = visible(r.text); return cell; }
      if (!segs) { appendPieces(cell, runs); return cell; }
      let at = 0;
      for (const seg of segs) {
        const end = at + seg.text.length;
        if (!runs) cell.append(seg.changed ? el("span", "dv-ch", visible(seg.text)) : visible(seg.text));
        else if (seg.changed) { const mark = el("span", "dv-ch"); appendPieces(mark, sliceRuns(runs, at, end)); cell.append(mark); }
        else appendPieces(cell, sliceRuns(runs, at, end));
        at = end;
      }
      return cell;
    }

    const addClass = (node, cls) => { node.className = `${node.className} ${cls}`; };
    const removeClass = (node, cls) => { node.className = node.className.split(" ").filter((c) => c !== cls).join(" "); };
    // The emphasis budget of this drawing: a pair is decided once, by whichever side is drawn first, and pairs are met in document
    // order in both layouts. A pair that would pass the cap is left plain, and so is every pair after it.
    function budgeted(r) {
      if (r.budget !== nav) {
        const cost = r.pair.filter((x) => x.changed).length + r.mate.pair.filter((x) => x.changed).length;
        const fits = !nav.limited && nav.spans + cost <= EMPHASIS_MAX_SPANS;
        if (fits) nav.spans += cost; else limit();
        r.budget = r.mate.budget = nav;
        r.shown = r.mate.shown = fits;
      }
      return r.shown ? r.pair : null;
    }
    function limit() {
      if (nav.limited) return;
      nav.limited = true;
      state.emphasisLimited = true;
      rootEl.insertBefore(el("div", "dv-notice", t("Partial highlighting to improve performance. All changes are shown.")), posEl);
    }

    // Remembers the cells of a changed line under its block, and marks them when the block is the current one.
    function register(r, cells) {
      if (r.block === undefined) return;
      state.blocksDrawn = Math.max(state.blocksDrawn, r.block + 1);
      if (!nav.cells.has(r.block)) nav.cells.set(r.block, []);
      nav.cells.get(r.block).push(...cells);
      if (r.block === state.block) for (const c of cells) addClass(c, "dv-cur");
    }

    function drawLine(grid, r) {
      const c = KINDS[r.kind];
      const cells = [el("span", `dv-n dv-n1 dv-${c}`, r.oldNo == null ? "" : String(r.oldNo)), el("span", `dv-n dv-n2 dv-${c}`, r.newNo == null ? "" : String(r.newNo)),
        el("span", `dv-sg dv-${c}`, SIGN[r.kind]), codeCell(`dv-code dv-${c}`, r)];
      grid.append(...cells);
      register(r, cells);
      if (r.noEol) grid.append(el("div", "dv-eol", t("No newline at end of file")));
      return 1;
    }

    // One row of the split view: number, sign and text of the old side, then of the new side; an empty side is blank and marked none.
    function drawPair(grid, r) {
      const cells = (s, right) => {
        const c = s ? KINDS[s.kind] : "none";
        return [el("span", `dv-n ${right ? "dv-nr" : "dv-nl"} dv-${c}`, s && s.no != null ? String(s.no) : ""), el("span", `dv-sg dv-${c}`, s ? SIGN[s.kind] : ""),
          s ? codeCell(`dv-code dv-${c}`, s.src) : el("span", `dv-code dv-${c}`)];
      };
      const left = cells(r.left, false), right = cells(r.right, true);
      grid.append(...left, ...right);
      if (r.left) register(r.left.src, left);
      if (r.right) register(r.right.src, right);
      if (r.left && r.left.noEol) grid.append(el("div", "dv-eol dv-eol-l", t("No newline at end of file")));
      if (r.right && r.right.noEol) grid.append(el("div", "dv-eol dv-eol-r", t("No newline at end of file")));
      return (r.left ? 1 : 0) + (r.right && r.right.kind !== "context" ? 1 : 0) || 1;
    }

    function step(mine, w) {
      if (mine !== token || !run || w !== wake || !active) return;   // a stale callback of a cancelled, replaced or paused run draws nothing
      pending = null;
      const { m, body, status } = run;
      const grid = el("div", "dv-grid");
      body.append(grid);
      let lines = 0;
      const rows = run.rows, split = state.layout === "split";
      while (run.at < rows.length && lines < chunk) {
        const r = rows[run.at++];
        if (r.type === "gap") { grid.append(el("div", "dv-gap", gapText(r))); continue; }
        const n = split ? drawPair(grid, r) : drawLine(grid, r);
        lines += n;
        state.drawn += n;
      }
      restoreScroll(run.at >= rows.length);
      if (run.at < rows.length) {
        status.textContent = t("Showing {n} of {total} lines…", { n: state.drawn, total: state.total });
        queue();
        return;
      }
      state.status = "done";
      status.remove();
      run = null;
    }

    // After a redraw the reader's scroll is put back as the content grows, until the reader scrolls on their own or the drawing ends.
    function restoreScroll(last) {
      if (!keep) return;
      if (keep.set && (rootEl.scrollTop !== keep.set[0] || rootEl.scrollLeft !== keep.set[1])) { keep = null; return; }
      rootEl.scrollTop = keep.top; rootEl.scrollLeft = keep.left;
      keep.set = [rootEl.scrollTop, rootEl.scrollLeft];
      if (last) keep = null;
    }

    function positionText(n) { return t("Change {n} of {total}", { n, total: state.blocks }); }
    function position() { return state.block < 0 ? "" : positionText(state.block + 1); }

    function goTo(block) {
      if (block === state.block) return false;
      keep = null;
      for (const c of nav.cells.get(state.block) || []) removeClass(c, "dv-cur");
      state.block = block;
      const cells = nav.cells.get(block) || [];
      for (const c of cells) addClass(c, "dv-cur");
      const first = cells[0];
      if (first) {
        const top = first.getBoundingClientRect().top - rootEl.getBoundingClientRect().top + rootEl.scrollTop;
        rootEl.scrollTop = Math.max(0, top - rootEl.clientHeight / 3);
        rootEl.scrollLeft = 0;
      }
      posEl.textContent = position();
      if (onNavigate) onNavigate({ block, blocks: state.blocks });
      announce();
      return true;
    }
    // Only blocks already drawn can be reached; false at the ends and when there is nothing to move to.
    function next() {
      if (state.status === "destroyed" || !state.blocksDrawn) return false;
      return goTo(Math.min(state.block + 1, state.blocksDrawn - 1));
    }
    function previous() {
      if (state.status === "destroyed" || !state.blocksDrawn) return false;
      return goTo(state.block < 0 ? 0 : Math.max(state.block - 1, 0));
    }
    // n and p on the focused viewer only: nothing global, nothing with a modifier, nothing typed into a field.
    function onKey(e) {
      if (state.status === "destroyed" || (e.key !== "n" && e.key !== "p")) return;
      if (e.ctrlKey || e.metaKey || e.altKey || e.shiftKey || e.isComposing) return;
      const target = e.target;
      if (target && (["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName) || target.isContentEditable)) return;
      if (!state.blocks) return;
      e.preventDefault();
      if (e.key === "n") next(); else previous();
    }
    rootEl.addEventListener("keydown", onKey);

    // Stops drawing and keeps what is drawn, saying how far it got.
    function cancelDrawing() {
      if (state.status !== "drawing") return;
      const status = run.status;
      stop();
      state.status = "cancelled";
      status.textContent = t("Stopped at {n} of {total} lines", { n: state.drawn, total: state.total });
    }

    // true or false overrides the default of the layout; null goes back to it. Only a class changes: nothing is rebuilt.
    function setWrap(on) {
      if (on !== null && typeof on !== "boolean") throw new Error("invalid wrap: use true, false or null");
      if (state.status === "destroyed") return;
      userWrap = on;
      applyWrap();
    }

    // Layout: "split" is only effective while the panel is at least SPLIT_MIN_WIDTH wide. A change of the effective layout redraws
    // from the model (no new request); a cancelled render stays as it was.
    function relayout() {
      const fits = panelWidth != null && panelWidth >= SPLIT_MIN_WIDTH;
      const changed = fits !== state.splitAvailable;
      state.splitAvailable = fits;
      const next = effective();
      if (next === state.layout) { if (changed) announce(); return; }
      if (!current || current.state !== "lines") { state.layout = next; mark("dv-split", next === "split"); applyWrap(); return; }   // nothing drawn depends on it
      if (state.status !== "cancelled") start(current, { block: state.block, top: rootEl.scrollTop, left: rootEl.scrollLeft, set: null });   // a cancelled render keeps the layout it was drawn in
    }
    function setLayout(value) {
      if (value !== "split" && value !== "unified") throw new Error(`invalid layout: ${value}`);
      if (state.status === "destroyed") return;
      wanted = value;
      state.wanted = value;
      relayout();
    }
    function setPanelWidth(width) {
      if (typeof width !== "number" || !Number.isFinite(width) || width < 0) throw new Error("invalid panel width");
      if (state.status === "destroyed") return;   // a late observer callback or caller resize
      panelWidth = width;
      relayout();
    }
    // Pauses or resumes the drawing of the tab's viewer. Pausing keeps the run, the cells drawn and the scroll; resuming queues one
    // step and puts the scroll back. A finished, cancelled or destroyed viewer has no run, so nothing restarts.
    function setActive(on) {
      if (typeof on !== "boolean") throw new Error("invalid active: use true or false");
      if (state.status === "destroyed" || on === active) return;
      active = on;
      state.active = on;
      if (!on) {
        saved = [rootEl.scrollTop, rootEl.scrollLeft];   // read before the caller hides the panel: a hidden box reads 0
        wake++;
        if (pending != null) { unlater(pending); pending = null; }
        return;
      }
      if (saved && (saved[0] || saved[1])) { rootEl.scrollTop = saved[0]; rootEl.scrollLeft = saved[1]; }
      saved = null;
      if (run && pending == null) queue();
    }
    function unwatch() { if (observer) { observer.disconnect(); observer = null; } }
    function watch(panel) {
      if (state.status === "destroyed") throw new Error("the diff viewer is destroyed");
      if (typeof RO !== "function") throw new Error("watch needs a ResizeObserver");
      unwatch();
      // a hidden panel measures 0: that is not a resize, the last real width stays
      const seen = (width) => { if (width > 0) setPanelWidth(width); };
      seen(panel.clientWidth);
      observer = new RO((entries) => { for (const e of entries) seen(e.target.clientWidth); });
      observer.observe(panel);
    }

    function destroy() {
      if (state.status === "destroyed") return;
      unwatch();
      stop();
      rootEl.removeEventListener("keydown", onKey);
      nav = { cells: new Map(), spans: 0, limited: false };
      keep = null;
      current = null;
      rootEl.replaceChildren();
      state.status = "destroyed";
    }

    return { element: rootEl, state, show, next, previous, position, cancel: cancelDrawing, setWrap, setLayout, setPanelWidth, setActive, watch, unwatch, destroy };
  }

  const api = { prepare, splitRows, intraline, languageOf, EMPHASIS_MAX_SPANS, HIGHLIGHT_MAX_CHARS, INTRALINE_MAX_CHARS, INTRALINE_MAX_TOKENS, createDiffViewer, DEFAULT_CHUNK, SPLIT_MIN_WIDTH };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.DiffViewer = api;
})(typeof globalThis !== "undefined" ? globalThis : this);
