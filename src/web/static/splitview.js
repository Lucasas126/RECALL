// Experimental split view: several chats side by side on a wide screen. Every pane is an iframe of this same app
// (`/?pane=1#chat/<agent>/<chat>`) with its own state; the page that owns the sidebar owns the layout. Loaded before
// app.js; the DOM part reads app.js globals (state, tr, $, newChat, openChatFromList...) only when something happens.
// The pure helpers (layout state, resizing, drop zones, persistence, pane URLs) take what they touch as arguments so the
// Node tests run them without a browser.
"use strict";

(function (root) {
  // ------------------------------------------------------------------ pure helpers
  const STORE_PREFIX = "splitView:";
  const MIN_WINDOW_WIDTH = 1100;   // below this the sidebar and the single chat behave as always
  const MIN_PANE_PX = 280;
  // A chat dropped on a pane: the pane's width is split into insert zone / replace zone / insert zone, about 35% / 30% / 35%.
  // An insert zone is at least DROP_EDGE_MIN_PX and at most DROP_EDGE_MAX_PX wide, and the replace zone in the middle never
  // gets under DROP_REPLACE_MIN_PX (so a narrow pane keeps a usable middle; a 300px pane splits 105/90/105). The gaps between panes and the ends of the row insert as well; the insert zones
  // of two neighbouring panes both mean the one slot between them.
  const DROP_EDGE_SHARE = 0.35;
  const DROP_EDGE_MIN_PX = 48;
  const DROP_EDGE_MAX_PX = 240;
  const DROP_REPLACE_MIN_PX = 90;
  // Reordering by the handle: a neighbour is passed once the pointer is this far (share of its width) into it. After the swap
  // the pointer sits far from the way back, which is what keeps the panes from flickering.
  const REORDER_SHARE = 0.35;
  const SOFT_LIMIT = 4;            // more panes than this only get a hint about performance
  const CHAT_MIME = "application/x-recall-chat";
  const MESSAGE_TYPE = "recall-split";

  const paneKey = (agentId, chatId) => `${agentId}/${chatId}`;

  // the same hash the address bar uses for an open chat (see chatHash in app.js)
  function paneUrl(agentId, chatId) {
    return `/?pane=1#chat/${encodeURIComponent(agentId)}/${encodeURIComponent(chatId)}`;
  }

  // The split needs room and a mouse: narrow windows and touch screens keep the single chat; a pane never splits further.
  function splitEligible({ width, finePointer, pane }) {
    return !pane && finePointer !== false && Number(width) >= MIN_WINDOW_WIDTH;
  }

  // "left" or "right" of the chat area, from the mouse position
  function dropSide(clientX, rect) {
    return clientX < rect.left + rect.width / 2 ? "left" : "right";
  }

  // How many panes fit side by side at this width (never fewer than two: that is what the split is).
  const maxPanes = (rowWidth) => Math.max(2, Math.floor(Number(rowWidth) / MIN_PANE_PX) || 0);

  // What a chat dragged over the open panes would do at `clientX`. `rects` are the panes' {left, right} in order.
  // replace: the pane at `index` takes the chat; insert: a new pane appears at `index` (before the pane that is there now);
  // focus: the chat is already open in the pane at `index`, so that pane just takes the focus (no duplicates).
  // The sides of a pane, the gaps between panes and the ends of the row insert, the rest of a pane replaces;
  // `canInsert` false (no room for more panes) turns every insert into a replace of the nearest pane.
  function dropZone(clientX, rects, { canInsert = true, openIndex = -1 } = {}) {
    const n = rects.length;
    if (!n) return { mode: "insert", index: 0 };
    if (openIndex >= 0 && openIndex < n) return { mode: "focus", index: openIndex };
    const insert = (index) => (canInsert ? { mode: "insert", index } : { mode: "replace", index: Math.min(index, n - 1) });
    if (clientX < rects[0].left) return insert(0);
    if (clientX > rects[n - 1].right) return insert(n);
    for (let i = 0; i < n; i++) {
      const { left, right } = rects[i];
      if (clientX >= left && clientX <= right) {
        const band = Math.min(Math.min(Math.max(DROP_EDGE_SHARE * (right - left), DROP_EDGE_MIN_PX), DROP_EDGE_MAX_PX), Math.max(0, (right - left - DROP_REPLACE_MIN_PX) / 2));
        if (clientX - left < band) return insert(i);
        if (right - clientX < band) return insert(i + 1);
        return { mode: "replace", index: i };
      }
      if (i < n - 1 && clientX > right && clientX < rects[i + 1].left) {
        return canInsert ? { mode: "insert", index: i + 1 } : { mode: "replace", index: clientX - right < rects[i + 1].left - clientX ? i : i + 1 };
      }
    }
    return { mode: "replace", index: n - 1 };
  }

  // The x where a new pane at `index` will start: the middle of the gap before it (the row's edge at the ends).
  function insertX(rects, index) {
    const n = rects.length;
    if (!n) return 0;
    if (index <= 0) return rects[0].left;
    if (index >= n) return rects[n - 1].right;
    return (rects[index - 1].right + rects[index].left) / 2;
  }

  // Centre of the insert bar kept inside [0, width], so the bar (and its glow) never reaches past the drop layer at either end.
  function clampBarX(x, width, half) {
    const h = Math.max(0, half || 0);
    if (!(width > 2 * h)) return Math.max(0, width) / 2;
    return Math.min(Math.max(x, h), width - h);
  }

  function equalSizes(count) {
    return count > 0 ? Array.from({ length: count }, () => 1 / count) : [];
  }

  // sizes are shares of the width that add up to 1; anything unusable becomes equal shares
  function normalizeSizes(sizes, count) {
    if (!Array.isArray(sizes) || sizes.length !== count || sizes.some((s) => !(Number.isFinite(s) && s > 0))) return equalSizes(count);
    const total = sizes.reduce((sum, s) => sum + s, 0);
    return sizes.map((s) => s / total);
  }

  const emptyState = () => ({ panes: [], focus: null });

  function findPane(split, agentId, chatId) {
    return split.panes.findIndex((pane) => pane.agentId === agentId && pane.chatId === chatId);
  }

  // Adds a pane at place `index` (0 = far left, count = far right); the others shrink to make room. A chat already open only takes the focus.
  function insertPane(split, pane, index) {
    const existing = findPane(split, pane.agentId, pane.chatId);
    if (existing >= 0) return { split: { ...split, focus: paneKey(pane.agentId, pane.chatId) }, index: existing, added: false };
    const count = split.panes.length;
    const at = Math.max(0, Math.min(count, index));
    const share = 1 / (count + 1);
    const scaled = split.panes.map((p) => ({ ...p, size: p.size * (1 - share) }));
    const fresh = { agentId: pane.agentId, chatId: pane.chatId, size: share };
    const panes = [...scaled.slice(0, at), fresh, ...scaled.slice(at)];
    return { split: { panes, focus: paneKey(pane.agentId, pane.chatId) }, index: at, added: true };
  }

  // Adds a pane at the left or the right end.
  function addPane(split, pane, side) {
    return insertPane(split, pane, side === "left" ? 0 : split.panes.length);
  }

  // The pane at `index` shows another chat and keeps its place and width. A chat already open elsewhere only takes the focus.
  function replacePane(split, index, agentId, chatId) {
    const existing = findPane(split, agentId, chatId);
    if (existing >= 0) return { split: { ...split, focus: paneKey(agentId, chatId) }, index: existing, replaced: false };
    if (index < 0 || index >= split.panes.length) return { split, index: -1, replaced: false };
    const panes = split.panes.map((p, i) => (i === index ? { ...p, agentId, chatId } : p));
    return { split: { panes, focus: paneKey(agentId, chatId) }, index, replaced: true };
  }

  function removePane(split, index) {
    if (index < 0 || index >= split.panes.length) return split;
    const rest = split.panes.filter((_, i) => i !== index);
    const sizes = normalizeSizes(rest.map((p) => p.size), rest.length);
    const panes = rest.map((p, i) => ({ ...p, size: sizes[i] }));
    const focused = split.panes[index] && paneKey(split.panes[index].agentId, split.panes[index].chatId) === split.focus;
    const focus = focused ? (panes[Math.min(index, panes.length - 1)] ? paneKey(panes[Math.min(index, panes.length - 1)].agentId, panes[Math.min(index, panes.length - 1)].chatId) : null) : split.focus;
    return { panes, focus };
  }

  // The chat of the focused pane (the last one when none is) is replaced; a chat that is already open takes the focus instead.
  function replaceFocused(split, agentId, chatId) {
    const existing = findPane(split, agentId, chatId);
    if (existing >= 0) return { split: { ...split, focus: paneKey(agentId, chatId) }, index: existing, replaced: false };
    let index = split.panes.findIndex((p) => paneKey(p.agentId, p.chatId) === split.focus);
    if (index < 0) index = split.panes.length - 1;
    if (index < 0) return { split, index: -1, replaced: false };
    const panes = split.panes.map((p, i) => (i === index ? { ...p, agentId, chatId } : p));
    return { split: { panes, focus: paneKey(agentId, chatId) }, index, replaced: true };
  }

  // Moves the pane at `from` to the place `to` (sizes travel with their panes).
  function movePane(split, from, to) {
    const n = split.panes.length;
    if (from < 0 || from >= n || to < 0 || to >= n || from === to) return split;
    const panes = split.panes.slice();
    const [moved] = panes.splice(from, 1);
    panes.splice(to, 0, moved);
    return { ...split, panes };
  }

  // While a pane is dragged by its handle: where it belongs for a pointer at `x`, given the {left, right} of all panes.
  // A pane on the right is passed once the pointer is REORDER_SHARE into it; one on the left stays passed until the pointer
  // is back within REORDER_SHARE of its right edge. Counting the passed ones gives the slot.
  function reorderTarget(rects, from, x) {
    return rects.reduce((count, r, i) => {
      if (i === from) return count;
      const w = r.right - r.left;
      return (i > from ? x > r.left + REORDER_SHARE * w : x >= r.right - REORDER_SHARE * w) ? count + 1 : count;
    }, 0);
  }

  // A pane moved on to another chat by itself (new chat, task chat): follow it without reloading the frame.
  function paneChatChanged(split, index, agentId, chatId) {
    const pane = split.panes[index];
    if (!pane || (pane.agentId === agentId && pane.chatId === chatId)) return split;
    const wasFocused = paneKey(pane.agentId, pane.chatId) === split.focus;
    const panes = split.panes.map((p, i) => (i === index ? { ...p, agentId, chatId } : p));
    return { panes, focus: wasFocused ? paneKey(agentId, chatId) : split.focus };
  }

  // Moves the separator after pane `index` by `delta` (a share of the width); neither neighbour goes under `min`.
  function resizeSizes(sizes, index, delta, min) {
    if (index < 0 || index >= sizes.length - 1) return sizes;
    const pair = sizes[index] + sizes[index + 1];
    const floor = Math.min(min, pair / 2);
    const left = Math.min(pair - floor, Math.max(floor, sizes[index] + delta));
    return sizes.map((s, i) => (i === index ? left : i === index + 1 ? pair - left : s));
  }

  // The agents that have an open pane, each once (two chats of one agent show one set of files), in the order of the panes.
  function distinctAgents(split) {
    const ids = [];
    for (const pane of split.panes) if (!ids.includes(pane.agentId)) ids.push(pane.agentId);
    return ids;
  }

  // Only the pane at the right end shows the files button: it opens the one panel that sits right of all columns.
  const rightmostIndex = (split) => split.panes.length - 1;
  // The leftmost pane shows the button that hides or shows the side list (the owner's own header is not on screen).
  const layoutMessage = (split, index, filesOpen, panelCollapsed) => ({
    type: MESSAGE_TYPE, action: "layout", rightmost: index >= 0 && index === rightmostIndex(split), leftmost: index === 0,
    filesOpen: Boolean(filesOpen), panelCollapsed: Boolean(panelCollapsed),
  });

  // What a pane may ask for the shared files panel; anything else is dropped. Cards carry plain strings only.
  function filesRequest(data) {
    if (!data || data.type !== MESSAGE_TYPE) return null;
    if (data.action === "files-toggle") return { action: "toggle" };
    if (data.action === "files-card") {
      const card = data.card;
      if (!card || typeof card.root !== "string" || typeof card.path !== "string" || typeof card.agent !== "string" || !card.agent) return null;
      const clean = { root: card.root, path: card.path, agent: card.agent };
      if (typeof card.name === "string") clean.name = card.name;
      if (typeof card.kind === "string") clean.kind = card.kind;
      return { action: data.live ? "receive" : "open", card: clean };
    }
    return null;
  }

  // A pane's request to show a Git project in the owner's files panel: plain strings only, a backend root, bounded path.
  const GIT_PATH_MAX = 4096;
  function gitRequest(data) {
    if (!data || data.type !== MESSAGE_TYPE || data.action !== "git-open") return null;
    const { id, agent, root, path } = data;
    if (typeof id !== "string" || !id || id.length > 64 || typeof agent !== "string" || !agent) return null;
    if (typeof root !== "string" || !/^backend:.+/.test(root) || typeof path !== "string" || path.length > GIT_PATH_MAX) return null;
    return { id, agent, root, path, section: data.section === "changes" ? "changes" : "files" };
  }
  const ExplorerLinks = (typeof module !== "undefined" && module.exports) ? require("./explorerlinks.js") : root.ExplorerLinks;
  // A pane's request to open an address written in its chat (an explorer link) in the owner's files panel: plain values, bounded.
  function addressRequest(data) {
    if (!data || data.type !== MESSAGE_TYPE || data.action !== "address-open") return null;
    const { id, agent, root, path, folder, line, branch } = data;
    if (typeof id !== "string" || !id || id.length > 64 || typeof agent !== "string" || !agent) return null;
    if (typeof root !== "string" || !root || root.length > 256 || typeof path !== "string" || path.length > GIT_PATH_MAX) return null;
    if (branch !== undefined) return ExplorerLinks.validBranchAddress(data) ? { id, agent, root, path, branch } : null;
    return { id, agent, root, path, folder: folder === true, line: Number.isInteger(line) && line >= 1 ? line : null };
  }
  // The owner's answer to a valid address request: the pane must still show that agent, the split must be on screen and the panel
  // must exist. Resolves to {ok: true} or {ok: false, reason, message}.
  async function answerAddress(request, pane, visible, panel) {
    if (!pane || pane.agentId !== request.agent) return { ok: false, reason: "agent", message: "" };
    if (!visible || !panel?.openAddress) return { ok: false, reason: "panel", message: "" };
    try {
      const { id: _id, ...want } = request;
      const outcome = await panel.openAddress(want);
      return outcome?.ok ? { ok: true } : { ok: false, reason: typeof outcome?.reason === "string" ? outcome.reason : "failed", message: typeof outcome?.message === "string" ? outcome.message : "" };
    } catch { return { ok: false, reason: "failed", message: "" }; }
  }
  // The pane side: one pending call per id, answered by `address-result` or dropped by the timeout (reason `failed`).
  function addressCalls(post, { timeoutMs = 30000, setTimer = (fn, ms) => setTimeout(fn, ms), clearTimer = (t) => clearTimeout(t) } = {}) {
    const pending = new Map();
    let counter = 0;
    return {
      open({ agent, root, path, folder, line, branch }) {
        if (typeof agent !== "string" || !agent || typeof root !== "string" || !root || typeof path !== "string") return Promise.resolve({ ok: false, reason: "invalid", message: "" });
        if (branch !== undefined && !ExplorerLinks.validBranchAddress({ root, path, branch })) return Promise.resolve({ ok: false, reason: "invalid", message: "" });
        const id = `addr-${Date.now().toString(36)}-${++counter}`;
        return new Promise((resolve) => {
          const timer = setTimer(() => { pending.delete(id); resolve({ ok: false, reason: "failed", message: "" }); }, timeoutMs);
          pending.set(id, { resolve, timer });
          post({ action: "address-open", id, agent, root, path, ...(branch !== undefined ? { branch } : { folder: folder === true, line: Number.isInteger(line) ? line : null }) });
        });
      },
      receive(data) {
        if (!data || data.type !== MESSAGE_TYPE || data.action !== "address-result" || typeof data.id !== "string") return;
        const call = pending.get(data.id);
        if (!call) return;
        pending.delete(data.id);
        clearTimer(call.timer);
        call.resolve(data.ok === true ? { ok: true } : { ok: false, reason: typeof data.reason === "string" ? data.reason : "failed", message: typeof data.message === "string" ? data.message : "" });
      },
    };
  }
  // The owner's answer to a valid request: the pane must still show that agent, the split must be on screen and the panel
  // must exist. Resolves to {ok: true} or {ok: false, reason}; the reason never carries error text.
  async function answerGit(request, pane, visible, panel) {
    if (!pane || pane.agentId !== request.agent) return { ok: false, reason: "agent" };
    if (!visible) return { ok: false, reason: "hidden" };
    if (!panel?.openGitProjectOutcome) return { ok: false, reason: "panel" };
    try {
      const outcome = await panel.openGitProjectOutcome(request.agent, request.root, request.path, { section: request.section });
      return outcome?.ok ? { ok: true } : { ok: false, reason: typeof outcome?.reason === "string" ? outcome.reason : "failed" };
    } catch { return { ok: false, reason: "failed" }; }
  }
  // The pane side: one pending call per id, answered by `git-result` or dropped by the timeout; late or unknown answers are ignored.
  function gitCalls(post, { timeoutMs = 20000, setTimer = (fn, ms) => setTimeout(fn, ms), clearTimer = (t) => clearTimeout(t) } = {}) {
    const pending = new Map();
    let counter = 0;
    return {
      open({ agent, root, path, section }) {
        if (typeof agent !== "string" || !agent || typeof root !== "string" || !root || typeof path !== "string") return Promise.resolve({ ok: false, reason: "invalid" });
        const id = `git-${Date.now().toString(36)}-${++counter}`;
        return new Promise((resolve) => {
          const timer = setTimer(() => { pending.delete(id); resolve({ ok: false, reason: "timeout" }); }, timeoutMs);
          pending.set(id, { resolve, timer });
          post({ action: "git-open", id, agent, root, path, section });
        });
      },
      receive(data) {
        if (!data || data.type !== MESSAGE_TYPE || data.action !== "git-result" || typeof data.id !== "string") return;
        const call = pending.get(data.id);
        if (!call) return;
        pending.delete(data.id);
        clearTimer(call.timer);
        call.resolve(data.ok === true ? { ok: true } : { ok: false, reason: typeof data.reason === "string" ? data.reason : "failed" });
      },
    };
  }

  // What a pane may ask the top page to show in its full-window viewer: a picture or a PDF as a plain {kind, src, name} or
  // {kind, images, index}. Only same-origin addresses and data: pictures / PDFs pass; anything else is dropped.
  const VIEWER_MAX_IMAGES = 100;
  const VIEWER_DATA = { image: /^data:image\/(png|jpe?g|gif|webp|avif|bmp|svg\+xml)[;,]/i, pdf: /^data:application\/pdf[;,]/i };
  function viewerSource(value, kind, origin) {
    if (typeof value !== "string" || !value || value.length > 64 * 1024 * 1024) return null;
    if (VIEWER_DATA[kind].test(value)) return value;
    if (/^data:/i.test(value) || value.startsWith("//")) return null;
    try {
      const url = new URL(value, origin);
      return (url.protocol === "http:" || url.protocol === "https:" || url.protocol === "blob:") && url.origin === origin ? value : null;
    } catch { return null; }
  }
  function viewerRequest(data, origin) {
    if (!data || data.type !== MESSAGE_TYPE || data.action !== "viewer") return null;
    const name = (value) => (typeof value === "string" ? value.slice(0, 255) : "");
    if (data.kind === "pdf") {
      const src = viewerSource(data.src, "pdf", origin);
      return src ? { kind: "pdf", src, name: name(data.name) } : null;
    }
    if (data.kind !== "image" || !Array.isArray(data.images) || !data.images.length || data.images.length > VIEWER_MAX_IMAGES) return null;
    const images = [];
    for (const item of data.images) {
      const src = item && viewerSource(item.src, "image", origin);
      if (!src) return null;
      images.push({ src, name: name(item.name) });
    }
    const index = Number.isInteger(data.index) && data.index >= 0 && data.index < images.length ? data.index : 0;
    return { kind: "image", images, index };
  }

  function loadSplit(storage, userId) {
    try {
      const raw = JSON.parse(storage.getItem(STORE_PREFIX + userId));
      if (!raw || !Array.isArray(raw.panes)) return emptyState();
      const valid = raw.panes.filter((p) => p && typeof p.agentId === "string" && typeof p.chatId === "string" && p.agentId && p.chatId);
      const unique = valid.filter((p, i) => valid.findIndex((q) => q.agentId === p.agentId && q.chatId === p.chatId) === i);
      const sizes = normalizeSizes(unique.map((p) => p.size), unique.length);
      const panes = unique.map((p, i) => ({ agentId: p.agentId, chatId: p.chatId, size: sizes[i] }));
      const focus = typeof raw.focus === "string" && panes.some((p) => paneKey(p.agentId, p.chatId) === raw.focus) ? raw.focus : null;
      return { panes, focus };
    } catch { return emptyState(); }
  }

  function saveSplit(storage, userId, split) {
    try {
      if (split.panes.length < 2) storage.removeItem(STORE_PREFIX + userId);
      else storage.setItem(STORE_PREFIX + userId, JSON.stringify({ panes: split.panes, focus: split.focus }));
    } catch { /* private mode: the split just is not remembered */ }
  }

  // The marks of one sidebar row. While the columns show, the page's own chat sits hidden behind them, so its row must not
  // keep the "active" look (null: leave the class as it is); once they are gone, the row of the page's chat gets it back.
  function rowMarks(split, key, { mounted, showing, wasShowing, current }) {
    return {
      inPane: Boolean(mounted) && split.panes.some((p) => paneKey(p.agentId, p.chatId) === key),
      focus: Boolean(mounted) && key === split.focus,
      active: showing ? false : wasShowing ? key === current : null,
    };
  }

  // What a drag carries: an existing chat {agentId, chatId} (the sidebar rows) or a chat still to be created {kind: "new",
  // disposable} (the "New chat" buttons). Anything else is not ours.
  const chatPayload = (agentId, chatId) => ({ agentId, chatId });
  const newChatPayload = (disposable) => ({ kind: "new", disposable: Boolean(disposable) });
  function parsePayload(raw) {
    let data = null;
    try { data = typeof raw === "string" ? JSON.parse(raw) : raw; } catch { return null; }
    if (!data || typeof data !== "object") return null;
    if (data.kind === "new") return { kind: "new", disposable: data.disposable === true };
    if (data.kind === undefined && typeof data.agentId === "string" && typeof data.chatId === "string") return { kind: "chat", agentId: data.agentId, chatId: data.chatId };
    return null;
  }
  // The pane that already shows the dragged chat (the focus zone); a chat that does not exist yet is never open anywhere.
  function openIndexOf(split, payload) {
    return payload && payload.kind !== "new" && payload.agentId ? findPane(split, payload.agentId, payload.chatId) : -1;
  }

  // The pane shell: a pane page that loads everything a pane needs (scripts, session, preferences) but no chat, and waits for
  // the owner to bind one. The owner sends `{action: "bind", agentId, chatId}` after the chat exists; only the owner (the parent
  // window, same origin) can bind, and only once.
  const PANE_SHELL_HASH = "#shell";
  const paneShellUrl = () => `/?pane=1${PANE_SHELL_HASH}`;
  const bindMessage = (agentId, chatId) => ({ action: "bind", agentId, chatId });
  function bindRequest(event, { origin, parent }) {
    if (!event || event.origin !== origin || event.source !== parent) return null;
    const data = event.data;
    if (!data || data.type !== MESSAGE_TYPE || data.action !== "bind") return null;
    if (typeof data.agentId !== "string" || !data.agentId || typeof data.chatId !== "string" || !data.chatId) return null;
    return { agentId: data.agentId, chatId: data.chatId };
  }

  // Warm frames by key, plus a hold: a drop that must wait for a chat to be created takes the frames it will use out of
  // reach of `cool` (the drag ending hides the overlay at once), and releases what it did not adopt when it is done.
  // `remove(entry)` takes an entry off the page.
  function createWarmStore(remove) {
    const warm = new Map();
    const holds = new Set();
    const drop = (entry) => { try { remove(entry); } catch { /* already gone */ } };
    return {
      has: (key) => warm.has(key),
      get: (key) => warm.get(key),
      set: (key, entry) => { warm.set(key, entry); },
      take(key) { const entry = warm.get(key); warm.delete(key); return entry; },
      size: () => warm.size + [...holds].reduce((n, h) => n + h.size, 0),
      cool() { for (const entry of warm.values()) drop(entry); warm.clear(); },
      // moves the named entries to a hold; the returned hold gives them back one by one (`take`) or discards them (`release`)
      hold(keys) {
        const kept = new Map();
        for (const key of keys) if (warm.has(key)) { kept.set(key, warm.get(key)); warm.delete(key); }
        holds.add(kept);
        let over = false;
        return {
          take(key) { const entry = kept.get(key); kept.delete(key); return entry; },
          // hands an entry to the live store under another key (the chat now exists), for the render to adopt
          give(from, to) { const entry = kept.get(from); if (!entry) return false; kept.delete(from); warm.set(to, entry); return true; },
          release() { if (over) return; over = true; for (const entry of kept.values()) drop(entry); kept.clear(); holds.delete(kept); },
        };
      },
      // everything, held or not (logout)
      clear() { this.cool(); for (const kept of holds) { for (const entry of kept.values()) drop(entry); kept.clear(); } holds.clear(); },
    };
  }

  const api = {
    PANE_SHELL_HASH, paneShellUrl, bindMessage, bindRequest, createWarmStore,
    chatPayload, newChatPayload, parsePayload, openIndexOf,
    MIN_WINDOW_WIDTH, MIN_PANE_PX, SOFT_LIMIT, CHAT_MIME, MESSAGE_TYPE,
    paneKey, paneUrl, splitEligible, dropSide, dropZone, insertX, clampBarX, maxPanes, DROP_EDGE_SHARE, DROP_EDGE_MIN_PX, DROP_EDGE_MAX_PX, DROP_REPLACE_MIN_PX, REORDER_SHARE, equalSizes, normalizeSizes, emptyState, findPane,
    addPane, insertPane, replacePane, removePane, movePane, reorderTarget, replaceFocused, paneChatChanged, resizeSizes, loadSplit, saveSplit,
    rowMarks, distinctAgents, rightmostIndex, layoutMessage, filesRequest, viewerRequest, gitRequest, answerGit, gitCalls, addressRequest, answerAddress, addressCalls,
  };

  // ------------------------------------------------------------------ DOM
  if (typeof document !== "undefined") {
    const isPane = document.documentElement.classList.contains("pane");

    // pane side: tell the page that owns the layout what happens here (same origin only)
    const toParent = (message) => {
      try { root.parent.postMessage({ type: MESSAGE_TYPE, ...message }, root.location.origin); } catch { /* no parent */ }
    };
    api.toParent = toParent;
    api.isPane = isPane;
    // a pane moved on to another chat on its own (new chat, a task chat): the owner keeps the list and the storage current
    api.paneChat = (agentId, chatId) => { if (isPane) toParent({ action: "chat", agentId, chatId }); };
    // an action that only the owner can do (settings, agents): the owner runs it
    api.ownerAction = (name) => { toParent({ action: "owner", name }); };

    // files: the panel is the owner's; a pane only shows its button while it is the rightmost one
    api.filesToggle = () => toParent({ action: "files-toggle" });
    api.filesCard = (card, live) => toParent({ action: "files-card", card, live: Boolean(live) });
    // the Git viewer is the owner's too: ask it to show a project and wait for its answer ({ok} or {ok: false, reason})
    const gitPending = gitCalls(toParent);
    api.gitOpen = (request) => gitPending.open(request);
    // the same for an address written in the chat (see FilePanel.openAddress); resolves {ok} or {ok: false, reason, message}
    const addressPending = addressCalls(toParent);
    api.addressOpen = (request) => addressPending.open(request);

    const initPane = () => {
      // the owner binds a shell pane to its chat once the chat exists (see `bindRequest`); a bind that comes before the page asks is kept
      let bound = null;
      let waiter = null;
      root.addEventListener("message", (event) => {
        if (bound) return;
        const request = bindRequest(event, { origin: root.location.origin, parent: root.parent });
        if (!request) return;
        bound = request;
        if (waiter) { waiter(request); waiter = null; }
      });
      api.waitBind = () => (bound ? Promise.resolve(bound) : new Promise((resolve) => { waiter = resolve; }));
      root.addEventListener("message", (event) => {
        if (event.origin !== root.location.origin || event.source !== root.parent || event.data?.type !== MESSAGE_TYPE) return;
        if (event.data.action === "git-result") { gitPending.receive(event.data); return; }
        if (event.data.action === "address-result") { addressPending.receive(event.data); return; }
        if (event.data.action !== "layout") return;
        document.documentElement.classList.toggle("pane-rightmost", event.data.rightmost === true);
        document.documentElement.classList.toggle("pane-leftmost", event.data.leftmost === true);
        document.documentElement.classList.toggle("panel-collapsed", event.data.panelCollapsed === true);   // the same rules as the single chat: the dot and the tint only while the list is hidden
        const toggle = document.querySelector("#chat-view .nav-toggle");
        if (toggle) {
          const label = tr(event.data.panelCollapsed ? "Show panel" : "Hide panel");
          toggle.title = label;
          toggle.setAttribute("aria-label", label);
          toggle.setAttribute("aria-expanded", String(event.data.panelCollapsed !== true));
        }
        document.getElementById("filepanel-toggle")?.setAttribute("aria-expanded", String(event.data.filesOpen === true));
      });
      toParent({ action: "ready" });
      document.addEventListener("pointerdown", () => toParent({ action: "focus" }), true);
      document.addEventListener("focusin", () => toParent({ action: "focus" }));
      document.getElementById("pane-close")?.addEventListener("click", () => toParent({ action: "close" }));
      document.querySelector("#chat-view .nav-toggle")?.addEventListener("click", () => toParent({ action: "nav-toggle" }));
      // the handle: dragging it reorders the panes (the owner moves them while the pointer is captured here)
      const grip = document.getElementById("pane-grip");
      if (grip) {
        grip.addEventListener("pointerdown", (event) => {
          if (event.button !== 0) return;
          event.preventDefault();
          grip.setPointerCapture(event.pointerId);
          grip.classList.add("dragging");
          toParent({ action: "reorder-start" });
        });
        grip.addEventListener("pointermove", (event) => { if (grip.classList.contains("dragging")) toParent({ action: "reorder-move", x: event.clientX }); });
        const end = () => { if (!grip.classList.contains("dragging")) return; grip.classList.remove("dragging"); toParent({ action: "reorder-end" }); };
        grip.addEventListener("pointerup", end);
        grip.addEventListener("pointercancel", end);
        grip.addEventListener("keydown", (event) => {
          if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
          event.preventDefault();
          toParent({ action: "reorder-step", delta: event.key === "ArrowLeft" ? -1 : 1 });
        });
      }
    };

    const initOwner = () => {
      const $ = (id) => document.getElementById(id);
      const main = document.querySelector("main");
      const chatView = $("chat-view");
      const list = $("chat-list");
      const fine = root.matchMedia("(hover: hover) and (pointer: fine)");
      let split = emptyState();
      let nextId = 1;
      let mounted = false;                 // the frames exist (a wide window and two or more panes)
      let hintDismissed = false;
      const nodes = new Map();             // pane id -> { wrap, frame }
      const eligible = () => splitEligible({ width: root.innerWidth, finePointer: fine.matches, pane: false });
      const userId = () => state.user?.id;
      // the "New chat" buttons: draggable like a row while the split is possible and the button works (the click handler
      // refuses the same cases)
      const newButtons = [["new-chat", false], ["new-disposable-chat", true]];
      const newButtonUsable = (button) => !button.disabled && !state.modelBusy && !state.settingsBusy && !!state.user;
      function decorateNewButtons() {
        for (const [id] of newButtons) { const button = $(id); if (button) button.draggable = eligible() && newButtonUsable(button); }
      }


      const view = document.createElement("div");
      view.id = "split-view";
      view.hidden = true;
      const hint = document.createElement("p");
      hint.id = "split-hint";
      hint.setAttribute("role", "status");
      hint.hidden = true;
      const hintText = document.createElement("span");
      const hintClose = document.createElement("button");
      hintClose.type = "button";
      hintClose.className = "icon-btn";
      hintClose.textContent = "\u00d7";
      hintClose.addEventListener("click", () => { hintDismissed = true; hint.hidden = true; });
      hint.append(hintText, hintClose);
      const row = document.createElement("div");
      row.id = "split-row";
      const footer = document.createElement("div");
      footer.id = "split-footer";   // the one subscription usage bar of the whole split lives here while it is on screen
      view.append(hint, row, footer);
      const usageBox = $("claude-usage");
      const dreamBox = $("dream-running");   // the dreams indicator is global as well: one instance, in the strip under all columns
      const underComposer = $("under-composer");

      const drop = document.createElement("div");
      drop.id = "split-drop";
      drop.hidden = true;
      drop.setAttribute("aria-hidden", "true");
      const zoneLeft = document.createElement("div");
      zoneLeft.className = "split-zone left";
      const zoneRight = document.createElement("div");
      zoneRight.className = "split-zone right";
      // with panes open the drop shows one hint at a time: a pane to replace (box + label) or the slot of a new pane (bar)
      const replaceBox = document.createElement("div");
      replaceBox.className = "split-replace";
      replaceBox.hidden = true;
      const replaceLabel = document.createElement("span");
      replaceBox.append(replaceLabel);
      const insertBar = document.createElement("div");
      insertBar.className = "split-insert";
      insertBar.hidden = true;
      const dropNote = document.createElement("div");
      dropNote.className = "split-drop-note";
      dropNote.hidden = true;
      drop.append(zoneLeft, zoneRight, replaceBox, insertBar, dropNote);
      main.append(view, drop);

      let restored = false;                // nothing is saved before the stored layout was read, or an early sync would erase it
      const save = () => { if (restored && userId()) saveSplit(localStorage, userId(), split); };

      // ---- frames
      const keyOfPane = (pane) => paneKey(pane.agentId, pane.chatId);
      function makeFrame(pane) {
        const frame = document.createElement("iframe");
        frame.className = "split-frame";
        frame.src = paneUrl(pane.agentId, pane.chatId);
        frame.title = tr("Chat");
        return frame;
      }
      // ---- warm frames: while a chat is dragged, its pane (and the chat on screen, for the first drop) already loads in
      // hidden frames that sit in the row, so the drop adopts them instead of starting a load (a moved frame would reload)
      const SHELL_KEY = "\u0000shell";    // the warm blank pane of a dragged "New chat" button (no chat yet)
      const warm = createWarmStore(({ wrap }) => wrap.remove());   // pane key -> { wrap, frame }
      function addWarm(key, frame) {
        const wrap = document.createElement("div");
        wrap.className = "split-pane warm";
        wrap.append(frame);
        row.append(wrap);
        warm.set(key, { wrap, frame });
        document.documentElement.classList.add("split-warm");
      }
      function warmUp(agentId, chatId) {
        const key = paneKey(agentId, chatId);
        if (warm.has(key) || split.panes.some((p) => keyOfPane(p) === key)) return;
        addWarm(key, makeFrame({ agentId, chatId }));
      }
      // a blank pane: loads like any pane, shows no chat until the owner binds the chat the drop creates
      function warmShell() {
        if (warm.has(SHELL_KEY)) return;
        const frame = document.createElement("iframe");
        frame.className = "split-frame";
        frame.src = paneShellUrl();
        frame.title = tr("Chat");
        addWarm(SHELL_KEY, frame);
      }
      // the hidden row stays laid out while any warm frame is still held by a drop that waits for its chat
      const warmClass = () => document.documentElement.classList.toggle("split-warm", warm.size() > 0);
      function cool() {
        warm.cool();
        warmClass();
      }
      const bindings = new Map();          // pane id -> { agentId, chatId } of a shell pane waiting for its chat
      function sendBind(paneId) {
        const want = bindings.get(paneId);
        const node = nodes.get(paneId);
        if (!want || !node) return;
        try { node.frame.contentWindow?.postMessage({ type: MESSAGE_TYPE, ...bindMessage(want.agentId, want.chatId) }, root.location.origin); } catch { /* frame not ready: its ready message asks again */ }
      }
      function relabel() {
        for (const { wrap } of nodes.values()) wrap.querySelector(".split-sep")?.setAttribute("aria-label", tr("Resize panes"));
        for (const sep of row.querySelectorAll(".split-sep")) sep.setAttribute("aria-label", tr("Resize panes"));
        zoneLeft.textContent = tr("Drop here to open on the left");
        zoneRight.textContent = tr("Drop here to open on the right");
        dropNote.textContent = tr("Pane limit reached: drop a chat on a pane to replace it");
        hintText.textContent = tr("Many chats open at once can slow this page down.");
        hintClose.title = tr("Dismiss");
        hintClose.setAttribute("aria-label", tr("Dismiss"));
        for (const frame of row.querySelectorAll("iframe")) frame.title = tr("Chat");
      }

      // while a pane is dragged by its handle: its slot (where it lands if dropped now) is highlighted, the others step back
      function markSlot(id) {
        row.classList.toggle("reordering", id !== null);
        for (const [key, node] of nodes) node.wrap.classList.toggle("reorder-slot", id !== null && key === id);
      }

      function render() {
        const live = new Set(split.panes.map((p) => p.id));
        for (const [id, node] of nodes) {
          if (!live.has(id)) { node.wrap.remove(); nodes.delete(id); }
        }
        for (const sep of row.querySelectorAll(".split-sep")) sep.remove();
        split.panes.forEach((pane, i) => {
          let node = nodes.get(pane.id);
          if (!node) {
            const ready = warm.take(keyOfPane(pane));
            const wrap = ready?.wrap ?? document.createElement("div");
            wrap.className = "split-pane";
            wrap.dataset.id = String(pane.id);
            node = { wrap, frame: ready?.frame ?? makeFrame(pane) };
            if (!ready) wrap.append(node.frame);
            nodes.set(pane.id, node);
            if (!ready) row.append(wrap);   // appended once (a warm frame is already in the row); its place comes from `order`, so a frame is never moved (moving reloads it)
          }
          node.wrap.style.order = String(i * 2);
          node.wrap.style.flex = `${pane.size} 1 0`;
          node.wrap.classList.toggle("focused", keyOfPane(pane) === split.focus);
          if (i < split.panes.length - 1) {
            const sep = document.createElement("div");
            sep.className = "split-sep";
            sep.setAttribute("role", "separator");
            sep.setAttribute("aria-orientation", "vertical");
            sep.setAttribute("aria-label", tr("Resize panes"));
            sep.tabIndex = 0;
            sep.style.order = String(i * 2 + 1);
            sep.addEventListener("pointerdown", (event) => startResize(event, i, sep));
            sep.addEventListener("keydown", (event) => {
              if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
              event.preventDefault();
              resizeBy(i, (event.key === "ArrowLeft" ? -0.02 : 0.02));
              save();
            });
            row.append(sep);
          }
        });
        hint.hidden = hintDismissed || split.panes.length <= SOFT_LIMIT;
      }

      function resizeBy(index, delta) {
        const width = row.clientWidth || 1;
        const sizes = resizeSizes(split.panes.map((p) => p.size), index, delta, MIN_PANE_PX / width);
        split = { ...split, panes: split.panes.map((p, i) => ({ ...p, size: sizes[i] })) };
        for (const pane of split.panes) {
          const node = nodes.get(pane.id);
          if (node) node.wrap.style.flex = `${pane.size} 1 0`;
        }
      }

      function startResize(event, index, sep) {
        event.preventDefault();
        sep.setPointerCapture(event.pointerId);   // keeps the moves coming while the mouse is over a frame
        view.classList.add("resizing");
        let last = event.clientX;
        const move = (e) => { resizeBy(index, (e.clientX - last) / (row.clientWidth || 1)); last = e.clientX; };
        const end = () => {
          sep.removeEventListener("pointermove", move);
          sep.removeEventListener("pointerup", end);
          sep.removeEventListener("pointercancel", end);
          view.classList.remove("resizing");
          save();
        };
        sep.addEventListener("pointermove", move);
        sep.addEventListener("pointerup", end);
        sep.addEventListener("pointercancel", end);
      }

      // ---- mounting
      function sync() {
        const want = split.panes.length >= 2 && eligible() && !!state.user;
        const visible = want && state.tab === "chats";
        if (!want && mounted) {
          for (const node of nodes.values()) node.wrap.remove();
          nodes.clear();
          mounted = false;
        }
        if (want && !mounted) mounted = true;
        document.documentElement.classList.toggle("split-on", visible);
        // Firefox loses iframe scroll positions when an ancestor switches to display:none.
        view.hidden = !mounted;
        view.inert = mounted && !visible;
        chatView.style.display = visible ? "none" : "";
        // the subscription usage and the dreams indicator are one block each: they move to the strip under all columns and goes back when the split closes
        if (visible && usageBox.parentNode !== footer) footer.append(usageBox);
        else if (!visible && usageBox.parentNode === footer) underComposer.append(usageBox);
        if (visible && dreamBox.parentNode !== footer) footer.prepend(dreamBox);
        else if (!visible && dreamBox.parentNode === footer) underComposer.prepend(dreamBox);
        if (want) render();
        decorate();
        relabel();
        save();
        syncFiles();
      }

      function nextPaneId() { return nextId++; }
      function setSplit(next) {
        // keep ids across edits; new panes get one
        const byKey = new Map(split.panes.map((p) => [keyOfPane(p), p.id]));
        split = { ...next, panes: next.panes.map((p) => ({ ...p, id: p.id ?? byKey.get(keyOfPane(p)) ?? nextPaneId() })) };
      }

      function focusPane(index) {
        const pane = split.panes[index];
        if (!pane) return;
        split = { ...split, focus: keyOfPane(pane) };
        for (const [id, node] of nodes) node.wrap.classList.toggle("focused", String(pane.id) === String(id));
        decorate();
        save();
        syncFiles();
      }

      // Where a dragged chat would land over the open panes (null while there are no panes: the two end zones apply).
      function currentZone(event, chat) {
        if (!split.panes.length) return null;
        const rects = paneRects();
        const room = split.panes.length < maxPanes(row.clientWidth);
        return { zone: dropZone(event.clientX, rects, { canInsert: room, openIndex: openIndexOf(split, chat) }), rects, room };
      }
      function paneRects() {
        return split.panes.map((pane) => {
          const r = nodes.get(pane.id)?.wrap.getBoundingClientRect() ?? { left: 0, right: 0, top: 0, bottom: 0 };
          return { left: r.left, right: r.right, top: r.top, bottom: r.bottom };
        });
      }
      // Shows exactly one hint (or none): the replace box, the insert bar, or the end zones when there are no panes.
      function showHint(info) {
        const box = drop.getBoundingClientRect();
        replaceBox.hidden = true;
        insertBar.hidden = true;
        if (!info) return;
        const { zone, rects, room } = info;
        if (zone.mode === "insert") {
          insertBar.hidden = false;
          insertBar.style.left = `${clampBarX(insertX(rects, zone.index) - box.left, box.width, 8)}px`;
          insertBar.style.top = `${rects[0].top - box.top}px`;
          insertBar.style.height = `${rects[0].bottom - rects[0].top}px`;
        } else {
          const r = rects[zone.index];
          replaceBox.hidden = false;
          replaceBox.classList.toggle("existing", zone.mode === "focus");
          replaceBox.style.left = `${r.left - box.left}px`;
          replaceBox.style.top = `${r.top - box.top}px`;
          replaceBox.style.width = `${r.right - r.left}px`;
          replaceBox.style.height = `${r.bottom - r.top}px`;
          replaceLabel.textContent = zone.mode === "focus" ? tr("Already open: show it") : tr("Replace");
        }
        dropNote.hidden = room;
      }
      const clearHint = () => { replaceBox.hidden = true; insertBar.hidden = true; };

      // Opens a chat as a new pane at the left or right end. The first drop turns the chat on screen into the first pane.
      // `anchor` is the chat that was on screen when the drag ended (a new chat is created after that and may change the page).
      function dropChat(agentId, chatId, side, zone, anchor = null, shell = false) {
        if (!eligible() || !state.user) return;
        if (zone && split.panes.length) {   // over open panes: replace one, or insert at the exact place
          const result = zone.mode === "insert" ? insertPane(split, { agentId, chatId }, zone.index) : replacePane(split, zone.index, agentId, chatId);
          setSplit(result.split);
          if (result.replaced) {
            const pane = split.panes[result.index];
            const node = nodes.get(pane.id);
            const ready = warm.take(keyOfPane(pane));
            if (node && ready) {   // the warm pane takes the place of the old one (moving its frame would reload it)
              ready.wrap.className = "split-pane";
              ready.wrap.dataset.id = String(pane.id);
              node.wrap.remove();
              nodes.set(pane.id, { wrap: ready.wrap, frame: ready.frame });
            } else if (node) { const frame = makeFrame(pane); node.frame.replaceWith(frame); node.frame = frame; }
          }
          sync();
          bindShell(chatId, agentId, shell);
          if (result.added === false || result.replaced === false) focusPane(result.index);
          return;
        }
        if (!split.panes.length) {
          const here = anchor ?? (state.chatId && state.agentId ? { agentId: state.agentId, chatId: state.chatId } : null);
          if (!here || (here.agentId === agentId && here.chatId === chatId)) return;   // nothing to put next to it
          setSplit({ panes: [{ ...here, size: 1 }], focus: paneKey(here.agentId, here.chatId) });
        }
        const result = addPane(split, { agentId, chatId }, side);
        setSplit(result.split);
        sync();
        bindShell(chatId, agentId, shell);
        if (!result.added) focusPane(result.index);
      }
      // a pane that was a blank shell now gets its chat (a pane that loaded the chat itself needs nothing)
      function bindShell(chatId, agentId, shell) {
        if (!shell) return;
        const pane = split.panes.find((p) => p.agentId === agentId && p.chatId === chatId);
        if (!pane) return;
        bindings.set(pane.id, { agentId, chatId });
        sendBind(pane.id);
      }
      // A "New chat" button dropped: the chat is created first (the agent of the preferences, as the click does), then it
      // goes where the drop was. Nothing is created when the drop cannot be used; a failed creation shows its error and
      // changes no pane. The chat on screen is read before creating, because creating can switch the page's agent.
      let creatingNew = false;
      async function dropNew(disposable, side, zone) {
        if (!eligible() || !state.user || creatingNew) return;
        if (zone && zone.mode === "focus") return;   // a chat that does not exist yet is never open in a pane
        creatingNew = true;
        const session = state.session;
        const anchor = !split.panes.length && state.chatId && state.agentId ? { agentId: state.agentId, chatId: state.chatId } : null;
        // The drag ends the moment the drop is handled (`hideDrop` cools every warm frame), but the chat is not created yet:
        // keep the blank shell and the warm anchor frame out of its reach until the chat is bound or the drop is given up.
        // Whatever is not adopted is removed in `finally`, whether the creation failed, was refused, or the session changed.
        const anchorKey = anchor ? paneKey(anchor.agentId, anchor.chatId) : null;
        const hold = warm.hold(anchorKey ? [SHELL_KEY, anchorKey] : [SHELL_KEY]);
        try {
          const made = await createChatForPane({ disposable });
          if (!made || session !== state.session) return;
          const key = paneKey(made.agentId, made.chatId);
          const shell = hold.give(SHELL_KEY, key);   // the blank pane becomes the pane of the new chat
          if (anchorKey) hold.give(anchorKey, anchorKey);
          dropChat(made.agentId, made.chatId, side, zone, anchor, shell);
        } finally {
          hold.release();
          if (!dragging) cool(); else warmClass();   // adopted frames left the store; a frame the drop could not use must not stay hidden in the row
          creatingNew = false;
        }
      }
      function openSingle(agentId, chatId) { return openChatFromList({ agent_id: agentId, id: chatId }); }

      // a click in the sidebar or a new chat: the focused pane shows it
      function showInFocused(agentId, chatId) {
        const result = replaceFocused(split, agentId, chatId);
        if (result.index < 0) return;
        setSplit(result.split);
        if (result.replaced) {
          const pane = split.panes[result.index];
          const node = nodes.get(pane.id);
          if (node) { const frame = makeFrame(pane); node.frame.replaceWith(frame); node.frame = frame; }
        }
        render();
        focusPane(result.index);
        syncFiles();
      }

      function closePane(index) {
        const gone = split.panes[index];
        if (!gone) return;
        setSplit(removePane(split, index));
        if (split.panes.length < 2) {
          const left = split.panes[0];
          split = emptyState();
          sync();
          if (left) {
            highlightChat(left.agentId, left.chatId);   // at once: the open chat takes the row's mark while it loads
            openSingle(left.agentId, left.chatId);   // the last chat goes back to the normal view
          }
          return;
        }
        sync();
      }

      // ---- the sidebar: draggable rows, marks, and clicks that go to the focused pane
      function rowChat(li) {
        const del = li.querySelector(".del");
        return del ? { agentId: del.dataset.agent, chatId: del.dataset.chat } : null;
      }
      // While the columns show, the page's own chat (hidden behind them) must not wear the "active" mark: the column marks say
      // which chats are open. When the columns go, the mark comes back to the page's chat.
      let activeHidden = false;
      function decorate() {
        const canDrag = eligible();
        decorateNewButtons();
        const showing = visibleSplit();
        const wasShowing = activeHidden;
        activeHidden = showing;
        for (const li of list.children) {
          const chat = rowChat(li);
          if (!chat) continue;
          const key = paneKey(chat.agentId, chat.chatId);
          li.draggable = canDrag;
          const marks = rowMarks(split, key, { mounted, showing, wasShowing, current: paneKey(state.agentId, state.chatId) });
          li.classList.toggle("in-pane", marks.inPane);
          li.classList.toggle("pane-focus", marks.focus);
          if (marks.active !== null) li.classList.toggle("active", marks.active);
        }
      }
      const visibleSplit = () => mounted && !view.inert;

      list.addEventListener("click", (event) => {
        if (!visibleSplit() || event.target.closest("button")) return;
        const li = event.target.closest("li");
        const chat = li && rowChat(li);
        if (!chat) return;
        event.stopPropagation();   // the single-chat handler of the row must not run
        showInFocused(chat.agentId, chat.chatId);
      }, true);
      for (const id of ["new-chat", "new-disposable-chat"]) {
        $(id).addEventListener("click", async (event) => {
          if (!visibleSplit()) return;
          event.stopImmediatePropagation();
          if (await newChat({ disposable: id === "new-disposable-chat" }) && state.chatId) showInFocused(state.agentId, state.chatId);
        }, true);
      }

      // ---- drag and drop: the overlay exists from the start of the drag, because frames swallow drag events
      let dragging = false;
      let dragged = null;                  // the chat being dragged, to know whether it is already open
      let overMain = false;                // the drag has been over the overlay: going back to the sidebar then hides it
      const hideDrop = () => { dragging = false; dragged = null; overMain = false; cool(); drop.hidden = true; drop.classList.remove("live"); dropNote.hidden = true; clearHint(); zoneLeft.classList.remove("hot"); zoneRight.classList.remove("hot"); };
      // `payload` is what parsePayload gives: an existing chat, or a chat to create ({kind: "new"}, nothing to warm up)
      function startDrag(event, payload) {
        event.dataTransfer.setData(CHAT_MIME, JSON.stringify(payload.kind === "new" ? newChatPayload(payload.disposable) : chatPayload(payload.agentId, payload.chatId)));
        event.dataTransfer.effectAllowed = "move";
        dragging = true;
        dragged = payload;
        // showing the overlay inside dragstart can cancel the drag in some browsers
        setTimeout(() => {
          if (!dragging) return;
          drop.hidden = false;
          // with two or more panes the new one gets 1/(n+1) of the width, so the zones show that share at each end
          const n = split.panes.length;
          drop.classList.toggle("slim", n >= 2);
          drop.classList.toggle("live", n >= 2);   // panes open: the hints replace the two end zones
          drop.style.setProperty("--zone-w", `calc(100% / ${n + 1})`);
          relabel();
          const here = !split.panes.length && state.chatId && state.agentId ? { agentId: state.agentId, chatId: state.chatId } : null;
          if (payload.kind === "new") { if (here) warmUp(here.agentId, here.chatId); if (!creatingNew) warmShell(); return; }
          if (here && !(here.agentId === payload.agentId && here.chatId === payload.chatId)) warmUp(here.agentId, here.chatId);
          if (!(here && here.agentId === payload.agentId && here.chatId === payload.chatId)) warmUp(payload.agentId, payload.chatId);
        }, 0);
      }
      list.addEventListener("dragstart", (event) => {
        const li = event.target.closest?.("li");
        const chat = li && rowChat(li);
        if (!chat || !eligible()) return;
        startDrag(event, { kind: "chat", ...chat });
      });
      for (const [id, disposable] of newButtons) {
        $(id).addEventListener("dragstart", (event) => {
          if (!eligible() || !newButtonUsable($(id))) { event.preventDefault(); return; }
          startDrag(event, { kind: "new", disposable });
        });
        $(id).addEventListener("dragend", hideDrop);
      }
      list.addEventListener("dragend", hideDrop);
      // Safety nets: the row's own dragend never arrives when the row was re-rendered mid-drag, and a drag that ends over the
      // sidebar, outside the window or on any other target must not leave the hints on the panes.
      const sidebar = list.closest("#sidebar") || list;
      document.addEventListener("dragend", () => { if (dragging) hideDrop(); }, true);
      document.addEventListener("drop", () => { if (dragging) hideDrop(); });   // bubbling: the overlay's own drop runs first and reads what it needs
      document.addEventListener("dragleave", (event) => {
        if (dragging && event.relatedTarget === null && (event.clientX <= 0 || event.clientY <= 0 || event.clientX >= root.innerWidth || event.clientY >= root.innerHeight)) hideDrop();
      });
      document.addEventListener("dragenter", (event) => {
        if (!dragging) return;
        if (sidebar.contains(event.target)) { if (overMain) { drop.hidden = true; clearHint(); zoneLeft.classList.remove("hot"); zoneRight.classList.remove("hot"); } return; }
        if (drop.contains(event.target)) { overMain = true; drop.hidden = false; }
      });
      const carries = (event) => [...(event.dataTransfer?.types ?? [])].includes(CHAT_MIME);
      drop.addEventListener("dragover", (event) => {
        if (!carries(event)) return;
        event.preventDefault();
        event.dataTransfer.dropEffect = "move";
        const info = currentZone(event, dragged);
        if (info) { showHint(info); return; }
        const side = dropSide(event.clientX, drop.getBoundingClientRect());
        zoneLeft.classList.toggle("hot", side === "left");
        zoneRight.classList.toggle("hot", side === "right");
      });
      drop.addEventListener("dragleave", (event) => {
        if (event.target === drop || !drop.contains(event.relatedTarget)) { zoneLeft.classList.remove("hot"); zoneRight.classList.remove("hot"); clearHint(); }
      });
      drop.addEventListener("drop", (event) => {
        if (!carries(event)) return;
        event.preventDefault();
        const side = dropSide(event.clientX, drop.getBoundingClientRect());
        const info = currentZone(event, dragged);
        const payload = parsePayload(event.dataTransfer.getData(CHAT_MIME));
        if (payload?.kind === "chat") dropChat(payload.agentId, payload.chatId, side, info?.zone);
        else if (payload?.kind === "new") dropNew(payload.disposable, side, info?.zone);
        hideDrop();   // after the drop took the warm frames it needs; the others go
      });

      // each pane learns whether it is the rightmost one (the only one with the files button) and whether the panel is open
      function pushLayout(only) {
        const open = Boolean(root.FilePanel?.isOpen?.());
        split.panes.forEach((pane, i) => {
          const node = nodes.get(pane.id);
          if (!node || (only && node !== only)) return;
          try { node.frame.contentWindow?.postMessage(layoutMessage(split, i, open, document.documentElement.classList.contains("panel-collapsed")), root.location.origin); } catch { /* frame not ready */ }
        });
      }
      // the shared files panel follows the panes: one section per distinct agent, gone with the split
      function syncFiles() {
        const focused = split.panes.find((p) => keyOfPane(p) === split.focus);
        root.FilePanel?.setShared?.(visibleSplit() ? distinctAgents(split) : [], { panes: split.panes.length, focusAgent: focused?.agentId || "" });
        pushLayout();
      }

      // ---- messages from the panes (same origin, from one of our frames)
      root.addEventListener("message", async (event) => {
        if (event.origin !== root.location.origin || event.data?.type !== MESSAGE_TYPE) return;
        const entry = [...nodes.entries()].find(([, node]) => node.frame.contentWindow === event.source);
        if (!entry) return;
        const index = split.panes.findIndex((p) => p.id === entry[0]);
        if (index < 0) return;
        const { action } = event.data;
        const request = filesRequest(event.data);
        if (action === "ready") { pushLayout(entry[1]); sendBind(entry[0]); api.paneReady?.(split.panes[index]); }
        else if (action === "address-open") {
          const asked = addressRequest(event.data);
          const reply = (result) => { try { event.source.postMessage({ type: MESSAGE_TYPE, action: "address-result", id: asked?.id ?? "", ...result }, root.location.origin); } catch { /* frame gone */ } };
          if (!asked) reply({ ok: false, reason: "invalid", message: "" });
          else {
            const result = await answerAddress(asked, split.panes[index], visibleSplit(), root.FilePanel);
            const pane = split.panes.find((p) => p.id === entry[0]);
            reply(result.ok && (!visibleSplit() || pane?.agentId !== asked.agent) ? { ok: false, reason: "agent", message: "" } : result);
          }
        } else if (action === "git-open") {
          const asked = gitRequest(event.data);
          const reply = (result) => { try { event.source.postMessage({ type: MESSAGE_TYPE, action: "git-result", id: asked?.id ?? "", ...result }, root.location.origin); } catch { /* frame gone */ } };
          if (!asked) reply({ ok: false, reason: "invalid" });
          else reply(await answerGit(asked, split.panes[index], visibleSplit(), root.FilePanel));
        } else if (action === "viewer") {
          const view = viewerRequest(event.data, root.location.origin);
          if (view && visibleSplit()) root.openViewer?.(view);   // the pane's picture or PDF opens over the whole window, not inside the pane
        } else if (request) {
          if (!visibleSplit()) return;
          if (request.action === "toggle") root.FilePanel?.toggleShared?.();
          else if (request.action === "open") root.FilePanel?.openCard?.(request.card);
          else root.FilePanel?.receiveCard?.(request.card);
        } else if (action === "focus") {
          if (keyOfPane(split.panes[index]) !== split.focus) focusPane(index);
        } else if (action === "close") {
          closePane(index);
        } else if (action === "nav-toggle") {
          setPanel(!document.documentElement.classList.contains("panel-collapsed"));
          pushLayout();
        } else if (action === "reorder-start") {
          markSlot(entry[0]);
        } else if (action === "reorder-move" && Number.isFinite(event.data.x)) {
          const x = entry[1].frame.getBoundingClientRect().left + event.data.x;
          const rects = split.panes.map((p) => { const r = nodes.get(p.id)?.wrap.getBoundingClientRect(); return r ? { left: r.left, right: r.right } : { left: 0, right: 0 }; });
          const target = reorderTarget(rects, index, x);
          if (target !== index) { setSplit(movePane(split, index, target)); render(); pushLayout(); }
        } else if (action === "reorder-step" && (event.data.delta === 1 || event.data.delta === -1)) {
          const target = index + event.data.delta;
          if (target >= 0 && target < split.panes.length) { setSplit(movePane(split, index, target)); render(); pushLayout(); save(); }
        } else if (action === "reorder-end") {
          markSlot(null);
          save();
        } else if (action === "chat" && typeof event.data.agentId === "string" && typeof event.data.chatId === "string") {
          split = paneChatChanged(split, index, event.data.agentId, event.data.chatId);
          bindings.delete(entry[0]);   // the pane shows its chat: nothing left to bind
          decorate();
          save();
          syncFiles();
        } else if (action === "owner") {
          if (event.data.name === "open-settings") $("settings-open").click();
          else if (event.data.name === "open-providers") openProvidersSection();
          else if (event.data.name === "create-agent") { await showTab("agents"); openNewAgent(); }
        }
      });

      // ---- lifecycle
      const recheck = () => { if (state.user) sync(); };
      root.addEventListener("resize", recheck);
      fine.addEventListener?.("change", recheck);

      api.sync = sync;
      // a chat opened from outside the sidebar (the agent editor): in a split view it replaces the focused pane
      api.showInFocusedPane = (agentId, chatId) => { if (!visibleSplit()) return false; showInFocused(agentId, chatId); return true; };
      api.pushLayout = () => pushLayout();
      // a notice for every pane (the page's change stream is the owner's alone): same origin only
      api.broadcast = (message) => {
        nodes.forEach((node) => {
          try { node.frame.contentWindow?.postMessage({ type: MESSAGE_TYPE, ...message }, root.location.origin); } catch { /* frame not ready */ }
        });
      };
      // a message for the pane that shows this chat (same origin only)
      api.relay = (agentId, chatId, message) => {
        const pane = split.panes.find((p) => p.agentId === agentId && p.chatId === chatId);
        const node = pane && nodes.get(pane.id);
        if (!node) return;
        try { node.frame.contentWindow?.postMessage({ type: MESSAGE_TYPE, ...message }, root.location.origin); } catch { /* frame not ready */ }
      };
      api.visible = visibleSplit;
      api.decorate = decorate;
      api.relabel = relabel;
      // after login: bring back the panes of this user (only agents they still have)
      api.restore = () => {
        const saved = loadSplit(localStorage, userId());
        const known = new Set((state.user?.agents ?? []).map((a) => a.id));
        const panes = saved.panes.filter((p) => known.has(p.agentId));
        setSplit({ panes, focus: panes.some((p) => keyOfPane(p) === saved.focus) ? saved.focus : null });
        restored = true;
        sync();
      };
      // on logout the frames go, the saved layout stays for the next login
      api.reset = () => {
        warm.clear();
        document.documentElement.classList.remove("split-warm");
        bindings.clear();
        for (const node of nodes.values()) node.wrap.remove();
        nodes.clear();
        mounted = false;
        split = emptyState();
        restored = false;
        document.documentElement.classList.remove("split-on");
        view.hidden = true;
        view.inert = false;
        chatView.style.display = "";
        root.FilePanel?.setShared?.([], { panes: 0 });
      };
      api.state = () => split;
      relabel();
    };

    api.init = () => { if (isPane) initPane(); else initOwner(); };
    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", api.init);
    else api.init();
  }

  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.SplitView = api;
})(typeof globalThis !== "undefined" ? globalThis : this);
