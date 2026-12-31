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


def _text(obj: object, *keys: str) -> bool:
    return isinstance(obj, dict) and all(isinstance(obj.get(key), str) for key in keys)


def _readable(record: object) -> bool:
    """Frozen copy of what the task store needs to read a record: an object with text `id`, `status` and `created_at`,
    a `parent` with text `agent_id` and `chat_id`, a `child` with a text `agent_id` and a text or null `chat_id`, and
    `wake` absent, null or an object. Anything else the store skips, so the migration leaves it byte for byte."""
    return (
        _text(record, "id", "status", "created_at")
        and _text(record["parent"] if "parent" in record else None, "agent_id", "chat_id")
        and _text(record.get("child"), "agent_id")
        and isinstance(record["child"].get("chat_id"), (str, type(None)))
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
