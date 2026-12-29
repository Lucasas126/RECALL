"""Offline restore of a committed migration run from its backup (admin command, never automatic).

`list_backups` is read-only. `restore` puts the originals of one trusted, committed run back with the same
verification and writes as the automatic recovery (`recovery.prepare` / `recovery.execute`), under the migration lock
and the stores' locks:

1. The backup id must match the name shape the runner writes and name a real folder (no link) of the backups folder;
   its journal must say `committed` (or `restoring`, to finish an interrupted restore) and name this very folder.
2. No other run may be unfinished. The journal must match the migrations this RECALL knows.
3. Before the first write every protected original must match its fingerprint, and every live file must still be
   exactly the original or exactly what the run wrote. A file edited since (by anyone) stops the restore with nothing
   changed: later work is never overwritten.
4. The journal moves to `restoring`, the files are put back (state file last), then the journal moves to `restored`.
   An interruption leaves `restoring`: nothing starts or migrates until `restore` is run again, which resumes by
   fingerprints. The backup folder is kept. Nothing is migrated again here.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from src.migrations import delta, journal, recovery
from src.migrations.errors import MigrationError
from src.migrations.registry import Migration, discover
from src.utils.files import exclusive_file_lock

_ID = re.compile(r"^pre-v\d{1,6}-\d{8}T\d{6,12}$")  # what the runner writes: pre-v<version>-<UTC stamp>
_WHEN = re.compile(r"^[0-9T:+\-.Z ]{10,40}$")
_NOTHING = "Nothing was changed."


@dataclass
class BackupInfo:
    id: str
    status: str  # a journal status, or legacy / unreadable / unsafe
    from_version: int | None = None
    to_version: int | None = None
    when: str | None = None
    config_files: int | None = None
    data_files: int | None = None

    @property
    def restorable(self) -> bool:
        return self.status in (journal.COMMITTED, journal.RESTORING)


@dataclass
class Preview:
    backup: str
    from_version: int
    to_version: int
    restore: list[str]  # live files that will be put back
    remove: list[str]  # files the run created, to be removed
    already: int  # files already original (an interrupted restore)
    resuming: bool


def _int(value: object) -> int | None:
    return value if type(value) is int and value >= 0 else None


def _count(value: object) -> int | None:
    return len(value) if isinstance(value, dict) else None


def _when(record: dict) -> str | None:
    for key in ("restored_at", "committed_at", "started_at"):
        value = record.get(key)
        if isinstance(value, str) and _WHEN.match(value):
            return value
    return None


def list_backups(config_dir: Path, backups_dir: str) -> tuple[list[BackupInfo], int]:
    """Every backup folder with what its journal says (nothing is read from the copies); also the count of skipped odd names."""
    backups = config_dir / backups_dir
    found: list[BackupInfo] = []
    skipped = 0
    if backups.is_symlink() or not backups.is_dir():
        return found, skipped
    for entry in sorted(backups.iterdir()):
        if not _ID.fullmatch(entry.name):
            skipped += 1
            continue
        if entry.is_symlink() or not entry.is_dir():
            found.append(BackupInfo(entry.name, "unsafe"))
            continue
        status = journal.status_of(entry)
        info = BackupInfo(entry.name, status)
        if status not in ("legacy", "unreadable"):
            record = journal.read(entry)
            info.from_version, info.to_version = _int(record.get("from_version")), _int(record.get("to_version"))
            info.when = _when(record)
            info.config_files, info.data_files = _count(record.get("config")), _count(record.get("data"))
        found.append(info)
    return found, skipped


def _refuse(why: str) -> MigrationError:
    return MigrationError(f"Cannot restore: {why}. {_NOTHING}")


def _select(config_dir: Path, backups_dir: str, backup_id: str) -> tuple[Path, str, dict]:
    """The run folder, its status and journal, after the id and trust checks."""
    if not isinstance(backup_id, str) or not _ID.fullmatch(backup_id):
        raise _refuse("the backup id is not one this RECALL writes (expected pre-v<version>-<stamp>, see `migrate backups`)")
    backups = config_dir / backups_dir
    folder = backups / backup_id
    if backups.is_symlink() or not backups.is_dir():
        raise _refuse("there is no backups folder")
    if folder.is_symlink() or not folder.is_dir():
        raise _refuse(f"backup {backup_id} does not exist or is not a real folder")
    status = journal.status_of(folder)
    if status == "legacy":
        raise _refuse(f"backup {backup_id} was made before journals and has nothing to verify a restore against")
    if status == "unreadable":
        raise _refuse(f"the journal of backup {backup_id} is unreadable")
    if status not in (journal.COMMITTED, journal.RESTORING):
        raise _refuse(f"backup {backup_id} is {status}, only a committed run can be restored")
    others = [(name, st) for name, st in journal.unfinished(config_dir, backups_dir) if name != backup_id]
    if others:
        raise _refuse(f"another migration run did not finish ({others[0][0]}, {others[0][1]}); the situation is ambiguous")
    return folder, status, journal.read(folder)


def _prepare(
    config_dir: Path, data_dir: Path, backup_id: str, migrations: list[Migration], *, backups_dir: str, state_file: str,
    reserved: tuple[str, ...], check_links,
) -> tuple[recovery.Prepared, str]:
    check_links(config_dir, data_dir)
    folder, status, record = _select(config_dir, backups_dir, backup_id)
    if record.get("backup") != backup_id or (status == journal.COMMITTED and not isinstance(record.get("committed_at"), str)):
        raise _refuse(f"the journal of {backup_id} does not belong to that folder or lacks its commit marker")
    prepared = recovery.prepare(
        folder, record, config_dir, data_dir, migrations, backups_dir=backups_dir, state_file=state_file, reserved=reserved,
    )
    return prepared, status


def preview(
    config_dir: Path, data_dir: Path, backup_id: str, *, backups_dir: str, state_file: str, reserved: tuple[str, ...],
    check_links, migrations: list[Migration] | None = None,
) -> Preview:
    """What a restore would do; writes nothing and takes no lock (the real restore verifies again under the locks)."""
    migrations = discover() if migrations is None else migrations
    prepared, status = _prepare(
        config_dir, data_dir, backup_id, migrations, backups_dir=backups_dir, state_file=state_file, reserved=reserved,
        check_links=check_links,
    )
    todo = [i for i in prepared.items if journal.fingerprint(i.live) != i.before]
    return Preview(
        backup_id, prepared.record["from_version"], prepared.record["to_version"],
        sorted(i.relative for i in todo if i.original is not None), sorted(i.relative for i in todo if i.original is None),
        len(prepared.items) - len(todo), status == journal.RESTORING,
    )


def restore(
    config_dir: Path, data_dir: Path, backup_id: str, *, writers_stopped: bool, backups_dir: str, lock_file: str,
    state_file: str, reserved: tuple[str, ...], check_links, migrations: list[Migration] | None = None,
) -> recovery.Recovery:
    """Restore one committed run; raises MigrationError and changes nothing when anything is not exactly as journaled."""
    if not writers_stopped:
        raise _refuse("it needs the explicit confirmation that RECALL and every other writer of these folders is stopped")
    migrations = discover() if migrations is None else migrations
    if not config_dir.is_dir():
        raise _refuse(f"{config_dir} is not a folder")
    check_links(config_dir, data_dir)  # before any lock is opened: a link in place of the lock must not create its target
    with exclusive_file_lock(config_dir / lock_file), delta.writer_locks(config_dir, data_dir):
        prepared, status = _prepare(
            config_dir, data_dir, backup_id, migrations, backups_dir=backups_dir, state_file=state_file, reserved=reserved,
            check_links=check_links,
        )
        transaction = journal.Transaction.attach(config_dir / backups_dir, backup_id, prepared.record)
        if status == journal.COMMITTED:
            transaction.restoring()  # from here an interruption is finished by running restore again
        return recovery.execute(prepared, config_dir, data_dir, backups_dir, status, journal.Transaction.restored)
