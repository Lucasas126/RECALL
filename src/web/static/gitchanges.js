// Local changes of an opened Git project: the state of one explorer's "Changes" section and the plain description (view
// model) of what it draws, as a grouped list or as a tree of the changed paths only. No DOM here: filepanel.js draws it.
// The controller takes the files client as an argument, so the Node tests run it with a fake one.
//
// Rules it keeps: the status is read only on an explicit action (open the section, refresh), never on a timer and never
// while browsing; an answer that arrives after the person moved on, switched agent or project is dropped; every number shown
// is counted from the entries received, none is invented; a partial answer is never presented as a complete one.
"use strict";

(function (root) {
  const GitProjects = (typeof module !== "undefined" && module.exports) ? require("./gitprojects.js") : root.GitProjects;
  const defaultT = (text, values) => String(text).replace(/\{(\w+)\}/g, (_, key) => values?.[key] ?? "");
  const STATES = {
    modified: ["M", "Modified"], typechange: ["T", "Type changed"], added: ["A", "Added"], deleted: ["D", "Deleted"],
    renamed: ["R", "Renamed"], copied: ["C", "Copied"],
  };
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
    const token = { load: 0 };
    const state = { agent: "", key: "", status: "idle", data: null, error: null, view: "list", folded: new Set() };
    const emit = () => onChange(state);
    const keyOf = (rootId, path) => `${rootId}|${GitProjects.cleanPath(path)}`;

    // Forget everything (another agent or project): a late answer of the old one is dropped.
    function reset(agent) {
      token.load++;
      Object.assign(state, { agent: agent || "", key: "", status: "idle", data: null, error: null, folded: new Set() });
      emit();
    }
    // One explicit read of the working tree status. A failure keeps no stale data of another project on screen.
    async function load(rootId, path) {
      const agent = state.agent;
      const key = keyOf(rootId, path);
      const mine = ++token.load;
      if (state.key !== key) { state.data = null; state.folded = new Set(); }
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
    // The person left the project: an unfinished read is dropped.
    function forget() { token.load++; Object.assign(state, { key: "", status: "idle", data: null, error: null, folded: new Set() }); emit(); }
    function setView(view) { if (view !== "list" && view !== "tree") return; state.view = view; emit(); }
    function toggleFolder(path) { if (state.folded.has(path)) state.folded.delete(path); else state.folded.add(path); emit(); }
    function setAllFolders(paths, folded) { state.folded = folded ? new Set(paths) : new Set(); emit(); }
    return { state, reset, load, forget, setView, toggleFolder, setAllFolders };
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
    const base = { status: state.status, mode: state.view, error: state.error, head: null, partial: false, empty: false, groups: [], rows: [], dirPaths: [], allFolded: false, note: "" };
    if (!data) return base;
    const entries = data.entries || [];
    const out = { ...base, partial: Boolean(data.partial), empty: entries.length === 0 };
    const upstream = data.upstream ? { name: data.upstream, ahead: data.ahead, behind: data.behind } : null;
    const label = GitProjects.headLabel(data.head, t);
    out.head = !upstream && opts.headerLabel && opts.headerLabel === label ? null : { label, upstream };
    if (state.view === "tree") {
      const tree = treeRows(entries, state.folded, t);
      Object.assign(out, { rows: tree.rows, dirPaths: tree.dirPaths, allFolded: tree.dirPaths.length > 0 && tree.dirPaths.every((p) => state.folded.has(p)) });
    } else out.groups = groups(entries, t);
    out.note = t("Submodules are not included. Line counts are not shown for local changes.");
    return out;
  }

  const api = { mark, groups, treeRows, createGitChanges, tabCount, view };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.GitChanges = api;
})(typeof globalThis !== "undefined" ? globalThis : this);
