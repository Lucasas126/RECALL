// The file panel: a right-hand panel with a read-only file explorer and document tabs (markdown, text and code, images,
// CSV, HTML, PDF). Loaded before app.js; it reads a few app.js globals (tr, state, confirmDialog, renderMarkdown,
// codeToHtml) only when something happens, never at load time. The pure helpers (CSV parser, paths, tab store, API client)
// take what they touch as arguments so the Node tests run them without a browser.
"use strict";

(function (root) {
  // ------------------------------------------------------------------ pure helpers
  const CSV_MAX_ROWS = 500;
  const TEXT_MAX_CHARS = 1000000;
  const HIGHLIGHT_MAX_CHARS = 200000;

  // Parses CSV text (quotes, doubled quotes, CRLF, embedded newlines). The delimiter is guessed from the first line.
  function parseCsv(text, maxRows = CSV_MAX_ROWS) {
    const source = String(text ?? "").replace(/^\uFEFF/, "");
    const firstLine = source.split(/\r?\n/, 1)[0] || "";
    let delimiter = ",";
    let best = -1;
    for (const candidate of [",", ";", "\t"]) {
      const count = firstLine.split(candidate).length - 1;
      if (count > best) { best = count; delimiter = candidate; }
    }
    const rows = [];
    let row = [];
    let field = "";
    let quoted = false;
    let truncated = false;
    let i = 0;
    const endRow = () => { row.push(field); field = ""; rows.push(row); row = []; };
    while (i < source.length) {
      if (rows.length >= maxRows) { truncated = true; break; }
      const ch = source[i];
      if (quoted) {
        if (ch === '"') {
          if (source[i + 1] === '"') { field += '"'; i += 2; continue; }
          quoted = false;
        } else field += ch;
        i++;
        continue;
      }
      if (ch === '"' && field === "") quoted = true;
      else if (ch === delimiter) { row.push(field); field = ""; }
      else if (ch === "\r") { if (source[i + 1] === "\n") i++; endRow(); }
      else if (ch === "\n") endRow();
      else field += ch;
      i++;
    }
    if (!truncated && (field !== "" || row.length)) endRow();
    return { rows, truncated, delimiter };
  }

  // Paths are relative to a root, with "/" separators and no leading or trailing slash; "" is the root itself.
  function normalizePath(path) {
    return String(path ?? "").split("/").filter((part) => part && part !== ".").join("/");
  }
  function joinPath(base, name) {
    return normalizePath(`${normalizePath(base)}/${name}`);
  }
  function parentPath(path) {
    const parts = normalizePath(path).split("/").filter(Boolean);
    parts.pop();
    return parts.join("/");
  }
  // [{ label, path }] from the root down to `path`; the first crumb is the root itself.
  // A location is locked while it needs the person's approval (a backend that is neither open nor granted yet).
  const isLockedRoot = (r) => r.kind === "backend" && !(r.open || r.granted);
  // Locked locations always come last; inside each group the order the server gave is kept.
  function orderRoots(roots) {
    return [...roots.filter((r) => !isLockedRoot(r)), ...roots.filter(isLockedRoot)];
  }
  function breadcrumbs(rootLabel, path) {
    const crumbs = [{ label: rootLabel, path: "" }];
    let current = "";
    for (const part of normalizePath(path).split("/").filter(Boolean)) {
      current = joinPath(current, part);
      crumbs.push({ label: part, path: current });
    }
    return crumbs;
  }
  // Keeps a long path on one row: the first crumb, a "..." entry holding the middle ones, and the last `max - 2` crumbs.
  // The result items are crumbs ({ label, path }) or { ellipsis: true, hidden: [crumbs] }.
  function collapseCrumbs(crumbs, max = 4) {
    const limit = Math.max(3, Math.floor(max));
    if (crumbs.length <= limit) return [...crumbs];
    const tail = limit - 2;
    return [crumbs[0], { ellipsis: true, hidden: crumbs.slice(1, crumbs.length - tail) }, ...crumbs.slice(crumbs.length - tail)];
  }
  function baseName(path) {
    const parts = normalizePath(path).split("/").filter(Boolean);
    return parts.length ? parts[parts.length - 1] : "";
  }
  function formatSize(bytes) {
    const n = Number(bytes);
    if (!Number.isFinite(n) || n < 0) return "";
    if (n < 1024) return `${n} B`;
    const units = ["KB", "MB", "GB", "TB"];
    let value = n / 1024;
    let unit = 0;
    while (value >= 1024 && unit < units.length - 1) { value /= 1024; unit++; }
    return `${value >= 10 ? Math.round(value) : value.toFixed(1)} ${units[unit]}`;
  }
  function formatDate(mtime) {
    const n = Number(mtime);
    if (!Number.isFinite(n) || n <= 0) return "";
    const date = new Date(n < 1e11 ? n * 1000 : n);  // seconds or milliseconds
    return Number.isNaN(date.getTime()) ? "" : date.toLocaleDateString(undefined, { year: "numeric", month: "short", day: "numeric" });
  }
  // Folders first, then by name (natural order) or by modification time; `desc` flips the order inside each group.
  function sortEntries(entries, by = "name", desc = false) {
    const sign = desc ? -1 : 1;
    const byName = (a, b) => String(a.name).localeCompare(String(b.name), undefined, { numeric: true, sensitivity: "base" });
    return [...(entries || [])].sort((a, b) => {
      if ((a.type === "dir") !== (b.type === "dir")) return a.type === "dir" ? -1 : 1;
      if (by === "date") {
        const diff = (Number(a.mtime) || 0) - (Number(b.mtime) || 0);
        if (diff) return sign * diff;
      }
      return sign * byName(a, b);
    });
  }

  // The four orders of the sort menu; the label is an English template translated by the panel.
  const SORT_CHOICES = [
    { by: "name", desc: false, label: "Name (A to Z)" },
    { by: "name", desc: true, label: "Name (Z to A)" },
    { by: "date", desc: true, label: "Newest first" },
    { by: "date", desc: false, label: "Oldest first" },
  ];
  const sameSort = (choice, by, desc) => choice.by === by && choice.desc === Boolean(desc);

  const EXT_KIND = {
    md: "markdown", markdown: "markdown", txt: "text", log: "text", pdf: "pdf", csv: "csv", tsv: "csv",
    html: "html", htm: "html", png: "image", jpg: "image", jpeg: "image", gif: "image", webp: "image", svg: "image",
    bmp: "image", avif: "image", zip: "binary", gz: "binary", tar: "binary", exe: "binary", bin: "binary",
    docx: "binary", xlsx: "binary", pptx: "binary", mp3: "binary", mp4: "binary", wav: "binary", mov: "binary",
    sqlite: "binary", db: "binary", so: "binary", dll: "binary", iso: "binary", "7z": "binary",
  };
  const CODE_EXT = ["py", "js", "mjs", "cjs", "ts", "tsx", "jsx", "json", "yaml", "yml", "toml", "ini", "sh", "bash", "css",
    "xml", "sql", "go", "rs", "java", "c", "h", "cpp", "hpp", "rb", "php", "diff", "patch", "lua", "kt", "swift", "cs", "conf"];
  function extension(name) {
    const match = /\.([A-Za-z0-9+_-]+)$/.exec(String(name ?? ""));
    return match ? match[1].toLowerCase() : "";
  }
  // A cheap guess from the name, used by the explorer to offer Download for known binaries; the viewer asks the server.
  function guessKind(name) {
    const ext = extension(name);
    if (EXT_KIND[ext]) return EXT_KIND[ext];
    return CODE_EXT.includes(ext) ? "code" : "text";
  }
  const HLJS_ALIAS = { mjs: "javascript", cjs: "javascript", js: "javascript", jsx: "javascript", ts: "typescript", tsx: "typescript",
    py: "python", sh: "bash", yml: "yaml", rs: "rust", rb: "ruby", h: "c", hpp: "cpp", kt: "kotlin", cs: "csharp", conf: "ini",
    patch: "diff", html: "xml", json: "json", jsonl: "json", ndjson: "json", toml: "ini", cfg: "ini", env: "ini", log: "plaintext", txt: "plaintext", htm: "xml", svg: "xml", zsh: "bash", bash: "bash" };
  function codeLanguageFor(name) {
    const ext = extension(name);
    return HLJS_ALIAS[ext] || ext;
  }

  // The icon of an explorer row: folders, then a guess from the name.
  function fileIconName(name, isDir = false) {
    if (isDir) return "folder";
    switch (guessKind(name)) {
      case "markdown": case "text": return "doc";
      case "code": return "code";
      case "image": return "image";
      case "csv": return "table";
      case "html": return "code";
      case "pdf": return "pdf";
      case "binary": return "archive";
      default: return "file";
    }
  }
  // Which agent the shared panel shows: the focused pane's agent follows the focus unless the person picked one by hand
  // since that focus last changed. `previous` is { selected, manual, focus }; the result is the same shape.
  function pickAgent(previous, agents, focusAgent) {
    const list = agents || [];
    const prev = previous || {};
    const focus = list.includes(focusAgent) ? focusAgent : list[0] || "";
    if (prev.manual && list.includes(prev.selected) && prev.focus === focus) return { selected: prev.selected, manual: true, focus };
    return { selected: focus, manual: false, focus };
  }

  // A diff tab has its own identity (a JSON list, so no file path can look like it): repository, agent, file, kind, ref, commit
  // and parent. Whether the file is mixed (selector shown) is not part of it.
  const isDiffCard = (card) => card?.kind === "diff" && Boolean(card.diff) && typeof card.diff === "object";
  function tabKey(card) {
    if (isDiffCard(card)) {
      const d = card.diff;
      return JSON.stringify(["diff", card.agent || "", card.root || "", normalizePath(card.path), String(d.file ?? ""), String(d.kind ?? ""), String(d.ref ?? ""), String(d.commit ?? ""), String(d.parent ?? ""), String(d.history_branch ?? ""), String(d.history_tip ?? "")]);
    }
    return [card.agent || "", card.root || "", normalizePath(card.path)].join("|");
  }

  // ---- the tab store: which documents are open and which tab is shown. "files" is the fixed explorer tab.
  // Where a dragged tab lands: `centers` are the x centres of the other document tabs, left to right; the result is the
// index among them (0 = before the first) for a pointer at `x`.
function tabDropIndex(centers, x) {
  let index = 0;
  for (const center of centers) if (x > center) index += 1;
  return index;
}
  // The opening click of a preview and the native second click of its double-click, as one short-lived gesture: `note`
  // after the opening click, `take` on the next mousedown (it returns the tab id when that press is the second click:
  // native count 2, same button, close to the first, tab still the active preview) and `swallow` for the click events
  // that follow it. Any other press, key or click without a pointer (detail 0) clears it, so nothing stays armed.
  const GESTURE_SLOP_PX = 8;
  function createOpenGesture() {
    let open = null;
    let swallowing = false;
    return {
      note(event, id) {
        open = event.detail === 1 && event.isTrusted !== false ? { id, button: event.button, x: event.clientX, y: event.clientY } : null;
      },
      take(event, isActivePreview) {
        const g = open;
        open = null;
        swallowing = Boolean(g) && event.detail === 2 && event.button === g.button && isActivePreview(g.id)
          && Math.abs(event.clientX - g.x) <= GESTURE_SLOP_PX && Math.abs(event.clientY - g.y) <= GESTURE_SLOP_PX;
        return swallowing ? g.id : null;
      },
      swallow(event, type) {
        if (!swallowing) return false;
        if (type === "dblclick") swallowing = false;
        else if (event.detail === 0) { swallowing = false; return false; }
        return true;
      },
      clear() { open = null; swallowing = false; },
    };
  }
  const TABS_KEY = "filePanelTabs";
  // A stored diff descriptor is checked field by field and rebuilt from scratch: only these local kinds, a relative file path,
  // a terminal backend root and plain strings; anything else is null (skipped, never read as a file). Extra fields are dropped.
  const DIFF_KINDS = ["staged", "unstaged", "net", "branch", "commit"];
  const FULL_OID = /^(?:[0-9a-f]{40}|[0-9a-f]{64})$/;
  const validCommitParent = (d) => typeof d.commit === "string" && FULL_OID.test(d.commit) && (d.parent === null || (Number.isInteger(d.parent) && d.parent >= 1 && d.parent <= 999));
  // A branch name as the server accepts it (strict text, no control characters, no leading dash or slash, at most 255 bytes).
  const validRef = (ref) => typeof ref === "string" && ref !== "" && !/^[-/]/.test(ref) && !/[\u0000-\u001f\u007f]/.test(ref)
    && !/[\ud800-\udfff]/.test(ref.replace(/[\ud800-\udbff][\udc00-\udfff]/g, "")) && new TextEncoder().encode(ref).length <= 255;
  function cleanDiffItem(item) {
    const d = item?.diff;
    if (!d || typeof d !== "object" || item.kind !== "diff") return null;
    if (typeof item.root !== "string" || !item.root.startsWith("backend:") || typeof item.path !== "string" || typeof item.agent !== "string" || !item.agent) return null;
    if (typeof d.file !== "string" || !d.file || d.file.startsWith("/") || d.file.split("/").some((part) => part === "" || part === "..")) return null;
    if (!DIFF_KINDS.includes(d.kind)) return null;
    const base = { root: item.root, path: item.path, agent: item.agent, preview: item.preview === true };
    if (d.kind === "commit") {
      const { history_branch, history_tip } = d;
      const scoped = history_branch !== undefined || history_tip !== undefined;
      if (!validCommitParent(d) || (scoped && (!validRef(history_branch) || typeof history_tip !== "string" || !FULL_OID.test(history_tip)))) return null;
      return { ...base, diff: { file: d.file, kind: "commit", mixed: false, commit: d.commit, parent: d.parent, ...(scoped ? { history_branch, history_tip } : {}) } };
    }
    if (d.kind === "branch") return validRef(d.ref) ? { ...base, diff: { file: d.file, kind: "branch", mixed: false, ref: d.ref } } : null;
    return { ...base, diff: { file: d.file, kind: d.kind, mixed: d.mixed === true } };
  }
  function createTabStore(storage, { diffName = null } = {}) {
    let counter = 0;
    const store = {
      tabs: [],
      active: "files",
      find(card) { const key = tabKey(card); return store.tabs.find((tab) => tab.key === key) || null; },
      get(id) { return store.tabs.find((tab) => tab.id === id) || null; },
      // The person opens a document: the tab is added if new and shown. A `preview` tab is the one replaceable tab of an
      // agent: opening another preview for that agent takes its place (`replaced` is the id of the tab that went away).
      // Opening a document that is already a tab only shows it; a plain open of a preview tab keeps it.
      open(card, { focus = true, preview = false } = {}) {
        let tab = store.find(card);
        const created = !tab;
        let replaced = null;
        if (!tab) {
          const agent = card.agent || "";
          tab = {
            id: `fp${++counter}`, key: tabKey(card), root: card.root, path: normalizePath(card.path),
            name: card.name || baseName(card.path) || card.path, kind: card.kind || null, agent, dot: false, preview, line: null,
          };
          if (isDiffCard(card)) tab.diff = { ...card.diff };
          const old = preview ? store.tabs.findIndex((other) => other.preview && other.agent === agent) : -1;
          if (old >= 0) {
            replaced = store.tabs[old].id;
            store.tabs.splice(old, 1, tab);
            if (store.active === replaced) store.active = tab.id;
          } else store.tabs.push(tab);
        } else if (!preview && tab.preview) tab.preview = false;
        if (Number.isInteger(card.line) && card.line >= 1) tab.line = card.line;   // the line a link points at; a plain open keeps the one it has
        if (focus) store.focus(tab.id);
        store.save();
        return { tab, created, replaced };
      },
      // The selector of a diff tab picks another comparison of the same file: the tab takes the new identity and name. When a tab
      // of that identity is already open nothing changes here and `{ merged: id }` names it (a kept tab makes it kept); the caller
      // shows it and closes this one. Null: not a diff tab.
      retarget(id, change, name) {
        const tab = store.get(id);
        if (!tab || !tab.diff || !change || typeof change.kind !== "string" || !change.kind) return null;
        const next = { ...tab.diff, kind: change.kind };
        const key = tabKey({ ...tab, diff: next });
        const other = store.tabs.find((x) => x.key === key && x.id !== id);
        if (other) {
          if (!tab.preview) other.preview = false;
          store.save();
          return { merged: other.id };
        }
        tab.diff = next;
        tab.key = key;
        if (typeof name === "string" && name) tab.name = name;
        store.save();
        return { tab };
      },
      // The person keeps a preview tab: it is permanent from now on.
      keep(id) {
        const tab = store.get(id);
        if (!tab || !tab.preview) return false;
        tab.preview = false;
        store.save();
        return true;
      },
      // An agent shows a file while the panel is up: the tab appears without taking the focus from the one in use.
      // `buttonDot` tells the caller to mark the button that opens a closed panel.
      receive(card, { panelOpen }) {
        const { tab, created } = store.open(card, { focus: false });
        if (store.active !== tab.id) tab.dot = true;
        store.save();
        return { tab, created, buttonDot: !panelOpen };
      },
      focus(id) {
        if (id !== "files" && !store.get(id)) return false;
        store.active = id;
        const tab = store.get(id);
        if (tab) tab.dot = false;
        store.save();
        return true;
      },
      close(id) {
        const index = store.tabs.findIndex((tab) => tab.id === id);
        if (index < 0) return false;
        store.tabs.splice(index, 1);
        if (store.active === id) store.active = (store.tabs[index] || store.tabs[index - 1])?.id || "files";
        store.save();
        return true;
      },
      // move a document tab to a position among the document tabs (0 = first after "Files"); the active tab stays active
      move(id, to) {
        const from = store.tabs.findIndex((tab) => tab.id === id);
        if (from < 0) return false;
        const target = Math.max(0, Math.min(store.tabs.length - 1, to));
        if (target === from) return false;
        const [tab] = store.tabs.splice(from, 1);
        store.tabs.splice(target, 0, tab);
        store.save();
        return true;
      },
      save() {
        try {
          storage?.setItem(TABS_KEY, JSON.stringify({
            // a diff tab stores its descriptor only (never the answer, patch, old path or a translated name)
            tabs: store.tabs.map(({ root, path, name, kind, agent, preview, diff }) => (diff
              ? { root, path, name: baseName(diff.file), kind: "diff", agent, preview: Boolean(preview), diff: diff.kind === "commit" ? { file: diff.file, kind: "commit", mixed: false, commit: diff.commit, parent: diff.parent, history_branch: diff.history_branch, history_tip: diff.history_tip } : diff.kind === "branch" ? { file: diff.file, kind: "branch", mixed: false, ref: diff.ref } : { file: diff.file, kind: diff.kind, mixed: Boolean(diff.mixed) } }
              : { root, path, name, kind, agent, preview: Boolean(preview) })),
            active: store.active === "files" ? -1 : store.tabs.findIndex((tab) => tab.id === store.active),
          }));
        } catch { /* storage may be blocked */ }
      },
      load() {
        try {
          const saved = JSON.parse(storage?.getItem(TABS_KEY) || "null");
          if (!saved || !Array.isArray(saved.tabs)) return;
          const ids = [];   // the tab each stored descriptor became (null: skipped)
          const moved = new Map();   // a preview that a later one replaced -> the tab that took its place
          for (const item of saved.tabs) {
            if (item && (item.diff !== undefined || item.kind === "diff")) {
              const clean = cleanDiffItem(item);
              if (!clean) { ids.push(null); continue; }
              const name = diffName ? diffName(clean.diff) : baseName(clean.diff.file);
              const { tab, replaced } = store.open({ ...clean, kind: "diff", name }, { focus: false, preview: clean.preview });
              if (replaced) moved.set(replaced, tab.id);
              ids.push(tab.id);
            } else if (item && typeof item.root === "string" && typeof item.path === "string") {
              const { tab, replaced } = store.open(item, { focus: false, preview: item.preview === true });
              if (replaced) moved.set(replaced, tab.id);
              ids.push(tab.id);
            } else ids.push(null);
          }
          let wanted = ids[saved.active] || null;
          while (wanted && moved.has(wanted)) wanted = moved.get(wanted);
          store.active = wanted && store.get(wanted) ? wanted : "files";
        } catch { /* a damaged value is ignored */ }
      },
    };
    return store;
  }

  // ---- the history of one explorer: the places the person visited in the panel (a folder of a location, or a document tab
  // in focus). Pure and immutable: every function returns a new history { stops, index }; nothing touches the browser history.
  const HISTORY_CAP = 50;
  const historyNew = () => ({ stops: [], index: -1 });
  const sameStop = (a, b) => Boolean(a && b && a.kind === b.kind && (a.kind === "tab" ? a.id === b.id : a.root === b.root && normalizePath(a.path) === normalizePath(b.path)));
  // A new visit drops everything that was ahead; the same place twice in a row is one stop; the oldest stops fall off at the cap.
  function historyPush(history, stop, cap = HISTORY_CAP) {
    if (!stop) return history;
    if (sameStop(history.stops[history.index], stop)) return history;
    const stops = [...history.stops.slice(0, history.index + 1), stop];
    while (stops.length > Math.max(1, cap)) stops.shift();
    return { stops, index: stops.length - 1 };
  }
  // One step back (dir -1) or forward (+1), skipping stops that are no longer valid (a closed tab); null when there is none.
  function historyStep(history, dir, valid = () => true) {
    let i = history.index + dir;
    while (i >= 0 && i < history.stops.length && !valid(history.stops[i])) i += dir;
    if (i < 0 || i >= history.stops.length) return null;
    return { history: { stops: history.stops, index: i }, stop: history.stops[i] };
  }
  const historyCan = (history, dir, valid) => historyStep(history, dir, valid) !== null;

  // ---- keyboard return from a diff tab. Esc is only a plain Escape (no modifier, no composition, not already handled, not typed
  // into a field or an editable target).
  function isPlainEscape(event) {
    if (!event || event.key !== "Escape" || event.defaultPrevented || event.isComposing || event.ctrlKey || event.metaKey || event.altKey || event.shiftKey) return false;
    const target = event.target;
    return !(target && (["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName) || target.isContentEditable));
  }
  // The row a diff tab was opened from, kept in memory only: { agent, root, repo, view, mode, ref, commit, parent, key, scroll }.
  // It is used again only while the explorer shows exactly that context (same agent, project, section, mode, branch, commit and parent).
  const ORIGIN_FIELDS = ["agent", "root", "repo", "view", "mode", "ref", "commit", "parent", "history_branch", "history_tip"];
  const originMatches = (origin, now) => Boolean(origin && now && origin.key && ORIGIN_FIELDS.every((f) => (origin[f] ?? null) === (now[f] ?? null)));
  // Up / Down in a list of rows that can open: the neighbour of the focused one, null at the ends or for anything else.
  function nextOpenRow(rows, current, key, mods = {}) {
    if ((key !== "ArrowUp" && key !== "ArrowDown") || mods.altKey || mods.ctrlKey || mods.metaKey || mods.shiftKey) return null;
    const at = rows.indexOf(current);
    return at < 0 ? null : rows[at + (key === "ArrowDown" ? 1 : -1)] || null;
  }

  // ---- the API client. A backend that is not open answers 403 { error: "approval_required", backend }: the person is
  // asked once, the grant is posted and the request retried. Concurrent requests for one backend share one question.
  class FilesError extends Error {
    constructor(message, status, code, backend, reason) { super(message); this.status = status; this.code = code; this.backend = backend; this.reason = reason; }
  }
  function createFilesClient({ fetchFn, confirm, t = (text, values) => String(text).replace(/\{(\w+)\}/g, (_, key) => values?.[key] ?? "") }) {
    const asking = new Map();
    function query(params) {
      const search = new URLSearchParams();
      for (const [key, value] of Object.entries(params || {})) if (value !== undefined && value !== null && value !== "") search.set(key, String(value));
      return search.toString();
    }
    const url = (endpoint, params) => `/api/files/${endpoint}?${query(params)}`;
    async function failure(response) {
      const body = await response.json().catch(() => ({}));
      return new FilesError(typeof body.error === "string" ? body.error : `HTTP ${response.status}`, response.status, body.error, body.backend, typeof body.code === "string" ? body.code : undefined);
    }
    async function grant(backend, agent) {
      if (!asking.has(backend)) {
        const run = (async () => {
          const ok = await confirm({
            title: t("Allow browsing"),
            message: t("Allow read-only browsing of {name} for this session?", { name: backend }),
            confirmLabel: t("Allow"),
          });
          if (!ok) throw new FilesError(t("Browsing of {name} was not allowed", { name: backend }), 403, "declined", backend);
          const response = await fetchFn(`/api/files/grant?${query({ agent })}`, {
            method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ backend }),
          });
          if (!response.ok) throw await failure(response);
        })();
        asking.set(backend, run);
        run.then(() => asking.delete(backend), () => asking.delete(backend));
      }
      return asking.get(backend);
    }
    // Returns the Response of a successful request.
    // `notModified`: a 304 is returned as it is (never read as JSON). `ask: false`: a missing approval is an error, no dialog
    // (a background read must not open one).
    async function request(endpoint, params, { notModified = false, ask = true, ...init } = {}) {
      for (let attempt = 0; ; attempt++) {
        const response = await fetchFn(url(endpoint, params), { credentials: "same-origin", ...init });
        if (response.ok || (notModified && response.status === 304)) return response;
        const error = await failure(response);
        if (ask && error.status === 403 && error.code === "approval_required" && error.backend && attempt < 1) {
          await grant(error.backend, params && params.agent);
          continue;
        }
        throw error;
      }
    }
    async function conditional(endpoint, params, { validator, signal, ask = true } = {}) {
      const send = (tag) => request(endpoint, params, { signal, notModified: true, ask: false, ...(tag ? { headers: { "If-None-Match": tag } } : {}) });
      let response;
      try {
        response = await send(validator);
      } catch (error) {
        if (!(ask && error.status === 403 && error.code === "approval_required" && error.backend)) throw error;
        await grant(error.backend, params && params.agent);
        response = await send(null);
      }
      const notModified = response.status === 304;
      return { notModified, data: notModified ? null : await response.json(), validator: response.headers.get("ETag") || null };
    }
    return {
      url,
      grant,
      request,
      async json(endpoint, params) { return (await request(endpoint, params)).json(); },
      async text(params) { return (await request("content", params)).text(); },
      roots: (agent) => request("roots", { agent }).then((r) => r.json()),
      list: (agent, rootId, path) => request("list", { agent, root: rootId, path }).then((r) => r.json()),
      info: (agent, rootId, path) => request("info", { agent, root: rootId, path }).then((r) => r.json()),
      resolve: (agent, rootId, path) => request("resolve", { agent, root: rootId, path }).then((r) => r.json()),
      contentUrl: (agent, rootId, path, extra = {}) => url("content", { agent, root: rootId, path, ...extra }),
      pdfPageUrl: (agent, rootId, path, page, width) => url("pdf-page", { agent, root: rootId, path, page, width }),
      // saved Git projects: the list reads local storage only; the project and the save run a fresh discovery (and may ask for the approval)
      gitPins: (agent) => request("git/pins", { agent }).then((r) => r.json()),
      gitProject: (agent, rootId, path) => request("git/project", { agent, root: rootId, path }).then((r) => r.json()),
      addGitPin: (agent, rootId, path) => request("git/pins", { agent }, {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ root: rootId, path }),
      }).then((r) => r.json()),
      gitHistory: (agent, rootId, path, { skip, tip, history_branch } = {}) => request("git/history", { agent, root: rootId, path, skip, tip, history_branch }).then((r) => r.json()),
      gitCommit: (agent, rootId, path, commit, parent, { history_branch, history_tip } = {}) => request("git/commit", { agent, root: rootId, path, commit, parent, history_branch, history_tip }).then((r) => r.json()),
      // The conditional reads of immutable-looking answers (commit detail, commit file diff): `validator` (the ETag of an earlier
      // answer of the same request) makes an unchanged answer a 304 without a body. An explicit read (the default) asks for the
      // approval like any other and retries once WITHOUT the old validator (the grant changed, so nothing kept is vouched for);
      // `ask: false` never opens the dialog. Resolves {notModified, data, validator}.
      gitCommitConditional: (agent, rootId, path, commit, parent, { history_branch, history_tip, ...opts } = {}) => conditional("git/commit", { agent, root: rootId, path, commit, parent, history_branch, history_tip }, opts),
      gitDiffConditional: (agent, rootId, path, { file, kind, ref, commit, parent, history_branch, history_tip }, opts = {}) =>
        conditional("git/diff", { agent, root: rootId, path, file, kind, ...(kind === "branch" ? { ref } : {}), ...(kind === "commit" ? { commit, history_branch, history_tip, ...(parent == null ? {} : { parent }) } : {}) }, opts),
      gitCompare: (agent, rootId, path, ref) => request("git/compare", { agent, root: rootId, path, ref }).then((r) => r.json()),
      // the diff of ONE tracked file (GET only); `signal` aborts it
      // `onFileState(value)` is called with the X-Git-File-State header of a local kind's answer (the baseline of the background check)
      gitDiff: (agent, rootId, path, { file, kind, ref, commit, parent, history_branch, history_tip }, { signal, onFileState } = {}) => request("git/diff", { agent, root: rootId, path, file, kind, ...(kind === "branch" ? { ref } : {}), ...(kind === "commit" ? { commit, history_branch, history_tip, ...(parent == null ? {} : { parent }) } : {}) }, { signal }).then((r) => { const state = r.headers?.get?.("X-Git-File-State"); if (state && onFileState) onFileState(state); return r.json(); }),
      gitStatus: (agent, rootId, path) => request("git/status", { agent, root: rootId, path }).then((r) => r.json()),
      // The conditional status read of the background refresh: `validator` (the ETag of an earlier answer) makes an unchanged status
      // a 304 without a body; `file` and `kind` ask for the state of one file's diff inputs, sent on a 200 and on a 304. Never asks for
      // the approval. Resolves {notModified, data, validator, fileState}.
      async gitStatusConditional(agent, rootId, path, { validator, file, kind, signal } = {}) {
        const response = await request("git/status", { agent, root: rootId, path, file, kind }, {
          signal, notModified: true, ask: false, ...(validator ? { headers: { "If-None-Match": validator } } : {}),
        });
        const notModified = response.status === 304;
        return {
          notModified, data: notModified ? null : await response.json(),
          validator: response.headers.get("ETag") || (notModified ? validator || null : null), fileState: response.headers.get("X-Git-File-State"),
        };
      },
      removeGitPin: (agent, rootId, path) => request("git/pins", { agent, root: rootId, path }, { method: "DELETE" }).then((r) => r.json()),
    };
  }

  // Reader hover: the box (top, height, inside the scrolled content) of the rendered line under the pointer, or null outside the text.
  // `y` is the pointer's offset from the top of the scrolled content; the layout comes from the rendered line height, so no node per line.
  function hoverLineBox(y, { padTop = 0, lineHeight, contentHeight }) {
    if (!Number.isFinite(y) || !(lineHeight > 0) || !(contentHeight > 0)) return null;
    const at = y - padTop;
    if (at < 0 || at >= contentHeight) return null;
    return { top: padTop + Math.floor(at / lineHeight) * lineHeight, height: lineHeight };
  }

  // The offsets [start, end) of line `line` (1-based) inside `text`, without its line break; null when the line does not exist
  // (not a positive integer, past the last line, or an empty text). Used to highlight the line a link points at.
  function lineSpan(text, line) {
    if (!Number.isInteger(line) || line < 1) return null;
    let start = 0;
    for (let n = 1; n < line; n++) {
      const next = text.indexOf("\n", start);
      if (next < 0) return null;
      start = next + 1;
    }
    if (start >= text.length) return null;
    const end = text.indexOf("\n", start);
    return { start, end: end < 0 ? text.length : end };
  }
  // The text node and offset of character `offset` of the text of `node` (its descendants in order). `after` picks the later node
  // when the point sits on the border of two (the start of a line, right after a line break).
  function textPoint(node, offset, after) {
    let left = offset;
    const walk = (n) => {
      if (n.nodeType === 3) {
        if (after ? left < n.data.length : left <= n.data.length) return { node: n, offset: left };
        left -= n.data.length;
        return null;
      }
      for (const child of n.childNodes || []) { const found = walk(child); if (found) return found; }
      return null;
    };
    return walk(node);
  }

  const api = {
    lineSpan, hoverLineBox, parseCsv, normalizePath, joinPath, parentPath, breadcrumbs, collapseCrumbs, SORT_CHOICES, sameSort, fileIconName, pickAgent, baseName, formatSize, formatDate, sortEntries, guessKind, orderRoots, isLockedRoot,
    isPlainEscape, originMatches, nextOpenRow, tabDropIndex, createOpenGesture, GESTURE_SLOP_PX, codeLanguageFor, extension, tabKey, HISTORY_CAP, historyNew, historyPush, historyStep, historyCan, sameStop, createTabStore, createFilesClient, FilesError, CSV_MAX_ROWS, TEXT_MAX_CHARS,
  };

  // ------------------------------------------------------------------ the panel (browser only)
  if (typeof document !== "undefined") {
    const OPEN_KEY = "filePanelOpen";
    const WIDTH_KEY = "filePanelWidth";
    const SORT_KEY = "filePanelSort";
    const WIDTH_MIN = 300;
    const WIDTH_DEFAULT = 440;
    const SVG = {
      files: '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
      folder: '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
      file: '<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/><path d="M14 3v5h5"/>',
      lock: '<rect x="5" y="11" width="14" height="9" rx="2"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/>',
      download: '<path d="M12 4v11m0 0-4-4m4 4 4-4M5 20h14"/>',
      refresh: '<path d="M20 11a8 8 0 1 0-2.3 5.7"/><path d="M20 4v7h-7"/>',
      close: '<path d="M18 6 6 18M6 6l12 12"/>',
      back: '<path d="m15 18-6-6 6-6"/>',
      arrowleft: '<path d="M19 12H5m0 0 6-6m-6 6 6 6"/>',
      arrowright: '<path d="M5 12h14m0 0-6-6m6 6-6 6"/>',
      doc: '<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/><path d="M14 3v5h5M9 13h6M9 17h6"/>',
      code: '<path d="m8 8-4 4 4 4M16 8l4 4-4 4M13.5 5l-3 14"/>',
      image: '<rect x="3" y="4" width="18" height="16" rx="2"/><circle cx="9" cy="10" r="1.6"/><path d="m21 16-5-5-8 8"/>',
      table: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 10h18M3 15h18M9 4v16"/>',
      pdf: '<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/><path d="M14 3v5h5"/><path d="M8.5 16.5h1.6a1.2 1.2 0 0 0 0-2.4H8.5v4M13 18.1v-4h1a2 2 0 0 1 0 4z"/>',
      archive: '<rect x="3" y="4" width="18" height="5" rx="1"/><path d="M5 9v9a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V9M10 13h4"/>',
      palace: '<path d="M4 20V10l8-6 8 6v10M2 20h20M9 20v-6h6v6"/>',
      chat: '<path d="M21 12a8 8 0 0 1-11.6 7.1L4 20l1.1-4.6A8 8 0 1 1 21 12z"/>',
      robot: '<rect x="4" y="8" width="16" height="12" rx="3"/><path d="M12 4v4M9 13v1.5M15 13v1.5"/><circle cx="12" cy="3.5" r="1"/>',
      upload: '<path d="M12 16V4m0 0-4 4m4-4 4 4M5 14v4a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2v-4"/>',
      book: '<path d="M5 4h11a3 3 0 0 1 3 3v13H8a3 3 0 0 1-3-3z"/><path d="M5 17a3 3 0 0 1 3-3h11"/>',
      server: '<rect x="3" y="4" width="18" height="7" rx="2"/><rect x="3" y="13" width="18" height="7" rx="2"/><path d="M7 7.5h.01M7 16.5h.01"/>',
      chevron: '<path d="m6 9 6 6 6-6"/>',
      warn: '<path d="M12 4 2.8 19h18.4zM12 10v4m0 3h.01"/>',
      copy: '<rect x="9" y="9" width="11" height="11" rx="2"/><path d="M5 15V6a2 2 0 0 1 2-2h8"/>',
      chevronright: '<path d="m9 6 6 6-6 6"/>',
      list: '<path d="M8 6h12M8 12h12M8 18h12M4 6h.01M4 12h.01M4 18h.01"/>',
      tree: '<path d="M4 5h6M4 12h6M4 19h6M7 5v14M10 12h10M10 19h10"/>',
      collapse: '<path d="M7 9l5-5 5 5M7 15l5 5 5-5"/>',
      expand: '<path d="M7 5l5 5 5-5M7 19l5-5 5 5"/>',
      sort: '<path d="M7 5v14m0 0-3-3m3 3 3-3M17 19V5m0 0-3 3m3-3 3 3"/>',
      check: '<path d="m5 12 5 5 9-10"/>',
      more: '<path d="M6 12h.01M12 12h.01M18 12h.01"/>',
      wrap: '<path d="M4 6h16M4 12h13a3 3 0 0 1 0 6h-4m0 0 2-2m-2 2 2 2M4 18h5"/>',
      split: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M12 4v16"/>',
      unified: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M7 9h10M7 15h10"/>',
      arrowup: '<path d="M12 19V5m0 0-6 6m6-6 6 6"/>',
      arrowdown: '<path d="M12 5v14m0 0-6-6m6 6 6-6"/>',
      branch: '<circle cx="6" cy="5" r="2"/><circle cx="6" cy="19" r="2"/><circle cx="18" cy="8" r="2"/><path d="M6 7v10M18 10c0 5-12 2-12 7"/>',
    };
    const icon = (name) => {
      const span = document.createElement("span");
      span.className = "fp-icon";
      span.innerHTML = `<svg class="icon" viewBox="0 0 24 24" aria-hidden="true" focusable="false">${SVG[name]}</svg>`;  // constant markup above
      return span;
    };
    const el = (tag, className, text) => {
      const node = document.createElement(tag);
      if (className) node.className = className;
      if (text != null) node.textContent = text;
      return node;
    };
    const iconButton = (name, label, onClick) => {
      const button = el("button", "icon-btn fp-btn");
      button.type = "button";
      button.title = label;
      button.setAttribute("aria-label", label);
      button.append(icon(name));
      if (onClick) button.addEventListener("click", onClick);
      return button;
    };
    // Translations come from app.js; a text without a Spanish entry stays English instead of throwing.
    const t = (text, values) => {
      try { if (typeof tr === "function") return tr(text, values); } catch { /* fall through */ }
      return String(text).replace(/\{(\w+)\}/g, (_, key) => values?.[key] ?? "");
    };
    const currentAgent = () => (typeof state !== "undefined" && state.agentId) || "";

    let storageLocal = null;
    let storageSession = null;
    try { storageLocal = window.localStorage; storageSession = window.sessionStorage; } catch { /* blocked */ }

    const store = createTabStore(storageSession, { diffName: (d) => (root.GitDiffTab ? root.GitDiffTab.tabName(d.file, d.kind, t, root.GitDiffTab.nameExtra(d)) : baseName(d.file)) });
    const client = createFilesClient({
      fetchFn: (...args) => fetch(...args),
      confirm: (options) => (typeof confirmDialog === "function" ? confirmDialog(options) : Promise.resolve(window.confirm(options.message))),
      t,
    });
    const panels = new Map();  // tab id -> { panel, tabButton, wrap, loaded, render }
    // One explorer: the locations of one agent, a path in one of them and the sorted entries. The panel has one for the
    // chat on screen; the shared panel of the split view has one per agent. `opts.agent()` and `opts.mount()` say whose
    // files and where to draw them; `heading: false` leaves out the "Files of ..." line (the section header says it).
    const ROOT_NAMES = { mind_palace: "Mind palace", conversations: "Conversations", agent: "Agent files", uploads: "Uploads", recall_docs: "RECALL docs" };
    const AGENT_ROOTS = new Set(["mind_palace", "conversations", "agent"]);  // what belongs to one agent (uploads are the user's)
    const nameOfRoot = (r) => (r.kind === "source" && ROOT_NAMES[r.id] ? t(ROOT_NAMES[r.id]) : r.label || r.id);
    // The display name of an agent: sources such as the mind palace belong to one agent, so the panel says which.
    const agentName = (id) => (typeof state !== "undefined" && state.user?.agents?.find((a) => a.id === id)?.name) || id || "";
    // the round avatar of an agent (its picture or its initial), as in the switcher
    function agentAvatar(id) {
      const avatar = el("span", "fp-avatar");
      const name = agentName(id);
      const info = typeof state !== "undefined" ? state.user?.agents?.find((a) => a.id === id) : null;
      try { if (typeof renderAvatar === "function") renderAvatar(avatar, info?.avatar, name); else avatar.textContent = name.slice(0, 1).toUpperCase(); } catch { avatar.textContent = name.slice(0, 1).toUpperCase(); }
      return avatar;
    }
    const isLocked = isLockedRoot;
    // ---- a small popup menu (roots, sort, collapsed path); closes on a pick, Escape or a click elsewhere
    let menuEl = null, menuAnchor = null, menuOff = null;
    function closeMenu({ restoreFocus = false } = {}) {
      if (!menuEl) return;
      menuEl.remove();
      menuAnchor?.setAttribute?.("aria-expanded", "false");
      menuOff?.();
      if (restoreFocus) menuAnchor?.focus?.();
      menuEl = menuAnchor = menuOff = null;
    }
    function openMenu(anchor, items, { label = "", align = "left" } = {}) {
      const again = menuAnchor === anchor;
      closeMenu();
      if (again) return;
      const menu = el("div", "fp-menu");
      menu.setAttribute("role", "menu");
      if (label) menu.setAttribute("aria-label", label);
      for (const item of items) {
        if (item.heading) { menu.append(el("div", "fp-menuhead", item.heading)); continue; }
        if (item.note) { const note = el("div", "fp-menunote", item.note); note.id = "fp-menunote"; menu.append(note); continue; }
        const button = el("button", "fp-menuitem");
        button.type = "button";
        button.setAttribute("role", item.checked === undefined ? "menuitem" : "menuitemradio");
        if (item.checked !== undefined) button.setAttribute("aria-checked", String(item.checked));
        const text = el("span", "fp-menutext", item.label);
        if (item.detail) text.append(el("small", "fp-menudetail", item.detail));
        button.append(item.icon ? icon(item.icon) : el("span", "fp-icon fp-icon-gap"), text);
        if (item.hint) button.title = item.hint;
        if (item.checked) button.append(icon("check"));
        if (item.info) {   // information only: readable and focusable, does nothing
          button.setAttribute("aria-disabled", "true");
          if (item.describedBy) button.setAttribute("aria-describedby", item.describedBy);
          button.classList.add("fp-menuinfo");
          button.addEventListener("click", () => {});
        } else button.addEventListener("click", () => { closeMenu(); item.onPick(); });
        menu.append(button);
      }
      document.body.append(menu);
      const rect = anchor.getBoundingClientRect();
      menu.style.top = `${Math.round(rect.bottom + 4)}px`;
      if (align === "right") menu.style.right = `${Math.max(8, Math.round(window.innerWidth - rect.right))}px`;
      else menu.style.left = `${Math.max(8, Math.round(rect.left))}px`;
      const overflow = menu.getBoundingClientRect().right - (window.innerWidth - 8);   // never leave the window (an anchor at the right edge)
      if (overflow > 0) { menu.style.right = ""; menu.style.left = `${Math.max(8, Math.round(menu.getBoundingClientRect().left - overflow))}px`; }
      anchor.setAttribute("aria-expanded", "true");
      const buttons = [...menu.querySelectorAll("button")];
      const onDown = (event) => { if (!menu.contains(event.target) && !anchor.contains(event.target)) closeMenu(); };
      const onKey = (event) => {
        if (event.key === "Escape") { event.preventDefault(); closeMenu({ restoreFocus: true }); return; }
        if (event.key !== "ArrowDown" && event.key !== "ArrowUp") return;
        event.preventDefault();
        const at = buttons.indexOf(document.activeElement);
        buttons[(at + (event.key === "ArrowDown" ? 1 : -1) + buttons.length) % buttons.length]?.focus();
      };
      document.addEventListener("pointerdown", onDown, true);
      menu.addEventListener("keydown", onKey);
      menuOff = () => document.removeEventListener("pointerdown", onDown, true);
      menuEl = menu;
      menuAnchor = anchor;
      (buttons.find((b) => b.getAttribute("aria-checked") === "true") || buttons[0])?.focus();
    }
    // the explorer row of the document that is on show gets the selected look
    function markSelected() {
      const tab = store.get(store.active);
      for (const row of document.querySelectorAll("#fp-files-body .fp-entry[data-key]")) {
        const on = Boolean(tab) && row.dataset.key === tab.key;
        row.classList.toggle("selected", on);
        if (on) row.setAttribute("aria-current", "true"); else row.removeAttribute("aria-current");
      }
    }
    function createExplorer(opts) {
      const explorer = { agent: null, roots: [], root: null, notice: "", failure: null, path: "", entries: [], truncated: false, state: "idle", error: "", token: 0, sortBy: "name", desc: false, hist: historyNew() };
      let navButtons = null;
      const gitProjects = root.GitProjects ? root.GitProjects.createGitProjects({ client, t, onChange: () => renderExplorer() }) : null;
      let statusRefresh = null;
      const gitChanges = root.GitChanges ? root.GitChanges.createGitChanges({ client, t, onChange: (_state, info) => { renderExplorer({ background: Boolean(info?.background) }); syncRefresh(); statusRefresh?.notify(); } }) : null;
      statusRefresh = gitChanges && root.GitStatusRefresh ? root.GitStatusRefresh.createStatusRefresh({ client, changes: gitChanges }) : null;
      // The background refresh of the local status runs only while this explorer's Changes section (local mode, an opened project) is on
      // screen: the page visible, the panel open on its Files tab, and this explorer the one shown. Called after every redraw and when
      // the panel, the tab, the agent or the page visibility changes.
      function syncRefresh() {
        if (!statusRefresh) return;
        const open = gitView === "changes" && gitChanges.state.mode === "work" && Boolean(gitProjects?.state.active);
        statusRefresh.setView({ visible: Boolean(opts.shown?.()) && document.visibilityState !== "hidden", open });
      }
      const gitHistory = root.GitHistory ? root.GitHistory.createGitHistory({ client, t, onChange: () => renderExplorer() }) : null;
      const gitCommit = root.GitCommit ? root.GitCommit.createGitCommit({ client, t, onChange: () => renderExplorer() }) : null;
      let branchOpen = 0;
      let gitView = "files";   // "files" | "changes" | "history": what an explicitly opened Git project shows under its header
      const validStop = (stop) => stop.kind !== "tab" || Boolean(store.get(stop.id));
      const here = () => (explorer.root ? { kind: "loc", root: explorer.root, path: explorer.path } : null);
      function syncNav() {
        if (!navButtons) return;
        navButtons.back.disabled = !historyCan(explorer.hist, -1, validStop);
        navButtons.forward.disabled = !historyCan(explorer.hist, 1, validStop);
      }
      const record = (stop) => { explorer.hist = historyPush(explorer.hist, stop); syncNav(); };
      try {
        const saved = JSON.parse(storageLocal?.getItem(SORT_KEY) || "null");
        if (saved && (saved.by === "name" || saved.by === "date")) { explorer.sortBy = saved.by; explorer.desc = Boolean(saved.desc); }
      } catch { /* ignore */ }
      const rootLabel = (rootId) => { const r = explorer.roots.find((x) => x.id === rootId); return r ? nameOfRoot(r) : rootId || ""; };
      function ensure() {
        const agent = opts.agent();
        if (!agent) return;
        if (explorer.state === "idle" || (agent && explorer.agent !== agent)) loadRoots(agent);
      }
      async function loadRoots(agent) {
        const token = ++explorer.token;
        if (explorer.agent && explorer.agent !== agent) explorer.hist = historyNew();  // another agent: another history
        if (gitProjects && gitProjects.state.agent !== agent) gitProjects.reset(agent);
        if (gitChanges && gitChanges.state.agent !== agent) { gitView = "files"; gitChanges.reset(agent); gitHistory?.reset(agent); gitCommit?.reset(agent); }
        explorer.agent = agent;
        explorer.state = "loading";
        renderExplorer();
        try {
          const data = await client.roots(agent);
          if (token !== explorer.token) return;
          explorer.roots = data.roots || [];
          if (gitProjects && explorer.roots.some((r) => r.kind === "backend") && gitProjects.state.pins.status === "idle") gitProjects.loadPins();   // local list only
          const kept = explorer.root && explorer.roots.some((r) => r.id === explorer.root);
          const saved = kept ? explorer.root : explorer.roots[0]?.id || null;
          explorer.root = saved;
          if (!kept) explorer.path = "";
          if (!saved) { explorer.state = "ready"; explorer.entries = []; renderExplorer(); return; }
          await loadList(explorer.root, explorer.path, { keepBranchOpen: true });
        } catch (error) {
          if (token !== explorer.token) return;
          explorer.state = "error";
          explorer.error = error.message;
          renderExplorer();
        }
      }
      async function loadList(rootId, path, { remember = true, keepBranchOpen = false } = {}) {
        if (!keepBranchOpen) branchOpen++;
        const token = ++explorer.token;
        explorer.notice = "";
        explorer.failure = null;
        explorer.root = rootId;
        explorer.path = normalizePath(path);
        gitProjects?.navigated(rootId, explorer.path);
        if (gitView !== "files") { gitView = "files"; gitChanges?.forget(); gitHistory?.forget(); gitCommit?.close(); }   // moving to a folder shows its files
        if (remember) record(here());
        explorer.state = "loading";
        renderExplorer();
        try {
          const data = await client.list(explorer.agent, rootId, explorer.path);
          if (token !== explorer.token) return;
          explorer.rawEntries = data.entries;
          explorer.entries = sortEntries(data.entries, explorer.sortBy, explorer.desc);
          explorer.truncated = Boolean(data.truncated);
          explorer.state = "ready";
          refreshRootsQuietly();  // a backend that was just allowed loses its lock
        } catch (error) {
          if (token !== explorer.token) return;
          explorer.state = "error";
          explorer.error = error.code === "declined" ? t("Browsing was not allowed.") : error.message;
          explorer.failure = { status: error.status, code: error.code };
          explorer.entries = [];
        }
        renderExplorer();
      }
      async function refreshRootsQuietly() {
        try {
          const data = await client.roots(explorer.agent);
          const before = JSON.stringify(explorer.roots);
          explorer.roots = data.roots || explorer.roots;
          if (JSON.stringify(explorer.roots) !== before) renderExplorer();
        } catch { /* the lock icon stays as it was */ }
      }
      const ROOT_ICONS = { mind_palace: "palace", conversations: "chat", agent: "robot", uploads: "upload", recall_docs: "book" };
      const rootIcon = (r) => (isLocked(r) ? "lock" : (r.kind === "source" && ROOT_ICONS[r.id]) || "server");
      // `background`: the data was refreshed in place. The scrolled box keeps its position (the browser clamps it when the list got
      // shorter) and the focus stays only where it already was: nothing is focused or scrolled into view for the person.
      function renderExplorer({ background = false } = {}) {
        const filesBody = opts.mount();
        if (!filesBody) return;
        const box = background ? scroller(filesBody) : null;
        const kept = box ? box.scrollTop : 0;
        // a redraw replaces every control: keep the focus on the Git control that had it (data-gp), also across the redraws of a slow read
        const held = document.activeElement;
        if (!focusKey && held && filesBody.contains?.(held) && held.dataset?.gp) focusKey = held.dataset.gp;
        closeMenu();
        const nodes = [];
        if (explorer.agent) {
          const heading = el("p", "fp-agent");
          heading.append(agentAvatar(explorer.agent), el("span", "fp-agent-text", t("Files of {name}", { name: agentName(explorer.agent) })));
          nodes.push(heading);
        }
        const bar = el("div", "fp-explorerbar");
        bar.setAttribute("role", "toolbar");
        bar.setAttribute("aria-label", t("Locations"));
        navButtons = { back: iconButton("arrowleft", t("Back"), () => navigate(-1)), forward: iconButton("arrowright", t("Forward"), () => navigate(1)) };
        navButtons.back.classList.add("fp-nav");
        navButtons.forward.classList.add("fp-nav");
        bar.append(navButtons.back, navButtons.forward);
        syncNav();
        // locations that need approval (the lock) always come last; each group keeps the order the server gave
        const ordered = orderRoots(explorer.roots);
        const current = explorer.roots.find((r) => r.id === explorer.root);
        if (ordered.length) {
          const picker = el("button", "fp-rootbtn");
          picker.type = "button";
          picker.setAttribute("aria-haspopup", "menu");
          picker.setAttribute("aria-expanded", "false");
          picker.title = t("Locations");
          picker.append(icon(current ? rootIcon(current) : "folder"), el("span", "fp-rootlabel", current ? nameOfRoot(current) : t("Locations")), icon("chevron"));
          picker.addEventListener("click", () => openMenu(picker, ordered.map((r) => ({
            label: nameOfRoot(r), icon: rootIcon(r), checked: r.id === explorer.root, hint: isLocked(r) ? t("Needs your approval") : "",
            onPick: () => loadList(r.id, ""),
          })), { label: t("Locations") }));
          bar.append(picker);
        }
        if (explorer.root) {
          const nav = el("nav", "fp-crumbs");
          nav.setAttribute("aria-label", t("Path"));
          const all = breadcrumbs("/", explorer.path);
          collapseCrumbs(all, 4).forEach((crumb, index, shown) => {
            if (index > 1) nav.append(el("span", "fp-sep", "/"));
            if (crumb.ellipsis) {
              const more = el("button", "fp-crumb fp-crumb-more", "\u2026");
              more.type = "button";
              more.title = crumb.hidden.map((c) => c.label).join(" / ");
              more.setAttribute("aria-haspopup", "menu");
              more.addEventListener("click", () => openMenu(more, crumb.hidden.map((c) => ({ label: c.label, icon: "folder", onPick: () => loadList(explorer.root, c.path) })), { label: t("Path") }));
              nav.append(more);
              return;
            }
            const last = index === shown.length - 1;
            const button = el("button", "fp-crumb", crumb.label);
            button.type = "button";
            button.title = crumb.path || crumb.label;
            if (last) button.setAttribute("aria-current", "page");
            else button.addEventListener("click", () => loadList(explorer.root, crumb.path));
            nav.append(button);
          });
          bar.append(nav);
          bar.append(iconButton("refresh", t("Refresh"), () => { if (gitView === "history" && gitCommit?.state.place && gitProjects?.state.active) gitCommit.retry(); else if (gitView === "history" && gitProjects?.state.active) gitHistory.restart(); else if (gitView === "changes" && gitProjects?.state.active) gitChanges.refresh(gitProjects.state.active.root, gitProjects.state.active.path); else loadList(explorer.root, explorer.path); if (gitProjects && gitProjects.state.pins.status !== "loading" && explorer.roots.some((r) => r.kind === "backend")) gitProjects.loadPins(); }));
          const sortButton = iconButton("sort", t("Sort by"));
          sortButton.setAttribute("aria-haspopup", "menu");
          sortButton.setAttribute("aria-expanded", "false");
          sortButton.addEventListener("click", () => openMenu(sortButton, SORT_CHOICES.map((choice) => ({
            label: t(choice.label), checked: sameSort(choice, explorer.sortBy, explorer.desc), onPick: () => setSort(choice.by, choice.desc),
          })), { label: t("Sort by"), align: "right" }));
          bar.append(sortButton);
        }
        nodes.push(bar);
        if (explorer.notice) {
          const notice = el("p", "fp-note fp-notice", explorer.notice);
          notice.setAttribute("role", "status");
          nodes.push(notice);
        }
        const gitNode = gitSection();
        if (gitNode) nodes.push(gitNode);
        const list = el("div", "fp-list");
        list.setAttribute("aria-busy", String(explorer.state === "loading"));
        if (gitView === "changes" && gitChanges && gitProjects?.state.active) {
          list.setAttribute("aria-busy", String(gitChanges.state.status === "loading"));
          const header = root.GitProjects.view(gitProjects.state, { root: explorer.root, path: explorer.path, rootInfo: explorer.roots.find((r) => r.id === explorer.root) }, t).branch;
          const known = gitProjects.state.active.project?.branches || [];
          list.append(root.GitChangesView.draw({ el, icon, t }, root.GitChanges.view(gitChanges.state, t, { headerLabel: header?.label, branches: known }), {
            setMode: (id) => { focusKey = `mode:${id}`; gitChanges.setMode(id); },
            pickRef: (anchor, choices) => openMenu(anchor, choices.map((c) => ({
              label: c.name, icon: "branch", checked: c.checked, onPick: () => { focusKey = "ref"; gitChanges.setRef(c.name); },
            })), { label: t("Choose a branch to compare with") }),
            setView: (id) => { focusKey = `view:${id}`; gitChanges.setView(id); },
            toggleFolder: (path) => { focusKey = `fold:${path}`; gitChanges.toggleFolder(path); },
            toggleGroup: (id) => { focusKey = `group:${id}`; gitChanges.toggleGroup(id); },
            foldAll: (paths, folded) => gitChanges.setAllFolders(paths, folded),
            ...changeOpeners(),
          }));
        } else if (gitView === "history" && gitCommit?.state.place && gitProjects?.state.active) {
          list.setAttribute("aria-busy", String(gitCommit.state.status === "loading"));
          list.append(root.GitCommitView.draw({ el, icon, t }, root.GitCommit.view(gitCommit.state, t), {
            back: () => closeCommit(),
            retry: () => { focusKey = "commit:retry"; gitCommit.retry(); },
            copy: (id) => copyCommitId(id),
            setParent: (n) => { focusKey = `parent:${n}`; gitCommit.setParent(n); },
            setView: (id) => { focusKey = `view:${id}`; gitCommit.setView(id); },
            toggleFolder: (path) => { focusKey = `fold:${path}`; gitCommit.toggleFolder(path); },
            foldAll: (paths, folded) => gitCommit.setAllFolders(paths, folded),
            ...changeOpeners("commit"),
          }));
        } else if (gitView === "history" && gitHistory && gitProjects?.state.active) {
          list.setAttribute("aria-busy", String(gitHistory.state.status === "loading"));
          const header = root.GitProjects.view(gitProjects.state, { root: explorer.root, path: explorer.path, rootInfo: explorer.roots.find((r) => r.id === explorer.root) }, t).branch;
          list.append(root.GitHistoryView.draw({ el, icon, t }, root.GitHistory.view(gitHistory.state, t, { headerLabel: gitHistory.state.place?.branch ?? header?.label }), {
            loadMore: () => { focusKey = root.GitHistoryView.MORE_KEY; gitHistory.loadMore(); },
            restart: () => { focusKey = "history:restart"; gitHistory.restart(); },
            openCommit: (row) => openCommit(row),
          }));
        } else if (explorer.state === "loading") list.append(el("p", "fp-note", t("Loading…")));
        else if (explorer.state === "error") {
          const note = el("p", "fp-note fp-error", explorer.error);
          note.setAttribute("role", "alert");
          list.append(note);
        } else if (!explorer.roots.length) list.append(el("p", "fp-note", t("No locations are available.")));
        else {
          const ul = el("ul", "fp-entries");
          if (explorer.path) {
            const li = el("li");
            const up = el("button", "fp-entry");
            up.type = "button";
            up.append(icon("back"), el("span", "fp-name", ".."), el("span", "fp-size"), el("span", "fp-date"));
            up.addEventListener("click", () => loadList(explorer.root, parentPath(explorer.path)));
            li.append(up);
            ul.append(li);
          }
          for (const entry of explorer.entries) ul.append(entryRow(entry));
          if (!explorer.entries.length) list.append(el("p", "fp-note", t("This folder is empty.")));
          list.append(ul);
          if (explorer.truncated) list.append(el("p", "fp-note", t("Only the first entries are shown.")));
        }
        nodes.push(list);
        filesBody.replaceChildren(...nodes);
        if (keepScroll !== null) { scroller(filesBody).scrollTop = keepScroll; keepScroll = null; }
        markSelected();
        if (gitProjects) restoreGitFocus(filesBody, background);
        if (box) box.scrollTop = kept;
        if (!filesBody.dataset.openRowKeys) { filesBody.dataset.openRowKeys = "1"; filesBody.addEventListener("keydown", openRowKeys); }
        if (gitCommit && !filesBody.dataset.commitKeys) { filesBody.dataset.commitKeys = "1"; filesBody.addEventListener("keydown", commitKeys); }
      }
      // Open a Git project for `agent` (the roots are read first when the explorer shows another agent or none yet).
      // `section: "changes"` (the task card) lands on the local Changes of the project once it was found; any other open shows Files.
      // Resolves to true, or to the reason nothing was opened: agent (another one on screen), root, project (failed or superseded discovery), panel.
      async function openProjectFor(agent, rootId, path, { section = "files" } = {}) {
        if (!agent || !gitProjects) return "panel";
        if (explorer.agent !== agent || explorer.state !== "ready") await loadRoots(agent);   // also when a read started by opening the panel is still running
        if (explorer.agent !== agent) return "agent";
        if (!explorer.roots.some((r) => r.id === rootId)) return "root";
        return (await openProject(rootId, path, section)) ? true : "project";
      }
      // The id of the root a link names: a source of that name wins over a terminal backend of the same name (the order of fetch_file).
      // The roots are read first when the explorer shows another agent or none yet. Resolves {ok: true, rootId} or {ok: false, reason}.
      async function pickRoot(agent, token, { backendOnly = false } = {}) {
        if (!agent) return { ok: false, reason: "panel" };
        if (explorer.agent !== agent || explorer.state !== "ready") await loadRoots(agent);
        if (explorer.agent !== agent) return { ok: false, reason: "agent" };
        const found = (!backendOnly && explorer.roots.find((r) => r.kind === "source" && r.id === token)) || explorer.roots.find((r) => r.kind === "backend" && (r.id === `backend:${token}` || (!backendOnly && r.id === token)));
        if (found) return { ok: true, rootId: found.id };
        return { ok: false, reason: explorer.roots.length || explorer.state === "ready" ? "root" : "failed" };
      }
      // Show folder `path` of `rootId` for `agent` (a link to a folder, or the parent of a file that is gone). A folder that does not exist
      // is replaced by its nearest existing parent. `missingMessage` stays under the bar until the next navigation when the
      // original file was missing or the folder itself had to be replaced. Resolves {ok: true, up} (`up`: a parent is shown instead) or
      // {ok: false, reason: agent | declined | protected | missing | failed}.
      async function showFolder(agent, rootId, path, { fileMissing, missingMessage }) {
        if (!agent || explorer.agent !== agent || !explorer.roots.some((r) => r.id === rootId)) return { ok: false, reason: "agent" };
        let target = normalizePath(path), up = false;
        for (;;) {
          const loading = loadList(rootId, target, { remember: false });
          const token = explorer.token;
          await loading;
          if (token !== explorer.token) return { ok: false, reason: "failed" };
          if (explorer.state === "ready") break;
          const failure = explorer.failure;
          const missing = failure?.status === 404 && failure.code === "not found";
          if (missing && target) { target = parentPath(target); up = true; continue; }
          const reason = failure?.code === "declined" ? "declined" : failure?.status === 403 ? "protected" : missing ? "missing" : "failed";
          return { ok: false, reason };
        }
        record(here());
        if (fileMissing || up) { explorer.notice = missingMessage; renderExplorer(); }
        return { ok: true, up };
      }
      // ---- saved Git projects (state and rules in gitprojects.js; this is only the drawing and the wiring)
      let focusKey = "";
      async function openProject(rootId, path, section = "files") {   // a fresh discovery first; the folder is shown only when it succeeded
        const mine = ++branchOpen;
        const agent = explorer.agent;
        const current = () => mine === branchOpen && opts.agent() === agent;
        const project = await gitProjects.open(rootId, path, current);
        if (!project || !current()) return false;
        focusKey = "branch";
        await loadList(rootId, path);
        const active = gitProjects.state.active;
        if (section === "changes" && explorer.agent === agent && active?.root === rootId && active.path === normalizePath(path)) showSection("changes");   // not when another project or agent took over meanwhile
        return true;
      }
      // Chat links and branch-only picker rows both go through openAddress. Keep the click current through
      // resolve, discovery, navigation and the first History page, not just the final network request.
      async function openBranchHistory(agent, backend, path, branch) {
        if (!gitProjects || !gitHistory) return addressFailure("panel");
        const mine = ++branchOpen;
        const live = () => mine === branchOpen && opts.agent() === agent && opts.shown();
        try {
          const picked = await pickRoot(agent, backend, { backendOnly: true });
          if (!live()) return addressFailure("superseded");
          if (!picked.ok) return addressFailure(picked.reason, { root: backend });
          const place = await client.resolve(agent, picked.rootId, path);
          if (!live()) return addressFailure("superseded");
          if (place.root !== picked.rootId || typeof place.path !== "string") return addressFailure("failed");
          const project = await gitProjects.open(place.root, place.path, live);
          if (!live()) return addressFailure("superseded");
          if (!project) {
            const error = gitProjects.state.attempt?.error;
            return error ? { ok: false, reason: error.reason || error.kind, message: error.message } : addressFailure("failed");
          }
          await loadList(place.root, place.path, { keepBranchOpen: true });
          if (!live()) return addressFailure("superseded");
          gitView = "history";
          focusKey = "section:history";
          const pending = gitHistory.open(place.root, place.path, branch);
          const current = gitHistory.state.place;
          const data = await pending;
          if (!live() || gitView !== "history" || gitHistory.state.place !== current) return addressFailure("superseded");
          if (data) return { ok: true };
          const error = gitHistory.state.error;
          return error ? { ok: false, reason: error.reason || error.kind, message: error.message } : addressFailure("failed");
        } catch (error) {
          if (!live()) return addressFailure("superseded");
          if (error.status === 400) return addressFailure(error.reason === "outside" ? "outside" : "invalid");
          return addressFailure(error.code === "declined" ? "declined" : error.status === 403 ? "protected" : "failed");
        }
      }
      // The project's own sections: Files, Changes and History, each read only on an explicit action. Leaving one drops its answers.
      function loadHistory() {
        const active = gitProjects.state.active;
        if (active) gitHistory.open(active.root, active.path);
      }
      function loadChanges() {
        const active = gitProjects.state.active;
        if (active) gitChanges.load(active.root, active.path);
      }
      // ---- the detail of one commit (state in gitcommit.js, drawing in gitcommitview.js). The loaded history stays where it is while
      // the detail is open, so Back (or Esc) shows the same pages, scroll and focused row again without reading anything.
      let keepScroll = null, savedScroll = 0, openedFrom = "";
      const scroller = (body) => body.closest?.("#fp-panel-files") || body.parentElement || body;
      function openCommit(row) {
        const active = gitProjects?.state.active;
        if (!gitCommit || !active || gitHistory.state.status !== "ready") return;
        const body = opts.mount();
        savedScroll = body ? scroller(body).scrollTop : 0;
        openedFrom = `commit:${row.id}`;
        focusKey = "commit:back";
        keepScroll = 0;
        const branch = gitHistory.state.place?.branch;
        gitCommit.open(active.root, active.path, { commit: row.id, parents: row.parents, ...(branch != null ? { history_branch: branch, history_tip: gitHistory.state.tip } : {}) });
      }
      // The context a row of the Git lists is drawn in, to come back to it from a diff tab (see originMatches).
      function originContext() {
        const place = gitProjects?.state.active;
        if (!place || !gitChanges || gitView === "files") return null;
        const detail = gitView === "history" && gitCommit?.state.place ? gitCommit.state : null;
        if (gitView === "history" && !detail) return null;
        const compare = gitView === "changes" && gitChanges.state.mode === "compare";
        return { agent: explorer.agent, root: place.root, repo: place.path, view: gitView, mode: gitView === "changes" ? gitChanges.state.mode : "", ref: compare ? gitChanges.state.ref : "", commit: detail ? detail.commit : "", parent: detail ? (detail.parent ?? null) : null, history_branch: detail?.place.history_branch, history_tip: detail?.place.history_tip };
      }
      function captureOrigin(key) {
        const context = originContext();
        const body = opts.mount();
        return key && context && body ? { ...context, key, scroll: scroller(body).scrollTop } : null;
      }
      const originHolds = (origin) => originMatches(origin, originContext());
      // Shows the row again (scroll first, then focus) when the context is the same and the row is still drawn; false otherwise,
      // and then nothing is read, changed or focused here.
      function restoreOrigin(origin) {
        const body = opts.mount();
        if (!body || !originHolds(origin)) return false;
        const row = Array.from(body.querySelectorAll?.("[data-gp]") || []).find((node) => node.dataset.gp === origin.key);
        if (!row) return false;
        scroller(body).scrollTop = origin.scroll;
        row.focus?.({ preventScroll: true });
        return true;
      }
      // Up and Down move the focus among the rows that open a diff and are drawn now; Enter and Space stay native.
      function openRowKeys(event) {
        const current = event.target;
        if (!current?.matches?.("button.fp-chopen")) return;
        const rows = Array.from(event.currentTarget.querySelectorAll("button.fp-chopen"));
        const next = nextOpenRow(rows, current, event.key, event);
        if (!next) return;
        event.preventDefault();
        next.focus();
      }
      function closeCommit() {
        if (!gitCommit?.state.place) return;
        focusKey = openedFrom;
        keepScroll = savedScroll;
        gitCommit.close();
      }
      function commitKeys(event) {
        if (event.key !== "Escape" || !gitCommit?.state.place || gitView !== "history") return;
        if (document.querySelector?.(".fp-menu")) return;   // an open menu takes its own Escape
        event.preventDefault();
        event.stopPropagation();
        closeCommit();
      }
      // Copies the full id: the clipboard where the page is secure, else a hidden field; when neither works the id is shown to select.
      async function copyCommitId(id) {
        focusKey = "commit:copy";
        let ok = false;
        if (window.isSecureContext && navigator.clipboard?.writeText) { try { await navigator.clipboard.writeText(id); ok = true; } catch { ok = false; } }
        if (!ok) {
          const box = document.createElement("textarea");
          box.value = id;
          box.setAttribute("readonly", "");
          box.style.cssText = "position:fixed;top:0;left:0;opacity:0;pointer-events:none";
          document.body.append(box);
          box.select();
          try { ok = Boolean(document.execCommand("copy")); } catch { ok = false; }
          box.remove();
        }
        gitCommit.setCopy(ok ? "done" : "failed");
      }
      function showSection(id) {
        branchOpen++;
        if (id === gitView) return;
        gitView = id;
        focusKey = `section:${id}`;
        if (id !== "changes") gitChanges.forget();
        if (id !== "history") gitHistory?.forget();
        gitCommit?.close();
        if (id === "changes") loadChanges();
        else if (id === "history") loadHistory();
        else renderExplorer();
      }
      function gitSection() {
        const gp = root.GitProjects;
        if (!gitProjects || !explorer.root) return null;
        const info = explorer.roots.find((r) => r.id === explorer.root);
        const v = gp.view(gitProjects.state, { root: explorer.root, path: explorer.path, rootInfo: info }, t);
        if (!v.visible) return null;
        const keep = (key) => { focusKey = key; };
        const section = el("section", "fp-git");
        section.setAttribute("aria-label", t("Git projects"));
        const head = el("div", "fp-githead");
        const toggle = el("button", "fp-gitbtn");
        toggle.type = "button";
        toggle.dataset.gp = "toggle";
        toggle.setAttribute("aria-expanded", String(v.expanded));
        toggle.append(icon("branch"), el("span", "fp-gitlabel", t("Git projects")), el("span", "fp-count", String(v.count)), icon("chevron"));
        toggle.addEventListener("click", () => { keep("toggle"); gitProjects.setExpanded(!v.expanded); });
        head.append(toggle);
        if (v.actions.length) {
          const more = iconButton("more", t("Project actions"));
          more.dataset.gp = "actions";
          more.setAttribute("aria-haspopup", "menu");
          more.setAttribute("aria-expanded", "false");
          more.addEventListener("click", () => openMenu(more, v.actions.map((a) => ({
            label: a.label, icon: a.id === "show" ? "branch" : "folder",
            onPick: () => {
              keep("actions");
              if (a.id === "show") { branchOpen++; gitProjects.open(explorer.root, explorer.path); }
              else if (a.id === "save-here") gitProjects.save(explorer.root, explorer.path);
              else gitProjects.remove(explorer.root, explorer.path);
            },
          })), { label: t("Project actions"), align: "right" }));
          head.append(more);
        }
        section.append(head);
        if (v.branch) {
          const row = el("div", "fp-gitbranch");
          const pick = el("button", "fp-gitbtn fp-gitpick");
          pick.type = "button";
          pick.dataset.gp = "branch";
          pick.title = t("Branches and worktrees");
          pick.setAttribute("aria-haspopup", "menu");
          pick.setAttribute("aria-expanded", "false");
          pick.append(icon("branch"), el("span", "fp-gitlabel", v.branch.label), icon("chevron"));
          const { worktrees, branches, explanation, notes } = v.branch.choices;
          pick.addEventListener("click", () => openMenu(pick, [
            ...(worktrees.length ? [{ heading: t("Worktrees") }] : []),
            ...worktrees.map((w) => ({
              label: w.label, detail: w.detail, icon: w.locked ? "lock" : "branch", checked: w.current, hint: w.locked ? t("Locked worktree") : "",
              info: !w.open,
              onPick: () => { keep("branch"); openProject(v.branch.root, w.path); },
            })),
            ...(branches.length ? [{ heading: t("Branches without an accessible worktree") }, { note: explanation }] : []),
            ...branches.map((b) => ({ label: b.label, icon: "branch", info: !gitHistory || !b.open,
              checked: b.label === gitHistory?.state.place?.branch ? true : undefined,
              onPick: () => api.openAddress({ agent: explorer.agent, root: v.branch.root.slice("backend:".length), path: v.branch.path || ".", branch: b.label }),
            })),
            ...notes.map((n) => ({ heading: n })),
          ], { label: t("Branches and worktrees") }));
          row.append(pick);
          section.append(row);
          if (gitChanges) {   // only wired sections are offered
            const nav = el("div", "fp-gitnav");
            nav.setAttribute("role", "group");
            nav.setAttribute("aria-label", t("Project sections"));
            for (const [id, label] of [["files", t("Files")], ["changes", t("Changes")], ...(gitHistory ? [["history", t("History")]] : [])]) {
              const b = el("button", "fp-gitseg", label);
              const count = id === "changes" ? root.GitChanges.tabCount(gitChanges.state) : null;
              if (count) { b.append(el("span", "fp-gitcount", count.label)); b.setAttribute("aria-label", root.GitChangesView.tabAria({ t }, label, count)); }
              b.type = "button";
              b.dataset.gp = `section:${id}`;
              b.setAttribute("aria-pressed", String(gitView === id));
              b.addEventListener("click", () => showSection(id));
              nav.append(b);
            }
            section.append(nav);
            const branch = gitHistory?.state.place?.branch;
            if (gitView === "history" && branch != null) section.append(el("p", "fp-note", t("Read-only history: {branch}", { branch })));
          }
        }
        if (v.attempt) {
          const note = el("p", v.attempt.status === "error" ? "fp-note fp-error" : "fp-note", v.attempt.status === "error" ? v.attempt.error.message : t("Checking the project…"));
          note.setAttribute(v.attempt.status === "error" ? "role" : "aria-live", v.attempt.status === "error" ? "alert" : "polite");
          section.append(note);
        }
        if (v.notice) { const note = el("p", "fp-note fp-error", v.notice.message); note.setAttribute("role", "alert"); section.append(note); }
        if (v.expanded) {
          const body = el("div", "fp-gitbody");
          if (v.pinsError) body.append(el("p", "fp-note fp-error", v.pinsError.message));
          else if (v.pinsLoading) body.append(el("p", "fp-note", t("Loading…")));
          else if (v.empty && !v.pins.length) body.append(el("p", "fp-note", t("No saved projects. Use the actions menu to save a folder.")));
          const ul = el("ul", "fp-entries fp-gitlist");
          for (const pin of v.pins) {
            const li = el("li");
            const rowEl = el("div", "fp-row");
            const open = el("button", "fp-entry fp-gitpin");
            open.type = "button";
            open.dataset.gp = `pin:${pin.key}`;
            if (pin.here) open.setAttribute("aria-current", "true");
            open.title = pin.locked ? t("Needs your approval") : pin.detail;
            const text = el("span", "fp-name", pin.name);
            text.append(el("small", "fp-menudetail", pin.detail));
            open.append(icon(pin.locked ? "lock" : "branch"), text, el("span", "fp-size"), el("span", "fp-date"));
            open.addEventListener("click", () => { keep(open.dataset.gp); openProject(pin.root, pin.path); });
            const unpin = iconButton("close", t("Remove {name} from saved projects", { name: pin.name }), () => { keep("toggle"); gitProjects.remove(pin.root, pin.path); });
            rowEl.append(open, unpin);
            li.append(rowEl);
            ul.append(li);
          }
          if (v.pins.length) body.append(ul);
          if (v.hiddenNote) body.append(el("p", "fp-note", v.hiddenNote));
          section.append(body);
        }
        return section;
      }
      function restoreGitFocus(filesBody, quiet = false) {
        if (!focusKey) return;
        const key = focusKey;
        focusKey = "";
        for (const node of filesBody.querySelectorAll?.("[data-gp]") || []) if (node.dataset.gp === key) { node.focus?.(quiet ? { preventScroll: true } : undefined); return; }
      }
      function setSort(by, desc) {
        explorer.sortBy = by;
        explorer.desc = desc;
        try { storageLocal?.setItem(SORT_KEY, JSON.stringify({ by, desc })); } catch { /* ignore */ }
        explorer.entries = sortEntries(explorer.rawEntries, by, desc);
        renderExplorer();
      }
      // A local change row opens as a diff tab: one click previews, a native second click or a double click keeps it.
      function changeCard(entry) {
        const place = gitProjects?.state.active;
        const plan = root.GitDiffTab?.plan(entry);
        if (!place || !plan) return null;
        return root.GitDiffTab.card({ agent: explorer.agent, root: place.root, repo: place.path, plan, t });
      }
      // A file of the Branch comparison on screen: the branch is the one whose answer is drawn (never a default).
      function compareCard(file) {
        const place = gitProjects?.state.active;
        const shown = gitChanges?.state.compare;
        const ref = shown?.status === "ready" ? shown.data?.reference?.name : null;
        const plan = root.GitDiffTab?.branchPlan(file, ref);
        if (!place || !plan || ref !== gitChanges.state.ref) return null;
        return root.GitDiffTab.card({ agent: explorer.agent, root: place.root, repo: place.path, plan, t });
      }
      // A file of the commit detail on screen: the exact commit and the parent whose answer is drawn (null for a root commit).
      function commitCard(file) {
        const place = gitProjects?.state.active;
        const shown = gitCommit?.state;
        const got = shown?.status === "ready" ? shown.data : null;
        if (!place || !got || got.commit?.commit !== shown.commit || (got.parent ?? null) !== (shown.parent ?? null)) return null;
        const plan = root.GitDiffTab?.commitPlan(file, { commit: shown.commit, parent: got.parent ?? null, history_branch: shown.place.history_branch, history_tip: shown.place.history_tip });
        return plan ? root.GitDiffTab.card({ agent: explorer.agent, root: place.root, repo: place.path, plan, t }) : null;
      }
      function changeOpeners(kind = "changes") {
        if (!root.GitDiffTab || !root.DiffViewer) return {};
        if (kind === "commit") {
          return {
            canOpenCompare: (file) => Boolean(commitCard(file)),
            openCompare: (file, event, key) => { gesture.clear(); const card = commitCard(file); const origin = card ? captureOrigin(key) : null; const tab = card && openCard(card, { preview: true }); if (tab) tab.origin = origin; if (tab?.preview) gesture.note(event, tab.id); if (tab && store.active === tab.id) panels.get(tab.id)?.focusContent?.(); },
            keepCompare: (file) => { const card = commitCard(file); if (card) keepKey(tabKey(card)); },
          };
        }
        const preview = (card, event, key) => {
          gesture.clear();
          const origin = card ? captureOrigin(key) : null;   // before the panel changes
          const tab = card && openCard(card, { preview: true });
          if (tab) tab.origin = origin;
          if (tab?.preview) gesture.note(event, tab.id);
          if (tab && store.active === tab.id) panels.get(tab.id)?.focusContent?.();   // so Esc works at once
        };
        const keep = (card) => { if (card) keepKey(tabKey(card)); };
        return {
          canOpen: (entry) => Boolean(changeCard(entry)),
          openChange: (entry, event, key) => preview(changeCard(entry), event, key),
          keepChange: (entry) => keep(changeCard(entry)),
          canOpenCompare: (file) => Boolean(compareCard(file)),
          openCompare: (file, event, key) => preview(compareCard(file), event, key),
          keepCompare: (file) => keep(compareCard(file)),
        };
      }
      function entryRow(entry) {
        const li = el("li");
        const isDir = entry.type === "dir";
        const binary = !isDir && guessKind(entry.name) === "binary";
        const row = el("div", "fp-row");
        const main = el("button", "fp-entry");
        main.type = "button";
        if (!isDir) main.dataset.key = tabKey({ agent: explorer.agent, root: explorer.root, path: joinPath(explorer.path, entry.name) });
        main.append(icon(fileIconName(entry.name, isDir)), el("span", "fp-name", entry.name),
          el("span", "fp-size", isDir ? "" : formatSize(entry.size)), el("span", "fp-date", formatDate(entry.mtime)));
        if (isDir) main.classList.add("fp-dir");
        main.addEventListener("click", (event) => {
          gesture.clear();
          if (isDir) loadList(explorer.root, joinPath(explorer.path, entry.name));
          else if (binary) download(explorer.root, joinPath(explorer.path, entry.name), explorer.agent);
          else {
            const tab = openCard({ root: explorer.root, path: joinPath(explorer.path, entry.name), name: entry.name, agent: explorer.agent }, { preview: true });
            if (tab?.preview) gesture.note(event, tab.id);
          }
        });
        // a second click that still reaches the row keeps the preview (the first one usually already shows the document)
        if (!isDir && !binary) main.addEventListener("dblclick", () => keepKey(main.dataset.key));
        row.append(main);
        if (binary) {
          const link = iconButton("download", t("Download {name}", { name: entry.name }));
          link.addEventListener("click", () => download(explorer.root, joinPath(explorer.path, entry.name), explorer.agent));
          row.append(link);
        }
        li.append(row);
        return li;
      }
      // a step of the history: back to a folder (no new stop is recorded) or to a tab
      const go = (stop) => loadList(stop.root, stop.path, { remember: false });
      return {
        state: explorer, ensure, openProjectFor, openBranchHistory, pickRoot, showFolder, cancelBranchOpen: () => { branchOpen++; }, render: renderExplorer, syncRefresh, dispose: () => { branchOpen++; gitHistory?.forget(); statusRefresh?.dispose(); gitCommit?.dispose(); }, record, here, syncNav, go, validStop, restoreOrigin, originHolds,
        history: () => explorer.hist, setHistory: (h) => { explorer.hist = h; syncNav(); },
      };
    }
    let panelEl = null, tabbar = null, tablist = null, body = null, toggle = null, filesPanel = null, filesBody = null;

    const IS_PANE_PAGE = document.documentElement.classList.contains("pane");   // a split-view pane never owns a files panel
    const SHARED_OPEN_KEY = "filePanelSharedOpen";
    const PANE_MIN_PX = 280;
    // The split view: the panel is shared by all panes, an agent switcher and one explorer per agent that has a pane (see setShared)
    const shared = { on: false, agents: [], sections: new Map(), panes: 0, sel: { selected: "", manual: false, focus: "" } };
    const switcher = el("div", "fp-agentbar");
    switcher.setAttribute("role", "tablist");
    switcher.hidden = true;
    const splitApi = () => (typeof globalThis !== "undefined" ? globalThis.SplitView : undefined);

    const isOpen = () => document.documentElement.classList.contains("filepanel-open");
    const isNarrow = () => window.matchMedia("(max-width: 800px)").matches;

    function setOpen(open, { remember = true } = {}) {
      if (IS_PANE_PAGE) return;
      if (!open) currentExplorer()?.cancelBranchOpen();
      document.documentElement.classList.toggle("filepanel-open", open);
      if (panelEl) panelEl.hidden = !open;
      if (toggle) {
        toggle.setAttribute("aria-expanded", String(open));
        if (open) delete toggle.dataset.dot;
      }
      if (remember) { try { storageLocal?.setItem(shared.on ? SHARED_OPEN_KEY : OPEN_KEY, open ? "1" : "0"); } catch { /* ignore */ } }
      if (open) { ensureExplorer(); renderTabs(); }
      syncRefreshes();
      splitApi()?.pushLayout?.();   // the files button of the rightmost pane shows whether the panel is open
    }

    // ---- width: a handle on the left edge, like the side panel's
    // as wide as 900 px or 70 % of the window, but never so wide that the chat column drops below --chat-min
    function widthMax() {
      const root = document.documentElement;
      const sidebar = root.classList.contains("panel-collapsed") ? 0 : (document.querySelector("#app > aside")?.getBoundingClientRect().width ?? 300);
      const chatMin = shared.on ? PANE_MIN_PX * Math.max(1, shared.panes) : parseInt(getComputedStyle(root).getPropertyValue("--chat-min"), 10) || 400;
      return Math.max(WIDTH_MIN, Math.min(900, Math.round(window.innerWidth * 0.7), Math.round(window.innerWidth - sidebar - chatMin)));
    }
    function applyWidth(px) {
      const value = Math.min(widthMax(), Math.max(WIDTH_MIN, Math.round(px)));
      document.documentElement.style.setProperty("--filepanel-w", `${value}px`);
      return value;
    }
    function saveWidth(px) { try { storageLocal?.setItem(WIDTH_KEY, String(px)); } catch { /* ignore */ } }
    function currentWidth() { return panelEl?.getBoundingClientRect().width || WIDTH_DEFAULT; }
    function wireResizer(handle) {
      const root = document.documentElement;
      handle.addEventListener("pointerdown", (event) => {
        event.preventDefault();
        handle.setPointerCapture(event.pointerId);
        handle.classList.add("dragging");
        root.classList.add("resizing-filepanel");
      });
      handle.addEventListener("pointermove", (event) => {
        if (handle.hasPointerCapture(event.pointerId)) applyWidth(window.innerWidth - event.clientX);
      });
      const stop = (event) => {
        if (!handle.hasPointerCapture(event.pointerId)) return;
        handle.releasePointerCapture(event.pointerId);
        handle.classList.remove("dragging");
        root.classList.remove("resizing-filepanel");
        saveWidth(Math.round(currentWidth()));
      };
      handle.addEventListener("pointerup", stop);
      handle.addEventListener("pointercancel", stop);
      handle.addEventListener("dblclick", () => { root.style.removeProperty("--filepanel-w"); try { storageLocal?.removeItem(WIDTH_KEY); } catch { /* ignore */ } });
      handle.addEventListener("keydown", (event) => {
        if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
        event.preventDefault();
        saveWidth(applyWidth(currentWidth() + (event.key === "ArrowLeft" ? 16 : -16)));
      });
    }

    // ---- tabs
    function renderTabs() {
      if (!tablist) return;
      const items = [{ id: "files", name: t("Files"), fixed: true }, ...store.tabs];
      tablist.replaceChildren(...items.map((item) => {
        const wrap = el("div", "fp-tabwrap");
        wrap.setAttribute("role", "presentation");
        const button = el("button", "fp-tab");
        button.type = "button";
        button.id = `fp-tab-${item.id}`;
        button.setAttribute("role", "tab");
        button.setAttribute("aria-selected", String(store.active === item.id));
        button.setAttribute("aria-controls", `fp-panel-${item.id}`);
        button.tabIndex = store.active === item.id ? 0 : -1;
        button.dataset.tab = item.id;
        if (item.dot) button.dataset.dot = "1";
        button.append(icon(item.fixed ? "folder" : fileIconName(item.name)));
        // with several agents in the panel a small avatar says whose file the tab is
        if (shared.agents.length > 1 && !item.fixed && item.agent) {
          const badge = agentAvatar(item.agent);
          badge.classList.add("fp-tab-agent");
          button.append(badge);
        }
        button.append(el("span", "fp-tab-label", item.name));
        if (item.preview) button.classList.add("fp-tab-preview");
        if (!item.fixed) button.title = `${shared.agents.length > 1 && item.agent ? `${agentName(item.agent)} \u00b7 ` : ""}${item.root}:${item.path}`;
        button.addEventListener("click", (event) => {
          activate(item.id);
          // a real pointer click on a diff tab puts the focus in its content so Esc works at once (a key press has detail 0 and keeps the tab strip focus)
          if (event.detail > 0 && store.active === item.id) panels.get(item.id)?.focusContent?.();
        });
        if (item.preview) button.addEventListener("dblclick", () => keepTab(item.id));
        button.addEventListener("auxclick", (event) => { if (event.button === 1 && !item.fixed) { event.preventDefault(); closeTab(item.id); } });
        button.addEventListener("mousedown", (event) => { if (event.button === 1) event.preventDefault(); });
        wrap.append(button);
        if (!item.fixed) wireTabDrag(wrap, item.id);
        if (!item.fixed) {
          const close = el("button", "fp-tabclose");
          close.type = "button";
          close.tabIndex = -1;
          close.title = t("Close {name}", { name: item.name });
          close.setAttribute("aria-label", close.title);
          close.append(icon("close"));
          close.addEventListener("click", (event) => { event.stopPropagation(); closeTab(item.id); });
          wrap.append(close);
        }
        return wrap;
      }));
      syncPanels();
      markSelected();
      tablist.querySelector('[aria-selected="true"]')?.scrollIntoView?.({ block: "nearest", inline: "nearest" });
      currentExplorer()?.syncNav();
    }
    // reorder document tabs by dragging them inside the strip ("Files" stays first); Ctrl+Shift+Left/Right moves the focused one
    let tabDrag = null;
    function wireTabDrag(wrap, id) {
      wrap.draggable = true;
      wrap.addEventListener("dragstart", (event) => {
        tabDrag = id;
        event.dataTransfer.effectAllowed = "move";
        event.dataTransfer.setData("application/x-recall-fptab", id);
        wrap.classList.add("fp-tab-dragging");
      });
      wrap.addEventListener("dragend", () => { tabDrag = null; tablist.querySelectorAll(".fp-tab-dragging, .fp-tab-before, .fp-tab-after").forEach((n) => n.classList.remove("fp-tab-dragging", "fp-tab-before", "fp-tab-after")); });
    }
    function dropSlot(event) {
      const others = [...tablist.querySelectorAll(".fp-tabwrap:not(:first-child)")].filter((n) => !n.classList.contains("fp-tab-dragging"));
      const centers = others.map((n) => { const r = n.getBoundingClientRect(); return r.left + r.width / 2; });
      return { others, index: tabDropIndex(centers, event.clientX) };
    }
    function wireTabStrip() {
      tablist.addEventListener("dragover", (event) => {
        if (!tabDrag) return;
        event.preventDefault();
        event.dataTransfer.dropEffect = "move";
        const { others, index } = dropSlot(event);
        tablist.querySelectorAll(".fp-tab-before, .fp-tab-after").forEach((n) => n.classList.remove("fp-tab-before", "fp-tab-after"));
        if (index < others.length) others[index].classList.add("fp-tab-before");
        else others[others.length - 1]?.classList.add("fp-tab-after");
      });
      tablist.addEventListener("drop", (event) => {
        if (!tabDrag) return;
        event.preventDefault();
        const id = tabDrag;
        tabDrag = null;
        if (store.move(id, dropSlot(event).index)) renderTabs();
        else tablist.querySelectorAll(".fp-tab-before, .fp-tab-after").forEach((n) => n.classList.remove("fp-tab-before", "fp-tab-after"));
      });
    }
    function syncPanels() {
      filesPanel.hidden = store.active !== "files";
      // a panel that stops being shown pauses its drawing before it is hidden (a hidden box forgets its scroll); one shown resumes after
      for (const [id, entry] of panels) if (store.active !== id) { entry.setActive?.(false); entry.panel.hidden = true; }
      const entry = panels.get(store.active);
      if (entry) { entry.panel.hidden = false; entry.setActive?.(true); }
      if (entry && !entry.loaded) { entry.loaded = true; entry.render(); }
      syncRefreshes();
    }
    function activate(id, { focusTab = false, remember = true } = {}) {
      if (!store.focus(id)) return;
      if (id !== "files") currentExplorer()?.cancelBranchOpen();
      if (id === "files") ensureExplorer();  // the agent may have changed since it was last shown
      if (id !== "files" && !panels.has(id)) buildDocPanel(store.get(id));
      if (remember) rememberFocus(id);
      renderTabs();
      if (focusTab) tablist.querySelector(`[data-tab="${id}"]`)?.focus();
    }
    // ---- back and forward: the history of the explorer on screen (folders and the tab in focus), only inside the panel
    const currentExplorer = () => (shared.on ? shared.sections.get(shared.sel.selected)?.explorer : main) || null;
    function rememberFocus(id) {
      const explorer = currentExplorer();
      explorer?.record(id === "files" ? explorer.here() : { kind: "tab", id });
    }
    function navigate(dir) {
      const explorer = currentExplorer();
      const step = explorer && historyStep(explorer.history(), dir, explorer.validStop);
      if (!step) return false;
      const hadFocus = panelEl.contains(document.activeElement);
      const origin = store.get(store.active)?.diff ? store.get(store.active).origin : null;   // the diff tab being left
      explorer.setHistory(step.history);
      if (step.stop.kind === "tab") activate(step.stop.id, { remember: false });
      else {
        store.focus("files");
        if (origin && sameStop(step.stop, explorer.here()) && explorer.originHolds(origin)) {
          // back to the Files tab where the diff came from: the same list is still there, so show its row again instead of reloading
          renderTabs();
          explorer.restoreOrigin(origin);
        } else {
          explorer.go(step.stop);
          renderTabs();
        }
      }
      // the list is redrawn: keep the focus in the panel so Alt+arrows go on working
      if (hadFocus && !panelEl.contains(document.activeElement)) panelEl.focus({ preventScroll: true });
      return true;
    }
    function wireNavigation() {
      panelEl.addEventListener("keydown", (event) => {
        if (!event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
        if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
        event.preventDefault();
        navigate(event.key === "ArrowLeft" ? -1 : 1);
      });
      // the mouse back (3) and forward (4) buttons: the browser would leave the page, so the panel takes them
      for (const type of ["mouseup", "auxclick"]) {
        panelEl.addEventListener(type, (event) => {
          if (event.button !== 3 && event.button !== 4) return;
          event.preventDefault();
          if (type === "mouseup") navigate(event.button === 3 ? -1 : 1);
        });
      }
    }
    function dropPanel(id) {
      const entry = panels.get(id);
      if (!entry) return;
      entry.closed = true;
      entry.dispose?.();
      entry.panel.remove();
      panels.delete(id);
    }
    function keepTab(id) {
      if (!store.keep(id)) return;
      panels.get(id)?.syncKeep?.();
      renderTabs();
    }
    const keepKey = (key) => { const tab = store.tabs.find((other) => other.key === key); if (tab) keepTab(tab.id); };
    // Esc on a diff tab: back to the Files tab without closing it, and to the row it came from when that context is still shown.
    function leaveDiff(tab) {
      activate("files");
      const explorer = currentExplorer();
      if (!(tab.origin && explorer?.restoreOrigin(tab.origin))) tablist?.querySelector('[data-tab="files"]')?.focus();
    }
    function closeTab(id) {
      dropPanel(id);
      store.close(id);
      if (store.active !== "files" && !panels.has(store.active)) buildDocPanel(store.get(store.active));
      renderTabs();
    }
    function wireTabKeys() {
      wireTabStrip();
      tablist.addEventListener("keydown", (event) => {
        if (event.altKey) return;  // Alt+arrows are back and forward
        if (event.ctrlKey && event.shiftKey && (event.key === "ArrowLeft" || event.key === "ArrowRight")) {
          const id = document.activeElement?.dataset?.tab;
          const at = store.tabs.findIndex((tab) => tab.id === id);
          if (at >= 0 && store.move(id, at + (event.key === "ArrowRight" ? 1 : -1))) {
            event.preventDefault();
            renderTabs();
            tablist.querySelector(`[data-tab="${id}"]`)?.focus();
          }
          return;
        }
        const ids = ["files", ...store.tabs.map((tab) => tab.id)];
        const at = ids.indexOf(document.activeElement?.dataset?.tab || store.active);
        let target = null;
        if (event.key === "ArrowRight") target = ids[(at + 1) % ids.length];
        else if (event.key === "ArrowLeft") target = ids[(at - 1 + ids.length) % ids.length];
        else if (event.key === "Home") target = ids[0];
        else if (event.key === "End") target = ids[ids.length - 1];
        else if ((event.key === "Delete" || event.key === "Backspace") && ids[at] !== "files") {
          event.preventDefault();
          closeTab(ids[at]);
          tablist.querySelector('[aria-selected="true"]')?.focus();
          return;
        }
        if (target) { event.preventDefault(); activate(target, { focusTab: true }); }
      });
    }

    // ---- explorer of the chat on screen
    const filesShown = () => isOpen() && store.active === "files";
    const main = createExplorer({ agent: currentAgent, mount: () => (shared.on ? null : filesBody), shown: () => !shared.on && filesShown() });
    const syncRefreshes = () => { main.syncRefresh(); for (const entry of shared.sections.values()) entry.explorer.syncRefresh(); for (const entry of panels.values()) entry.syncWatch?.(); };
    function ensureExplorer() {
      if (shared.on) { shared.sections.get(shared.sel.selected)?.explorer.ensure(); return; }
      main.ensure();
    }

    // ---- the shared panel of the split view: a switcher of the agents that have a pane (shown when there are several) and
    // the explorer of the selected one; each agent keeps its own explorer (location, path, sort) while it has a pane
    function buildSection(agent) {
      const mount = el("div", "fp-agentbody");
      const entry = { mount, explorer: null };
      entry.explorer = createExplorer({ agent: () => agent, mount: () => mount, shown: () => shared.on && shared.sel.selected === agent && filesShown() });
      return entry;
    }
    function paintSwitcher() {
      const list = shared.agents;
      switcher.hidden = list.length < 2;
      panelEl?.classList.toggle("fp-multi", list.length > 1);   // the switcher row says "Files of X", so the explorer drops its own line
      switcher.replaceChildren();
      if (list.length < 2) return;
      const label = el("span", "fp-agentlabel", t("Files of {name}", { name: agentName(shared.sel.selected) }));
      label.setAttribute("aria-live", "polite");
      switcher.append(label);
      for (const id of list) {
        const on = id === shared.sel.selected;
        const button = el("button", "fp-agenttab");
        button.type = "button";
        button.setAttribute("role", "tab");
        button.setAttribute("aria-selected", String(on));
        button.tabIndex = on ? 0 : -1;
        button.dataset.agent = id;
        button.title = t("Files of {name}", { name: agentName(id) });
        button.setAttribute("aria-label", t("Files of {name}", { name: agentName(id) }));
        button.append(agentAvatar(id));
        button.addEventListener("click", () => {
          if (id !== shared.sel.selected) currentExplorer()?.cancelBranchOpen();
          shared.sel = { selected: id, manual: true, focus: shared.sel.focus };
          paintShared();
          if (isOpen() && store.active === "files") ensureExplorer();
        });
        switcher.append(button);
      }
    }
    function paintShared() {
      paintSwitcher();
      for (const [agent, entry] of shared.sections) entry.mount.hidden = agent !== shared.sel.selected;
      renderTabs();
      syncRefreshes();
    }
    // Switching between one chat and the split view keeps the panel as the user sees it. The two stored choices only
    // decide the state at page load, so both get the visible state here and a reload after the switch agrees with it.
    function carryOpen() {
      const open = isOpen();
      if (isNarrow()) return open;   // narrow screens close the panel on a switch and keep what was chosen on a wide one
      try { for (const key of [OPEN_KEY, SHARED_OPEN_KEY]) storageLocal?.setItem(key, open ? "1" : "0"); } catch { /* ignore */ }
      return open;
    }
    // The page that owns the split says which agents have a pane (none: the split is over) and which agent has the
    // focus. Idempotent.
    function setShared(agents, { panes = 0, focusAgent = "" } = {}) {
      if (IS_PANE_PAGE || !panelEl) return;
      const list = [...new Set(agents || [])];
      const was = shared.on;
      if (!list.length && !was) return;
      if (!list.length) {
        shared.on = false;
        shared.agents = [];
        for (const entry of shared.sections.values()) entry.explorer.dispose();
        shared.sections.clear();
        shared.sel = { selected: "", manual: false, focus: "" };
        switcher.hidden = true;
        switcher.replaceChildren();
        document.documentElement.style.removeProperty("--chat-min");
        setOpen(carryOpen() && !isNarrow(), { remember: false });
        main.render();
        renderTabs();
        return;
      }
      shared.on = true;
      shared.panes = panes;
      document.documentElement.style.setProperty("--chat-min", `${PANE_MIN_PX * Math.max(1, panes)}px`);
      for (const id of [...shared.sections.keys()]) if (!list.includes(id)) { shared.sections.get(id).explorer.dispose(); shared.sections.delete(id); }
      for (const id of list) if (!shared.sections.has(id)) shared.sections.set(id, buildSection(id));
      shared.agents = list;
      const selection = pickAgent(shared.sel, list, focusAgent);
      if (!was) main.cancelBranchOpen();
      else if (selection.selected !== shared.sel.selected) currentExplorer()?.cancelBranchOpen();
      shared.sel = selection;
      filesBody.replaceChildren(switcher, ...list.map((id) => shared.sections.get(id).mount));
      paintShared();
      if (!was) {
        setOpen(carryOpen() && !isNarrow(), { remember: false });
      } else if (isOpen()) { ensureExplorer(); applyWidth(currentWidth()); }
      splitApi()?.pushLayout?.();
    }
    function toggleShared() { if (shared.on) setOpen(!isOpen()); }
    function download(rootId, path, agent) {
      const link = document.createElement("a");
      link.href = client.contentUrl(agent, rootId, path, { download: 1 });
      link.download = baseName(path);
      link.rel = "noopener";
      document.body.append(link);
      link.click();
      link.remove();
    }

    // ---- document tabs
    function buildDocPanel(tab) {
      if (!tab || panels.has(tab.id)) return;
      const panel = el("div", "fp-doc");
      panel.id = `fp-panel-${tab.id}`;
      panel.setAttribute("role", "tabpanel");
      panel.setAttribute("aria-labelledby", `fp-tab-${tab.id}`);
      panel.hidden = true;
      const header = el("div", "fp-dochead");
      const title = el("div", "fp-doctitle");
      const docName = el("strong", "fp-docname", tab.name);
      const docPath = el("span", "fp-docpath", tab.diff && root.GitDiffTab ? root.GitDiffTab.title(tab) : `${AGENT_ROOTS.has(tab.root) ? `${agentName(tab.agent)} · ` : ""}${tab.root}:${tab.path}`);
      title.append(docName, docPath);
      const actions = el("div", "fp-docactions");
      const docBody = el("div", "fp-docbody");
      const entry = { panel, loaded: false, closed: false, docBody, info: null, dispose: null, render: null, syncKeep: null };
      const dl = tab.diff ? null : iconButton("download", t("Download"), () => download(tab.root, tab.path, tab.agent));
      const refresh = iconButton("refresh", t("Refresh"), () => entry.render());
      entry.actions = actions;
      // A diff tab whose file changed after it was drawn: the same Refresh button turns accent-coloured and says "Reload" (a status
      // line announces it); it is never reloaded by itself.
      const stale = el("span", "fp-sronly");
      stale.setAttribute("role", "status");
      const staleWord = el("span", "fp-reloadword", t("Reload"));
      entry.setStale = (on) => {
        refresh.classList.toggle("fp-stale", on);
        if (on) { refresh.append(staleWord); } else staleWord.remove();
        refresh.title = on ? t("The file changed. Reload to see the new diff.") : t("Refresh");
        refresh.setAttribute("aria-label", on ? t("The file changed. Reload to see the new diff.") : t("Refresh"));
        stale.textContent = on ? t("The file changed. Reload to see the new diff.") : "";
      };
      if (tab.diff) actions.append(stale);
      const keep = iconButton("check", t("Keep tab"), () => keepTab(tab.id));
      entry.syncKeep = () => { keep.hidden = !tab.preview; panel.classList.toggle("fp-doc-preview", Boolean(tab.preview)); };
      entry.syncKeep();
      actions.append(...[keep, dl, refresh].filter(Boolean));
      header.append(title, actions);
      panel.append(header, docBody);
      entry.render = () => renderDocument(tab, entry);
      if (tab.diff && root.GitDiffTab && root.DiffViewer) {
        // a diff tab shows the diff controller instead of a document; no download (there is no file to fetch)
        root.GitDiffTab.mountPanel({
          store, tab, entry, client, t, el, icon,
          createViewer: (options) => {
            const viewer = root.DiffViewer.createDiffViewer({ el, t, ...options });
            if (typeof ResizeObserver === "function") viewer.watch(panel);
            return viewer;
          },
          hooks: {
            show: (id) => activate(id), close: (id) => closeTab(id), tabsChanged: () => renderTabs(),
            retitle: (changed) => { docName.textContent = changed.name; },
            stale: (on) => entry.setStale(on),
            shown: () => isOpen() && store.active === tab.id && document.visibilityState !== "hidden",
          },
        });
      }
      if (tab.diff) {
        panel.addEventListener("keydown", (event) => {
          if (!isPlainEscape(event) || store.active !== tab.id || document.querySelector?.(".fp-menu")) return;   // an open menu takes its own Escape
          event.preventDefault();
          event.stopPropagation();
          leaveDiff(tab);
        });
      }
      panels.set(tab.id, entry);
      body.append(panel);
    }
    // The click that opens a preview hides the explorer, so the second click of a double-click lands on the document.
    // Only that gesture is taken (see createOpenGesture); everything else, such as a double-click that selects a word, is untouched.
    const gesture = createOpenGesture();
    function wireOpenGesture() {
      const isActivePreview = (id) => Boolean(store.get(id)?.preview) && store.active === id;
      panelEl.addEventListener("mousedown", (event) => {
        const id = gesture.take(event, isActivePreview);
        if (id) {
          event.preventDefault();   // no word selection, no focus change
          event.stopPropagation();
          keepTab(id);
        }
      }, true);
      for (const type of ["click", "dblclick"]) {
        panelEl.addEventListener(type, (event) => {
          if (!gesture.swallow(event, type)) return;
          event.preventDefault();   // a link or control under the pointer does not act
          event.stopPropagation();
        }, true);
      }
      panelEl.addEventListener("keydown", () => gesture.clear(), true);
    }
    function note(text, error = false) {
      const p = el("p", error ? "fp-note fp-error" : "fp-note", text);
      if (error) p.setAttribute("role", "alert");
      return p;
    }
    async function renderDocument(tab, entry) {
      entry.dispose?.();
      entry.dispose = null;
      entry.showLine = null;
      const target = entry.docBody;
      target.replaceChildren(note(t("Loading…")));
      target.setAttribute("aria-busy", "true");
      try {
        const info = await client.info(tab.agent, tab.root, tab.path);
        if (entry.closed) return;
        entry.info = info;
        tab.kind = info.kind;
        const stamp = Date.now();
        const view = await viewerFor(tab, info, entry, stamp);
        if (entry.closed) { entry.dispose?.(); entry.dispose = null; return; }
        target.replaceChildren(view);
        if (tab.line) entry.showLine?.(tab.line, { scroll: true });
      } catch (error) {
        if (entry.closed) return;
        target.replaceChildren(note(error.code === "declined" ? t("Browsing was not allowed.") : error.message, true));
      } finally {
        target.removeAttribute("aria-busy");
      }
    }
    async function viewerFor(tab, info, entry, stamp) {
      const url = client.contentUrl(tab.agent, tab.root, tab.path, { _: stamp });
      switch (info.kind) {
        case "markdown": {
          const text = await client.text({ agent: tab.agent, root: tab.root, path: tab.path });
          const wrap = el("div", "fp-markdown");
          const holder = el("div", "body");
          if (typeof renderMarkdown === "function") renderMarkdown(holder, text);  // marked + DOMPurify, like a chat message
          else holder.textContent = text;
          for (const a of holder.querySelectorAll("a")) { a.target = "_blank"; a.rel = "noopener noreferrer"; }
          wrap.append(holder);
          return wrap;
        }
        case "text":
        case "code": {
          const text = await client.text({ agent: tab.agent, root: tab.root, path: tab.path });
          return textView(tab, text, entry);
        }
        case "csv": {
          const text = await client.text({ agent: tab.agent, root: tab.root, path: tab.path });
          return csvView(text);
        }
        case "image": return imageView(tab, url);
        case "html": {
          const view = document.createDocumentFragment();
          view.append(el("p", "fp-html-notice", t("JavaScript is disabled in this preview.")), htmlView(tab, url));
          return view;
        }
        case "pdf": return pdfView(tab, info, entry);
        default: return binaryView(tab, info);
      }
    }
    // One tint box under the pointer, moved by the rendered line height (a wrapped line tints the row of text the pointer is on).
    // The box takes no pointer events and sits over the text, so selection, copy and scrolling are the browser's own.
    function attachLineHover(pre, code, make) {
      const box = make("div", "fp-linehover");
      box.setAttribute("aria-hidden", "true");
      box.hidden = true;
      pre.append(box);
      let frame = 0, last = null;
      const hide = () => { box.hidden = true; };
      const move = () => {
        frame = 0;
        if (!last) return hide();
        const style = window.getComputedStyle(pre);
        const rect = pre.getBoundingClientRect();
        const hit = hoverLineBox(last.y - rect.top + pre.scrollTop, { padTop: parseFloat(style.paddingTop) || 0, lineHeight: parseFloat(style.lineHeight), contentHeight: code.offsetHeight });
        if (!hit) return hide();
        box.style.top = `${hit.top}px`;
        box.style.height = `${hit.height}px`;
        box.style.width = `${Math.max(pre.scrollWidth, pre.clientWidth)}px`;
        box.hidden = false;
      };
      pre.addEventListener("pointermove", (event) => {
        if (event.buttons) { last = null; hide(); return; }   // dragging a selection: no tint
        last = { y: event.clientY };
        if (!frame) frame = requestAnimationFrame(move);
      });
      pre.addEventListener("pointerleave", () => { last = null; hide(); });
      pre.addEventListener("scroll", () => { last = null; hide(); });
    }
    // The line a link points at: a persistent mark over it (unlike the hover tint) and the line scrolled into view. The box is measured
    // from the rendered text, so a wrapped line is marked as a whole, and it follows the size of the viewer (wrapping, panel width).
    // `entry.showLine(line, {scroll})` sets it (a line that does not exist clears it: the file stays at the top).
    function attachLineMark(pre, code, text, entry) {
      const mark = el("div", "fp-linemark");
      mark.setAttribute("aria-hidden", "true");
      mark.hidden = true;
      pre.append(mark);
      let line = null, wantScroll = false;
      const place = () => {
        mark.hidden = true;
        const span = line && lineSpan(text, line);
        if (!span || typeof document.createRange !== "function" || !(pre.offsetHeight > 0)) return false;
        const from = textPoint(code, span.start, true), to = textPoint(code, span.end, false);
        if (!from || !to) return false;
        const range = document.createRange();
        range.setStart(from.node, from.offset);
        range.setEnd(to.node, to.offset);
        const rects = [...range.getClientRects()].filter((r) => r.height > 0);
        if (!rects.length) return false;
        const box = pre.getBoundingClientRect();
        const lineHeight = parseFloat(window.getComputedStyle(pre).lineHeight);
        const pad = lineHeight > rects[0].height ? (lineHeight - rects[0].height) / 2 : 0;
        const top = Math.min(...rects.map((r) => r.top)) - pad, bottom = Math.max(...rects.map((r) => r.bottom)) + pad;
        mark.style.top = `${top - box.top + pre.scrollTop - pre.clientTop}px`;
        mark.style.height = `${bottom - top}px`;
        mark.style.width = `${Math.max(pre.scrollWidth, pre.clientWidth)}px`;
        mark.hidden = false;
        return true;
      };
      const settle = () => {
        if (!place() || !wantScroll) return;
        wantScroll = false;
        mark.scrollIntoView?.({ block: "center" });
      };
      entry.showLine = (value, { scroll = false } = {}) => {
        line = Number.isInteger(value) && value >= 1 && lineSpan(text, value) ? value : null;
        wantScroll = Boolean(line) && scroll;
        settle();
        return Boolean(line);
      };
      if (typeof ResizeObserver === "function") {
        const watcher = new ResizeObserver(() => settle());   // also fires when the panel is shown, which is when a hidden box can be measured
        watcher.observe(pre);
        entry.dispose = () => watcher.disconnect();
      }
      return { place: () => { if (line) place(); } };
    }
    function textView(tab, text, entry) {
      const wrap = el("div", "fp-textwrap");
      const clipped = text.length > TEXT_MAX_CHARS;
      const shown = clipped ? text.slice(0, TEXT_MAX_CHARS) : text;
      const bar = el("div", "fp-toolbar");
      const wrapButton = iconButton("wrap", t("Wrap lines"));
      wrapButton.setAttribute("aria-pressed", "true");
      bar.append(wrapButton);
      const pre = el("pre", "fp-text wrap");
      const code = el("code");
      let html = null;
      if (shown.length <= HIGHLIGHT_MAX_CHARS && typeof codeToHtml === "function") {
        const language = codeLanguageFor(tab.name);
        // JSON Lines: every line is its own JSON document, so each one is highlighted on its own
        html = /\.(jsonl|ndjson)$/i.test(tab.name)
          ? shown.split("\n").map((line) => codeToHtml(line, "json") ?? line.replace(/&/g, "&amp;").replace(/</g, "&lt;")).join("\n")
          : codeToHtml(shown, language);
      }
      if (html) code.innerHTML = html;  // hljs output, sanitised by codeToHtml with DOMPurify
      else code.textContent = shown;
      pre.append(code);
      attachLineHover(pre, code, el);
      const showLine = attachLineMark(pre, code, shown, entry);
      wrapButton.addEventListener("click", () => {
        const on = wrapButton.getAttribute("aria-pressed") !== "true";
        wrapButton.setAttribute("aria-pressed", String(on));
        pre.classList.toggle("wrap", on);
        showLine.place();
      });
      wrap.append(bar, pre);
      if (clipped) wrap.append(note(t("The file is long: only the first part is shown. Download it to read the rest.")));
      return wrap;
    }
    function csvView(text) {
      const { rows, truncated } = parseCsv(text);
      const wrap = el("div", "fp-csv");
      if (!rows.length) return note(t("The file is empty."));
      const table = el("table");
      const width = Math.max(...rows.map((r) => r.length));
      const [head, ...rest] = rows;
      const thead = el("thead");
      const headRow = el("tr");
      for (let i = 0; i < width; i++) { const th = el("th", "", head[i] ?? ""); th.scope = "col"; headRow.append(th); }
      thead.append(headRow);
      const tbody = el("tbody");
      for (const r of rest) {
        const tr_ = el("tr");
        for (let i = 0; i < width; i++) tr_.append(el("td", "", r[i] ?? ""));
        tbody.append(tr_);
      }
      table.append(thead, tbody);
      const scroller = el("div", "fp-csv-scroll");
      scroller.tabIndex = 0;
      scroller.setAttribute("role", "region");
      scroller.setAttribute("aria-label", t("Table"));
      scroller.append(table);
      wrap.append(scroller);
      if (truncated) wrap.append(note(t("Only the first {count} rows are shown.", { count: CSV_MAX_ROWS })));
      return wrap;
    }
    function imageView(tab, url) {
      const wrap = el("div", "fp-image");
      const img = el("img");
      img.alt = tab.name;
      img.src = url;
      img.addEventListener("click", () => wrap.classList.toggle("actual"));
      img.addEventListener("error", () => wrap.replaceChildren(note(t("The image could not be loaded."), true)));
      wrap.title = t("Click to toggle the actual size");
      wrap.append(img);
      return wrap;
    }
    function htmlView(tab, url) {
      const frame = el("iframe", "fp-html");
      frame.setAttribute("sandbox", "");  // no scripts, no forms, no same-origin access
      frame.referrerPolicy = "no-referrer";
      frame.title = tab.name;
      frame.src = url;
      return frame;
    }
    function binaryView(tab, info) {
      const card = el("div", "fp-binary");
      card.append(icon("file"), el("strong", "", tab.name), el("span", "fp-muted", [info.mime, formatSize(info.size)].filter(Boolean).join(" · ")),
        el("p", "fp-muted", t("This file cannot be shown here.")));
      const button = el("button", "primary", t("Download"));
      button.type = "button";
      button.addEventListener("click", () => download(tab.root, tab.path, tab.agent));
      card.append(button);
      return card;
    }
    function pdfView(tab, info, entry) {
      const pages = Math.max(1, Number(info.pages) || 1);
      const wrap = el("div", "fp-pdf");
      const indicator = el("div", "fp-pageind", t("Page {page} of {pages}", { page: 1, pages }));
      indicator.setAttribute("role", "status");
      const scroller = el("div", "fp-pdf-scroll");
      scroller.tabIndex = 0;
      const stamp = Date.now();
      const slots = [];
      const pageWidth = () => Math.max(200, Math.round((scroller.clientWidth || panelEl?.clientWidth || WIDTH_DEFAULT) * (window.devicePixelRatio > 1 ? 1.5 : 1)));
      for (let page = 1; page <= pages; page++) {
        const slot = el("div", "fp-page");
        slot.dataset.page = String(page);
        slot.setAttribute("aria-label", t("Page {page} of {pages}", { page, pages }));
        slot.append(el("span", "fp-page-n", String(page)));
        scroller.append(slot);
        slots.push(slot);
      }
      const load = (slot) => {
        if (slot.dataset.loaded) return;
        slot.dataset.loaded = "1";
        const img = el("img");
        img.alt = t("Page {page} of {pages}", { page: slot.dataset.page, pages });
        img.addEventListener("load", () => { slot.style.minHeight = ""; slot.classList.add("ready"); });
        img.addEventListener("error", () => { slot.textContent = t("The page could not be loaded."); slot.classList.add("failed"); });
        img.src = `${client.pdfPageUrl(tab.agent, tab.root, tab.path, slot.dataset.page, pageWidth())}&_=${stamp}`;
        slot.append(img);
      };
      if (typeof IntersectionObserver === "function") {
        const visible = new Map();
        const lazy = new IntersectionObserver((items) => {
          for (const item of items) {
            if (item.isIntersecting) load(item.target);
            visible.set(item.target, item.intersectionRatio);
          }
          let best = null;
          for (const [slot, ratio] of visible) if (ratio > 0 && (!best || ratio > best.ratio)) best = { slot, ratio };
          if (best) indicator.textContent = t("Page {page} of {pages}", { page: best.slot.dataset.page, pages });
        }, { root: scroller, rootMargin: "300px 0px", threshold: [0, 0.25, 0.5, 0.75, 1] });
        for (const slot of slots) lazy.observe(slot);
        entry.dispose = () => lazy.disconnect();
      } else slots.slice(0, 3).forEach(load);
      wrap.append(indicator, scroller);
      return wrap;
    }

    // ---- opening documents
    function openCard(card, { focus = true, preview = false } = {}) {
      if (IS_PANE_PAGE) { splitApi()?.filesCard?.({ ...card, agent: card.agent || currentAgent() }, false); return null; }
      if (focus) currentExplorer()?.cancelBranchOpen();
      if (!isOpen()) setOpen(true);
      const { tab, replaced } = store.open({ ...card, agent: card.agent || currentAgent() }, { focus, preview });
      if (replaced) dropPanel(replaced);
      if (!preview) panels.get(tab.id)?.syncKeep?.();
      if (!panels.has(tab.id) && focus) buildDocPanel(tab);
      if (focus) rememberFocus(tab.id);
      renderTabs();
      if (focus && isNarrow()) panelEl?.scrollIntoView?.({ block: "nearest" });
      return tab;
    }
    // A file card that arrives live from the agent: no focus change; a dot says there is something new.
    function receiveCard(card) {
      if (IS_PANE_PAGE) { splitApi()?.filesCard?.({ ...card, agent: card.agent || currentAgent() }, true); return null; }
      const { tab, buttonDot } = store.receive({ ...card, agent: card.agent || currentAgent() }, { panelOpen: isOpen() });
      if (buttonDot && toggle) toggle.dataset.dot = "1";
      panels.get(tab.id)?.syncKeep?.();
      if (isOpen()) renderTabs();
      return tab;
    }

    function cardElement(card) {
      const button = el("button", "file-card");
      button.type = "button";
      button.title = t("Open in the file panel");
      const kind = card.kind || guessKind(card.name || card.path);
      button.append(icon("file"));
      const text = el("span", "file-card-text");
      text.append(el("span", "file-card-name", card.name || baseName(card.path)), el("span", "file-card-path", `${card.root}:${normalizePath(card.path)}`));
      button.append(text, el("span", "file-card-kind", String(kind).toUpperCase()));
      button.addEventListener("click", () => openCard(card));
      return button;
    }
    // The chat attachment's small button: it opens the upload in the panel (root `uploads`, `<chat id>/<stored file>`, the
    // stored file being `<timestamp>-<name>`, what the server kept on the turn).
    function attachmentButton(attachment, chatId) {
      if (!attachment?.name || !attachment?.file || !chatId) return null;
      const button = el("button", "attachment-open");
      button.type = "button";
      button.title = t("Open in the file panel");
      button.setAttribute("aria-label", t("Open {name} in the file panel", { name: attachment.name }));
      button.append(icon("files"));
      button.addEventListener("click", (event) => {
        event.preventDefault();
        event.stopPropagation();
        openCard({ root: "uploads", path: `${chatId}/${attachment.file}`, name: attachment.name });
      });
      return button;
    }

    // ---- start-up
    function init() {
      if (IS_PANE_PAGE) {   // the panel is the owner's: this page only asks for it
        document.getElementById("filepanel-toggle")?.addEventListener("click", () => splitApi()?.filesToggle?.());
        return;
      }
      panelEl = document.getElementById("file-panel");
      if (!panelEl) return;
      tabbar = panelEl.querySelector(".fp-tabbar");
      tablist = document.getElementById("fp-tablist");
      body = document.getElementById("fp-body");
      filesPanel = document.getElementById("fp-panel-files");
      filesBody = document.getElementById("fp-files-body");
      toggle = document.getElementById("filepanel-toggle");
      wireTabKeys();
      panelEl.tabIndex = -1;
      wireNavigation();
      wireOpenGesture();
      wireResizer(document.getElementById("filepanel-resizer"));
      document.getElementById("fp-close").addEventListener("click", () => setOpen(false));
      toggle?.addEventListener("click", () => setOpen(!isOpen()));
      try { const saved = Number(storageLocal?.getItem(WIDTH_KEY)); if (saved) applyWidth(saved); } catch { /* ignore */ }
      store.load();
      let open = false;
      try { open = storageLocal?.getItem(OPEN_KEY) === "1"; } catch { /* ignore */ }
      if (store.active !== "files") buildDocPanel(store.get(store.active));
      for (const tab of store.tabs) tab.dot = false;
      setOpen(open && !isNarrow(), { remember: false });
      renderTabs();
      window.addEventListener("resize", () => { if (isOpen()) applyWidth(currentWidth()); });
      document.addEventListener("visibilitychange", syncRefreshes);
    }

    api.openCard = openCard;
    api.receiveCard = receiveCard;
    api.cardElement = cardElement;
    api.attachmentButton = attachmentButton;
    api.setOpen = setOpen;
    // Show the Git project `path` of backend root `root` (a `backend:NAME` id) of `agent` in the files panel. A split pane forwards the
    // request to the page that owns the panel. `openGitProjectOutcome` resolves to {ok: true} or {ok: false, reason} with the reason
    // one of invalid, agent, root, project, panel, hidden, timeout, failed; `openGitProject` resolves to its boolean.
    // `section: "changes"` opens its local Changes instead of Files.
    api.openGitProjectOutcome = async (agent, root, path, { section = "files" } = {}) => {
      if (!agent || !root) return { ok: false, reason: "invalid" };
      if (IS_PANE_PAGE) {
        const ask = splitApi()?.gitOpen;
        return ask ? ask({ agent, root, path: String(path ?? ""), section }) : { ok: false, reason: "panel" };
      }
      if (!panelEl) return { ok: false, reason: "panel" };
      let target = main;
      if (shared.on) {
        const section = shared.sections.get(agent);
        if (!section) return { ok: false, reason: "agent" };
        target = section.explorer;
        if (agent !== shared.sel.selected) currentExplorer()?.cancelBranchOpen();
        shared.sel.selected = agent;
        paintShared();
      } else if (currentAgent() !== agent) return { ok: false, reason: "agent" };
      setOpen(true);
      activate("files");
      const result = await target.openProjectFor(agent, root, String(path ?? ""), { section });
      return result === true ? { ok: true } : { ok: false, reason: result };
    };
    // ---- addresses written by agents in chat (explorer links): `openAddress` is the one entry the chat uses. See docs/architecture/file-panel-api.md.
    const ADDRESS_MESSAGES = {
      invalid: "This link is not valid.", root: "Unknown location: {root}", outside: "That path is outside the folder this location shows.",
      declined: "Browsing was not allowed.", protected: "This path is protected and cannot be opened.", agent: "These files belong to another agent.",
      panel: "The file panel is not available.", superseded: "This link was superseded by another action.", failed: "Could not open this link.",
    };
    const addressFailure = (reason, values = {}) => ({ ok: false, reason, message: t(ADDRESS_MESSAGES[reason] || ADDRESS_MESSAGES.failed, values) });
    // The explorer that shows `agent`'s files, made ready for it (the panel opened on its Files tab); a failure result otherwise.
    function addressExplorer(agent) {
      if (!panelEl) return addressFailure("panel");
      let target = main;
      if (shared.on) {
        const section = shared.sections.get(agent);
        if (!section) return addressFailure("agent");
        target = section.explorer;
        if (agent !== shared.sel.selected) currentExplorer()?.cancelBranchOpen();
        shared.sel.selected = agent;
        paintShared();
      } else if (currentAgent() !== agent) return addressFailure("agent");
      return { target };
    }
    // Open what a chat link names: `{ agent, root, path, folder, line }` (root: a source name or a backend name as written in the link,
    // path: as written, maybe `~/x` or `/x` on a backend, folder: trailing slash, line: integer or null). Resolves to {ok: true} or
    // {ok: false, reason, message}; reason is one of invalid, root, outside, missing, declined, protected, agent, panel, failed and
    // `message` a short translated text for the link tooltip. A missing target opens its nearest existing parent in the Explorer
    // (with a notice there) and answers `missing`. A split pane forwards the request to the page that owns the panel.
    api.openAddress = async (request) => {
      const { agent, root: token, path, folder = false, line = null, branch } = request || {};
      if (typeof agent !== "string" || !agent || typeof token !== "string" || !token || typeof path !== "string") return addressFailure("invalid");
      const want = { agent, root: token, path, ...(branch !== undefined ? { branch } : { folder: folder === true, line: Number.isInteger(line) && line >= 1 ? line : null }) };
      if (branch !== undefined && !root.ExplorerLinks?.validBranchAddress(want)) return addressFailure("invalid");
      if (IS_PANE_PAGE) {
        const ask = splitApi()?.addressOpen;
        return ask ? ask(want) : addressFailure("panel");
      }
      const found = addressExplorer(agent);
      if (!found.target) return found;
      const explorer = found.target;
      explorer.cancelBranchOpen();
      setOpen(true);
      if (branch !== undefined) {
        activate("files");
        return explorer.openBranchHistory(agent, token, path, branch);
      }
      try {
        const picked = await explorer.pickRoot(agent, token);
        if (!picked.ok) return addressFailure(picked.reason, { root: token });
        const fail = (error) => addressFailure(error.code === "declined" ? "declined" : error.status === 403 ? "protected" : "failed");
        let place;
        try { place = await client.resolve(agent, picked.rootId, want.path); } catch (error) {
          if (error.status === 400) return addressFailure(error.reason === "outside" ? "outside" : "invalid");
          return fail(error);
        }
        const rootId = place.root, rel = place.path;
        const name = baseName(rel) || token;
        const showFolder = async (folderPath, fileMissing = false) => {
          const message = t("{name} no longer exists", { name });
          const shown = await explorer.showFolder(agent, rootId, folderPath, { fileMissing, missingMessage: message });
          if (shown.ok) {
            activate("files");
            if (!fileMissing && !shown.up) return { ok: true };
          } else if (shown.reason !== "missing") return addressFailure(shown.reason);
          return { ok: false, reason: "missing", message };
        };
        if (want.folder || !rel) return await showFolder(rel);
        let info;
        try { info = await client.info(agent, rootId, rel); } catch (error) {
          if (error.status === 404 && error.code === "not found") return await showFolder(parentPath(rel), true);
          if (error.status === 400 && error.code === "is a directory") return await showFolder(rel);
          return fail(error);
        }
        const tab = openCard({ root: rootId, path: rel, name, agent, kind: info.kind, ...(want.line ? { line: want.line } : {}) });
        if (tab && want.line) panels.get(tab.id)?.showLine?.(want.line, { scroll: true });
        return { ok: true };
      } catch {
        return addressFailure("failed");
      }
    };
    // Show a folder in the Explorer: `root` is a source name or a root id (`backend:NAME`), `path` relative to it. Same outcome as openAddress.
    api.openFolder = (agent, root, path) => api.openAddress({ agent, root, path: String(path ?? ""), folder: true, line: null });
    api.openGitProject = async (agent, root, path, options) => (await api.openGitProjectOutcome(agent, root, path, options)).ok;
    api.setShared = setShared;
    api.toggleShared = toggleShared;
    api.isOpen = () => isOpen();
    api.sync = () => { if (!IS_PANE_PAGE && isOpen() && !shared.on) ensureExplorer(); };
    api.store = store;
    api.client = client;
    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
    else init();
  }

  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.FilePanel = api;
})(typeof globalThis !== "undefined" ? globalThis : this);
