"""Snapshot of the JSON schema of every model persisted on disk; see `test_schema_snapshot`.

Regenerate after an intended change (and its migration): `uv run python -m tests.migrations.snapshot --update`.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

from src.config.favorites import _Favorites
from src.config.git_pins import _Pins
from src.config.model_profiles import ModelProfiles
from src.config.models import AgentConfig, UserConfig
from src.config.preferences import UserPreferences
from src.core.sources.conversations import (
    ChatApprovalMode, ChatCompactionAuto, ChatModel, ChatOrigin, ChatReasoningEffort, ChatTask, ChatTitle,
)

SNAPSHOT = Path(__file__).with_name("schema_snapshot.json")
BASELINE = Path(__file__).with_name("schema_baseline.json")  # the schema of the last release; see test_schema_guard
REVIEWS = Path(__file__).with_name("schema_reviews.json")
COMMAND = "uv run python -m tests.migrations.snapshot --update"
TASK_FILE = "<data>/<user>/.tasks/<task id>.json"
# Schemas that are not derived from the code of a release: the baseline keeps what a reviewer wrote (for the task record,
# the wake state `held` that versions up to 0.13 left on disk) and `--rebaseline` never overwrites them.
HAND_MODELLED = {TASK_FILE: "task records are plain dicts in the code; the model is hand-kept and keeps the historical wake state `held`"}


class TaskWake(BaseModel):
    """The `wake` object of a task record (`<data>/<user>/.tasks/<12 hex>.json`). Task records are plain dicts in
    `src/service/tasks.py`, so this hand-kept model is the only schema they have; `test_schema_guard` checks that
    every wake state the code writes is listed here. Keep it in step with the code, then add a migration if a state
    disappears."""

    model_config = ConfigDict(extra="allow")
    state: Literal["none", "pending", "claimed", "delivered", "consumed", "orphaned"]


class TaskRecord(BaseModel):
    """The persisted part of a task record that migrations and the schema guard care about (other keys are free)."""

    model_config = ConfigDict(extra="allow")
    id: str = Field(pattern=r"^[0-9a-f]{12}$")
    wake: Optional[TaskWake] = None

# file -> model; AgentConfig carries the dream schedule, folders, terminal and delegation blocks
PERSISTED: dict[str, type[BaseModel]] = {
    "<user>/user.yaml": UserConfig,
    "<user>/agents/<agent>.yaml": AgentConfig,
    "<user>/preferences.json": UserPreferences,
    "<user>/model-profiles.json": ModelProfiles,
    "<user>/openrouter-favorites.json": _Favorites,
    "<user>/git-project-pins.json": _Pins,
    "<chat>.model.json": ChatModel,
    "<chat>.effort.json": ChatReasoningEffort,
    "<chat>.approval.json": ChatApprovalMode,
    "<chat>.compaction.json": ChatCompactionAuto,
    "<chat>.title.json": ChatTitle,
    "<chat>.origin.json": ChatOrigin,
    "<chat>.task.json": ChatTask,
    "<data>/<user>/.tasks/<task id>.json": TaskRecord,
}


def current() -> dict:
    return {name: model.model_json_schema() for name, model in sorted(PERSISTED.items())}


def render(schemas: dict) -> str:
    return json.dumps(schemas, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def main(argv: list[str]) -> int:
    if argv == ["--update"]:
        SNAPSHOT.write_text(render(current()), encoding="utf-8")
        print(f"wrote {SNAPSHOT}")
        return 0
    if len(argv) == 2 and argv[0] == "--rebaseline":
        # only on a release: run it from an archive of that release tag (docs/architecture/migrations.md), never to make a failing guard pass
        schemas = current()
        if BASELINE.exists():  # hand-modelled entries are kept as the reviewers left them
            schemas.update({name: json.loads(BASELINE.read_text(encoding="utf-8"))["schemas"][name] for name in HAND_MODELLED})
        text = json.dumps({"release": argv[1], "hand_modelled": HAND_MODELLED, "schemas": schemas}, indent=2, sort_keys=True, ensure_ascii=False)
        BASELINE.write_text(text + "\n", encoding="utf-8")
        print(f"wrote {BASELINE} for release {argv[1]}")
        return 0
    print(f"usage: python -m tests.migrations.snapshot --update | --rebaseline <release>  (rewrites {SNAPSHOT.name} | {BASELINE.name})")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
