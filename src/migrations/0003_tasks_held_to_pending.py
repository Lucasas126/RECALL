"""Task records: the wake state `held` (a removed cap on automatic wakes) is now `pending`.

The migration takes no lock itself: the runner holds the task store's `.state.lock` while it applies, and writes data
files itself (with a `.bak-m0003` copy) after the configuration validated."""

from __future__ import annotations

import logging

from src.migrations.errors import MigrationError
from src.migrations.isolation import task_files
from src.utils.logger import get_logger
from src.utils.logjson import log_event

logger = get_logger("migrations")

ID = "0003_tasks_held_to_pending"
DESCRIPTION = "tasks: wake.state held -> pending"


def _readable(record: object) -> bool:
    """Frozen copy of what the task store needs to read a record (every writer since the task store wrote these fields):
    an object with text `id`, `status` and `created_at`, and `wake` absent, null or an object. Anything else the store
    skips, so the migration leaves it byte for byte as it is."""
    return (
        isinstance(record, dict)
        and all(isinstance(record.get(key), str) for key in ("id", "status", "created_at"))
        and (record.get("wake") is None or isinstance(record["wake"], dict))
    )


def apply(ctx) -> dict:
    changed = 0
    for path in task_files(ctx.data_dir):  # the traversal the link guard checks
        try:
            record = ctx.read_json(path)
        except MigrationError:  # bad JSON or encoding: the store skips such a file too; left as it is
            record = None
        if not _readable(record):
            log_event(logger, logging.WARNING, "migrations.task_record.skipped")  # left untouched; no name or content logged
            continue
        wake = record.get("wake")
        if isinstance(wake, dict) and wake.get("state") == "held":
            wake["state"] = "pending"
            ctx.write_json(path, record)
            changed += 1
    return {"task_files_changed": changed}
