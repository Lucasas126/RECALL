// Saved Git projects of the file explorer: the state of one explorer's project shortcuts and of the project it is showing,
// and the plain description (view model) of what the explorer draws for them. No DOM here: filepanel.js draws it. The
// controller takes the files client as an argument, so the Node tests run it with a fake one.
//
// Rules it keeps: the saved list reads local storage only (never a grant, never a backend); a project is discovered only on
// an explicit action (open a shortcut, show branches, pick a worktree), never while browsing; an answer that arrives after the
// person moved on, switched agent or asked for something else is dropped; a worktree is only opened after it was discovered.
"use strict";

(function (root) {
  const SHORT_SHA = 7;
  const cleanPath = (path) => String(path ?? "").split("/").filter((part) => part && part !== ".").join("/");
  const shortSha = (sha) => String(sha || "").slice(0, SHORT_SHA);
  const pinKey = (rootId, path) => `${rootId}|${cleanPath(path)}`;
  const samePlace = (a, b) => Boolean(a && b) && a.root === b.root && cleanPath(a.path) === cleanPath(b.path);
  const baseOf = (path) => cleanPath(path).split("/").pop() || "";
  // Is `path` of `rootId` the project folder or inside it?
  function within(project, rootId, path) {
    if (!project || project.root !== rootId) return false;
    const base = cleanPath(project.path);
    const here = cleanPath(path);
    return base === "" || here === base || here.startsWith(`${base}/`);
  }
  const defaultT = (text, values) => String(text).replace(/\{(\w+)\}/g, (_, key) => values?.[key] ?? "");

  // What the person reads for a refused or failed request. `kind` lets the panel pick a look; `message` is already translated.
  function describeError(error, t = defaultT) {
    const reason = error?.reason || error?.code;
    const byReason = {
      declined: ["denied", "Browsing was not allowed."],
      approval_required: ["denied", "Browsing was not allowed."],
      git_unavailable: ["unavailable", "Git is not available on this machine."],
      not_git_repository: ["not_git", "This folder is not a Git project."],
      not_project_root: ["not_root", "Open the root folder of the project."],
      unsupported_layout: ["unsupported", "This repository layout is not supported here."],
      outside_authorized_folder: ["forbidden", "This folder is outside the folder you can browse."],
      protected_path: ["forbidden", "This folder is outside the folder you can browse."],
      not_found: ["missing", "This folder no longer exists."],
      git_pins_full: ["full", "Too many saved projects. Remove one first."],
      reference_not_found: ["missing_reference", "That branch no longer exists. Choose another."],
      invalid_reference: ["invalid_reference", "That is not a valid branch name."],
      unborn_head: ["unborn", "This project has no commits yet."],
      no_common_history: ["no_common", "This branch shares no history with the chosen one."],
      ambiguous_merge_base: ["ambiguous", "These branches have several common bases, so there is no single comparison."],
      shallow_unsupported: ["shallow", "Shallow repositories are not supported here."],
      compare_too_large: ["too_large", "This comparison has too many files to list here."],
      compare_unreadable: ["unreadable", "The comparison could not be read."],
      stale_history: ["stale", "The branch moved while you were reading."],
      history_too_large: ["too_large", "This page of history is too large to show."],
      history_too_deep: ["too_deep", "The history is too long to page any further here."],
      history_unreadable: ["unreadable", "The history could not be read."],
      invalid_commit: ["unreadable", "That commit cannot be shown."],
      invalid_parent: ["unreadable", "That commit cannot be shown."],
      commit_not_found: ["missing_commit", "That commit is no longer part of this branch."],
      commit_too_large: ["too_large", "This commit has too many changes to list here."],
      commit_unreadable: ["unreadable", "The commit could not be read."],
      invalid_history_tip: ["unreadable", "The history could not be read."],
      invalid_tip: ["unreadable", "The history could not be read."],
      invalid_skip: ["unreadable", "The history could not be read."],
      invalid_count: ["unreadable", "The history could not be read."],
      status_too_large: ["too_large", "This project has too many changes to list here."],
      status_unreadable: ["unreadable", "The status of this project could not be read."],
      partial_clone_unsupported: ["unsupported", "Partial clones are not supported here."],
    };
    if (byReason[reason]) return { kind: byReason[reason][0], reason, message: t(byReason[reason][1]) };
    if (typeof error?.status !== "number") return { kind: "offline", message: t("Could not reach the server.") };
    if (error.status === 404) return { kind: "missing", message: t("This folder no longer exists.") };
    return { kind: "other", message: error.message || t("Something went wrong.") };
  }

  // The label of a HEAD: a branch name, a detached commit or an unborn branch.
  function headLabel(head, t = defaultT) {
    if (!head) return "";
    if (head.state === "detached") return t("Detached at {commit}", { commit: shortSha(head.commit) });
    if (head.state === "unborn") return t("{branch} (no commits yet)", { branch: head.branch || "" });
    return head.branch || "";
  }

  // Worktree rows navigate to those folders; branches without a reachable worktree open read-only History.
  function branchChoices(project, t = defaultT) {
    const worktrees = (project?.worktrees || []).map((w) => ({
      kind: "worktree",
      label: w.state === "detached" ? t("Detached at {commit}", { commit: shortSha(w.head) })
        : w.state === "bare" ? t("Bare repository") : w.branch || "",
      detail: w.path || t("Project folder"),
      path: w.path,
      current: Boolean(w.current),
      locked: Boolean(w.locked),
      open: w.state !== "bare",
    }));
    const branches = (project?.branches || []).filter((b) => !b.worktree).map((b) => ({
      kind: "branch",
      label: b.name,
      current: Boolean(b.current),
      open: true,
    }));
    const notes = [];
    if (project?.hidden_worktrees > 0) notes.push(t("{n} worktrees are outside the folder you can browse or not available", { n: project.hidden_worktrees }));
    if (project?.truncated) notes.push(t("Only the first branches and worktrees are shown."));
    const explanation = branches.length ? t("Open read-only history without switching the worktree.") : "";
    return { worktrees, branches, explanation, notes };
  }

  function createGitProjects({ client, onChange = () => {}, t = defaultT }) {
    const tokens = { pins: 0, open: 0, edit: 0 };
    const state = {
      agent: "",
      pins: { status: "idle", list: [], hidden: 0, error: null },
      active: null,     // { root, path, project }: the project the explorer shows branches of
      attempt: null,    // { status: "loading" | "error", root, path, error }: the last explicit request that is not an answer yet
      notice: null,     // { kind, message } of the last save or remove that failed
      expanded: false,
    };
    const emit = () => onChange(state);
    const current = (agent, kind, token) => state.agent === agent && tokens[kind] === token;

    // Forget everything (another agent): late answers of the old state are dropped.
    function reset(agent) {
      tokens.pins++; tokens.open++; tokens.edit++;
      Object.assign(state, { agent: agent || "", active: null, attempt: null, notice: null, pins: { status: "idle", list: [], hidden: 0, error: null } });
      emit();
    }
    // The saved list: local storage and live grants on the server, never a backend, never a grant prompt.
    async function loadPins() {
      const agent = state.agent;
      const token = ++tokens.pins;
      state.pins = { ...state.pins, status: "loading", error: null };
      emit();
      try {
        const data = await client.gitPins(agent);
        if (!current(agent, "pins", token)) return;
        state.pins = { status: "ready", list: data.pins || [], hidden: data.hidden || 0, error: null };
      } catch (error) {
        if (!current(agent, "pins", token)) return;
        state.pins = { ...state.pins, status: "error", error: describeError(error, t) };
      }
      emit();
    }
    // Fresh discovery of a folder (the client asks for the session approval when it is missing). The result replaces the
    // shown project only when it is still the latest request; a failure keeps the project that is on screen.
    async function open(rootId, path, isLive = () => true) {
      const agent = state.agent;
      const folder = cleanPath(path);
      const token = ++tokens.open;
      state.attempt = { status: "loading", root: rootId, path: folder, error: null };
      emit();
      try {
        const project = await client.gitProject(agent, rootId, folder);
        if (!current(agent, "open", token)) return null;
        if (!isLive()) { state.attempt = null; emit(); return null; }
        state.active = { root: rootId, path: folder, project };
        state.attempt = null;
        emit();
        return project;
      } catch (error) {
        if (!current(agent, "open", token)) return null;
        if (!isLive()) { state.attempt = null; emit(); return null; }
        state.attempt = { status: "error", root: rootId, path: folder, error: describeError(error, t) };
        emit();
        return null;
      }
    }
    // The explorer moved to a folder: an unfinished request is dropped and a project that does not contain it is forgotten.
    function navigated(rootId, path) {
      tokens.open++;
      state.attempt = null;
      if (state.active && !within(state.active, rootId, path)) state.active = null;
      emit();
    }
    async function save(rootId, path) {
      const agent = state.agent;
      const token = ++tokens.edit;
      state.notice = null;
      try {
        const data = await client.addGitPin(agent, rootId, cleanPath(path));
        if (!current(agent, "edit", token)) return null;
        await loadPins();
        return data;
      } catch (error) {
        if (!current(agent, "edit", token)) return null;
        state.notice = describeError(error, t);
        emit();
        return null;
      }
    }
    async function remove(rootId, path) {
      const agent = state.agent;
      const token = ++tokens.edit;
      state.notice = null;
      try {
        await client.removeGitPin(agent, rootId, cleanPath(path));
        if (!current(agent, "edit", token)) return false;
        state.pins = { ...state.pins, list: state.pins.list.filter((p) => !samePlace(p, { root: rootId, path })) };
        emit();
        return true;
      } catch (error) {
        if (!current(agent, "edit", token)) return false;
        state.notice = describeError(error, t);
        emit();
        return false;
      }
    }
    function setExpanded(on) { state.expanded = Boolean(on); emit(); }
    return { state, reset, loadPins, open, navigated, save, remove, setExpanded };
  }

  // What the explorer draws. `place` is { root, path, rootInfo } of the folder on screen. Text is translated with `t`.
  function view(state, place, t = defaultT) {
    const info = place?.rootInfo;
    const usable = Boolean(info && info.kind === "backend" && (info.open || info.granted));
    const pins = state.pins.list.map((p) => ({
      key: pinKey(p.root, p.path), root: p.root, path: cleanPath(p.path),
      name: baseOf(p.path) || t("Project folder"), detail: `${String(p.root).replace(/^backend:/, "")}: /${cleanPath(p.path)}`,
      locked: !p.granted, here: samePlace(p, place),
    }));
    const shown = state.active && within(state.active, place?.root, place?.path) ? state.active : null;
    const visible = usable || pins.length > 0 || state.pins.hidden > 0 || Boolean(shown) || Boolean(state.attempt);
    const actions = [];
    if (usable) {
      if (!(shown && samePlace(shown, place))) actions.push({ id: "show", label: t("Show branches of this folder") });
      const pinned = state.pins.list.some((p) => samePlace(p, place));
      actions.push(pinned ? { id: "remove-here", label: t("Remove this folder from saved projects") } : { id: "save-here", label: t("Save this folder as a project") });
    }
    return {
      visible,
      expanded: state.expanded,
      count: pins.length,
      pins,
      pinsLoading: state.pins.status === "loading" && state.pins.list.length === 0,
      pinsError: state.pins.status === "error" ? state.pins.error : null,
      empty: state.pins.status === "ready" && pins.length === 0 && state.pins.hidden === 0,
      hiddenNote: state.pins.hidden > 0 ? t("{n} saved projects belong to machines this agent no longer has", { n: state.pins.hidden }) : "",
      notice: state.notice,
      attempt: state.attempt,
      branch: shown ? { label: headLabel(shown.project.head, t), choices: branchChoices(shown.project, t), root: shown.root, path: shown.path } : null,
      actions,
    };
  }

  const api = { cleanPath, within, samePlace, pinKey, describeError, headLabel, branchChoices, createGitProjects, view };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.GitProjects = api;
})(typeof globalThis !== "undefined" ? globalThis : this);
