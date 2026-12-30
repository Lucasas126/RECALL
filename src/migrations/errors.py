"""Errors of the state migration system."""

from __future__ import annotations

import errno
import os


class MigrationError(RuntimeError):
    """A migration run failed or must not start; the message says what happened and where the backups are."""


_HINTS = {
    errno.ENOSPC: "free disk space on the volume that holds the config, data and backup folders",
    errno.EDQUOT: "free space or raise the quota of the user that runs RECALL",
    errno.EACCES: "the user that runs RECALL needs read and write access to the config and data folders",
    errno.EPERM: "the user that runs RECALL needs read and write access to the config and data folders",
    errno.EROFS: "the folder is on a read-only file system; remount it read-write",
    errno.EMFILE: "too many open files; raise the limit of the process",
}


def describe_os_error(exc: OSError) -> str:
    """One short line for an operating-system error: its meaning, the path and what to check (no traceback, no content)."""
    code = exc.errno
    meaning = (os.strerror(code) if code else exc.strerror or str(exc.args[0] if exc.args else type(exc).__name__)).lower()
    where = f" on {exc.filename}" if isinstance(exc.filename, (str, os.PathLike)) and str(exc.filename) else ""
    hint = _HINTS.get(code)
    return f"{meaning}{where}" + (f" ({hint})" if hint else "")
