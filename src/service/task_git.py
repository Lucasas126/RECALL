"""The Git folders a task worked in: recording (hot path, no Git) and the view of what was resolved (cached)."""

from __future__ import annotations

MAX_FOLDERS = 20  # distinct (backend, folder) pairs kept per task
STATES = ("ok", "no_access", "protected", "not_git")
STORED = ("ok", "not_git")  # the answers kept in the record: a refusal belongs to one session, not to the folder


SIGNALS = ("edit", "cwd", "hint")  # strongest first: a successful file write or patch, an explicit working folder, a literal `cd` / `git -C`
SIGNAL_KEYS = {kind: f"{kind}_ts" for kind in SIGNALS}  # the record keeps the time of the last one per folder (older records have none)


def record_folder(observed: list[dict], backend: str, folder: str, first: str, last: str, count: int = 1,
                  signals: dict[str, str] | None = None) -> None:
    """Add `count` calls in `folder` of `backend` to the list (one entry per backend and folder, at most MAX_FOLDERS).

    `signals` maps a kind of SIGNALS to the time of its last occurrence. A folder beyond the cap is dropped: the first
    ones stay, so what the user saw does not move.
    """
    for entry in observed:
        if entry["backend"] == backend and entry["folder"] == folder:
            entry["count"] += count
            entry["last_ts"] = max(entry["last_ts"], last)
            _merge_signals(entry, signals)
            return
    if len(observed) < MAX_FOLDERS:
        entry = {"backend": backend, "folder": folder, "first_ts": first, "last_ts": last, "count": count}
        _merge_signals(entry, signals)
        observed.append(entry)


def _merge_signals(entry: dict, signals: dict[str, str] | None) -> None:
    for kind, ts in (signals or {}).items():
        key = SIGNAL_KEYS.get(kind)
        if key and ts > entry.get(key, ""):
            entry[key] = ts


TIERS = (("edit",), ("cwd", "hint"))  # an edit outranks where commands ran; among those, the latest place wins


def _tier_leader(resolved: list[dict], kinds: tuple[str, ...]) -> dict | None:
    """The entry with the latest signal of any of `kinds`; None when no resolved project has one."""
    def latest(entry: dict) -> str:
        return max((entry.get(SIGNAL_KEYS[kind]) or "" for kind in kinds), default="")

    marked = [e for e in resolved if latest(e)]
    return max(marked, key=latest) if marked else None


def pick(observed: list[dict]) -> tuple[dict | None, list[dict]]:
    """(primary, others): the folder that resolved to a Git project and that the task most plausibly works on, and the rest.

    Per validated project, in order: the last successful file write or patch (a later one in another project switches
    the choice, whatever was only read since); else the place of the last executed command, by an explicit working
    folder or a literal `cd` / `git -C` hint of a command that succeeded (a later one moves the choice); then the most
    used folder (the older rule, for records without signals).
    """
    resolved = [e for e in observed if (e.get("git") or {}).get("state") == "ok"]
    if not resolved:
        return None, []
    ranked = sorted(resolved, key=lambda e: (-e["count"], e["first_ts"]))
    primary = next((leader for kinds in TIERS if (leader := _tier_leader(resolved, kinds)) is not None), ranked[0])
    return primary, [e for e in ranked if e is not primary]


def leaders(observed: list[dict]) -> tuple:
    """What decides the primary folder by signal, folder only: it changes when a signal moves to another folder."""
    out = []
    for kind in SIGNALS:
        key = SIGNAL_KEYS[kind]
        marked = [e for e in observed if e.get(key)]
        top = max(marked, key=lambda e: e[key]) if marked else None
        out.append((top["backend"], top["folder"]) if top else None)
    return tuple(out)


MAX_CLIMB = 8  # parent folders tried when an observed folder is inside a project but is not its root
_REFUSALS = {"protected_path": "protected", "protected path": "protected", "not_git_repository": "not_git", "not_found": "not_git"}


def resolve_folder(panel, backend: str, folder: str, now: str, previous: dict | None = None) -> dict:
    """Resolve one observed folder to its Git project with the viewer's own discovery (grant, protected paths, audit).

    Returns the cached `git` entry: `{state, project, branch, worktree, commit, resolved_at}`; a refused folder
    carries the state only. `commit` is the HEAD at the first resolution and is kept by later ones.
    """
    from src.service.files import FileError
    from src.service.git_projects import discover

    path = folder
    for _ in range(MAX_CLIMB):
        try:
            found = discover(panel, f"backend:{backend}", path)
        except FileError as exc:
            code = exc.body.get("code") or exc.body.get("error")
            if code == "not_project_root" and path:
                path = path.rpartition("/")[0]
                continue
            if exc.status >= 500 or code == "git_failed":  # a timeout or a failed run says nothing about access: not cached
                raise
            state = _REFUSALS.get(code, "no_access")
            return {"state": state, "resolved_at": now}
        head = found["head"]
        trees = found["worktrees"]
        index = next((i for i, tree in enumerate(trees) if tree["current"]), 0)
        name = path.rpartition("/")[2] or backend
        first = (previous or {}).get("commit") if (previous or {}).get("state") == "ok" else None
        return {
            "state": "ok", "project": path, "branch": head["branch"], "worktree": name if index > 0 else None,
            "commit": first or head["commit"], "resolved_at": now,
        }
    return {"state": "not_git", "resolved_at": now}


def denied(panel, entry: dict) -> str | None:
    """`no_access` or `protected` when the viewer's session may not look at the entry now, else None (no Git is run).

    The grant and the protected paths are checked on the observed folder and, for a cached project, on its Git and common
    directories too (one audited discovery scope, two light stages), so a revoked grant or a new rule hides an older answer.
    """
    from src.service.files import FileError

    cached = entry.get("git") or {}
    try:
        session = panel.backend_session(f"backend:{entry['backend']}")
        panel._protected(session, entry["folder"])
        if cached.get("state") == "ok":  # the audited scope of discovery: grant, protected, Git dir and common dir
            from src.service.git_projects import _scope

            _scope(panel, f"backend:{entry['backend']}", cached["project"])
    except FileError as exc:
        code = exc.body.get("code") or exc.body.get("error")
        if exc.status >= 500 or code == "git_failed":
            raise
        return _REFUSALS.get(code, "no_access")
    return None


def resolve_pending(panel, observed: list[dict], now: str, *, refresh: bool = False) -> list[tuple[int, dict]]:
    """(index, git entry) for what this session sees now: refused entries (never stored), and the ones to resolve.

    An entry the session may not look at is answered `no_access` or `protected` whatever was cached. The others are
    resolved when they have no usable answer (all of them with `refresh`); a cached `ok` or `not_git` is left as is.
    A refusal cached by an older version counts as no answer: it was one session's, not the folder's.
    """
    out = []
    for index, entry in enumerate(observed):
        refusal = denied(panel, entry)
        if refusal:
            out.append((index, {"state": refusal, "resolved_at": now}))
        elif refresh or (entry.get("git") or {}).get("state") not in STORED:
            previous = entry.get("git")
            out.append((index, resolve_folder(panel, entry["backend"], entry["folder"], now, previous)))
    return out


def view(observed: list[dict], rev: int = 0) -> dict | None:
    """The `git` field of an ordinary task view (list, detail, stream): a hint only, no Git and no metadata.

    `rev` counts the moves of a signal to another folder: the card asks again when it changes, as when `folders` does.
    It says that folders were observed and not how many names, where or on which backend; the Git route gives the rest.
    """
    if not observed:
        return None
    return {"state": "pending", "origin": "observed", "extra_folders": [], "pending": True, "folders": len(observed), "rev": rev}


def resolved_view(observed: list[dict], rev: int = 0) -> dict | None:
    """The `git` field of the explicit Git route, from the answers this session got; None when nothing was observed.

    `pending` is true while any observed folder has no answer yet (a new folder after others were resolved included),
    `folders` counts the observed folders: the card reads the pair to know when to ask again. Refused and unresolved
    folders are never named.
    """
    if not observed:
        return None
    waiting = any("git" not in e for e in observed)
    primary, others = pick(observed)
    if primary is None:
        states = [(e.get("git") or {}).get("state") for e in observed]
        state = "pending" if waiting else next((s for s in ("protected", "no_access", "not_git") if s in states), "not_git")
        return {"state": state, "origin": "observed", "backend": observed[0]["backend"], "extra_folders": [],
                "pending": waiting, "folders": len(observed), "rev": rev}
    git = primary["git"]
    extra, seen = [], {(primary["backend"], git["project"])}
    for entry in others:
        key = (entry["backend"], entry["git"]["project"])
        if key not in seen:
            seen.add(key)
            extra.append({"backend": key[0], "project": key[1]})
    return {
        "state": "ok", "origin": "observed", "backend": primary["backend"], "project": git["project"],
        "branch": git.get("branch"), "worktree": git.get("worktree"),
        "commit_short": (git.get("commit") or "")[:8] or None, "extra_folders": extra,
        "pending": waiting, "folders": len(observed), "rev": rev,
    }
