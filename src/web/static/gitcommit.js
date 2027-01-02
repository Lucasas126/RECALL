// The detail of one commit in the History section of an opened Git project: the state of one explorer's commit view and the plain
// description (view model) of what it draws. No DOM here: gitcommitview.js draws it. The controller takes the files client as an
// argument, so the Node tests run it with a fake one.
//
// Rules it keeps: a commit is read only on an explicit action (open it, choose another parent, retry), never on a timer; only a
// full object id is ever sent (the id comes from a loaded history row, never from typed text); a merge offers every one of its
// parents (1-based, the first by default) and choosing one reads only that comparison; a root commit sends no parent and is
// compared with the empty tree; an answer that does not echo the request, or that arrives after the person went back, changed
// parent or commit, or switched agent, is dropped; every number shown comes from the answer; no patch is read or shown.
"use strict";

(function (root) {
  const GitProjects = (typeof module !== "undefined" && module.exports) ? require("./gitprojects.js") : root.GitProjects;
  const GitChanges = (typeof module !== "undefined" && module.exports) ? require("./gitchanges.js") : root.GitChanges;
  const defaultT = (text, values) => String(text).replace(/\{(\w+)\}/g, (_, key) => values?.[key] ?? "");
  const SHORT_SHA = 7;
  const FULL_OID = /^(?:[0-9a-f]{40}|[0-9a-f]{64})$/;
  const pad = (n) => String(n).padStart(2, "0");
  const shortSha = (sha) => String(sha || "").slice(0, SHORT_SHA);
  const byName = (a, b) => (a < b ? -1 : a > b ? 1 : 0);
  const CACHE_MAX = 8;
  const isFullOid = (value) => typeof value === "string" && FULL_OID.test(value);

  // "2026-12-25 11:00 UTC": the same everywhere. A missing time says nothing.
  function dateLabel(seconds) {
    if (typeof seconds !== "number" || !Number.isFinite(seconds)) return "";
    const d = new Date(seconds * 1000);
    return `${d.getUTCFullYear()}-${pad(d.getUTCMonth() + 1)}-${pad(d.getUTCDate())} ${pad(d.getUTCHours())}:${pad(d.getUTCMinutes())} UTC`;
  }

  function createGitCommit({ client, onChange = () => {}, t = defaultT }) {
    const token = { load: 0 };
    const blank = () => ({ key: "", place: null, commit: "", parents: [], parent: null, status: "idle", data: null, error: null, view: "list", folded: new Map(), copy: "" });
    const state = { agent: "", ...blank() };
    const emit = () => onChange(state);
    const wipe = () => { token.load++; Object.assign(state, blank()); };
    // Answers kept only to be revalidated: an entry is shown only after the server said 304 to its validator. In memory, per
    // explorer, scoped to agent, root, project, commit and parent; at most CACHE_MAX (the oldest goes), dropped on any error,
    // on another agent or project and when disposed.
    const cache = new Map();
    let scope = "";   // root|project of the kept answers, tracked apart from `state.place` (close() wipes that one)
    const cacheKey = (agent, place, commit, parent) => JSON.stringify([agent, place.root, place.path, place.history_branch, place.history_tip, commit, parent ?? null]);
    const remember = (key, data, validator) => {
      cache.delete(key);
      if (!validator) return;
      cache.set(key, { data, validator });
      while (cache.size > CACHE_MAX) cache.delete(cache.keys().next().value);
    };

    // Forget everything (another agent): a late answer of the old state is dropped.
    function reset(agent) { wipe(); cache.clear(); scope = ""; state.agent = agent || ""; emit(); }
    function dispose() { wipe(); cache.clear(); scope = ""; emit(); }
    // The person went back or left the section or project: an unfinished read is dropped.
    function close() { wipe(); emit(); }

    // One explicit read of the chosen parent (or of a root commit). Only the latest request of the same agent, project, commit and parent may fill the state.
    async function read(parent) {
      const agent = state.agent, key = state.key, place = state.place, commit = state.commit;
      if ((place.history_branch !== undefined || place.history_tip !== undefined) && (typeof place.history_branch !== "string" || !place.history_branch || !isFullOid(place.history_tip))) {
        Object.assign(state, { status: "error", error: GitProjects.describeError({ reason: "invalid_tip" }, t) });
        emit();
        return null;
      }
      const mine = ++token.load;
      Object.assign(state, { status: "loading", data: null, error: null, parent });
      emit();
      const live = () => token.load === mine && state.agent === agent && state.key === key && state.parent === parent;
      const ckey = cacheKey(agent, place, commit, parent);
      try {
        const kept = cache.get(ckey);
        const reply = await client.gitCommitConditional(agent, place.root, place.path, commit, parent ?? undefined, { ...(kept ? { validator: kept.validator } : {}), ...(place.history_branch !== undefined ? { history_branch: place.history_branch, history_tip: place.history_tip } : {}) });
        if (!live()) return null;
        let data;
        if (reply.notModified) {
          // a 304 is only meaningful for a validator this controller sent
          if (!kept) throw Object.assign(new Error("answer"), { reason: "commit_unreadable", status: 502 });
          data = kept.data;
        } else data = reply.data;
        const got = data?.commit;
        const echoed = got && got.commit === commit && (data.parent ?? null) === (parent ?? null) && Array.isArray(got.parents) && got.parents.length === state.parents.length;
        if (!echoed || (data.history_branch ?? undefined) !== place.history_branch || (data.history_tip ?? undefined) !== place.history_tip) { cache.delete(ckey); throw Object.assign(new Error("answer"), { reason: "commit_unreadable", status: 502 }); }
        remember(ckey, data, reply.notModified ? reply.validator || kept.validator : reply.validator);
        Object.assign(state, { status: "ready", data, parents: got.parents });
        emit();
        return data;
      } catch (error) {
        cache.clear();   // any failure (revoked access included) forgets every kept answer, whichever read it was
        if (!live()) return null;
        Object.assign(state, { status: "error", data: null, error: GitProjects.describeError(error, t) });
        emit();
        return null;
      }
    }

    // `info`: the loaded history row, `{ commit, parents }` (full ids). Another commit starts empty and unfolded.
    async function open(rootId, path, info) {
      const commit = info?.commit;
      const parents = Array.isArray(info?.parents) ? info.parents : [];
      const { history_branch, history_tip } = info || {};
      const place = { root: rootId, path: GitProjects.cleanPath(path), ...(history_branch !== undefined || history_tip !== undefined ? { history_branch, history_tip } : {}) };
      const now = JSON.stringify([place.root, place.path, history_branch, history_tip]);
      if (scope !== now) cache.clear();
      scope = now;
      wipe();
      Object.assign(state, { key: `${rootId}|${place.path}|${commit}`, place, commit: String(commit || ""), parents });
      if (!isFullOid(commit) || !parents.every(isFullOid)) {
        Object.assign(state, { status: "error", error: GitProjects.describeError({ reason: "invalid_commit", status: 400 }, t) });
        emit();
        return null;
      }
      return read(parents.length ? 1 : null);
    }
    // A merge: compare with another of its own parents (1-based). The shown one, an index beyond the list or a commit without a choice reads nothing.
    async function setParent(index) {
      if (!state.place || state.parents.length < 2 || !Number.isInteger(index) || index < 1 || index > state.parents.length || index === state.parent) return null;
      return read(index);
    }
    function retry() { return state.place && state.commit && isFullOid(state.commit) ? read(state.parents.length ? (state.parent || 1) : null) : Promise.resolve(null); }
    function setView(view) { if (view !== "list" && view !== "tree") return; state.view = view; emit(); }
    const foldSet = () => { const k = String(state.parent ?? 0); if (!state.folded.has(k)) state.folded.set(k, new Set()); return state.folded.get(k); };
    function toggleFolder(path) { const set = foldSet(); if (set.has(path)) set.delete(path); else set.add(path); emit(); }
    function setAllFolders(paths, folded) { state.folded.set(String(state.parent ?? 0), folded ? new Set(paths) : new Set()); emit(); }
    function setCopy(value) { state.copy = value === "done" || value === "failed" ? value : ""; emit(); }
    return { state, reset, close, dispose, open, setParent, retry, setView, toggleFolder, setAllFolders, setCopy };
  }

  // What the commit detail draws. `opts.copy` overrides the copy note (tests).
  function view(state, t = defaultT, opts = {}) {
    const data = state.status === "ready" ? state.data : null;
    const got = data?.commit || {};
    const rootCommit = state.place !== null && state.parents.length === 0 && state.commit !== "";
    const multi = state.parents.length > 1;
    const out = {
      status: state.status, error: state.error, root: rootCommit, copy: opts.copy ?? state.copy, mode: state.view, headerParents: state.parents.length,
      short: shortSha(state.commit), full: state.commit, subject: "", author: "", dateText: "", totals: null, partial: false, empty: false,
      emptyText: t("This commit has no file changes."), baseText: "", files: [], rows: [], dirPaths: [], allFolded: false,
      parents: multi ? state.parents.map((p, i) => ({ index: i + 1, short: shortSha(p), full: p, checked: state.parent === i + 1, label: t("Parent {n}", { n: i + 1 }) })) : [],
      subtitle: rootCommit ? t("Root commit") : multi ? t("Merge commit, {n} parents", { n: state.parents.length }) : "",
      note: t("Patches are not shown yet."), partialText: t("Partial list: protected paths were left out."),
    };
    if (!data) return out;
    const files = (data.files || []).slice().sort((a, b) => byName(a.path, b.path));
    const tot = data.totals || {};
    Object.assign(out, {
      subject: String(got.subject || "").trim() || t("(no subject)"), author: got.author || "", dateText: dateLabel(got.time),
      totals: { files: tot.files ?? files.length, additions: tot.additions ?? 0, deletions: tot.deletions ?? 0 },
      partial: Boolean(data.partial), empty: files.length === 0,
      baseText: rootCommit ? t("Compared with the empty tree") : t("Compared with parent {id}", { id: shortSha(data.base) }),
    });
    if (state.view === "tree") {
      const folded = state.folded.get(String(state.parent ?? 0)) || new Set();
      const tree = GitChanges.treeRows(files, folded, t);
      Object.assign(out, { rows: tree.rows.map((r) => (r.type === "file" ? { ...r, ...GitChanges.diffFields(r.entry, t) } : r)), dirPaths: tree.dirPaths, allFolded: tree.dirPaths.length > 0 && tree.dirPaths.every((p) => folded.has(p)) });
    } else out.files = files.map((f) => ({ entry: f, ...GitChanges.diffFields(f, t) }));
    return out;
  }

  const api = { isFullOid, dateLabel, createGitCommit, view };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.GitCommit = api;
})(typeof globalThis !== "undefined" ? globalThis : this);
