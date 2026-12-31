"""Permission preflight: refuse a migration run that the current user could not finish, before anything is written.

A leftover file the process cannot read (a hand-made copy owned by another user, for example) would otherwise fail the
staging copy of every start. The walk follows the skip rules of the staging copy, never follows links (the link guard
handles those) and uses `os.access`, the same question the copy asks. Task records are checked for reading AND writing,
because a migration rewrites them. Only paths are reported, never contents.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Callable

from src.migrations import isolation
from src.migrations.errors import MigrationError

MAX_SHOWN = 5


def _readable_folder(path: str) -> bool:
    return os.access(path, os.R_OK | os.X_OK, follow_symlinks=False)


def _walk(root: Path, skipped: Callable[[str], bool]) -> list[str]:
    """Relative paths under `root` that cannot be read (folders: listed and entered)."""
    found: list[str] = []
    if not _readable_folder(str(root)):
        return ["."]

    def visit(folder: Path, top: bool) -> None:
        try:
            entries = sorted(os.scandir(folder), key=lambda e: e.name)
        except OSError:
            found.append(str(folder.relative_to(root)))
            return
        for entry in entries:
            if top and skipped(entry.name):
                continue
            path = Path(entry.path)
            if entry.is_symlink():
                continue
            if entry.is_dir(follow_symlinks=False):
                if _readable_folder(entry.path):
                    visit(path, False)
                else:
                    found.append(str(path.relative_to(root)))
            elif not os.access(entry.path, os.R_OK, follow_symlinks=False):
                found.append(str(path.relative_to(root)))

    visit(root, True)
    return found


def _task_records(data_dir: Path) -> list[str]:
    """Task records that cannot be read or written, and `.tasks` folders that cannot be listed."""
    found: list[str] = []
    if not data_dir.is_dir():
        return found
    try:
        users = sorted(data_dir.iterdir())
    except OSError:
        return [str(data_dir.name)]
    for user in users:
        if not isolation._ID_RE.match(user.name) or user.is_symlink() or not user.is_dir():
            continue
        folder = user / ".tasks"
        if folder.is_symlink() or not folder.is_dir():
            continue
        if not _readable_folder(str(folder)):
            found.append(str(folder.relative_to(data_dir)))
            continue
        for record in sorted(folder.iterdir()):
            if isolation._TASK_FILE_RE.match(record.name) and not record.is_symlink() and not os.access(record, os.R_OK | os.W_OK, follow_symlinks=False):
                found.append(str(record.relative_to(data_dir)))
    return found


def _writable_folder(path: Path) -> bool:
    return os.access(path, os.R_OK | os.W_OK | os.X_OK, follow_symlinks=False)


def _unwritable_folders(config_dir: Path, data_dir: Path, backups_dir: str) -> list[str]:
    """Folders a run writes into but cannot: the config root (staging, state file), its backups folder, every user
    folder and its `agents/` (backups and swapped files), and each `.tasks` folder (rewritten records, `.bak-m` copies)."""
    found: list[str] = []
    if not _writable_folder(config_dir):
        found.append("config/.")
    backups = config_dir / backups_dir
    if backups.is_dir() and not backups.is_symlink() and not _writable_folder(backups):
        found.append(f"config/{backups_dir}")
    try:
        users = sorted(config_dir.iterdir())
    except OSError:
        users = []
    for user in users:
        if not isolation._ID_RE.match(user.name) or user.is_symlink() or not user.is_dir():
            continue
        for folder in (user, user / "agents"):
            if folder.is_dir() and not folder.is_symlink() and _readable_folder(str(folder)) and not _writable_folder(folder):
                found.append(f"config/{folder.relative_to(config_dir)}")
    if data_dir.is_dir():
        try:
            data_users = sorted(data_dir.iterdir())
        except OSError:
            data_users = []
        for user in data_users:
            folder = user / ".tasks"
            if (isolation._ID_RE.match(user.name) and not user.is_symlink() and folder.is_dir() and not folder.is_symlink()
                    and _readable_folder(str(folder)) and not _writable_folder(folder)):
                found.append(f"data/{folder.relative_to(data_dir)}")
    return found


def check(config_dir: Path, data_dir: Path, skipped: Callable[[str], bool], backups_dir: str = ".backups") -> list[str]:
    """Labelled paths (`config/...`, `data/...`) the process cannot use; empty when all is well."""
    unreadable = [f"config/{p}" for p in _walk(config_dir, skipped)] + [f"data/{p}" for p in _task_records(data_dir)]
    return unreadable + [p for p in _unwritable_folders(config_dir, data_dir, backups_dir) if p not in unreadable]


def refuse(found: list[str], config_dir: Path, data_dir: Path) -> None:
    """Raise one short `MigrationError` for the paths `check` found."""
    shown = ", ".join(found[:MAX_SHOWN]) + (f" and {len(found) - MAX_SHOWN} more" if len(found) > MAX_SHOWN else "")
    uid, gid = os.geteuid(), os.getegid()
    folders = f"{config_dir}" + (f" {data_dir}" if any(p.startswith("data/") for p in found) else "")
    raise MigrationError(
        f"{len(found)} file(s) or folder(s) cannot be used by the user RECALL runs as (uid {uid}, gid {gid}): {shown}. "
        f"Give that user access, for example `chown -R {uid}:{gid} {folders}`, or remove leftover files you do not need "
        "(such as hand-made backup copies), and start again. No migration was run."
    )
