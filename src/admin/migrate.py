"""Administrator commands for the versioned state migrations.

    python -m src.admin migrate status [--config-dir D] [--data-dir D]
    python -m src.admin migrate run [--dry-run] [--config-dir D] [--data-dir D]
    python -m src.admin migrate backups [--config-dir D] [--data-dir D]
    python -m src.admin migrate restore BACKUP_ID [--dry-run | --confirm-writers-stopped] [--config-dir D] [--data-dir D]

The services run pending migrations themselves at start; `run` does the same by hand. `--config-dir` and `--data-dir`
point at another tree (for example a copy of a real install) so a migration can be rehearsed first; `--dry-run`
migrates a temporary copy, validates it and writes nothing. `backups` lists the backups (read only). `restore` puts a
committed run's originals back, offline: `--dry-run` shows what it would do and writes nothing; the real restore needs
`--confirm-writers-stopped` (RECALL and every other writer of the folders are stopped). It does not migrate again:
start the previous RECALL version afterwards, a newer one would migrate the state forward at its next start.
"""

from __future__ import annotations

import sys
from pathlib import Path

from src.migrations.errors import MigrationError


def add_parsers(sub) -> None:
    migrate = sub.add_parser("migrate", help="show or run the versioned migrations of the persisted state")
    msub = migrate.add_subparsers(dest="migrate_command", required=True)
    status = msub.add_parser("status", help="show the state version and the pending migrations")
    run = msub.add_parser("run", help="apply the pending migrations (backup first, validated, all or nothing)")
    run.add_argument("--dry-run", action="store_true", help="migrate a temporary copy and report; write nothing")
    backups = msub.add_parser("backups", help="list the migration backups and what each can do (read only)")
    restore = msub.add_parser("restore", help="put a committed run's original files back (offline; --dry-run previews)")
    restore.add_argument("backup_id", help="a backup id from `migrate backups`")
    restore.add_argument("--dry-run", action="store_true", help="verify and show what would be restored; write nothing")
    restore.add_argument(
        "--confirm-writers-stopped", action="store_true",
        help="required for a real restore: RECALL (web, Telegram, automations) and any other writer are stopped",
    )
    for parser in (status, run, backups, restore):
        parser.add_argument("--config-dir", type=Path, default=None, help="config tree to use (default: settings.yaml)")
        parser.add_argument("--data-dir", type=Path, default=None, help="data tree to use (default: settings.yaml)")


def _dirs(args) -> tuple[Path, Path]:
    from src.config.settings import CONFIG_DIR, DATA_DIR

    return args.config_dir or CONFIG_DIR, args.data_dir or DATA_DIR


def run(args) -> int:
    from src.migrations.runner import run_pending, status

    config_dir, data_dir = _dirs(args)
    if args.migrate_command == "backups":
        return _backups(config_dir)
    if args.migrate_command == "restore":
        return _restore(args, config_dir, data_dir)
    try:
        if args.migrate_command == "status":
            info = status(config_dir)
            print(f"state version: {info.version} (latest known: {info.latest}) in {config_dir}")
            if info.unfinished:
                name, run_status = info.unfinished[0]
                more = f" ({len(info.unfinished) - 1} more unfinished)" if len(info.unfinished) > 1 else ""
                if run_status == "restoring":
                    action = f"finish it with `migrate restore {name}` (offline, with the previous RECALL version pinned)"
                else:
                    action = "start RECALL or run `migrate run` to roll it back automatically; nothing is changed by this status"
                print(
                    f"error: a migration run did not finish (backup {name}, journal status: {run_status}){more}; {action}. "
                    "The state version above is not trustworthy until then.", file=sys.stderr,
                )
                return 1
            if info.newer:
                print("error: the state was written by a newer RECALL; upgrade or restore a backup.", file=sys.stderr)
                return 1
            for item in info.applied:
                print(f"applied: {item.get('id')} at {item.get('at')} (RECALL {item.get('app_version')})")
            for migration in info.pending:
                print(f"pending: {migration.id} - {migration.description}")
            if not info.pending:
                print("nothing pending")
            return 0
        result = run_pending(config_dir, data_dir, dry_run=args.dry_run)
    except MigrationError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    for warning in result.warnings:
        print(f"warning: {warning}", file=sys.stderr)
    prefix = "dry run: would apply" if args.dry_run else "applied"
    if result.fresh:
        print(f"{'dry run: ' if args.dry_run else ''}fresh install (no users): state stamped at version {result.to_version}, nothing run")
        return 0
    if not result.applied:
        print(f"nothing pending (state version {result.to_version})")
        return 0
    for item in result.applied:
        print(f"{prefix}: {item['id']} {item['summary']}")
    print(f"{result.data_files} data file(s) {'would change' if args.dry_run else 'changed'}")
    if result.backup:
        print(f"state version {result.from_version} -> {result.to_version}; previous configuration saved in {result.backup}")
    else:
        print(f"state version would go {result.from_version} -> {result.to_version}; nothing was written")
    return 0


def _backups(config_dir: Path) -> int:
    from src.migrations.runner import list_backups

    try:
        found, skipped = list_backups(config_dir)
    except MigrationError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    for item in found:
        versions = f"v{item.from_version} -> v{item.to_version}" if item.from_version is not None else "versions unknown"
        counts = f", {item.config_files} config / {item.data_files} data file(s) changed" if item.config_files is not None else ""
        note = "restorable" if item.restorable else "not restorable"
        print(f"{item.id}  {item.status}  {versions}  {item.when or 'time unknown'}{counts}  [{note}]")
    if skipped:
        print(f"{skipped} entr{'y' if skipped == 1 else 'ies'} in the backups folder ignored (not a migration backup)")
    if not found:
        print("no migration backups")
    return 0


def _restore(args, config_dir: Path, data_dir: Path) -> int:
    from src.migrations.runner import preview_restore, restore_backup

    try:
        if args.dry_run:
            plan = preview_restore(config_dir, data_dir, args.backup_id)
            print(f"dry run: restoring {plan.backup} would put the state back from version {plan.to_version} to {plan.from_version}")
            if plan.resuming:
                print("this finishes an interrupted restore")
            for name in plan.restore:
                print(f"would restore: {name}")
            for name in plan.remove:
                print(f"would remove: {name}")
            print(f"{len(plan.restore)} file(s) to restore, {len(plan.remove)} to remove, {plan.already} already original; nothing was written")
            return 0
        done = restore_backup(config_dir, data_dir, args.backup_id, writers_stopped=args.confirm_writers_stopped)
    except MigrationError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(f"restored backup {done.run}: {len(done.restored)} file(s) put back, {len(done.removed)} removed; the backup is kept")
    print(
        "Before starting RECALL again, pin the previous version (the image or checkout that wrote this state): a newer "
        "RECALL migrates the state forward again at its start. Nothing was migrated by this command."
    )
    return 0
