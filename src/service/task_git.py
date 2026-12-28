"""The Git folders a task worked in: recording (hot path, no Git) and the view of what was resolved (cached)."""

from __future__ import annotations

MAX_FOLDERS = 20  # distinct (backend, folder) pairs kept per task
STATES = ("ok", "no_access", "protected", "not_git")


def record_folder(observed: list[dict], backend: str, folder: str, first: str, last: str, count: int = 1) -> None:
    """Add `count` calls in `folder` of `backend` to the list (one entry per backend and folder, at most MAX_FOLDERS).

    A folder beyond the cap is dropped: the first ones stay, so what the user saw does not move.
    """
    for entry in observed:
        if entry["backend"] == backend and entry["folder"] == folder:
            entry["count"] += count
            entry["last_ts"] = max(entry["last_ts"], last)
            return
    if len(observed) < MAX_FOLDERS:
        observed.append({"backend": backend, "folder": folder, "first_ts": first, "last_ts": last, "count": count})


def pick(observed: list[dict]) -> tuple[dict | None, list[dict]]:
    """(primary, others): the most used folder that resolved to a Git project, and the other resolved folders."""
    resolved = [e for e in observed if (e.get("git") or {}).get("state") == "ok"]
    if not resolved:
        return None, []
    ranked = sorted(resolved, key=lambda e: (-e["count"], e["first_ts"]))
    return ranked[0], ranked[1:]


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


def resolve_pending(panel, observed: list[dict], now: str, *, refresh: bool = False) -> list[tuple[int, dict]]:
    """Resolve the entries without a cached answer (all of them with `refresh`); (index, git entry) for each."""
    out = []
    for index, entry in enumerate(observed):
        if refresh or "git" not in entry:
            out.append((index, resolve_folder(panel, entry["backend"], entry["folder"], now, entry.get("git"))))
    return out


def view(observed: list[dict]) -> dict | None:
    """The `git` field of a task view, from cached answers only (never runs discovery); None when nothing was observed.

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
                "pending": waiting, "folders": len(observed)}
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
        "pending": waiting, "folders": len(observed),
    }
