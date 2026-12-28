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
