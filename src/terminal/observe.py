"""Which folder of a backend a tool call works in, as a path relative to the backend's working folder."""

from __future__ import annotations

import posixpath

FILE_TOOLS = frozenset({"sandbox_read", "sandbox_write", "sandbox_patch", "sandbox_search", "send_file", "view_image"})
DEFAULT_CWD = "~/workspace"  # what the terminal tool sends when the model gives no folder (see TerminalSession.local_cwd)


def observed_folder(workdir: str, tool: str, cwd: str | None, path: str) -> str | None:
    """The folder a call works in relative to `workdir` ('' is the working folder itself), or None when it cannot be told.

    A file tool works in the folder of its resolved `path`; any other tool in its `cwd`. A folder outside the working
    folder, or one that cannot be compared with it (`~` against an absolute path), gives None. Nothing of the command
    or of a file's content is read.
    """
    base = _clean(workdir)
    if tool in FILE_TOOLS and path:
        target = posixpath.dirname(_clean(path))
    elif not cwd or cwd == DEFAULT_CWD:
        target = base
    else:
        target = _clean(cwd)
        if not target.startswith(("/", "~")):
            target = posixpath.normpath(posixpath.join(base, target))
    if target.startswith("~") != base.startswith("~") or (target.startswith("/") != base.startswith("/") and not base.startswith("~")):
        return None
    if base == "/":
        rel = target.lstrip("/") or ""
    elif target == base:
        rel = ""
    elif target.startswith(base + "/"):
        rel = target[len(base) + 1:]
    else:
        return None
    if any(c in rel for c in ("\x00", "\n", "\r")) or len(rel) > 1024:
        return None
    return rel


def _clean(path: str) -> str:
    return posixpath.normpath(path) if path else "."
