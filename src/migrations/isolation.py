"""Link guard: a migration run must never read or write outside the config and data trees it was given.

A symbolic link that leaves a tree (an absolute link to another user's folder, a relative `../..` link) would make
the staging copy, the backups or a migration write into someone else's files, even in a dry run, because the copy
keeps links as links. Such a tree is refused before anything is written.

- Config tree: it is small and copied anyway, so every entry is checked, fail closed. Links are refused where the
  migrations work (user folders, `agents/` and everything in it, `user.yaml`, `preferences.json`) and as aliases of
  those. Any other link must be relative and, resolved for real (every intermediate link followed), end at a regular
  file inside the tree that is not bookkeeping (lock, state file, `.backups/`, staging) nor a migrated path; a link
  that cannot be resolved is refused. The bookkeeping names must be real files and folders.
- Data tree: it can be huge, so only what the migrations touch is checked, with the same traversal the migrations
  use (`task_files`): user folders, their `.tasks` folder and its task records (`<12 hex>.json`), plus the agent folders. Nothing
  below an agent folder is inspected.
- The roots themselves may be links (a mounted volume, a shared folder): they are resolved once and trusted.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

from src.migrations.errors import MigrationError

_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")  # same rule as MigrationContext
# a task record is `<12 lowercase hex>.json` (TaskStore ids, frozen here like any migration constant); everything else in
# `.tasks` (`.state.json`, locks, command inboxes, backups, stray files) is not a record and is neither read nor checked
_TASK_FILE_RE = re.compile(r"^[0-9a-f]{12}\.json$")
_NOTHING = "Nothing was changed."


def _refuse(path: Path, why: str) -> MigrationError:
    return MigrationError(f"Refusing to migrate: {path} {why}. Replace the link with a real file or folder. {_NOTHING}")


def _link(path: Path) -> bool:
    return path.is_symlink()


def check_bookkeeping(
    config_dir: Path, lock_file: str, state_file: str, backups_dir: str, staging_prefix: str, journal_dir: str | None = None,
) -> None:
    """The names the runner itself creates, replaces or deletes in `config_dir` must not be links."""
    for name in (lock_file, state_file, backups_dir, *([journal_dir] if journal_dir else [])):
        if _link(config_dir / name):
            raise _refuse(config_dir / name, "is a symbolic link")
    if config_dir.is_dir():
        backups = config_dir / backups_dir
        for entry in (backups.iterdir() if backups.is_dir() else []):
            if _link(entry):
                raise _refuse(entry, "is a symbolic link")
            if journal_dir and (entry / journal_dir).is_symlink():
                raise _refuse(entry / journal_dir, "is a symbolic link")
            if journal_dir and (entry / journal_dir).is_dir():
                _check_journal(entry / journal_dir)
        for entry in config_dir.glob(f"{staging_prefix}*"):
            if _link(entry):
                raise _refuse(entry, "is a symbolic link")


def _check_journal(folder: Path) -> None:
    """A run's journal folder (journal file and protected data originals) holds real files and folders only."""
    for current, dirs, files in os.walk(folder, followlinks=False):
        for name in dirs + files:
            if _link(Path(current) / name):
                raise _refuse(Path(current) / name, "is a symbolic link")


def _inside(target: Path, root: Path) -> bool:
    return target == root or root in target.parents


def _migrated(parts: tuple[str, ...]) -> bool:
    """Is this path, relative to the config folder, one the migrations read or write?"""
    # a top-level name (a user folder; a link to a top-level file is refused too), or inside a user folder the
    # files and the folder the migrations touch
    return len(parts) == 1 or parts[1] in ("user.yaml", "preferences.json", "agents")


def check_config_tree(config_dir: Path, skip: tuple[str, ...], staging_prefix: str = ".migrating-") -> None:
    """Fail closed on every link of the config tree that is not a plainly harmless relative file link."""
    root = config_dir.resolve()
    for current, dirs, files in os.walk(config_dir, followlinks=False):
        here = Path(current)
        if here == config_dir:
            dirs[:] = [d for d in dirs if d not in skip and not d.startswith(staging_prefix)]
            files[:] = [f for f in files if f not in skip]
        for name in dirs + files:
            path = here / name
            if not _link(path):
                continue
            relative = path.relative_to(config_dir).parts
            if _migrated(relative):
                raise _refuse(path, "is a symbolic link where migrations work")
            if os.path.isabs(os.readlink(path)):
                raise _refuse(path, "is an absolute symbolic link")
            try:
                target = path.resolve(strict=True)
            except (OSError, RuntimeError):
                raise _refuse(path, "is a symbolic link that cannot be resolved") from None
            if not _inside(target, root) or target == root:
                raise _refuse(path, "is a symbolic link that leaves the configuration folder")
            inner = target.relative_to(root).parts
            if not target.is_file():
                raise _refuse(path, "is a symbolic link to something that is not a regular file")
            if inner[0] in skip or inner[0].startswith(staging_prefix) or _migrated(inner):
                raise _refuse(path, "is a symbolic link into bookkeeping or into files migrations change")


def task_files(data_dir: Path):
    """Task records `<data_dir>/<user>/.tasks/<12 hex>.json`, sorted: the one traversal shared by migrations and the guard."""
    if not data_dir.is_dir():
        return
    for user in sorted(data_dir.iterdir()):
        if not _ID_RE.match(user.name):
            continue
        folder = user / ".tasks"
        if folder.is_dir():
            yield from sorted(path for path in folder.glob("*.json") if _TASK_FILE_RE.match(path.name))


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
        if _link(user / ".tasks"):
            raise _refuse(user / ".tasks", "is a symbolic link")
        for agent in user.iterdir():
            if _ID_RE.match(agent.name) and _link(agent):
                raise _refuse(agent, "is a symbolic link")
    for record in task_files(data_dir):
        if _link(record):
            raise _refuse(record, "is a symbolic link")


def partial_restore_evidence(config_dir: Path, data_dir: Path) -> list[Path]:
    """Recognizable RECALL files that exist although there is no state and no user: what a half restore leaves.

    User data (a task record, or anything inside an agent folder of a user folder) and orphan config (a user folder
    with agent files or preferences but no `user.yaml`). Loose files, hidden folders such as `.observability` and empty
    folders are not evidence, so a genuinely empty installation still counts as fresh.
    """
    found: list[Path] = []
    found.extend(task_files(data_dir))
    if data_dir.is_dir():
        for user in sorted(data_dir.iterdir()):
            if _ID_RE.match(user.name) and user.is_dir():
                found.extend(
                    next(agent.iterdir()) for agent in sorted(user.iterdir())
                    if _ID_RE.match(agent.name) and agent.is_dir() and any(agent.iterdir())
                )
    if config_dir.is_dir():
        for user in sorted(config_dir.iterdir()):
            if _ID_RE.match(user.name) and user.is_dir():
                found.extend(
                    path for path in (user / "preferences.json", *sorted((user / "agents").glob("*.yaml")))
                    if path.is_file()
                )
    return found
