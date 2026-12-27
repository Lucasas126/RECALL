// Local changes of an opened Git project: the state of one explorer's "Changes" section and the plain description (view
// model) of what it draws, as a grouped list or as a tree of the changed paths only. No DOM here: filepanel.js draws it.
// The controller takes the files client as an argument, so the Node tests run it with a fake one.
//
// Rules it keeps: the status is read on an explicit action (open the section, refresh); the only timer is the local-mode
// background refresh of gitstatusrefresh.js, which hands a changed answer to applyRefresh; never while browsing; an answer that arrives after the person moved on, switched agent or project is dropped; every number shown
// is counted from the entries received, none is invented; a partial answer is never presented as a complete one.
"use strict";

(function (root) {
  const GitProjects = (typeof module !== "undefined" && module.exports) ? require("./gitprojects.js") : root.GitProjects;
  const defaultT = (text, values) => String(text).replace(/\{(\w+)\}/g, (_, key) => values?.[key] ?? "");
  const STATES = {
    modified: ["M", "Modified"], typechange: ["T", "Type changed"], added: ["A", "Added"], deleted: ["D", "Deleted"],
    renamed: ["R", "Renamed"], copied: ["C", "Copied"],
  };
  const DEFAULT_REF = "main";
  const SHORT_SHA = 7;
  const byName = (a, b) => (a < b ? -1 : a > b ? 1 : 0);

  // The mark of one side of an entry: `letter` is what is drawn, `label` already translated, `staged` styles it.
  // A conflict or an untracked path has no staged side: it is one mark, on the right-hand (not staged) side.
  function mark(entry, side, t = defaultT) {
    if ((entry.kind === "conflict" || entry.kind === "untracked") && side === "staged") return null;
    if (entry.kind === "conflict") return { letter: "!", tone: "conflict", label: t("In conflict: {code}", { code: entry.conflict || "" }), staged: false };
    if (entry.kind === "untracked") return { letter: "U", tone: "untracked", label: t("Untracked"), staged: false };
    const state = side === "staged" ? entry.staged : entry.unstaged;
    const found = STATES[state];
    if (!found) return null;
    const prefix = side === "staged" ? t("Staged: {state}", { state: t(found[1]) }) : t("Not staged: {state}", { state: t(found[1]) });
    return { letter: found[0], tone: found[0], label: prefix, staged: side === "staged" };
  }

  // The grouped list: conflicts, staged, not staged, untracked. An entry changed on both sides is in both groups.
  function groups(entries, t = defaultT) {
    const defs = [
      ["conflicts", t("Conflicts"), (e) => e.kind === "conflict", null],
      ["staged", t("Staged"), (e) => e.kind !== "conflict" && e.kind !== "untracked" && Boolean(e.staged), "staged"],
      ["unstaged", t("Not staged"), (e) => e.kind !== "conflict" && e.kind !== "untracked" && Boolean(e.unstaged), "unstaged"],
      ["untracked", t("Untracked"), (e) => e.kind === "untracked", null],
    ];
    const result = [];
    for (const [id, title, test, side] of defs) {
      const items = entries.filter(test).sort((a, b) => byName(a.path, b.path)).map((entry) => ({ entry, side, mark: side || entry.kind === "conflict" || entry.kind === "untracked" ? mark(entry, side, t) : null }));
      if (items.length) result.push({ id, title, count: items.length, items });
    }
    return result;
  }

  // The tree of the changed paths only (no folder without a change), a folder with one child folder and no file joins it
  // ("a/b/c"). Rows are in drawing order; a folded folder hides its children. `folded` is a Set of folder paths.
  function treeRows(entries, folded = new Set(), t = defaultT) {
    const top = { path: "", dirs: new Map(), files: [] };
    for (const entry of entries) {
      const parts = entry.path.split("/");
      let node = top;
      for (let i = 0; i < parts.length - 1; i++) {
        const path = parts.slice(0, i + 1).join("/");
        if (!node.dirs.has(parts[i])) node.dirs.set(parts[i], { name: parts[i], path, dirs: new Map(), files: [] });
        node = node.dirs.get(parts[i]);
      }
      node.files.push({ entry, leaf: parts[parts.length - 1] + (entry.is_dir ? "/" : "") });
    }
    const total = (node) => node.files.length + [...node.dirs.values()].reduce((sum, d) => sum + total(d), 0);
    const compact = (node) => {
      while (node.files.length === 0 && node.dirs.size === 1) { const only = [...node.dirs.values()][0]; node = { ...only, name: `${node.name}/${only.name}` }; }
      return node;
    };
    const rows = [];
    const dirPaths = [];
    const walk = (node, depth) => {
      for (const dir of [...node.dirs.values()].map(compact).sort((a, b) => byName(a.name, b.name))) {
        const open = !folded.has(dir.path);
        dirPaths.push(dir.path);
        rows.push({ type: "dir", path: dir.path, name: dir.name, depth, count: total(dir), open, label: t("Folder {path}, {n} changed", { path: dir.path, n: total(dir) }) });
        if (open) walk(dir, depth + 1);
      }
      for (const file of node.files.sort((a, b) => byName(a.leaf, b.leaf))) {
        rows.push({ type: "file", path: file.entry.path, name: file.leaf, depth, entry: file.entry, staged: mark(file.entry, "staged", t), unstaged: mark(file.entry, "unstaged", t) });
      }
    };
    walk(top, 0);
    return { rows, dirPaths };
  }

  function createGitChanges({ client, onChange = () => {}, t = defaultT }) {
    const token = { load: 0, cmp: 0 };
    const fresh = () => ({ mode: "work", ref: DEFAULT_REF, compare: { status: "idle", data: null, error: null }, foldedCompare: new Set(), foldedGroups: new Set(), place: null });
    const state = { agent: "", key: "", status: "idle", data: null, error: null, view: "list", folded: new Set(), ...fresh() };
    const emit = (info) => onChange(state, info);   // `info.background`: a refresh of the data in place, nothing the person did
    const keyOf = (rootId, path) => `${rootId}|${GitProjects.cleanPath(path)}`;

    // Forget everything (another agent or project): a late answer of the old one is dropped.
    function reset(agent) {
      token.load++; token.cmp++;
      Object.assign(state, { agent: agent || "", key: "", status: "idle", data: null, error: null, folded: new Set(), ...fresh() });
      emit();
    }
    // One explicit read of the working tree status. A failure keeps no stale data of another project on screen.
    async function load(rootId, path) {
      const agent = state.agent;
      const key = keyOf(rootId, path);
      const mine = ++token.load;
      if (state.key !== key) { token.cmp++; Object.assign(state, { data: null, folded: new Set(), ...fresh() }); }
      state.place = { root: rootId, path: GitProjects.cleanPath(path) };
      Object.assign(state, { key, status: "loading", error: null });
      emit();
      try {
        const data = await client.gitStatus(agent, rootId, GitProjects.cleanPath(path));
        if (token.load !== mine || state.agent !== agent) return null;
        Object.assign(state, { status: "ready", data });
        emit();
        return data;
      } catch (error) {
        if (token.load !== mine || state.agent !== agent) return null;
        Object.assign(state, { status: "error", error: GitProjects.describeError(error, t) });
        emit();
        return null;
      }
    }
    // A background refresh answered with a changed status: it replaces the data of the snapshot it was asked against, only while
    // that snapshot is still the one shown (same agent, project and data, no explicit read running). Folds and groups are kept.
    // Returns whether the screen changed; an identical answer changes nothing and draws nothing.
    function applyRefresh(data, from) {
      if (state.agent !== from.agent || state.key !== from.key || state.data !== from.data || state.status !== "ready") return false;
      if (JSON.stringify(state.data) === JSON.stringify(data)) return false;
      state.data = data;
      emit({ background: true });
      return true;
    }
    // The person left the project: an unfinished read is dropped.
    function forget() { token.load++; token.cmp++; Object.assign(state, { key: "", status: "idle", data: null, error: null, folded: new Set(), ...fresh() }); emit(); }
    // One explicit read of the comparison of HEAD with a local branch. Only the latest request of the same agent, project and
    // reference may fill the state.
    async function loadCompare() {
      const place = state.place;
      if (!place) return null;
      const agent = state.agent, key = state.key, ref = state.ref;
      const mine = ++token.cmp;
      state.compare = { status: "loading", data: null, error: null };
      emit();
      const live = () => token.cmp === mine && state.agent === agent && state.key === key && state.ref === ref;
      try {
        const data = await client.gitCompare(agent, place.root, place.path, ref);
        if (!live()) return null;
        state.compare = { status: "ready", data, error: null };
        emit();
        return data;
      } catch (error) {
        if (!live()) return null;
        state.compare = { status: "error", data: null, error: GitProjects.describeError(error, t) };
        emit();
        return null;
      }
    }
    // Locales / Rama. Choosing a mode is an explicit read; choosing the one already shown reads nothing.
    async function setMode(mode) {
      if ((mode !== "work" && mode !== "compare") || mode === state.mode || !state.place) return null;
      state.mode = mode;
      if (mode === "compare") return loadCompare();
      return load(state.place.root, state.place.path);
    }
    async function setRef(name) {
      const ref = String(name || "");
      if (!ref || !state.place) return null;
      state.ref = ref;
      state.mode = "compare";
      return loadCompare();
    }
    // Refresh: the local status always, the comparison only while it is the mode on screen.
    async function refresh(rootId, path) {
      const jobs = [load(rootId, path)];
      if (state.mode === "compare") jobs.push(loadCompare());
      await Promise.all(jobs);
    }
    function setView(view) { if (view !== "list" && view !== "tree") return; state.view = view; emit(); }
    const foldKey = () => (state.mode === "compare" ? "foldedCompare" : "folded");
    function toggleFolder(path) { const set = state[foldKey()]; if (set.has(path)) set.delete(path); else set.add(path); emit(); }
    // A group of the grouped list (staged, not staged...): open until the person folds it. Kept in memory with the project, never stored.
    function toggleGroup(id) { if (state.foldedGroups.has(id)) state.foldedGroups.delete(id); else state.foldedGroups.add(id); emit(); }
    function setAllFolders(paths, folded) { state[foldKey()] = folded ? new Set(paths) : new Set(); emit(); }
    return { state, reset, load, applyRefresh, loadCompare, forget, setMode, setRef, refresh, setView, toggleFolder, toggleGroup, setAllFolders };
  }

  // One file of a comparison: the status mark (centred, never staged-styled), the + and − texts from the answer, a word in place of
  // counts for binary files, submodules and mode-only changes, and the spoken label. Nothing is computed that the server did not send.
  function diffFields(file, t = defaultT) {
    const found = STATES[file.status];
    const state = found ? t(found[1]) : String(file.status || "");
    const mark = { letter: found ? found[0] : "?", tone: found ? found[0] : "X", label: state, staged: false };
    let meta = null, add = null, del = null, counts = "";
    if (file.binary) { meta = { word: t("binary"), mono: false }; counts = t("binary"); }
    else if (file.submodule) { meta = { word: t("submodule"), mono: false }; counts = t("submodule"); }
    else if (file.mode_only) { meta = { word: `${String(file.old_mode || "").slice(-3)}\u2192${String(file.new_mode || "").slice(-3)}`, mono: true }; counts = t("only the mode changes"); }
    else {
      add = file.additions ? `+${file.additions}` : ""; del = file.deletions ? `\u2212${file.deletions}` : "";   // a zero side is hidden, its slot stays
      counts = t("{a} added, {d} removed", { a: file.additions ?? 0, d: file.deletions ?? 0 });
    }
    const label = [file.path, file.old_path ? t("renamed from {path}", { path: file.old_path }) : "", state, counts].filter(Boolean).join(", ");
    return { mark, add, del, meta, label };
  }

  function compareView(state, t, opts, base) {
    const c = state.compare;
    const branches = (opts.branches || []).filter((b) => !b.current);
    const choices = branches.map((b) => ({ name: b.name, checked: b.name === state.ref }));
    const out = { ...base, section: "compare", status: c.status, error: c.error, files: [],
      compare: { ref: state.ref, headLabel: opts.headerLabel || "", choices, totals: null, base: "", emptyText: "" } };
    out.note = t("Only committed changes. Local changes and submodule contents are not included.");
    const data = c.status === "ready" ? c.data : null;
    if (!data) return out;
    const files = (data.files || []).slice().sort((a, b) => byName(a.path, b.path));
    const tot = data.totals || {};
    Object.assign(out, { partial: Boolean(data.partial), empty: files.length === 0 });
    out.compare.totals = { files: tot.files ?? files.length, additions: tot.additions ?? 0, deletions: tot.deletions ?? 0 };
    out.compare.base = String(data.merge_base || "").slice(0, SHORT_SHA);
    out.compare.emptyText = t("No committed changes since the common base with {ref}.", { ref: data.reference?.name || state.ref });
    if (state.view === "tree") {
      const tree = treeRows(files, state.foldedCompare, t);
      const rows = tree.rows.map((r) => (r.type === "file" ? { ...r, ...diffFields(r.entry, t) } : r));
      Object.assign(out, { rows, dirPaths: tree.dirPaths, allFolded: tree.dirPaths.length > 0 && tree.dirPaths.every((p) => state.foldedCompare.has(p)) });
    } else out.files = files.map((f) => ({ entry: f, ...diffFields(f, t) }));
    return out;
  }

  // What the Changes section draws. Text is translated with `t`.
  // How many paths the last answer lists (one per path, both sides together), for the section tab: only for a fresh, ready answer.
  function tabCount(state) {
    if (state.status !== "ready" || !state.data) return null;
    const n = (state.data.entries || []).length;
    const partial = Boolean(state.data.partial);
    return { n, partial, label: partial ? `${n}+` : String(n) };
  }

  // `opts.headerLabel`: the branch the project header already shows; the head line is dropped when it would only repeat it.
  function view(state, t = defaultT, opts = {}) {
    const data = state.status === "ready" ? state.data : null;
    const base = { section: "work", status: state.status, mode: state.view, error: state.error, head: null, partial: false, empty: false, groups: [], files: [], rows: [], dirPaths: [], allFolded: false, note: "", compare: null };
    if (state.mode === "compare") return compareView(state, t, opts, base);
    if (!data) return base;
    const entries = data.entries || [];
    const out = { ...base, partial: Boolean(data.partial), empty: entries.length === 0 };
    const upstream = data.upstream ? { name: data.upstream, ahead: data.ahead, behind: data.behind } : null;
    const label = GitProjects.headLabel(data.head, t);
    out.head = !upstream && opts.headerLabel && opts.headerLabel === label ? null : { label, upstream };
    if (state.view === "tree") {
      const tree = treeRows(entries, state.folded, t);
      Object.assign(out, { rows: tree.rows, dirPaths: tree.dirPaths, allFolded: tree.dirPaths.length > 0 && tree.dirPaths.every((p) => state.folded.has(p)) });
    } else out.groups = groups(entries, t).map((g) => ({ ...g, open: !state.foldedGroups.has(g.id) }));
    out.note = t("Submodules are not included. Line counts are not shown for local changes.");
    return out;
  }

  // "1 file" / "2 files" (0 is plural): two strings, so every language can translate both forms.
  const filesLabel = (n, t = defaultT) => (n === 1 ? t("{n} file", { n }) : t("{n} files", { n }));

  const api = { filesLabel, mark, groups, treeRows, diffFields, createGitChanges, tabCount, view };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.GitChanges = api;
})(typeof globalThis !== "undefined" ? globalThis : this);
