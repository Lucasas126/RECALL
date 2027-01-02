// Commit history of an opened Git project: the state of one explorer's "History" section and the plain description (view
// model) of what it draws. No DOM here: githistoryview.js draws it. The controller takes the files client as an argument, so the
// Node tests run it with a fake one.
//
// Rules it keeps: a page is read only on an explicit action (open the section, load more, retry, restart), never on a timer; the
// first page has no position and anchors the list at the tip it answers with, every next page sends that tip back with the
// previous answer's `next_skip`, so commits made meanwhile never shift it; an answer that does not echo the requested position is
// refused; an answer that arrives after the person moved on, switched agent or project, or restarted, is dropped; when the tip is
// no longer part of HEAD (`stale_history`) paging stops, the loaded commits stay and a restart reads the first page again.
"use strict";

(function (root) {
  const GitProjects = (typeof module !== "undefined" && module.exports) ? require("./gitprojects.js") : root.GitProjects;
  const defaultT = (text, values) => String(text).replace(/\{(\w+)\}/g, (_, key) => values?.[key] ?? "");
  const SHORT_SHA = 7;
  const MINUTE = 60, HOUR = 3600, DAY = 86400, RECENT_DAYS = 30;
  const shortSha = (sha) => String(sha || "").slice(0, SHORT_SHA);
  const pad = (n) => String(n).padStart(2, "0");

  // "5 min ago", "3 h ago", "2 d ago", then the date (UTC, so the same everywhere). A missing time says nothing; a time in the
  // future (clock skew) shows its date rather than an invented "ago".
  function timeLabel(seconds, now, t = defaultT) {
    if (typeof seconds !== "number" || !Number.isFinite(seconds)) return "";
    const diff = now - seconds;
    if (diff >= 0 && diff < MINUTE) return t("just now");
    if (diff >= 0 && diff < HOUR) return t("{n} min ago", { n: Math.floor(diff / MINUTE) });
    if (diff >= 0 && diff < DAY) return t("{n} h ago", { n: Math.floor(diff / HOUR) });
    if (diff >= 0 && diff < RECENT_DAYS * DAY) return t("{n} d ago", { n: Math.floor(diff / DAY) });
    const d = new Date(seconds * 1000);
    return `${d.getUTCFullYear()}-${pad(d.getUTCMonth() + 1)}-${pad(d.getUTCDate())}`;
  }

  function createGitHistory({ client, onChange = () => {}, t = defaultT }) {
    const token = { page: 0 };
    const blank = () => ({ key: "", place: null, status: "idle", error: null, commits: [], tip: "", skip: 0, nextSkip: null, more: false, loadingMore: false, moreError: null, stale: false });
    const state = { agent: "", ...blank() };
    const emit = () => onChange(state);
    const positionError = () => Object.assign(new Error("position"), { reason: "history_unreadable", status: 502 });
    function checkScope(data, branch) {
      if ((data?.history_branch ?? null) !== branch || (branch !== null &&
          (data.tip !== data.history_tip || typeof data.tip !== "string" || !/^(?:[0-9a-f]{40}|[0-9a-f]{64})$/.test(data.tip)))) throw positionError();
    }
    const wipe = () => { token.page++; Object.assign(state, blank()); };

    // Forget everything (another agent): a late answer of the old state is dropped.
    function reset(agent) { wipe(); state.agent = agent || ""; emit(); }
    // The person left the project or the section: an unfinished read is dropped.
    function forget() { wipe(); emit(); }

    // First page: explicit open or restart. Another project starts empty; the same one keeps what it shows until the answer.
    async function open(rootId, path, branch = null) {
      path = GitProjects.cleanPath(path);
      const agent = state.agent;
      const key = JSON.stringify([rootId, path, branch]);
      const mine = ++token.page;
      if (state.key !== key) Object.assign(state, blank());
      Object.assign(state, { key, place: { root: rootId, path, branch }, status: "loading", error: null, loadingMore: false, moreError: null, stale: false });
      emit();
      const live = () => token.page === mine && state.agent === agent && state.key === key;
      try {
        const data = await client.gitHistory(agent, rootId, path, branch === null ? {} : { history_branch: branch });
        if (!live()) return null;
        checkScope(data, branch);
        Object.assign(state, { status: "ready", error: null, commits: data.commits || [], tip: data.tip || "", skip: data.skip || 0, nextSkip: data.next_skip ?? null, more: Boolean(data.more) && data.next_skip != null, moreError: null, stale: false });
        emit();
        return data;
      } catch (error) {
        if (!live()) return null;
        const described = GitProjects.describeError(error, t);
        Object.assign(state, { status: "error", error: described, commits: [], tip: "", more: false });
        emit();
        return null;
      }
    }
    function restart() { return state.place ? open(state.place.root, state.place.path, state.place.branch) : Promise.resolve(null); }

    // Next page, at the position the last answer announced. Paging is stopped while stale; a read in flight is not repeated.
    async function loadMore() {
      if (state.status !== "ready" || !state.more || state.stale || state.loadingMore || !state.place) return null;
      const agent = state.agent, key = state.key, skip = state.nextSkip, tip = state.tip, place = state.place;
      const mine = ++token.page;
      Object.assign(state, { loadingMore: true, moreError: null });
      emit();
      const live = () => token.page === mine && state.agent === agent && state.key === key;
      try {
        const data = await client.gitHistory(agent, place.root, place.path, { skip, tip, ...(place.branch === null ? {} : { history_branch: place.branch }) });
        if (!live()) return null;
        checkScope(data, place.branch);
        if (data.tip !== tip || data.skip !== skip) throw positionError();
        Object.assign(state, { commits: state.commits.concat(data.commits || []), nextSkip: data.next_skip ?? null, more: Boolean(data.more) && data.next_skip != null, loadingMore: false });
        emit();
        return data;
      } catch (error) {
        if (!live()) return null;
        const stale = (error?.reason || error?.code) === "stale_history";
        Object.assign(state, { loadingMore: false, stale, more: stale ? false : state.more, moreError: stale ? null : GitProjects.describeError(error, t) });
        emit();
        return null;
      }
    }
    return { state, reset, forget, open, restart, loadMore };
  }

  // What the History section draws. `opts.now` (seconds) fixes the clock for tests; `opts.headerLabel` is the branch the header shows.
  function view(state, t = defaultT, opts = {}) {
    const now = opts.now ?? Math.floor(Date.now() / 1000);
    const ready = state.status === "ready";
    const rows = ready || state.commits.length ? state.commits.map((c) => {
      const merge = (c.parents || []).length > 1;
      const subject = String(c.subject || "").trim() || t("(no subject)");
      const when = timeLabel(c.time, now, t);
      const short = shortSha(c.commit);
      const author = c.author || "";
      const label = [subject, short, author, when, merge ? t("merge commit") : ""].filter(Boolean).join(", ");
      return { id: c.commit, parents: (c.parents || []).slice(), short, subject, author, when, merge, mergeLabel: merge ? t("merge") : "", label };
    }) : [];
    const empty = ready && rows.length === 0;
    const unborn = state.place?.branch == null && state.status === "error" && state.error?.kind === "unborn";
    const out = {
      status: state.status, rows, count: rows.length, more: ready && state.more && !state.stale, loadingMore: state.loadingMore,
      stale: state.stale, moreError: state.moreError, error: state.status === "error" && !unborn ? state.error : null,
      empty: empty || unborn, emptyText: t("This project has no commits yet."), tipShort: shortSha(state.tip),
      loadedText: t("{n} loaded", { n: rows.length }), endText: t("End of history · {n} commits", { n: rows.length }),
      headerLabel: opts.headerLabel || "",
    };
    return out;
  }

  const api = { timeLabel, createGitHistory, view };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.GitHistory = api;
})(typeof globalThis !== "undefined" ? globalThis : this);
