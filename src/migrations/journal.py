"""Transaction journal and protected original backup of one migration run.

Layout inside `<config_dir>/.backups/pre-v<old>-<stamp>/` (one folder per run, so it rotates as a unit):

    <the whole config tree as it was>       the config originals (the folder the runner always made)
    .migration-journal/journal.json         the plan and the status of the run
    .migration-journal/data/<relative>      the original of every data file the run changes; a file that did not
                                            exist is recorded as absent in the journal, not copied

The journal holds relative paths only (config paths relative to the config folder, data paths to the data folder) and
a before/after fingerprint for each file the run changes, so a later recovery can tell "still original", "already
migrated" and "changed by someone else" apart without reading the copies. Status flow:

    preparing -> applying -> committed       the marker is written only after the state file was written
    committed -> restoring -> restored       an admin `migrate restore`; `restoring` is unfinished until it is run again
    preparing -> (run folder removed)        failed before the first live change; nothing to recover

A run left in `preparing` or `applying`, or with an unreadable journal, is unfinished: the runner refuses to start
and to dry-run until it is recovered, and the rotation never removes it. The copies and the journal are written once,
under the migration lock, and never overwritten. Every run folder this RECALL creates starts with a small marker file
(`.migration-run`, next to the journal folder, durable before anything else) so that a run folder which lost its whole
journal folder is still recognised as one of these runs: it reads as `unreadable` (unfinished, refused, never rotated),
not as finished. Only a backup folder with neither marker nor journal is a legacy (made before journals, finished) one.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from src.migrations.durable import fsync_dir, fsync_file, fsync_tree, write_text
from src.migrations.errors import MigrationError

JOURNAL_DIR = ".migration-journal"  # reserved name inside every run folder, and at the top of the config tree
RUN_MARKER = ".migration-run"  # written first in every run folder: tells a run of this format from a legacy backup
DELETING_PREFIX = ".deleting-"  # a finished backup renamed to `.deleting-<run id>` while it is removed
TOMBSTONE_MARKER = ".migration-deleting"  # written inside a backup before it is renamed to `.deleting-<run id>`: the proof it is ours
TOMBSTONE_TEXT = "recall-migration-backup-removal 1\n"
RUN_ID = re.compile(r"^pre-v\d{1,6}-\d{8}T\d{6,12}$")  # the only names the runner gives a run folder: pre-v<version>-<UTC stamp>
JOURNAL_FILE = "journal.json"
DATA_DIR = "data"
FORMAT = 2

PREPARING, APPLYING, COMMITTED, ROLLED_BACK = "preparing", "applying", "committed", "rolled_back"
RESTORING, RESTORED = "restoring", "restored"  # an admin restore of a committed run: under way, finished
FINISHED = (COMMITTED, ROLLED_BACK, RESTORED)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def fingerprint_bytes(data: bytes) -> dict:
    return {"sha256": hashlib.sha256(data).hexdigest(), "size": len(data)}


def fingerprint(path: Path) -> dict | None:
    """What a recovery compares: a file's hash and size, a link's target, or None when nothing is there."""
    if path.is_symlink():
        return {"link": os.readlink(path)}
    if not path.exists():
        return None
    if path.is_dir():
        return {"dir": True}
    return fingerprint_bytes(path.read_bytes())


def tree_entries(root: Path, skip: Callable[[str], bool]) -> dict[str, Path]:
    """Files and links under `root` by relative posix path (links not followed); `skip` filters top-level names."""
    found: dict[str, Path] = {}
    for current, dirs, files in os.walk(root, followlinks=False):
        here = Path(current)
        if here == root:
            dirs[:] = [d for d in dirs if not skip(d)]
            files[:] = [f for f in files if not skip(f)]
        for name in files + [d for d in dirs if (here / d).is_symlink()]:
            found[(here / name).relative_to(root).as_posix()] = here / name
    return found


def journal_dir(backups: Path, name: str) -> Path:
    return backups / name / JOURNAL_DIR


def read(run_dir: Path) -> dict:
    """The journal record of a run folder; MigrationError when it is missing or damaged."""
    path = run_dir / JOURNAL_DIR / JOURNAL_FILE
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(record, dict) or record.get("status") not in (PREPARING, APPLYING, COMMITTED, ROLLED_BACK, RESTORING, RESTORED):
            raise ValueError("unexpected content")
    except (OSError, ValueError, UnicodeError) as exc:
        raise MigrationError(f"The migration journal {path} is unreadable ({exc}).") from exc
    return record


def _exists(path: Path) -> bool:
    return path.exists() or path.is_symlink()


def status_of(run_dir: Path) -> str | None:
    """`committed`, `applying`, `preparing`; `legacy` for a backup made before journals; `unreadable` when damaged."""
    if not _exists(run_dir / JOURNAL_DIR) and not _exists(run_dir / RUN_MARKER):
        return "legacy"
    try:
        return read(run_dir)["status"]
    except MigrationError:
        return "unreadable"


def has_marker(folder: Path, marker: str, text: str) -> bool:
    """Is `folder` a real folder holding `marker` as a regular file with exactly `text`? (A name alone is no proof.)"""
    try:
        path = folder / marker
        return folder.is_dir() and not folder.is_symlink() and path.is_file() and not path.is_symlink() and path.read_text(encoding="utf-8") == text
    except (OSError, UnicodeError):
        return False


def is_tombstone(path: Path) -> bool:
    """A real folder named `.deleting-<run id>` that holds the removal marker: what rotation left when a removal was interrupted."""
    name = path.name
    return (
        name.startswith(DELETING_PREFIX) and bool(RUN_ID.fullmatch(name[len(DELETING_PREFIX):]))
        and has_marker(path, TOMBSTONE_MARKER, TOMBSTONE_TEXT)
    )


def is_hidden_name(path: Path) -> bool:
    """A `.deleting-<run id>` folder, owned or not: never a run, never listed, never classified."""
    return path.name.startswith(DELETING_PREFIX) and bool(RUN_ID.fullmatch(path.name[len(DELETING_PREFIX):]))


def remove_marked_tree(folder: Path, marker: str) -> None:
    """Delete `folder` (links are removed, never followed), its `marker` last: an interrupted removal stays provably ours."""
    for entry in folder.iterdir():
        if entry.name == marker:
            continue
        if entry.is_dir() and not entry.is_symlink():
            shutil.rmtree(entry)
        else:
            entry.unlink()
    (folder / marker).unlink()
    folder.rmdir()


def run_folders(config_dir: Path, backups_dir: str = ".backups") -> list[Path]:
    backups = config_dir / backups_dir
    if not backups.is_dir():
        return []
    return sorted(d for d in backups.iterdir() if d.is_dir() and not is_hidden_name(d))


def unfinished(config_dir: Path, backups_dir: str = ".backups") -> list[tuple[str, str]]:
    """`(backup name, status)` of every run that did not commit, sorted by name."""
    found = []
    for folder in run_folders(config_dir, backups_dir):
        status = status_of(folder)
        if status not in (*FINISHED, "legacy"):
            found.append((folder.name, status))
    return found


def is_empty_remnant(folder: Path) -> bool:
    """A run folder that holds only its marker and an empty (or missing) journal folder: the run died before writing anything."""
    try:
        names = {entry.name for entry in folder.iterdir()}
        inner = folder / JOURNAL_DIR
        if inner.is_symlink() or (inner.exists() and not inner.is_dir()):
            return False
        inner_names = list(inner.iterdir()) if inner.is_dir() else []
        marker = folder / RUN_MARKER
        if marker.is_symlink() or not marker.is_file() or marker.read_text(encoding="utf-8") != f"{FORMAT}\n":
            return False  # a folder, a link or other content under the marker's name is not ours
        return names <= {RUN_MARKER, JOURNAL_DIR} and not inner_names
    except (OSError, UnicodeError):
        return False


def refuse_unfinished(config_dir: Path, backups_dir: str = ".backups") -> None:
    """Raise when an earlier run did not finish. Recovery is not implemented yet: nothing may start on top of it."""
    runs = unfinished(config_dir, backups_dir)
    if not runs:
        return
    name, status = runs[0]
    folder = config_dir / backups_dir / name
    if status == RESTORING:
        raise MigrationError(
            f"An admin restore of backup {name} did not finish. Finish it with `migrate restore {name}` (offline, with the "
            "previous RECALL version pinned); nothing starts and nothing is migrated until then. Nothing was changed."
        )
    if status == "unreadable" and is_empty_remnant(folder):
        raise MigrationError(
            f"An empty run folder {folder} is left from a migration run that failed before it wrote anything (it holds no "
            "copies and no plan). A dry run never removes it; start RECALL or run `migrate run` to clean it up. Nothing was changed."
        )
    raise MigrationError(
        f"A previous migration run did not finish (backup {name}, journal status: {status}"
        + (f"; {len(runs) - 1} more unfinished" if len(runs) > 1 else "")
        + f"). The original configuration is in {folder} and the original data files in "
        f"{folder / JOURNAL_DIR / DATA_DIR}. A dry run never recovers; start RECALL or run `migrate run` to roll the run back "
        "automatically. Nothing was changed."
    )


class Transaction:
    """One run's journal; every status change rewrites `journal.json` atomically and durably."""

    def __init__(self, backups: Path, name: str, record: dict) -> None:
        self.backups = backups
        self.name = name
        self.folder = backups / name
        self.dir = self.folder / JOURNAL_DIR
        self.record = record

    @classmethod
    def attach(cls, backups: Path, name: str, record: dict) -> "Transaction":
        """The transaction of an existing run folder, to finish it (recovery)."""
        return cls(backups, name, record)

    @property
    def data_originals(self) -> Path:
        return self.dir / DATA_DIR

    def _save(self, status: str, **extra) -> None:
        self.record.update(extra, status=status)
        write_text(self.dir / JOURNAL_FILE, json.dumps(self.record, indent=2, ensure_ascii=False) + "\n")

    def protect_data(
        self, data_dir: Path, held: dict[Path, tuple[str, str]], seen: dict[Path, dict | None],
    ) -> dict[str, dict]:
        """Copy the original of every held data file next to the journal; returns the data plan (not yet saved).

        The original is what the migration first saw (`seen`), not what the file holds now: if the file changed since,
        the copy does not match and the run stops. A file the migration rewrote with the same bytes is not in the plan.
        """
        plan = {}
        for path, (text, migration_id) in held.items():
            relative = path.relative_to(data_dir).as_posix()
            before = seen[path] if path in seen else fingerprint(path)
            after = fingerprint_bytes(text.encode("utf-8"))
            if before == after:
                continue
            if before is not None:
                if "sha256" not in before:
                    raise MigrationError(f"Cannot protect {relative}: it is not a regular file.")
                target = self.data_originals / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(path, target)
                if fingerprint(target) != before:
                    raise MigrationError(f"{relative} changed while the migration was running, so it is not safe to overwrite it.")
            plan[relative] = {"before": before, "after": after, "migration": migration_id}
            if before is not None:
                bak = path.with_name(f"{path.name}.bak-m{migration_id.split('_', 1)[0]}")
                bak_before = seen[bak] if bak in seen else fingerprint(bak)  # an existing `.bak` is kept; otherwise the run writes the original bytes
                plan[relative]["bak"] = {
                    "path": bak.relative_to(data_dir).as_posix(), "before": bak_before,
                    "after": before if bak_before is None else bak_before,
                }
        return plan

    def arm(
        self, *, config: dict[str, dict], data: dict[str, dict], dirs_created: list[str],
        state_before: dict | None, state_after: dict, to_version: int,
    ) -> None:
        """Make the copies and the complete plan durable, then mark the run `applying`: the first live change may follow."""
        fsync_tree(self.folder)
        fsync_dir(self.backups)
        self._save(
            APPLYING, config=config, data=data, dirs_created=dirs_created,
            state={"before": state_before, "after": state_after, "after_version": to_version},
        )

    def sync_changes(self, config_dir: Path, data_dir: Path) -> None:
        """Make every live file and folder the run changed durable; called before the commit marker."""
        folders: set[Path] = {config_dir}
        for root, plan in ((config_dir, self.record["config"]), (data_dir, self.record["data"])):
            for relative, entry in plan.items():
                for path in (root / relative, *([root / entry["bak"]["path"]] if entry.get("bak") else [])):
                    if path.is_file() and not path.is_symlink():
                        fsync_file(path)
                    folders.add(path.parent)
        for relative in self.record["dirs_created"]:
            folders.add((config_dir / relative).parent)
            folders.add(config_dir / relative)
        for folder in sorted(folders):
            if folder.is_dir():
                fsync_dir(folder)

    def commit(self) -> None:
        """The state file was written: mark the run committed (the only marker that lets the backup rotate)."""
        self._save(COMMITTED, committed_at=_now())

    def rolled_back(self) -> None:
        """Recovery restored every original: the run is finished and its backup may rotate."""
        self._save(ROLLED_BACK, rolled_back_at=_now())

    def restoring(self) -> None:
        """An admin restore verified everything and is about to put the originals back (resumable from here)."""
        self._save(RESTORING, restoring_at=_now())

    def restored(self) -> None:
        """The restore put every original back and made it durable; the backup itself is kept."""
        self._save(RESTORED, restored_at=_now())

    def abort(self) -> None:
        """Failed before the first live change: nothing was modified, so the partial run folder is removed."""
        shutil.rmtree(self.folder)


def begin(
    backups: Path, name: str, *, from_version: int, to_version: int, migrations: list[str], app_version: str,
) -> Transaction:
    """Create the run folder and its first journal (`preparing`); refuses to touch a run that already exists."""
    folder = backups / name
    if folder.exists() or folder.is_symlink():
        raise MigrationError(f"Backup {name} already exists in {backups}; it is never overwritten.")
    made_backups = not backups.exists()
    try:
        backups.mkdir(exist_ok=True)
        folder.mkdir()
        write_text(folder / RUN_MARKER, f"{FORMAT}\n")  # before the journal folder: losing the journal must not read as legacy
        (folder / JOURNAL_DIR).mkdir()
        record = {
            "format": FORMAT, "backup": name, "from_version": from_version, "to_version": to_version,
            "migrations": migrations, "app_version": app_version, "started_at": _now(),
        }
        transaction = Transaction(backups, name, record)
        transaction._save(PREPARING)
        fsync_dir(backups)
    except BaseException:
        _discard_new_artifacts(backups, folder, made_backups)
        raise
    return transaction


def _discard_new_artifacts(backups: Path, folder: Path, made_backups: bool) -> None:
    """Remove what `begin` itself created, but only when the folder holds nothing else (never `rmtree`).

    Anything unexpected keeps the folder as it is: with its marker it reads as an unfinished run and blocks until it is
    handled, the same as a crash at that point.
    """
    try:
        if not folder.is_dir() or folder.is_symlink():
            return
        names = {entry.name for entry in folder.iterdir()}
        inner = folder / JOURNAL_DIR
        inner_names = {entry.name for entry in inner.iterdir()} if inner.is_dir() and not inner.is_symlink() else set()
        if not names <= {RUN_MARKER, JOURNAL_DIR} or not inner_names <= {JOURNAL_FILE}:
            return
        for path in (inner / JOURNAL_FILE, folder / RUN_MARKER):
            path.unlink(missing_ok=True)
        if inner.is_dir():
            inner.rmdir()
        folder.rmdir()
        if made_backups:
            backups.rmdir()  # only when empty: rmdir refuses otherwise
    except OSError:
        pass  # the original error is the one to report; what is left blocks like a crash at that point
