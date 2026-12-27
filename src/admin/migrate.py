"""Administrator commands for the versioned state migrations.

    python -m src.admin migrate status [--config-dir D] [--data-dir D]
    python -m src.admin migrate run [--dry-run] [--config-dir D] [--data-dir D]

The services run pending migrations themselves at start; `run` does the same by hand. `--config-dir` and `--data-dir`
point at another tree (for example a copy of a real install) so a migration can be rehearsed first; `--dry-run`
migrates a temporary copy, validates it and writes nothing.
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
    for parser in (status, run):
        parser.add_argument("--config-dir", type=Path, default=None, help="config tree to use (default: settings.yaml)")
        parser.add_argument("--data-dir", type=Path, default=None, help="data tree to use (default: settings.yaml)")


def _dirs(args) -> tuple[Path, Path]:
    from src.config.settings import CONFIG_DIR, DATA_DIR

    return args.config_dir or CONFIG_DIR, args.data_dir or DATA_DIR


def run(args) -> int:
    from src.migrations.runner import run_pending, status

    config_dir, data_dir = _dirs(args)
    try:
        if args.migrate_command == "status":
            info = status(config_dir)
            print(f"state version: {info.version} (latest known: {info.latest}) in {config_dir}")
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
