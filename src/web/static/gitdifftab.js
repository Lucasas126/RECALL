// Local tracked changes as a diff tab: which status entries open and as what, the read-only request, and the controller of one
// tab (one request at a time, abort and disposal). No DOM of its own beyond what `el` creates, no Git logic of the page: the
// server decides every comparison and rename origin. Every text goes in with textContent or setAttribute, never as markup.
"use strict";

(function (root) {
  const defaultT = (text, values) => String(text).replace(/\{(\w+)\}/g, (_, key) => values?.[key] ?? "");
  const KINDS = ["staged", "unstaged", "net"];
  const BRANCH = "branch", COMMIT = "commit";
  const KEEP_MAX = 4, KEEP_BYTES = 1024 * 1024;   // per tab; the budget is serialized UTF-8 bytes, not heap
  const encoder = typeof TextEncoder === "function" ? new TextEncoder() : null;
  // UTF-8 length of a string: `.length` counts UTF-16 code units, which undercounts every non-ASCII character
  const utf8Bytes = (text) => (encoder ? encoder.encode(text).length : unescape(encodeURIComponent(text)).length);
  const FULL_OID = /^(?:[0-9a-f]{40}|[0-9a-f]{64})$/;
  const MAX_PARENT = 999;
  const validCommit = (commit) => typeof commit === "string" && FULL_OID.test(commit);
  // 1-based index of a parent of the commit, or null for a root commit (compared with the empty tree). Nothing else is a parent.
  const validParent = (parent) => parent === null || (Number.isInteger(parent) && parent >= 1 && parent <= MAX_PARENT);
  const LABEL = { net: "All changes", staged: "Staged", unstaged: "Not staged", branch: "Branch {ref}", commit: "Commit {id}" };
  const FROMTO = { net: "HEAD to working tree", staged: "HEAD to index", unstaged: "Index to working tree", branch: "Merge base with {ref} to HEAD", commit: "Parent {n} to commit {id}" };
  const COMMIT_ROOT = "Empty tree to commit {id}", COMMIT_PARENT_NAME = "Commit {id}, parent {n}";
  const shortId = (commit) => String(commit).slice(0, 7);
  const NEEDS_SELECTOR = ["net", "staged", "unstaged"];
  // What the person reads for a failure: a fixed, translated text chosen by the server's error code, never the raw message.
  const FAILURES = {
    file_diff_unsupported: "This file cannot be shown as a diff.",
    file_diff_not_found: "This file is no longer a tracked file.",
    file_diff_stale: "The files changed while it was read. Try again.",
    file_diff_too_large: "This diff is too large to show.",
    protected_path: "This file is protected.",
    unborn_head: "The repository has no commits yet.",
    invalid_commit: "This commit id is not valid.",
    invalid_parent: "This parent is not valid.",
    commit_not_found: "This commit can no longer be found.",
    invalid_reference: "This branch name is not valid.",
    reference_not_found: "The branch to compare with no longer exists.",
    no_common_history: "This branch shares no history with the one to compare with.",
    ambiguous_merge_base: "The common base with this branch is not unique.",
    shallow_unsupported: "A shallow repository cannot be compared.",
    invalid_history_tip: "The history could not be read.",
    stale_history: "The branch moved while you were reading.",
    unexpected_answer: "The answer was not the diff that was asked for.",
  };
  const baseName = (file) => String(file).split("/").pop();
  const openState = (s) => s === "modified" || s === "added" || s === "deleted" || s === "renamed";

  // A local branch name as the server accepts it: strict text, no control characters, no leading dash or slash, at most 255 bytes.
  function validRef(ref) {
    if (typeof ref !== "string" || !ref || ref.startsWith("-") || ref.startsWith("/")) return false;
    if (/[\u0000-\u001f\u007f]/.test(ref) || /[\ud800-\udfff]/.test(ref.replace(/[\ud800-\udbff][\udc00-\udfff]/g, ""))) return false;
    return new TextEncoder().encode(ref).length <= 255;
  }

  function historyScope({ history_branch, history_tip }) {
    if (history_branch === undefined && history_tip === undefined) return {};
    return validRef(history_branch) && validCommit(history_tip) ? { history_branch, history_tip } : null;
  }

  // A file of a branch comparison (merge base with the chosen branch to HEAD): null when it cannot open as a diff. A rename opens
  // at its destination. The ref is the exact branch that was compared; an invalid one never becomes `main`.
  function branchPlan(file, ref) {
    if (!file || typeof file.path !== "string" || !file.path || file.submodule || !openState(file.status) || !validRef(ref)) return null;
    return { kind: BRANCH, mixed: false, modes: [BRANCH], file: file.path, ref };
  }

  // A file of one commit of the History against the parent that was chosen (null: a root commit). The commit is the exact full id.
  function commitPlan(file, selected) {
    const { commit, parent } = selected || {};
    const scope = historyScope(selected || {});
    if (!file || typeof file.path !== "string" || !file.path || file.submodule || !openState(file.status) || !validCommit(commit) || parent === undefined || !validParent(parent) || !scope) return null;
    return { kind: COMMIT, mixed: false, modes: [COMMIT], file: file.path, commit, parent, ...scope };
  }

  // What opening a status entry means: null when it cannot open. A rename opens at its destination; the origin is never sent.
  function plan(entry) {
    if (!entry || entry.is_dir || (entry.kind !== "changed" && entry.kind !== "renamed")) return null;
    const staged = entry.staged || null, unstaged = entry.unstaged || null;
    if (!staged && !unstaged) return null;
    if ((staged && !openState(staged)) || (unstaged && !openState(unstaged))) return null;
    if (typeof entry.path !== "string" || !entry.path) return null;
    if (staged && unstaged) return { kind: "net", mixed: true, modes: NEEDS_SELECTOR.slice(), file: entry.path };
    return { kind: staged ? "staged" : "unstaged", mixed: false, modes: [staged ? "staged" : "unstaged"], file: entry.path };
  }

  // The only fields the server reads for a local diff.
  function requestOf(diff) {
    if (!diff || (!KINDS.includes(diff.kind) && diff.kind !== BRANCH && diff.kind !== COMMIT)) throw new Error("invalid diff kind");
    const file = diff.file;
    if (typeof file !== "string" || !file || file.startsWith("/") || file.split("/").some((p) => p === ".." || p === "")) throw new Error("invalid diff file");
    if (diff.kind === COMMIT) {
      if (!validCommit(diff.commit)) throw new Error("invalid diff commit");
      if (diff.parent === undefined || !validParent(diff.parent)) throw new Error("invalid diff parent");
      const scope = historyScope(diff);
      if (!scope) throw new Error("invalid history scope");
      return { file, kind: COMMIT, commit: diff.commit, ...(diff.parent === null ? {} : { parent: diff.parent }), ...scope };
    }
    if (diff.kind === BRANCH) {
      if (!validRef(diff.ref)) throw new Error("invalid diff ref");
      return { file, kind: BRANCH, ref: diff.ref };
    }
    return { file, kind: diff.kind };
  }

  // `extra`: the branch name of a branch tab, or `{ commit, parent }` of a commit tab (the parent is named only past the first).
  function tabName(file, kind, t = defaultT, extra = "") {
    if (kind === COMMIT) {
      const id = shortId(extra?.commit ?? "");
      return `${baseName(file)} \u00b7 ${extra?.parent > 1 ? t(COMMIT_PARENT_NAME, { id, n: extra.parent }) : t(LABEL.commit, { id })}${extra?.history_branch ? ` \u00b7 ${extra.history_branch}` : ""}`;
    }
    return `${baseName(file)} \u00b7 ${t(LABEL[kind], { ref: extra })}`;
  }
  const nameExtra = (d) => (d.kind === COMMIT ? { commit: d.commit, parent: d.parent, ...(d.history_branch ? { history_branch: d.history_branch } : {}) } : d.ref || "");
  const title = (tab) => `${tab.root}:${[tab.path, tab.diff.file].filter(Boolean).join("/")}`;
  function cardDiff(p) {
    if (p.kind === BRANCH) return { file: p.file, kind: p.kind, mixed: false, ref: p.ref };
    if (p.kind === COMMIT) return { file: p.file, kind: p.kind, mixed: false, commit: p.commit, parent: p.parent, ...historyScope(p) };
    return { file: p.file, kind: p.kind, mixed: p.mixed };
  }
  function card({ agent, root: rootId, repo, plan: p, t = defaultT }) {
    return { agent, root: rootId, path: repo, name: tabName(p.file, p.kind, t, p.kind === COMMIT ? p : p.ref), kind: "diff", diff: cardDiff(p) };
  }

  // One descendant: a DOM selector in the browser, a predicate on the tiny fake DOM of the tests.
  const pick = (node, test, selector) => (typeof node.querySelector === "function" ? node.querySelector(selector) : node.all(test)[0]);

  function createDiffTab({ client, t = defaultT, el, icon = null, tab, createViewer, onSelect = () => {}, onStale = () => {}, onLife = () => {} }) {
    const element = el("div", "fp-diff");
    element.setAttribute("tabindex", "-1");   // a stable place for the focus while the diff is read or when it fails (no tab stop)
    // `baseline`: the X-Git-File-State of the answer on screen ({ file, kind, value }), only for a local kind; `stale`: the file
    // changed after it was drawn. The person decides when to reload: nothing replaces the diff by itself.
    const state = { status: "idle", error: null, baseline: null, stale: false };
    const viewer = createViewer({ onChange: () => syncToolbar() });
    viewer.element.hidden = true;
    // Commit diffs kept only to be revalidated (never shown before the server confirms them with a 304): in memory for this tab, at
    // most KEEP_MAX answers and KEEP_BYTES of text, keyed by agent, root, project, commit, parent and file; dropped on any error and
    // when the tab is disposed.
    const kept = new Map();
    let keptBytes = 0;
    const keptKey = (r) => JSON.stringify([tab.agent, tab.root, tab.path, r.commit, r.parent ?? null, r.file, r.history_branch, r.history_tip]);
    const keptClear = () => { kept.clear(); keptBytes = 0; };
    function keptPut(key, answer, validator) {
      const old = kept.get(key);
      if (old) { keptBytes -= old.size; kept.delete(key); }
      if (!validator) return;
      const size = utf8Bytes(JSON.stringify(answer));
      if (size > KEEP_BYTES) return;
      kept.set(key, { answer, validator, size });
      keptBytes += size;
      while (kept.size > KEEP_MAX || keptBytes > KEEP_BYTES) { const first = kept.keys().next().value; keptBytes -= kept.get(first).size; kept.delete(first); }
    }
    let token = 0, abort = null, focusKind = null, wantViewer = false, shown = null, pendingKeep = null, wasStale = false;
    const LOCAL = (kind) => KINDS.includes(kind);
    function setStale(on) { if (state.stale === on) return; state.stale = on; onStale(on); onLife(); }
    // The file changed since the drawn answer was read (only against the baseline it was asked for).
    function markStale(from) {
      if (state.status !== "ready" || !state.baseline || !from || from.file !== state.baseline.file || from.kind !== state.baseline.kind) return false;
      if (from.file !== tab.diff.file || from.kind !== kindNow()) return false;
      setStale(true);
      return true;
    }
    // Is the focus inside this tab (its own node, the viewer, a button)?
    const holdsFocus = () => Boolean(element.focused || viewer.element.focused || (typeof document !== "undefined" && document.activeElement && typeof element.contains === "function" && element.contains(document.activeElement)));
    // After a Git list opened this tab: the viewer when it is drawn, otherwise the tab itself, and the viewer when the answer
    // comes only if the focus is still here (a late answer never takes focus from somewhere else).
    function focusContent() {
      if (state.status === "disposed") return;
      if (state.status === "ready") { wantViewer = false; viewer.element.focus?.(); return; }
      wantViewer = true;
      element.focus?.();
    }
    const kindNow = () => tab.diff.kind;

    function stop() { token++; if (abort) { abort.abort(); abort = null; } viewer.cancel(); }
    function note(text, error) {
      const p = el("p", error ? "fp-note fp-error" : "fp-note", text);
      p.setAttribute(error ? "role" : "role", error ? "alert" : "status");
      return p;
    }
    function selector() {
      const group = el("div", "fp-diffsel");
      group.setAttribute("role", "radiogroup");
      group.setAttribute("aria-label", t("What to compare"));
      for (const mode of NEEDS_SELECTOR) {
        const b = el("button", "fp-chsegbtn", t(LABEL[mode]));
        b.type = "button";
        b.dataset.mode = mode;
        b.setAttribute("role", "radio");
        b.setAttribute("aria-checked", String(kindNow() === mode));
        b.addEventListener("click", () => { if (kindNow() !== mode) { focusKind = mode; onSelect(mode); } });
        group.append(b);
      }
      return group;
    }
    function fromTo() {
      const d = tab.diff;
      if (kindNow() !== COMMIT) return t(FROMTO[kindNow()], { ref: d.ref || "" });
      return d.parent === null ? t(COMMIT_ROOT, { id: shortId(d.commit) }) : t(FROMTO.commit, { n: d.parent, id: shortId(d.commit) });
    }
    function head(answer) {
      const box = el("div", "fp-diffinfo");
      if (tab.diff.mixed) box.append(selector());
      const line = el("div", "fp-chline");
      line.append(el("span", "fp-mono", fromTo()));
      if (answer?.diff) line.append(el("span", "fp-chadd", `+${answer.diff.additions}`), el("span", "fp-chdel", `\u2212${answer.diff.deletions}`));
      box.append(line);
      if (tab.diff.history_branch) box.append(el("div", "fp-note", t("Read-only history: {branch}", { branch: tab.diff.history_branch })));
      return box;
    }
    // The tools of the diff itself: wrap, before / after (only while the panel is wide enough), previous and next change. The viewer
    // keeps every state (wrap, layout, position); this only draws it and asks the viewer to act. Nothing is stored.
    let bar = null, barFocus = null;
    function toolButton(key, label, name, pressed, onClick) {
      const b = el("button", "icon-btn fp-btn");
      b.type = "button";
      b.dataset.k = key;
      b.title = label;
      b.setAttribute("aria-label", label);
      if (pressed !== null) b.setAttribute("aria-pressed", String(pressed));
      if (icon) b.append(icon(name));
      b.addEventListener("click", () => { barFocus = key; try { onClick(); } finally { barFocus = null; } });
      return b;
    }
    function toolbar() {
      const v = viewer.state;
      const box = el("div", "fp-diffbar");
      box.setAttribute("role", "toolbar");
      box.setAttribute("aria-label", t("Diff tools"));
      const count = v.blocks === 0 ? t("No changes") : t(v.blocks === 1 ? "1 change" : "{n} changes", { n: v.blocks });
      box.append(el("span", "fp-diffcount", count), el("span", "fp-spacer"));
      box.append(toolButton("wrap", t("Wrap long lines"), "wrap", Boolean(v.wrap), () => viewer.setWrap(!viewer.state.wrap)));
      if (v.splitAvailable) {
        const split = v.layout === "split";
        box.append(toolButton("layout", t(split ? "Show unified view" : "Show before / after"), split ? "unified" : "split", split, () => viewer.setLayout(split ? "unified" : "split")));
      }
      const prev = toolButton("prev", t("Previous change (p)"), "arrowup", null, () => viewer.previous());
      const next = toolButton("next", t("Next change (n)"), "arrowdown", null, () => viewer.next());
      if (v.blocks === 0 || v.block <= 0) prev.setAttribute("disabled", "true");
      if (v.blocks === 0 || v.block >= v.blocks - 1) next.setAttribute("disabled", "true");
      box.append(prev, el("span", "fp-diffpos", v.block < 0 ? `\u2013 / ${v.blocks}` : `${v.block + 1} / ${v.blocks}`), next);
      return box;
    }
    // The key of the toolbar button that has focus right now, if any (so a redraw can give it back).
    const heldKey = () => (typeof bar.querySelector === "function" ? bar.querySelector(":focus") : bar.all((n) => n.focused)[0])?.dataset?.k ?? null;
    // Only the toolbar changes: the viewer and everything else keep their node, scroll, selection and focus. Focus moves only to the
    // button that was just clicked (or to the viewer when that button is now disabled) or stays on a toolbar button that had it.
    function syncToolbar() {
      if (state.status !== "ready" || !bar) return;
      const key = barFocus || heldKey();
      const next = toolbar();
      bar.replaceChildren(...Array.from(next.children));
      if (key) {
        const target = pick(bar, (n) => n.dataset?.k === key && n.attrs?.disabled !== "true", `[data-k="${key}"]:not([disabled])`);
        (target || viewer.element).focus?.();
      }
    }
    function paint(answer, body) {
      const parts = [head(answer)];
      if (body) parts.push(body);
      bar = state.status === "ready" ? toolbar() : null;
      if (bar) parts.push(bar);
      parts.push(viewer.element);
      element.replaceChildren(...parts);
      if (focusKind) { const b = pick(element, (n) => n.dataset?.mode === focusKind, `[data-mode="${focusKind}"]`); b?.focus(); }
    }
    function focusSelector() {
      pick(element, (n) => n.attrs?.role === "radio" && n.attrs["aria-checked"] === "true", '[role="radio"][aria-checked="true"]')?.focus();
    }

    // A branch answer must name the branch that was asked for and the merge base it was computed from.
    // A commit answer must name that commit, the chosen parent (none for a root commit) and the base it was compared with.
    const answeredCommit = (answer, request) => answer.commit === request.commit && (answer.parent ?? null) === (request.parent ?? null) && typeof answer.base === "string" && answer.base !== "" && (answer.history_branch ?? undefined) === request.history_branch && (answer.history_tip ?? undefined) === request.history_tip;
    const answeredRef = (answer, ref) => answer.reference?.name === ref && typeof answer.reference.commit === "string" && typeof answer.merge_base === "string" && answer.merge_base !== "";
    function invalidReason(want) {
      const d = tab.diff;
      if (want === BRANCH && !validRef(d.ref)) return { reason: "invalid_reference" };
      if (want === COMMIT) return { reason: validCommit(d.commit) ? "invalid_parent" : "invalid_commit" };
      return {};
    }
    function load() {
      if (state.status === "disposed") return;
      stop();
      const mine = token;
      const want = kindNow();
      const ctl = new AbortController();
      abort = ctl;
      // a reload of the diff on screen keeps the reader's place; another file or kind starts at the top
      if (state.status === "ready") pendingKeep = shown && shown.file === tab.diff.file && shown.kind === want ? { block: viewer.state.block, top: viewer.element.scrollTop || 0, left: viewer.element.scrollLeft || 0 } : null;
      else if (!(shown && shown.file === tab.diff.file && shown.kind === want)) pendingKeep = null;
      wasStale = wasStale || state.stale;
      state.baseline = null;
      setStale(false);
      onLife();
      state.status = "loading";
      state.error = null;
      if (!wantViewer && holdsFocus()) wantViewer = true;   // a refresh: the viewer is hidden while reading, so keep the focus in the tab
      if (wantViewer) element.focus?.();
      viewer.element.hidden = true;
      paint(null, note(t("Reading the changes…")));
      element.setAttribute("aria-busy", "true");
      let request;
      try { request = requestOf({ ...tab.diff, kind: want }); } catch (error) { fail(Object.assign(error, invalidReason(want)), mine); return; }
      let pending;
      const onFileState = LOCAL(want) ? (value) => { if (value && token === mine) state.baseline = { file: request.file, kind: want, value }; } : undefined;
      const key = want === COMMIT && typeof client.gitDiffConditional === "function" ? keptKey(request) : null;
      const before = key ? kept.get(key) : null;
      try {
        pending = key
          ? Promise.resolve(client.gitDiffConditional(tab.agent, tab.root, tab.path, request, { signal: ctl.signal, ...(before ? { validator: before.validator } : {}) })).then((reply) => {
            if (token !== mine) return null;
            if (reply.notModified) {
              if (!before) throw Object.assign(new Error("unexpected answer"), { reason: "unexpected_answer" });   // a 304 nobody asked for
              keptPut(key, before.answer, reply.validator || before.validator);
              return before.answer;
            }
            keptPut(key, reply.data, reply.validator);
            return reply.data;
          })
          : Promise.resolve(client.gitDiff(tab.agent, tab.root, tab.path, request, { signal: ctl.signal, onFileState }));
      } catch (error) { if (key) keptClear(); fail(error, mine); return; }
      pending.then((answer) => {
        if (token !== mine) return;
        if (!answer || answer.kind !== want || answer.file !== tab.diff.file || (want === BRANCH && !answeredRef(answer, request.ref)) || (want === COMMIT && !answeredCommit(answer, request))) throw Object.assign(new Error("unexpected answer"), { reason: "unexpected_answer" });
        viewer.show(answer, pendingKeep);
        pendingKeep = null;
        wasStale = false;
        shown = { file: tab.diff.file, kind: want };
        state.status = "ready";
        element.removeAttribute("aria-busy");
        let extra = null;
        if (!answer.changed && want === "net" && tab.diff.mixed) {
          extra = el("div", "fp-note");
          extra.append(el("p", "", t("No net changes: what was staged was undone in the working tree.")), el("p", "", t("Choose Staged or Not staged to see each step.")));
        }
        paint(answer, extra);
        viewer.element.hidden = false;
        if (wantViewer && holdsFocus()) viewer.element.focus?.();
        wantViewer = false;
        onLife();
      }).catch((error) => fail(error, mine));
    }
    function fail(error, mine) {
      if (token !== mine || state.status === "disposed") return;
      if (error?.name === "AbortError") return;
      keptClear();
      state.status = "error";
      state.error = error;
      state.baseline = null;
      pendingKeep = null;
      shown = null;
      onLife();
      element.removeAttribute("aria-busy");
      viewer.element.hidden = true;
      wantViewer = false;
      const reason = error?.reason || error?.code;
      const known = tab.diff.history_branch && reason === "reference_not_found" ? "That branch no longer exists. Choose another." : FAILURES[reason];
      const text = error?.code === "declined" ? t("Browsing was not allowed.") : known ? t(known) : t("The diff could not be shown.");
      paint(null, note(text, true));
    }
    function select(kind) {
      if (!tab.diff.mixed || !KINDS.includes(kind)) throw new Error("invalid diff kind for this tab");
      onSelect(kind);
    }
    // The tab is shown or hidden: a hidden one keeps its drawing where it is and a refresh that answers meanwhile waits too.
    function setActive(on) {
      if (state.status === "disposed") return;
      viewer.setActive(on);
    }
    function dispose() {
      if (state.status === "disposed") return;
      stop();
      keptClear();
      state.status = "disposed";
      onLife();
      viewer.destroy();
      element.replaceChildren();
      element.removeAttribute("aria-busy");
    }
    return { element, state, load, markStale, select, focusSelector, focusContent, setActive, dispose };
  }

  // The background check of one open local diff (staged, unstaged or net): while the tab is shown (`shown()`), it reads the status
  // with the file and kind of the diff on screen (the status refresh of gitstatusrefresh.js, one read at a time, 3 s apart, no
  // approval dialog) and compares the X-Git-File-State with the baseline of the drawn answer. A difference only marks the tab
  // stale; it never reloads. Call `sync()` whenever the controller, the tab or its visibility changed. A baseline-less, failed,
  // loading, stale or non-local diff has no check; a new baseline starts a new one (an old read can not decide for it).
  function createStaleWatch({ client, ctl, tab, shown, Refresh, timers }) {
    let cur = null;
    function drop() { if (cur) { cur.refresh.dispose(); cur = null; } }
    function start(base, key) {
      const place = { root: tab.root, path: tab.path };
      const changes = { state: { agent: tab.agent, key: "diff", status: "ready", data: {}, place }, applyRefresh(data) { changes.state.data = data; return true; } };
      const refresh = Refresh.createStatusRefresh({ client, changes, timers, onFileState: (value, target) => {
        if (target && target.file === base.file && target.kind === base.kind && value !== base.value) { drop(); ctl.markStale({ file: base.file, kind: base.kind }); }
      } });
      refresh.setTarget({ file: base.file, kind: base.kind });
      cur = { key, refresh };
    }
    function sync() {
      const base = ctl.state.baseline;
      const want = ctl.state.status === "ready" && !ctl.state.stale && base && KINDS.includes(tab.diff.kind) && base.kind === tab.diff.kind && base.file === tab.diff.file;
      if (!want) { drop(); return; }
      const key = `${base.file}|${base.kind}|${base.value}`;
      if (cur && cur.key !== key) drop();
      if (!cur) start(base, key);
      cur.refresh.setView({ visible: Boolean(shown()), open: true });
    }
    return { sync, dispose: drop, running: () => Boolean(cur) };
  }

  // The panel of a diff tab: a controller mounted in the document body of `entry`. The selector retargets the tab in the store;
  // `hooks` are what only the panel can do: show(id), close(id), tabsChanged(), retitle(tab). Null for a tab without a diff.
  function mountPanel({ store, tab, entry, client, t = defaultT, el, icon = null, createViewer, hooks }) {
    if (!tab?.diff) return null;
    const Refresh = root.GitStatusRefresh;
    const watch = Refresh && hooks.shown ? createStaleWatch({ client, tab, shown: hooks.shown, Refresh, timers: hooks.timers, ctl: { get state() { return ctl.state; }, markStale: (from) => ctl.markStale(from) } }) : null;
    const ctl = createDiffTab({
      client, t, el, icon, tab, createViewer,
      onStale: (on) => hooks.stale?.(on),
      onLife: () => watch?.sync(),
      onSelect(kind) {
        const result = store.retarget(tab.id, { kind }, tabName(tab.diff.file, kind, t, nameExtra(tab.diff)));
        if (!result) return;
        if (result.merged) { hooks.show(result.merged); hooks.close(tab.id); return; }
        hooks.retitle(tab);
        hooks.tabsChanged();
        ctl.load();
      },
    });
    entry.docBody.replaceChildren(ctl.element);
    entry.render = () => ctl.load();
    entry.focusContent = () => ctl.focusContent();
    entry.setActive = (on) => ctl.setActive(on);
    entry.dispose = () => { watch?.dispose(); ctl.dispose(); };
    entry.syncWatch = () => watch?.sync();
    return ctl;
  }

  const api = { createStaleWatch, mountPanel, plan, branchPlan, commitPlan, nameExtra, validRef, requestOf, card, tabName, title, createDiffTab, KINDS };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.GitDiffTab = api;
})(typeof globalThis !== "undefined" ? globalThis : this);
