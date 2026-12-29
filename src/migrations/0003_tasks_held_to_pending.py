"""Task records: the wake state `held` (a removed cap on automatic wakes) is now `pending`.

The migration takes no lock itself: the runner holds the task store's `.state.lock` while it applies, and writes data
files itself (with a `.bak-m0003` copy) after the configuration validated."""

from __future__ import annotations

from src.migrations.isolation import task_files

ID = "0003_tasks_held_to_pending"
DESCRIPTION = "tasks: wake.state held -> pending"


def apply(ctx) -> dict:
    changed = 0
    for path in task_files(ctx.data_dir):  # the traversal the link guard checks
        record = ctx.read_json(path)
        wake = record.get("wake") if isinstance(record, dict) else None
        if isinstance(wake, dict) and wake.get("state") == "held":
            wake["state"] = "pending"
            ctx.write_json(path, record)
            changed += 1
    return {"task_files_changed": changed}
