"""Runs the pending migrations on a staging copy of the config tree, validates it and swaps it in.

The original configuration is never edited in place: migrations work on a copy, the copy is loaded with the real
loaders, and only then its files replace the live ones (one atomic rename per file, so a mounted `config_dir` works
and a crash never leaves a half-written file). The previous tree is copied to `.backups/` first.
"""

from __future__ import annotations

import filecmp
import os
import shutil
import tempfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from src.migrations import isolation, journal, recovery
from src.migrations.context import MigrationContext
from src.migrations.errors import MigrationError
from src.migrations.registry import Migration, discover
from src.migrations.state import STATE_FILE, State, now_iso, read_state, write_state
from src.migrations.validate import validate_config
from src.utils.files import exclusive_file_lock
from src.utils.logger import get_logger
from src.utils.version import app_version

logger = get_logger("migrations")

LOCK_FILE = ".migrate.lock"
BACKUPS_DIR = ".backups"
STAGING_PREFIX = ".migrating-"
KEEP_BACKUPS = 3
_SKIP = (LOCK_FILE, BACKUPS_DIR, journal.JOURNAL_DIR)  # reserved top-level names: never copied, backed up or swapped


@dataclass
class RunResult:
    from_version: int
    to_version: int
    applied: list[dict] = field(default_factory=list)  # {"id", "summary"} per migration run
    fresh: bool = False  # a new install stamped at the latest version without running anything
    dry_run: bool = False
    backup: Path | None = None
    data_files: int = 0  # data files written (dry run: that would be written)


@dataclass
class Status:
    version: int
    latest: int
    pending: list[Migration]
    applied: list[dict]
    newer: bool  # the state on disk is newer than this code



def _skipped(name: str) -> bool:
    return name in _SKIP or name.startswith(STAGING_PREFIX)


def status(config_dir: Path, migrations: list[Migration] | None = None) -> Status:
    migrations = discover() if migrations is None else migrations
    state = read_state(config_dir)
    return Status(state.version, len(migrations), migrations[state.version:], state.applied, state.version > len(migrations))


def _copy_tree(source: Path, target: Path, *, exist_ok: bool = False) -> None:
    target.mkdir(parents=True, exist_ok=exist_ok)
    for entry in source.iterdir():
        if _skipped(entry.name):
            continue
        if entry.is_dir() and not entry.is_symlink():
            shutil.copytree(entry, target / entry.name, symlinks=True)
        else:
            shutil.copy2(entry, target / entry.name, follow_symlinks=False)


def _same(a: Path, b: Path) -> bool:
    if a.is_symlink() or b.is_symlink():
        return a.is_symlink() and b.is_symlink() and os.readlink(a) == os.readlink(b)
    return filecmp.cmp(a, b, shallow=False)


def _exists(path: Path) -> bool:
    return path.exists() or path.is_symlink()


def _swap_in(staging: Path, live: Path) -> None:
    """Make `live` hold what `staging` holds, file by file (one atomic rename each); the state file is left alone.

    Only the contents are touched, never `live` itself, so it can be a mounted volume.
    """
    wanted = {Path(root).relative_to(staging) / name for root, dirs, files in os.walk(staging) for name in dirs + files}
    for root, dirs, files in os.walk(staging):
        relative = Path(root).relative_to(staging)
        for name in dirs:
            if not (Path(root) / name).is_symlink():
                (live / relative / name).mkdir(parents=True, exist_ok=True)
        for name in files + [d for d in dirs if (Path(root) / d).is_symlink()]:
            if relative == Path(".") and name == STATE_FILE:
                continue
            source, target = Path(root) / name, live / relative / name
            if _exists(target) and not target.is_dir() and _same(source, target):
                continue
            os.replace(source, target)
    for root, dirs, files in os.walk(live, topdown=False):
        relative = Path(root).relative_to(live)
        top = relative.parts[0] if relative.parts else None
        if top is not None and _skipped(top):
            continue
        for name in files + [d for d in dirs if (Path(root) / d).is_symlink()]:
            if relative == Path(".") and (_skipped(name) or name == STATE_FILE):
                continue
            if relative / name not in wanted:
                (Path(root) / name).unlink()
        for name in dirs:
            path = Path(root) / name
            if relative == Path(".") and _skipped(name):
                continue
            if not path.is_symlink() and relative / name not in wanted:
                shutil.rmtree(path)


def _rotate_backups(config_dir: Path) -> None:
    """Keep the newest `KEEP_BACKUPS` committed (or pre-journal) backups and the newest `KEEP_BACKUPS` rolled-back ones.

    An unfinished run is never removed. Rolled-back runs are a separate, bounded pool, so a loop of failing and
    recovered attempts can neither pile up copies nor push the last good backups out.
    """
    folders = journal.run_folders(config_dir, BACKUPS_DIR)
    for kinds in ((journal.COMMITTED, "legacy"), (journal.ROLLED_BACK,)):
        pool = sorted((d for d in folders if journal.status_of(d) in kinds), key=lambda d: d.name.rsplit("-", 1)[-1])
        for old in pool[:-KEEP_BACKUPS]:
            shutil.rmtree(old)


def _remove_stale_staging(config_dir: Path) -> None:
    for entry in config_dir.glob(f"{STAGING_PREFIX}*"):
        shutil.rmtree(entry, ignore_errors=True)


def _check_links(config_dir: Path, data_dir: Path) -> None:
    isolation.check_bookkeeping(config_dir, LOCK_FILE, STATE_FILE, BACKUPS_DIR, STAGING_PREFIX, journal.JOURNAL_DIR)
    isolation.check_config_tree(config_dir, _SKIP, STAGING_PREFIX)
    isolation.check_data_tree(data_dir)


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
            reserved=(LOCK_FILE, BACKUPS_DIR, journal.JOURNAL_DIR, STATE_FILE),
        )  # under the lock, before the state is read and before every shortcut
        if done is not None:
            logger.warning(
                "Rolled back the unfinished migration run %s (journal status %s): %d file(s) restored, %d removed.",
                done.run, done.status, len(done.restored), len(done.removed),
            )
            _rotate_backups(config_dir)  # keeps a loop of failing attempts bounded
    state = read_state(config_dir)
    if state.version > latest:
        raise MigrationError(
            f"The state in {config_dir} is at version {state.version}, but this RECALL only knows migrations up to "
            f"{latest}: it was written by a newer RECALL. Upgrade RECALL, or restore a backup from "
            f"{config_dir / BACKUPS_DIR} (or the one you took before upgrading)."
        )
    if state.version == latest:
        return RunResult(state.version, latest, dry_run=dry_run)
    if not state.exists and not MigrationContext(config_dir, data_dir).users():
        if not dry_run:
            write_state(config_dir, State(latest, [], True))
            logger.info("Fresh install: state stamped at version %d.", latest)
        return RunResult(0, latest, fresh=True, dry_run=dry_run)

    _check_links(config_dir, data_dir)  # under the lock, before any staging, backup or swap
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
    try:
        _copy_tree(config_dir, staging)
        held: dict = {}
        applied = list(state.applied)
        for migration in pending:
            ctx = MigrationContext(staging, data_dir, migration.id, held)
            try:
                summary = migration.apply(ctx) or {}
            except Exception as exc:
                raise MigrationError(
                    f"Migration {migration.id} failed: {type(exc).__name__}: {exc}. Nothing was changed."
                ) from exc
            result.applied.append({"id": migration.id, "summary": summary})
            applied.append({"id": migration.id, "at": now_iso(), "app_version": app_version()})
            logger.info("Migration %s done on the staging copy: %s", migration.id, summary)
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
        transaction = journal.begin(
            config_dir / BACKUPS_DIR, name, from_version=state.version, to_version=latest,
            migrations=[m.id for m in pending], app_version=app_version(),
        )
        try:
            _copy_tree(config_dir, backup, exist_ok=True)
            data_plan = transaction.protect_data(data_dir, held)
            config_plan = journal.plan_config(config_dir, staging, lambda n: _skipped(n) or n == STATE_FILE)
            new_state = State(latest, applied, True)
            transaction.arm(
                config=config_plan, data=data_plan, to_version=latest,
                dirs_created=journal.plan_dirs(config_dir, staging, _skipped),
                state_before=journal.fingerprint(config_dir / STATE_FILE),
                state_after=journal.fingerprint_bytes(new_state.to_json().encode("utf-8")),
            )
        except Exception as exc:
            transaction.abort()
            raise MigrationError(
                f"Could not back up the original files ({type(exc).__name__}: {exc}). Nothing was changed."
            ) from exc
        result.backup = backup
        try:
            _swap_in(staging, config_dir)
            MigrationContext(config_dir, data_dir, "", held).apply_data_writes()
            write_state(config_dir, new_state)
        except Exception as exc:
            raise MigrationError(
                f"Applying the migrations failed halfway ({type(exc).__name__}: {exc}). The original files are in "
                f"{backup} (configuration) and {transaction.data_originals} (data); the run is journaled as unfinished "
                "and RECALL will not start until it is recovered."
            ) from exc
        try:
            transaction.sync_changes(config_dir, data_dir)
            transaction.commit()
        except Exception as exc:
            raise MigrationError(
                f"The state was written but the journal could not be marked committed ({type(exc).__name__}: {exc}); "
                f"the run stays unfinished: {backup}."
            ) from exc
        _rotate_backups(config_dir)
        return result
    except MigrationError as exc:
        logger.error("%s", exc)
        raise
    finally:
        if holder is not None:
            holder.cleanup()
        else:
            shutil.rmtree(staging, ignore_errors=True)


def migrate_at_startup() -> None:
    """Entry-point hook, before any configuration is loaded: migrate the configured trees or exit with status 1."""
    from src.config.settings import CONFIG_DIR, DATA_DIR

    try:
        result = run_pending(CONFIG_DIR, DATA_DIR)
    except MigrationError as exc:
        logger.error("Refusing to start: %s", exc)
        raise SystemExit(f"RECALL cannot start: {exc}") from exc
    if result.applied:
        logger.info("State migrated from version %d to %d.", result.from_version, result.to_version)
