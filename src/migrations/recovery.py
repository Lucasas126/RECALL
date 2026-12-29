"""Automatic, resumable rollback of a migration run that did not finish (see `journal` for the layout).

Called by the runner under the migration lock, before the state file is read. It handles one trusted unfinished run:

1. Validate the journal (format, status, versions, fingerprints, relative safe paths) and the run folder (no links).
2. Verify everything before writing anything: every original copy must exist and match its `before` fingerprint, and
   every live path must still be either exactly `before` (not touched yet) or exactly `after` (written by the run).
   Anything else is drift (someone changed the file, or a different tool did): recovery stops and changes nothing.
3. Restore only the files the run changed, from the protected copies, each with a durable atomic write; a file the run
   created is removed; the folders the swap created are removed when empty; the state file goes last.
4. Mark the journal `rolled_back`, only after every restored file and folder is durable.

Every step is idempotent and judged by fingerprints, so a recovery that is interrupted resumes where it stopped. The
original copies are never modified or removed here. A run still in `preparing` never touched a live file: its partial
folder is simply removed. Several unfinished runs are ambiguous and refused.
"""

from __future__ import annotations

import os
import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from src.migrations import delta, journal
from src.migrations.durable import fsync_dir, write_bytes
from src.migrations.errors import MigrationError
from src.migrations.isolation import _link
from src.migrations.registry import Migration

_HEX = re.compile(r"^[0-9a-f]{64}$")
_NOTHING = "Nothing was changed."


@dataclass
class Recovery:
    run: str
    status: str
    restored: list[str] = field(default_factory=list)  # relative paths put back (config and data)
    removed: list[str] = field(default_factory=list)  # files the run created, now removed


def _fail(run: str, why: str, *, changed: bool = False) -> MigrationError:
    tail = "" if changed else f" {_NOTHING}"
    return MigrationError(
        f"Cannot roll back the migration run {run}: {why}.{tail} The protected originals stay in the run folder; "
        "restore them by hand or ask for help."
    )


# ---------------------------------------------------------------------------------------------- journal validation


def _fingerprint_ok(value: object) -> bool:
    if value is None:
        return True
    if not isinstance(value, dict):
        return False
    if set(value) == {"sha256", "size"}:
        return isinstance(value["sha256"], str) and bool(_HEX.match(value["sha256"])) and type(value["size"]) is int and value["size"] >= 0
    return set(value) == {"link"} and isinstance(value["link"], str)


def _safe_relative(relative: object, reserved: tuple[str, ...]) -> bool:
    if not isinstance(relative, str) or not relative or "\\" in relative or "\0" in relative or relative.startswith("/"):
        return False
    parts = relative.split("/")
    if any(part in ("", ".", "..") for part in parts):
        return False
    return not (parts[0] in reserved or parts[0].startswith(".migrating-"))


def _entries(record: dict, key: str, reserved: tuple[str, ...], run: str) -> dict[str, dict]:
    plan = record.get(key)
    if not isinstance(plan, dict):
        raise _fail(run, f"the journal has no valid {key} plan")
    for relative, entry in plan.items():
        if not _safe_relative(relative, reserved):
            raise _fail(run, f"the journal lists an unsafe {key} path")
        if not isinstance(entry, dict) or not _fingerprint_ok(entry.get("before")) or not _fingerprint_ok(entry.get("after")):
            raise _fail(run, f"the journal has a damaged entry for {relative}")
        if entry["before"] == entry["after"]:
            raise _fail(run, f"the journal entry for {relative} changes nothing")
        bak = entry.get("bak")
        if bak is not None:
            if not isinstance(bak, dict) or not _safe_relative(bak.get("path"), ()) or not all(
                _fingerprint_ok(bak.get(k)) for k in ("before", "after")
            ):
                raise _fail(run, f"the journal has a damaged backup entry for {relative}")
    return plan


_PREPARING_KEYS = {"format", "backup", "from_version", "to_version", "migrations", "app_version", "started_at", "status"}


def _check_preparing(run: str, record: dict, migrations: list[Migration]) -> None:
    """A `preparing` journal is deleted with its folder: be sure it is what this RECALL wrote, nothing more."""
    start, end, ids = record.get("from_version"), record.get("to_version"), record.get("migrations")
    if record.get("format") != journal.FORMAT or record.get("backup") != run or set(record) != _PREPARING_KEYS:
        raise _fail(run, "its preparing journal is not one this RECALL wrote, so its folder is kept")
    if type(start) is not int or type(end) is not int or not 0 <= start < end or not isinstance(ids, list) \
            or end > len(migrations) or [m.id for m in migrations[start:end]] != ids \
            or not isinstance(record.get("app_version"), str) or not isinstance(record.get("started_at"), str):
        raise _fail(run, "its preparing journal does not match the migrations this RECALL knows, so its folder is kept")


@dataclass
class _Plan:
    record: dict
    config: dict[str, dict]
    data: dict[str, dict]
    dirs: list[str]
    state_before: dict | None
    state_after: dict


def _validate(run: str, record: dict, migrations: list[Migration], reserved: tuple[str, ...], state_file: str) -> _Plan:
    if record.get("format") != journal.FORMAT:
        raise _fail(run, f"its journal format ({record.get('format')!r}) is not the one this RECALL understands ({journal.FORMAT})")
    if record.get("backup") != run:
        raise _fail(run, "the journal belongs to another run folder")
    start, end = record.get("from_version"), record.get("to_version")
    ids = record.get("migrations")
    if type(start) is not int or type(end) is not int or not 0 <= start < end or not isinstance(ids, list):
        raise _fail(run, "the journal versions are damaged")
    if end > len(migrations) or [m.id for m in migrations[start:end]] != ids:
        raise _fail(run, f"it moved the state from version {start} to {end} with migrations this RECALL does not know or order differently")
    config = _entries(record, "config", reserved, run)
    data = _entries(record, "data", (), run)
    if state_file in config:
        raise _fail(run, "the journal lists the state file as a config file")
    dirs = record.get("dirs_created")
    if not isinstance(dirs, list) or not all(_safe_relative(d, reserved) for d in dirs):
        raise _fail(run, "the journal has no valid list of created folders")
    state = record.get("state")
    if not isinstance(state, dict) or not _fingerprint_ok(state.get("before")) or not _fingerprint_ok(state.get("after")) \
            or state.get("after") is None or state.get("after_version") != end:
        raise _fail(run, "the journal has no valid state fingerprints")
    return _Plan(record, config, data, sorted(dirs), state["before"], state["after"])


# ---------------------------------------------------------------------------------------------- filesystem checks


def _live_fingerprint(root: Path, relative: str) -> dict | None:
    return journal.fingerprint(root / relative)


def _check_folder_tree(run_dir: Path, run: str) -> None:
    for current, dirs, files in os.walk(run_dir / journal.JOURNAL_DIR, followlinks=False):
        for name in dirs + files:
            if _link(Path(current) / name):
                raise _fail(run, f"{Path(current) / name} in the run folder is a symbolic link")


@dataclass
class _Item:
    live: Path
    relative: str
    original: Path | None  # the protected copy to restore from; None when the file did not exist before
    before: dict | None
    after: dict | None
    kind: str


def _collect(run_dir: Path, plan: _Plan, config_dir: Path, data_dir: Path, run: str, state_file: str) -> list[_Item]:
    """Every file to put back, and the verification of originals and live files; raises before anything is written."""
    items: list[_Item] = []
    drift: list[str] = []
    sources = [
        ("config", config_dir, plan.config, run_dir),
        ("data", data_dir, plan.data, run_dir / journal.JOURNAL_DIR / journal.DATA_DIR),
    ]
    for kind, root, entries, originals in sources:
        for relative, entry in entries.items():
            if not delta.parents_real(root, relative) or not delta.parents_real(originals, relative):
                raise _fail(run, f"a folder on the path of {relative} is a symbolic link")
            original = originals / relative
            if entry["before"] is not None and journal.fingerprint(original) != entry["before"]:
                raise _fail(run, f"the protected original of {relative} is missing or damaged")
            live = _live_fingerprint(root, relative)
            if live not in (entry["before"], entry["after"]):
                drift.append(relative)
                continue
            items.append(_Item(root / relative, relative, original if entry["before"] is not None else None,
                               entry["before"], entry["after"], kind))
            bak = entry.get("bak")
            if bak is not None and bak["before"] is None:  # a `.bak` file the run created: remove it, it holds the original
                bak_live = _live_fingerprint(root, bak["path"])
                if bak_live not in (None, bak["after"]):
                    drift.append(bak["path"])
                else:
                    items.append(_Item(root / bak["path"], bak["path"], None, None, bak["after"], kind))
    state_live = _live_fingerprint(config_dir, state_file)
    if state_live not in (plan.state_before, plan.state_after):
        drift.append(state_file)
    if plan.state_before is not None:
        original = run_dir / state_file
        if journal.fingerprint(original) != plan.state_before:
            raise _fail(run, "the protected original of the state file is missing or damaged")
    if drift:
        listed = ", ".join(sorted(drift)[:10]) + (f" and {len(drift) - 10} more" if len(drift) > 10 else "")
        raise _fail(run, f"these files are neither the original nor what the run wrote (changed since): {listed}")
    items.append(_Item(config_dir / state_file, state_file, run_dir / state_file if plan.state_before else None,
                       plan.state_before, plan.state_after, "state"))
    return items


# ---------------------------------------------------------------------------------------------- restoring


def _ensure_parent(path: Path, root: Path) -> None:
    missing = []
    current = path.parent
    while current != root and not current.exists():
        missing.append(current)
        current = current.parent
    for folder in reversed(missing):
        folder.mkdir()
        fsync_dir(folder.parent)


def _still_ours(item: _Item, root: Path) -> None:
    """Raise unless the live path is still the original or what the run wrote (the check just before a write)."""
    if not delta.parents_real(root, item.relative):
        raise delta.drift(f"A folder on the path of {item.relative}")
    if journal.fingerprint(item.live) not in (item.before, item.after):
        raise delta.drift(item.relative)


def _put_back(item: _Item, root: Path) -> bool:
    """Make `item.live` its original again; True when it had to change.

    The live path is verified again immediately before the write (the verification of all files happened earlier, and
    something may have changed since): a third value is never overwritten, the recovery stops and stays resumable.
    """
    if journal.fingerprint(item.live) == item.before:
        return False
    _still_ours(item, root)
    if item.original is None:
        item.live.unlink()
        fsync_dir(item.live.parent)
        return True
    _ensure_parent(item.live, root)
    guard = lambda: _still_ours(item, root)  # noqa: E731
    if item.before is not None and "link" in item.before:
        temporary = item.live.with_name(f".{item.live.name}-recover.tmp")
        temporary.unlink(missing_ok=True)
        os.symlink(item.before["link"], temporary)
        try:
            guard()
            os.replace(temporary, item.live)
        finally:
            temporary.unlink(missing_ok=True)
        fsync_dir(item.live.parent)
    else:
        write_bytes(item.live, item.original.read_bytes(), item.original.stat().st_mode, guard=guard)
    return True


def recover(
    config_dir: Path, data_dir: Path, migrations: list[Migration], *, backups_dir: str, state_file: str, reserved: tuple[str, ...],
) -> Recovery | None:
    """Roll back the one unfinished run, if there is one; None when there is nothing to recover. Caller holds the lock."""
    runs = journal.unfinished(config_dir, backups_dir)
    if not runs:
        return None
    if len(runs) > 1:
        names = ", ".join(name for name, _ in runs)
        raise MigrationError(
            f"Several migration runs did not finish ({names}), so it is unclear which one to roll back. {_NOTHING} "
            "Keep the folders in the backups folder and ask for help."
        )
    run, status = runs[0]
    run_dir = config_dir / backups_dir / run
    if status == journal.RESTORING:
        journal.refuse_unfinished(config_dir, backups_dir)  # an interrupted restore is finished by `migrate restore`, never here
    if status == "unreadable":
        entries = list((run_dir / journal.JOURNAL_DIR).iterdir()) if (run_dir / journal.JOURNAL_DIR).is_dir() else None
        names = {p.name for p in run_dir.iterdir()}
        if entries in ([], None) and journal.RUN_MARKER in names and names <= {journal.RUN_MARKER, journal.JOURNAL_DIR}:
            shutil.rmtree(run_dir)  # crashed before the first journal was written: nothing exists yet
            return Recovery(run, journal.PREPARING)
        raise _fail(run, "its journal is missing or damaged")
    record = journal.read(run_dir)
    if status == journal.PREPARING:
        _check_preparing(run, record, migrations)
        _check_folder_tree(run_dir, run)
        shutil.rmtree(run_dir)  # no live file was touched before the plan was armed
        fsync_dir(run_dir.parent)
        return Recovery(run, status)

    prepared = prepare(run_dir, record, config_dir, data_dir, migrations, backups_dir=backups_dir, state_file=state_file, reserved=reserved)
    return execute(prepared, config_dir, data_dir, backups_dir, status, journal.Transaction.rolled_back)


@dataclass
class Prepared:
    run: str
    run_dir: Path
    record: dict
    plan: _Plan
    items: list[_Item]


def prepare(
    run_dir: Path, record: dict, config_dir: Path, data_dir: Path, migrations: list[Migration], *,
    backups_dir: str, state_file: str, reserved: tuple[str, ...],
) -> Prepared:
    """Validate the journal and verify originals and live files for one run; raises before anything is written."""
    run = run_dir.name
    plan = _validate(run, record, migrations, reserved, state_file)
    _check_folder_tree(run_dir, run)
    return Prepared(run, run_dir, record, plan, _collect(run_dir, plan, config_dir, data_dir, run, state_file))


def execute(
    prepared: Prepared, config_dir: Path, data_dir: Path, backups_dir: str, status: str,
    finish: Callable[[journal.Transaction], None],
) -> Recovery:
    """Put every file of a prepared run back (idempotent, resumable), then call `finish` on its transaction."""
    plan, items, run = prepared.plan, prepared.items, prepared.run
    result = Recovery(run, status)
    roots = {"config": config_dir, "data": data_dir, "state": config_dir}
    for item in sorted(items, key=lambda i: i.kind == "state"):  # the state file last
        if _put_back(item, roots[item.kind]):
            (result.removed if item.original is None else result.restored).append(item.relative)
    for relative in sorted(plan.dirs, key=lambda r: -r.count("/")):  # folders the swap created, deepest first
        folder = config_dir / relative
        if folder.is_dir() and not folder.is_symlink() and not any(folder.iterdir()):
            folder.rmdir()
            fsync_dir(folder.parent)
    for root in (config_dir, data_dir):
        if root.is_dir():  # the data folder may not exist (a run that changed no data)
            fsync_dir(root)
    for item in items:
        if item.live.parent.is_dir():
            fsync_dir(item.live.parent)
    finish(journal.Transaction.attach(config_dir / backups_dir, run, prepared.record))
    return result
