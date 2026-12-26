// Local tracked changes as a diff tab: which status entries open and as what, the read-only request, and the controller of one
// tab (one request at a time, abort and disposal). No DOM of its own beyond what `el` creates, no Git logic of the page: the
// server decides every comparison and rename origin. Every text goes in with textContent or setAttribute, never as markup.
"use strict";

(function (root) {
  const defaultT = (text, values) => String(text).replace(/\{(\w+)\}/g, (_, key) => values?.[key] ?? "");
  const KINDS = ["staged", "unstaged", "net"];
  const LABEL = { net: "All changes", staged: "Staged", unstaged: "Not staged" };
  const FROMTO = { net: "HEAD to working tree", staged: "HEAD to index", unstaged: "Index to working tree" };
  const NEEDS_SELECTOR = ["net", "staged", "unstaged"];
  // What the person reads for a failure: a fixed, translated text chosen by the server's error code, never the raw message.
  const FAILURES = {
    file_diff_unsupported: "This file cannot be shown as a diff.",
    file_diff_not_found: "This file is no longer a tracked file.",
    file_diff_stale: "The files changed while it was read. Try again.",
    file_diff_too_large: "This diff is too large to show.",
    protected_path: "This file is protected.",
    unborn_head: "The repository has no commits yet.",
    unexpected_answer: "The answer was not the diff that was asked for.",
  };
  const baseName = (file) => String(file).split("/").pop();
  const openState = (s) => s === "modified" || s === "added" || s === "deleted" || s === "renamed";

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
    if (!diff || !KINDS.includes(diff.kind)) throw new Error("invalid diff kind");
    const file = diff.file;
    if (typeof file !== "string" || !file || file.startsWith("/") || file.split("/").some((p) => p === ".." || p === "")) throw new Error("invalid diff file");
    return { file, kind: diff.kind };
  }

  const tabName = (file, kind, t = defaultT) => `${baseName(file)} \u00b7 ${t(LABEL[kind])}`;
  const title = (tab) => `${tab.root}:${[tab.path, tab.diff.file].filter(Boolean).join("/")}`;
  function card({ agent, root: rootId, repo, plan: p, t = defaultT }) {
    return { agent, root: rootId, path: repo, name: tabName(p.file, p.kind, t), kind: "diff", diff: { file: p.file, kind: p.kind, mixed: p.mixed } };
  }

  // One descendant: a DOM selector in the browser, a predicate on the tiny fake DOM of the tests.
  const pick = (node, test, selector) => (typeof node.querySelector === "function" ? node.querySelector(selector) : node.all(test)[0]);

  function createDiffTab({ client, t = defaultT, el, tab, createViewer, onSelect = () => {} }) {
    const element = el("div", "fp-diff");
    const state = { status: "idle", error: null };
    const viewer = createViewer();
    viewer.element.hidden = true;
    let token = 0, abort = null, focusKind = null;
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
    function head(answer) {
      const box = el("div", "fp-diffinfo");
      if (tab.diff.mixed) box.append(selector());
      const line = el("div", "fp-chline");
      line.append(el("span", "fp-mono", t(FROMTO[kindNow()])));
      if (answer?.diff) line.append(el("span", "fp-chadd", `+${answer.diff.additions}`), el("span", "fp-chdel", `\u2212${answer.diff.deletions}`));
      box.append(line);
      return box;
    }
    function paint(answer, body) {
      const parts = [head(answer)];
      if (body) parts.push(body);
      parts.push(viewer.element);
      element.replaceChildren(...parts);
      if (focusKind) { const b = pick(element, (n) => n.dataset?.mode === focusKind, `[data-mode="${focusKind}"]`); b?.focus(); }
    }
    function focusSelector() {
      pick(element, (n) => n.attrs?.role === "radio" && n.attrs["aria-checked"] === "true", '[role="radio"][aria-checked="true"]')?.focus();
    }

    function load() {
      if (state.status === "disposed") return;
      stop();
      const mine = token;
      const want = kindNow();
      const ctl = new AbortController();
      abort = ctl;
      state.status = "loading";
      state.error = null;
      viewer.element.hidden = true;
      paint(null, note(t("Reading the changes…")));
      element.setAttribute("aria-busy", "true");
      let request;
      try { request = requestOf({ file: tab.diff.file, kind: want }); } catch (error) { fail(error, mine); return; }
      let pending;
      try { pending = Promise.resolve(client.gitDiff(tab.agent, tab.root, tab.path, request, { signal: ctl.signal })); } catch (error) { fail(error, mine); return; }
      pending.then((answer) => {
        if (token !== mine) return;
        if (!answer || answer.kind !== want || answer.file !== tab.diff.file) throw Object.assign(new Error("unexpected answer"), { reason: "unexpected_answer" });
        viewer.show(answer);
        state.status = "ready";
        element.removeAttribute("aria-busy");
        let extra = null;
        if (!answer.changed && want === "net" && tab.diff.mixed) {
          extra = el("div", "fp-note");
          extra.append(el("p", "", t("No net changes: what was staged was undone in the working tree.")), el("p", "", t("Choose Staged or Not staged to see each step.")));
        }
        paint(answer, extra);
        viewer.element.hidden = false;
      }).catch((error) => fail(error, mine));
    }
    function fail(error, mine) {
      if (token !== mine || state.status === "disposed") return;
      if (error?.name === "AbortError") return;
      state.status = "error";
      state.error = error;
      element.removeAttribute("aria-busy");
      viewer.element.hidden = true;
      const known = FAILURES[error?.reason] || FAILURES[error?.code];
      const text = error?.code === "declined" ? t("Browsing was not allowed.") : known ? t(known) : t("The diff could not be shown.");
      paint(null, note(text, true));
    }
    function select(kind) {
      if (!tab.diff.mixed || !KINDS.includes(kind)) throw new Error("invalid diff kind for this tab");
      onSelect(kind);
    }
    function dispose() {
      if (state.status === "disposed") return;
      stop();
      state.status = "disposed";
      viewer.destroy();
      element.replaceChildren();
      element.removeAttribute("aria-busy");
    }
    return { element, state, load, select, focusSelector, dispose };
  }

  // The panel of a diff tab: a controller mounted in the document body of `entry`. The selector retargets the tab in the store;
  // `hooks` are what only the panel can do: show(id), close(id), tabsChanged(), retitle(tab). Null for a tab without a diff.
  function mountPanel({ store, tab, entry, client, t = defaultT, el, createViewer, hooks }) {
    if (!tab?.diff) return null;
    const ctl = createDiffTab({
      client, t, el, tab, createViewer,
      onSelect(kind) {
        const result = store.retarget(tab.id, { kind }, tabName(tab.diff.file, kind, t));
        if (!result) return;
        if (result.merged) { hooks.show(result.merged); hooks.close(tab.id); return; }
        hooks.retitle(tab);
        hooks.tabsChanged();
        ctl.load();
      },
    });
    entry.docBody.replaceChildren(ctl.element);
    entry.render = () => ctl.load();
    entry.dispose = () => ctl.dispose();
    return ctl;
  }

  const api = { mountPanel, plan, requestOf, card, tabName, title, createDiffTab, KINDS };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.GitDiffTab = api;
})(typeof globalThis !== "undefined" ? globalThis : this);
