"""The Git folders a task worked in: recording (hot path, no Git) and the view of what was resolved (cached)."""

from __future__ import annotations

MAX_FOLDERS = 20  # distinct (backend, folder) pairs kept per task
STATES = ("ok", "no_access", "protected", "not_git")


def record_folder(observed: list[dict], backend: str, folder: str, now: str) -> bool:
    """Count one call in `folder` of `backend`; True when the list changed (a new folder, or one more call).

    A folder beyond the cap is dropped: the 20 first ones stay, so what the user saw does not move.
    """
    for entry in observed:
        if entry["backend"] == backend and entry["folder"] == folder:
            entry["count"] += 1
            entry["last_ts"] = now
            return True
    if len(observed) >= MAX_FOLDERS:
        return False
    observed.append({"backend": backend, "folder": folder, "first_ts": now, "last_ts": now, "count": 1})
    return True


def pick(observed: list[dict]) -> tuple[dict | None, list[dict]]:
    """(primary, others): the most used folder that resolved to a Git project, and the other resolved folders."""
    resolved = [e for e in observed if (e.get("git") or {}).get("state") == "ok"]
    if not resolved:
        return None, []
    ranked = sorted(resolved, key=lambda e: (-e["count"], e["first_ts"]))
    return ranked[0], ranked[1:]
