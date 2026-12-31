"""Durable file writes for the migration bookkeeping: write, fsync the file, rename, fsync the folder.

Where the platform cannot sync a folder (Windows, or a filesystem that answers "not supported") the folder sync is
skipped; every other error propagates.
"""

from __future__ import annotations

import errno
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Callable

_UNSUPPORTED = {errno.EINVAL, errno.ENOTSUP}


def fsync_file(path: Path) -> None:
    fd = os.open(path, os.O_RDWR if os.name == "nt" else os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def fsync_dir(path: Path) -> None:
    if os.name == "nt":
        return
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
    try:
        os.fsync(fd)
    except OSError as exc:
        if exc.errno not in _UNSUPPORTED:
            raise
    finally:
        os.close(fd)


def fsync_tree(root: Path, skip: Callable[[str], bool] = lambda name: False) -> None:
    """Sync every regular file and folder under `root` (links are not followed); `skip` filters top-level names."""
    for current, dirs, files in os.walk(root, followlinks=False):
        here = Path(current)
        if here == root:
            dirs[:] = [d for d in dirs if not skip(d)]
            files[:] = [f for f in files if not skip(f)]
        for name in files:
            if not (here / name).is_symlink():
                fsync_file(here / name)
        fsync_dir(here)


def write_bytes(path: Path, data: bytes, mode: int | None = None, guard: Callable[[], None] | None = None) -> None:
    """Replace `path` atomically with `data` and make the new content and the rename durable.

    `mode` sets the permissions of the new file (default: the private mode of a temporary file). `guard` runs once the
    new content is durable in its temporary file, immediately before the rename: it raises to refuse the write.
    """
    temporary: Path | None = None
    try:
        with NamedTemporaryFile(mode="wb", dir=path.parent, prefix=f".{path.name}-", suffix=".tmp", delete=False) as handle:
            temporary = Path(handle.name)
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        if mode is not None:
            os.chmod(temporary, mode & 0o7777)
        if guard is not None:
            guard()
        temporary.replace(path)
        temporary = None
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    fsync_dir(path.parent)


def write_text(path: Path, text: str, guard: Callable[[], None] | None = None) -> None:
    """`write_bytes` of `text` encoded as UTF-8 (no newline translation, so the bytes are exactly the text)."""
    write_bytes(path, text.encode("utf-8"), guard=guard)
