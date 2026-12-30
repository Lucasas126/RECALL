"""Apply only what a run changed, and only on top of what the run saw: drift checks and the writer locks.

A run copies the live config tree to a staging folder and records its fingerprints (the baseline). Everything it later
changes is the difference between the staging tree and that baseline, never between the staging tree and the live tree
of that later moment, so a file somebody else added, edited or deleted in the meantime is left alone. A path the run
itself changes (or read to decide something) must still be exactly what the run saw: if not, that is drift and the run
stops before the first live change, or, once started, between two writes, where the journal makes recovery possible.

The check before each write is a check, not a lock: a writer that is not taking the locks below can still slip in
between the check and the rename. The locks only cover the writers that use them (agent store, preferences store, task
store); for any other writer (an editor, a sync tool, a script) the install has to be quiet while a migration runs.
"""

from __future__ import annotations

import os
import re
from contextlib import ExitStack, contextmanager
from pathlib import Path
from typing import Callable, Iterator

from src.migrations import journal
from src.migrations.errors import MigrationError
from src.utils.files import exclusive_file_lock

_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")  # same rule as MigrationContext and the isolation guard


def baseline_of(staging: Path, skip: Callable[[str], bool]) -> tuple[dict[str, dict | None], set[str]]:
    """Fingerprints of the files and links, and the folders, of the staging copy as it was just after it was made."""
    files = {relative: journal.fingerprint(path) for relative, path in journal.tree_entries(staging, skip).items()}
    folders: set[str] = set()
    for current, dirs, _files in os.walk(staging, followlinks=False):
        here = Path(current)
        if here == staging:
            dirs[:] = [d for d in dirs if not skip(d)]
        folders.update((here / d).relative_to(staging).as_posix() for d in dirs if not (here / d).is_symlink())
    return files, folders


def plan_config(
    baseline: dict[str, dict | None], staging: Path, skip: Callable[[str], bool],
) -> dict[str, dict]:
    """What the migrations changed in the staging copy compared with the baseline: relative path -> before/after."""
    staged = {relative: journal.fingerprint(path) for relative, path in journal.tree_entries(staging, skip).items()}
    plan = {}
    for relative in sorted(baseline.keys() | staged.keys()):
        before, after = baseline.get(relative), staged.get(relative)
        if before != after:
            plan[relative] = {"before": before, "after": after}
    return plan


def plan_dirs(baseline_dirs: set[str], staging: Path, skip: Callable[[str], bool]) -> list[str]:
    """Folders the migrations created in the staging copy (not in the baseline), parents first."""
    created = []
    for current, dirs, _files in os.walk(staging, followlinks=False):
        here = Path(current)
        if here == staging:
            dirs[:] = [d for d in dirs if not skip(d)]
        for name in dirs:
            relative = (here / name).relative_to(staging).as_posix()
            if not (here / name).is_symlink() and relative not in baseline_dirs:
                created.append(relative)
    return sorted(created)


def parents_real(root: Path, relative: str) -> bool:
    """No folder between `root` and the file is a link."""
    current = root
    for part in relative.split("/")[:-1]:
        current = current / part
        if current.is_symlink():
            return False
    return True


def drift(what: str) -> MigrationError:
    return MigrationError(
        f"{what} changed while the migration was running (or is not what it started from), so it is not safe to "
        "overwrite it. Stop whatever writes to the configuration or data folders and run the migration again."
    )


def expect(root: Path, relative: str, fingerprint: dict | None, *, shown: str | None = None) -> None:
    """Raise unless `root/relative` is exactly `fingerprint` and no folder on its path is a link."""
    if not parents_real(root, relative):
        raise drift(f"A folder on the path of {shown or relative}")
    if journal.fingerprint(root / relative) != fingerprint:
        raise drift(shown or relative)


@contextmanager
def writer_locks(config_dir: Path, data_dir: Path) -> Iterator[None]:
    """The locks the stores take for their read-modify-write: agent files, preferences and task records, per user.

    Only lock files that already exist are taken (a store creates its lock on first use; creating one here would add
    files to the trees), in sorted order and under the migration lock. A lock path that is a link is refused.
    """
    candidates: list[Path] = []
    if config_dir.is_dir():
        for user in sorted(config_dir.iterdir()):
            if _ID_RE.match(user.name) and (user / "user.yaml").is_file():
                candidates += [user / "agents.lock", user / "preferences.lock"]
    if data_dir.is_dir():
        for user in sorted(data_dir.iterdir()):
            if _ID_RE.match(user.name):
                candidates.append(user / ".tasks" / ".state.lock")
    paths = []
    for path in candidates:
        if path.is_symlink() or path.parent.is_symlink():
            raise MigrationError(f"Refusing to migrate: the lock {path} is a symbolic link. Nothing was changed.")
        if path.is_file():
            paths.append(path)
    with ExitStack() as stack:
        for path in paths:
            stack.enter_context(exclusive_file_lock(path))
        yield


def verify_start(
    *, config_dir: Path, data_dir: Path, backup: Path, baseline: dict[str, dict], config_plan: dict[str, dict],
    data_plan: dict[str, dict], state_file: str, state_before: dict | None, reads: set[str], seen: dict[Path, dict | None],
) -> None:
    """Everything the run depends on is still what it saw, and the protected copies match: raise before arming."""
    for relative, entry in config_plan.items():
        expect(config_dir, relative, entry["before"])
        if entry["before"] is not None and journal.fingerprint(backup / relative) != entry["before"]:
            raise drift(f"{relative} (its backup copy)")
    for relative in sorted(reads):  # files a migration read to decide something: still the same
        expect(config_dir, relative, baseline.get(relative))
    expect(config_dir, state_file, state_before)
    if state_before is not None and journal.fingerprint(backup / state_file) != state_before:
        raise drift(f"{state_file} (its backup copy)")
    for path, fingerprint in seen.items():  # every data file read or written
        relative = path.relative_to(data_dir).as_posix()
        expect(data_dir, relative, fingerprint)
    for entry in data_plan.values():
        bak = entry.get("bak")
        if bak is not None:
            expect(data_dir, bak["path"], bak["before"])


def apply_config(staging: Path, live: Path, plan: dict[str, dict], dirs: list[str]) -> None:
    """Make the planned changes in the live tree: delete, create the folders, then one atomic rename per file.

    Each path is checked immediately before it is written or removed. Nothing else in `live` is read or touched, so it
    can be a mounted volume and unrelated files (and folders somebody emptied or removed) survive.
    """
    for relative, entry in sorted(plan.items()):
        if entry["after"] is None:
            expect(live, relative, entry["before"])
            (live / relative).unlink()
    for relative in dirs:
        folder = live / relative
        if not parents_real(live, relative) or folder.is_symlink() or (folder.exists() and not folder.is_dir()):
            raise drift(f"The folder {relative}")
        folder.mkdir(exist_ok=True)
    for relative, entry in sorted(plan.items()):
        if entry["after"] is None:
            continue
        expect(live, relative, entry["before"])
        source = staging / relative
        if journal.fingerprint(source) != entry["after"]:
            raise MigrationError(f"The staged copy of {relative} changed after it was planned.")
        os.replace(source, live / relative)
