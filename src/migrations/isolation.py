"""Link guard: a migration run must never read or write outside the config and data trees it was given.

A symbolic link that leaves a tree (an absolute link to another user's folder, a relative `../..` link) would make
the staging copy, the backups or a migration write into someone else's files, even in a dry run, because the copy
keeps links as links. Such a tree is refused before anything is written.

- Config tree: it is small and copied anyway, so every entry is checked. Only relative links that stay inside the
  tree are allowed; the bookkeeping names (lock, state file, `.backups/` and its folders, staging leftovers) must be
  real files and folders.
- Data tree: it can be huge, so only what the migrations touch is checked: the user folders, their `.tasks` folder
  and the task files, and the agent folders. Nothing below an agent folder is inspected.
- The roots themselves may be links (a mounted volume, a shared folder): they are resolved once and trusted.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

from src.migrations.errors import MigrationError

_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")  # same rule as MigrationContext
_NOTHING = "Nothing was changed."


def _refuse(path: Path, why: str) -> MigrationError:
    return MigrationError(f"Refusing to migrate: {path} {why}. Replace the link with a real file or folder. {_NOTHING}")


def _link(path: Path) -> bool:
    return path.is_symlink()


def check_bookkeeping(config_dir: Path, lock_file: str, state_file: str, backups_dir: str, staging_prefix: str) -> None:
    """The names the runner itself creates, replaces or deletes in `config_dir` must not be links."""
    for name in (lock_file, state_file, backups_dir):
        if _link(config_dir / name):
            raise _refuse(config_dir / name, "is a symbolic link")
    if config_dir.is_dir():
        backups = config_dir / backups_dir
        for entry in (backups.iterdir() if backups.is_dir() else []):
            if _link(entry):
                raise _refuse(entry, "is a symbolic link")
        for entry in config_dir.glob(f"{staging_prefix}*"):
            if _link(entry):
                raise _refuse(entry, "is a symbolic link")


def _inside(target: Path, root: Path) -> bool:
    return target == root or root in target.parents


def check_config_tree(config_dir: Path, skip: tuple[str, ...]) -> None:
    """Every entry of the config tree (top-level names in `skip` apart) is a real file or folder, or a relative link
    that resolves inside the tree."""
    root = config_dir.resolve()
    for current, dirs, files in os.walk(config_dir, followlinks=False):
        here = Path(current)
        if here == config_dir:
            dirs[:] = [d for d in dirs if d not in skip and not d.startswith(".migrating-")]
        for name in dirs + files:
            path = here / name
            if here == config_dir and name in skip:
                continue
            if not _link(path):
                continue
            target = os.readlink(path)
            if os.path.isabs(target):
                raise _refuse(path, "is an absolute symbolic link")
            if not _inside(Path(os.path.normpath(here.resolve() / target)), root):
                raise _refuse(path, "is a symbolic link that leaves the configuration folder")
            if not path.exists():
                raise _refuse(path, "is a symbolic link to nothing")


def check_data_tree(data_dir: Path) -> None:
    """The data folders migrations read or write: user folders, their `.tasks` and its files, the agent folders."""
    if not data_dir.is_dir():
        return
    for user in sorted(data_dir.iterdir()):
        if not _ID_RE.match(user.name):
            continue
        if _link(user):
            raise _refuse(user, "is a symbolic link")
        if not user.is_dir():
            continue
        tasks = user / ".tasks"
        if _link(tasks):
            raise _refuse(tasks, "is a symbolic link")
        if tasks.is_dir():
            for record in tasks.glob("*.json"):
                if _link(record):
                    raise _refuse(record, "is a symbolic link")
        for agent in user.iterdir():
            if _ID_RE.match(agent.name) and _link(agent):
                raise _refuse(agent, "is a symbolic link")
