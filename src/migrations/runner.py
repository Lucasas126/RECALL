"""Runs the pending migrations on a staging copy of the config tree, validates it and swaps it in.

The original configuration is never edited in place: migrations work on a copy, the copy is loaded with the real
loaders, and only then its files replace the live ones (one atomic rename per file, so a mounted `config_dir` works
and a crash never leaves a half-written file). The previous tree is copied to `.backups/` first.
"""

from __future__ import annotations

import functools
import logging
import re
import shutil
import tempfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from src.migrations import delta, isolation, journal, preflight, recovery, restore
from src.migrations.durable import write_text
from src.migrations.context import MigrationContext
from src.migrations.errors import MigrationError, describe_os_error
from src.migrations.registry import Migration, discover
from src.migrations.state import STATE_FILE, State, now_iso, read_state, write_state
from src.migrations.validate import validate_config
from src.utils.files import exclusive_file_lock
from src.utils.logger import get_logger
from src.utils.logjson import log_event
from src.utils.version import app_version

logger = get_logger("migrations")

LOCK_FILE = ".migrate.lock"
BACKUPS_DIR = ".backups"
STAGING_PREFIX = ".migrating-"
STAGING_MARKER = ".migration-staging"  # first file in every staging folder: the proof, with its name, that the folder is ours
STAGING_TEXT = "recall-migration-staging 1\n"
_STAGING_ID = re.compile(r"^\.migrating-\d{8}T\d{6,12}$")
KEEP_BACKUPS = 3
_SKIP = (LOCK_FILE, BACKUPS_DIR, journal.JOURNAL_DIR, journal.RUN_MARKER, STAGING_MARKER)  # reserved top-level names: never copied, backed up or swapped


@dataclass
class RunResult:
    from_version: int
    to_version: int
    applied: list[dict] = field(default_factory=list)  # {"id", "summary"} per migration run
    fresh: bool = False  # a new install stamped at the latest version without running anything
    dry_run: bool = False
    backup: Path | None = None
    data_files: int = 0  # data files written (dry run: that would be written)
    warnings: list[str] = field(default_factory=list)  # problems after the commit that do not undo it


@dataclass
class Status:
    version: int
    latest: int
    pending: list[Migration]
    applied: list[dict]
    newer: bool  # the state on disk is newer than this code
    unfinished: list[tuple[str, str]] = field(default_factory=list)  # `(backup name, journal status)` of runs that did not commit


_RESERVED = (*_SKIP, STATE_FILE)


def _os_errors(function):
    """Turn a file system error into a MigrationError: one short actionable line, never a traceback.

    The text does not claim that nothing changed: an unfinished run is rolled back at the next start.
    """
    @functools.wraps(function)
    def wrapper(*args, **kwargs):
        try:
            return function(*args, **kwargs)
        except OSError as exc:
            raise MigrationError(
                f"File system error during the migration step: {describe_os_error(exc)}. Fix it and start again. A run that "
                "stopped halfway is rolled back at the next start; an interrupted restore is finished by running it again."
            ) from exc
    return wrapper


def _skipped(name: str) -> bool:
    return name in _SKIP or name.startswith(STAGING_PREFIX)


@_os_errors
def status(config_dir: Path, migrations: list[Migration] | None = None) -> Status:
    migrations = discover() if migrations is None else migrations
    state = read_state(config_dir)
    # read only, and consulted even when the state file says "up to date": the state can be written before the commit marker
    return Status(
        state.version, len(migrations), migrations[state.version:], state.applied, state.version > len(migrations),
        journal.unfinished(config_dir, BACKUPS_DIR),
    )


def _copy_tree(source: Path, target: Path, *, exist_ok: bool = False) -> None:
    target.mkdir(parents=True, exist_ok=exist_ok)
    for entry in source.iterdir():
        if _skipped(entry.name):
            continue
        if entry.is_dir() and not entry.is_symlink():
            shutil.copytree(entry, target / entry.name, symlinks=True)
        else:
            shutil.copy2(entry, target / entry.name, follow_symlinks=False)


def _rotate_backups(config_dir: Path) -> list[str]:
    """Keep the newest `KEEP_BACKUPS` committed (or pre-journal) backups and the newest `KEEP_BACKUPS` rolled-back or restored ones.

    Only folders named exactly like a run (`pre-v<n>-<stamp>`) are ever removed; any other name is left alone, and an unfinished run is never removed. Rolled-back runs are a separate, bounded pool, so a loop of failing and
    recovered attempts can neither pile up copies nor push the last good backups out. It runs after the commit, so a
    file system error here is returned as warnings, never raised: an old backup is renamed out of the way first, so a
    half-deleted one can never be mistaken for a run.
    """
    warnings: list[str] = []
    backups = config_dir / BACKUPS_DIR

    def attempt(action: Callable[[], None], what: str) -> None:
        try:
            action()
        except OSError as exc:
            warnings.append(f"Could not remove {what} ({describe_os_error(exc)}); remove it by hand, or it is retried at the next run.")

    def sweep() -> None:
        for entry in sorted(backups.iterdir()):
            if journal.is_tombstone(entry):  # only `.deleting-<run id>` real folders: any other name is somebody else's
                attempt(lambda entry=entry: journal.remove_marked_tree(entry, journal.TOMBSTONE_MARKER), f"the leftover {entry.name}")
        folders = [d for d in journal.run_folders(config_dir, BACKUPS_DIR) if journal.RUN_ID.fullmatch(d.name) and not d.is_symlink()]
        for kinds in ((journal.COMMITTED, "legacy"), (journal.ROLLED_BACK, journal.RESTORED)):
            pool = sorted((d for d in folders if journal.status_of(d) in kinds), key=lambda d: d.name.rsplit("-", 1)[-1])
            for old in pool[:-KEEP_BACKUPS]:
                def remove(old=old) -> None:
                    write_text(old / journal.TOMBSTONE_MARKER, journal.TOMBSTONE_TEXT)  # the proof, before the folder is hidden
                    try:
                        hidden = old.rename(old.with_name(f"{journal.DELETING_PREFIX}{old.name}"))
                    except OSError:
                        (old / journal.TOMBSTONE_MARKER).unlink(missing_ok=True)
                        raise
                    journal.remove_marked_tree(hidden, journal.TOMBSTONE_MARKER)
                attempt(remove, f"the old backup {old.name}")

    if backups.is_dir() and not backups.is_symlink():
        attempt(sweep, "old backups (the backups folder could not be listed)")
    return warnings


def _remove_stale_staging(config_dir: Path) -> None:
    """Remove the staging folders an earlier run left, only those with a generated name AND the marker this runner writes.

    Anything else called `.migrating-*` (a look-alike, a link, a folder somebody made) is kept; the link guard already
    refuses links. A failure to remove is logged and the run goes on: its own staging has a new unique name.
    """
    for entry in sorted(config_dir.glob(f"{STAGING_PREFIX}*")):
        if not _STAGING_ID.fullmatch(entry.name) or not journal.has_marker(entry, STAGING_MARKER, STAGING_TEXT):
            continue
        try:
            journal.remove_marked_tree(entry, STAGING_MARKER)
        except OSError as exc:
            log_event(logger, logging.WARNING, "migrations.staging.cleanup_failed", error_type=type(exc).__name__)  # retried at the next run


def _check_links(config_dir: Path, data_dir: Path) -> None:
    isolation.check_bookkeeping(config_dir, LOCK_FILE, STATE_FILE, BACKUPS_DIR, STAGING_PREFIX, journal.JOURNAL_DIR)
    isolation.check_config_tree(config_dir, _SKIP, STAGING_PREFIX)
    isolation.check_data_tree(data_dir)


def _refuse_partial_restore(config_dir: Path, data_dir: Path) -> None:
    """No state and no user is a fresh install only when nothing recognizable is there: else it is a partial restore."""
    _check_links(config_dir, data_dir)  # a link is refused before anything is discovered through it
    found = isolation.partial_restore_evidence(config_dir, data_dir)
    if found:
        raise MigrationError(
            f"Refusing to stamp {config_dir} as a fresh install: there is no migration state and no user, but "
            f"{found[0]} and {len(found) - 1} more file(s) of RECALL exist. This looks like a partly restored "
            f"installation (data without its configuration, or the other way round). Restore the configuration "
            f"that matches this data (with its {STATE_FILE}) and start again. Nothing was changed."
        )


@_os_errors
def run_pending(
    config_dir: Path, data_dir: Path, *,
    migrations: list[Migration] | None = None,
    validate: Callable[[Path, Path], list[str]] | None = None,
    dry_run: bool = False,
) -> RunResult:
    """Apply the migrations the state file has not seen yet; raises MigrationError and changes nothing on failure.

    A real run holds `<config_dir>/.migrate.lock`, so a second process waits and then finds nothing pending. A dry run
    works on a temporary copy and writes nothing in either tree.
    """
    migrations = discover() if migrations is None else migrations
    validate = validate or validate_config
    latest = len(migrations)
    # links that leave a tree are refused before anything is written: no lock file, staging, backup or swap
    isolation.check_bookkeeping(config_dir, LOCK_FILE, STATE_FILE, BACKUPS_DIR, STAGING_PREFIX, journal.JOURNAL_DIR)
    if not config_dir.is_dir():
        _refuse_partial_restore(config_dir, data_dir)  # before the folder is created
        if dry_run:
            return RunResult(0, latest, fresh=True, dry_run=True)
        config_dir.mkdir(parents=True)
    if dry_run:
        return _run(config_dir, data_dir, migrations, validate, dry_run=True)
    with exclusive_file_lock(config_dir / LOCK_FILE):
        return _run(config_dir, data_dir, migrations, validate, dry_run=False)


def _run(
    config_dir: Path, data_dir: Path, migrations: list[Migration],
    validate: Callable[[Path, Path], list[str]], *, dry_run: bool,
) -> RunResult:
    latest = len(migrations)
    if dry_run:
        journal.refuse_unfinished(config_dir, BACKUPS_DIR)  # a dry run never recovers or writes
    else:
        done = recovery.recover(
            config_dir, data_dir, migrations, backups_dir=BACKUPS_DIR, state_file=STATE_FILE,
            reserved=_RESERVED,
        )  # under the lock, before the state is read and before every shortcut
        if done is not None:
            log_event(logger, logging.WARNING, "migrations.rollback.recovered", count=len(done.restored) + len(done.removed))
            for _warning in _rotate_backups(config_dir):  # keeps a loop of failing attempts bounded
                log_event(logger, logging.WARNING, "migrations.backups.rotation_failed")
    state = read_state(config_dir)
    if state.version > latest:
        raise MigrationError(
            f"The state in {config_dir} is at version {state.version}, but this RECALL only knows migrations up to "
            f"{latest}: it was written by a newer RECALL. Upgrade RECALL, or restore a backup from "
            f"{config_dir / BACKUPS_DIR} (or the one you took before upgrading)."
        )
    if state.version == latest:
        return RunResult(state.version, latest, dry_run=dry_run)
    if not state.exists:
        _check_links(config_dir, data_dir)  # before anything is discovered through a link
    if not state.exists and not MigrationContext(config_dir, data_dir).users():
        _refuse_partial_restore(config_dir, data_dir)
        if not dry_run:
            write_state(config_dir, State(latest, [], True))
            log_event(logger, logging.INFO, "migrations.state.stamped_fresh", version=str(latest))
        return RunResult(0, latest, fresh=True, dry_run=dry_run)

    _check_links(config_dir, data_dir)  # under the lock, before any staging, backup or swap
    unusable = preflight.check(config_dir, data_dir, _skipped, BACKUPS_DIR)  # only reached with migrations pending: a current install is not walked
    if unusable:
        log_event(logger, logging.ERROR, "migrations.preflight.unreadable", count=len(unusable))
        preflight.refuse(unusable, config_dir, data_dir)
    pending = migrations[state.version:]
    result = RunResult(state.version, latest, dry_run=dry_run)
    if dry_run:
        holder = tempfile.TemporaryDirectory(prefix="recall-migrate-")
        staging = Path(holder.name) / "config"
    else:
        _remove_stale_staging(config_dir)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%f")
        staging = config_dir / f"{STAGING_PREFIX}{stamp}"
        holder = None
        staging.mkdir()
        write_text(staging / STAGING_MARKER, STAGING_TEXT)  # before anything else is copied: a crash leaves provably ours
    try:
        _copy_tree(config_dir, staging, exist_ok=True)
        # what the run starts from: the staging copy as just made; every later check compares live files with it
        skip_plan = lambda n: _skipped(n) or n == STATE_FILE  # noqa: E731
        baseline, baseline_dirs = delta.baseline_of(staging, skip_plan)
        state_before = journal.fingerprint(staging / STATE_FILE)
        held: dict = {}
        seen: dict = {}
        reads: set = set()
        applied = list(state.applied)
        for migration in pending:
            ctx = MigrationContext(staging, data_dir, migration.id, held, seen, reads)
            try:
                summary = migration.apply(ctx) or {}
            except Exception as exc:
                raise MigrationError(
                    f"Migration {migration.id} failed: {type(exc).__name__}: {exc}. Nothing was changed."
                ) from exc
            result.applied.append({"id": migration.id, "summary": summary})
            applied.append({"id": migration.id, "at": now_iso(), "app_version": app_version()})
            log_event(logger, logging.INFO, "migrations.migration.applied")
        problems = validate(staging, data_dir)
        if problems:
            raise MigrationError(
                "The configuration does not load after the migrations ("
                + "; ".join(problems[:10]) + (f"; and {len(problems) - 10} more" if len(problems) > 10 else "")
                + "). Nothing was changed."
            )
        result.data_files = len(held)
        if dry_run:
            return result
        _check_links(config_dir, data_dir)  # again: the trees may have changed while the migrations ran
        name = f"pre-v{state.version}-{stamp}"
        backup = config_dir / BACKUPS_DIR / name
        new_state = State(latest, applied, True)
        with delta.writer_locks(config_dir, data_dir):  # the stores' own locks, held until the state is written
            transaction = journal.begin(
                config_dir / BACKUPS_DIR, name, from_version=state.version, to_version=latest,
                migrations=[m.id for m in pending], app_version=app_version(),
            )
            try:
                _copy_tree(config_dir, backup, exist_ok=True)
                data_plan = transaction.protect_data(data_dir, held, seen)
                config_plan = delta.plan_config(baseline, staging, skip_plan)
                delta.verify_start(  # nothing the run depends on changed since it was read: the last check before arming
                    config_dir=config_dir, data_dir=data_dir, backup=backup, baseline=baseline, config_plan=config_plan,
                    data_plan=data_plan, state_file=STATE_FILE, state_before=state_before, reads=reads, seen=seen,
                )
                transaction.arm(
                    config=config_plan, data=data_plan, to_version=latest,
                    dirs_created=delta.plan_dirs(baseline_dirs, staging, _skipped),
                    state_before=state_before,
                    state_after=journal.fingerprint_bytes(new_state.to_json().encode("utf-8")),
                )
            except Exception as exc:
                transaction.abort()
                if isinstance(exc, MigrationError):
                    raise
                raise MigrationError(
                    f"Could not back up the original files ({type(exc).__name__}: {exc}). Nothing was changed."
                ) from exc
            result.backup = backup
            try:
                delta.apply_config(staging, config_dir, config_plan, transaction.record["dirs_created"])
                MigrationContext(config_dir, data_dir, "", held).apply_data_writes(data_plan, transaction.data_originals)
                write_state(config_dir, new_state, guard=lambda: delta.expect(config_dir, STATE_FILE, state_before))
            except Exception as exc:
                raise MigrationError(
                    f"Applying the migrations failed halfway ({type(exc).__name__}: {exc}). The original files are in "
                    f"{backup} (configuration) and {transaction.data_originals} (data); the run is journaled as "
                    "unfinished and RECALL will not start until it is recovered."
                ) from exc
            try:
                transaction.sync_changes(config_dir, data_dir)
                transaction.commit()
            except Exception as exc:
                raise MigrationError(
                    f"The state was written but the journal could not be marked committed ({type(exc).__name__}: {exc}); "
                    f"the run stays unfinished: {backup}."
                ) from exc
        for warning in _rotate_backups(config_dir):
            text = f"The migration is committed (state version {latest}) and stays in effect. {warning}"
            log_event(logger, logging.WARNING, "migrations.backups.rotation_failed")
            result.warnings.append(text)
        return result
    except MigrationError as exc:
        log_event(logger, logging.ERROR, "migrations.run.failed")  # the error text reaches the caller, not the log
        raise
    finally:
        if holder is not None:
            holder.cleanup()
        else:
            shutil.rmtree(staging, ignore_errors=True)


@_os_errors
def list_backups(config_dir: Path) -> tuple[list[restore.BackupInfo], int]:
    """The backups of `config_dir` with their journal status (read only)."""
    return restore.list_backups(config_dir, BACKUPS_DIR)


@_os_errors
def preview_restore(config_dir: Path, data_dir: Path, backup_id: str, migrations: list[Migration] | None = None) -> restore.Preview:
    """What `restore_backup` would change; writes nothing."""
    return restore.preview(
        config_dir, data_dir, backup_id, backups_dir=BACKUPS_DIR, state_file=STATE_FILE, reserved=_RESERVED,
        check_links=_check_links, migrations=migrations,
    )


@_os_errors
def restore_backup(
    config_dir: Path, data_dir: Path, backup_id: str, *, writers_stopped: bool, migrations: list[Migration] | None = None,
) -> recovery.Recovery:
    """Put the originals of one committed run back (offline); see `restore`. Never migrates again."""
    return restore.restore(
        config_dir, data_dir, backup_id, writers_stopped=writers_stopped, backups_dir=BACKUPS_DIR, lock_file=LOCK_FILE,
        state_file=STATE_FILE, reserved=_RESERVED, check_links=_check_links, migrations=migrations,
    )


def migrate_at_startup() -> None:
    """Entry-point hook, before any configuration is loaded: migrate the configured trees or exit with status 1."""
    from src.config.settings import CONFIG_DIR, DATA_DIR

    try:
        result = run_pending(CONFIG_DIR, DATA_DIR)
    except MigrationError as exc:
        log_event(logger, logging.ERROR, "migrations.startup.refused")
        raise SystemExit(f"RECALL cannot start: {exc}") from exc
    if result.applied:
        log_event(logger, logging.INFO, "migrations.state.migrated", version=str(result.to_version))
