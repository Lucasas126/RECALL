"""Task records: the wake state `held` (a removed cap on automatic wakes) is now `pending`.

The migration takes no lock itself: the runner holds the task store's `.state.lock` while it applies, and writes data
files itself (with a `.bak-m0003` copy) after the configuration validated."""

from __future__ import annotations

from src.migrations.errors import MigrationError
from src.migrations.isolation import task_files
from src.utils.logger import get_logger

logger = get_logger("migrations")

ID = "0003_tasks_held_to_pending"
DESCRIPTION = "tasks: wake.state held -> pending"


def apply(ctx) -> dict:
    changed = 0
    for path in task_files(ctx.data_dir):  # the traversal the link guard checks
        try:
            record = ctx.read_json(path)
        except MigrationError:  # bad JSON or encoding: the store skips such a file too; left as it is
            record = None
        if not isinstance(record, dict):  # historical records may lack fields (kept as they are); only non-objects are skipped
            logger.warning("Skipping malformed task record %s (left untouched).", path.name)  # the name only
            continue
        wake = record.get("wake")
        if isinstance(wake, dict) and wake.get("state") == "held":
            wake["state"] = "pending"
            ctx.write_json(path, record)
            changed += 1
    return {"task_files_changed": changed}
