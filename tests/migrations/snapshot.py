"""Snapshot of the JSON schema of every model persisted on disk; see `test_schema_snapshot`.

Regenerate after an intended change (and its migration): `uv run python -m tests.migrations.snapshot --update`.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from pydantic import BaseModel

from src.config.favorites import _Favorites
from src.config.git_pins import _Pins
from src.config.model_profiles import ModelProfiles
from src.config.models import AgentConfig, UserConfig
from src.config.preferences import UserPreferences
from src.core.sources.conversations import (
    ChatApprovalMode, ChatCompactionAuto, ChatModel, ChatOrigin, ChatReasoningEffort, ChatTask, ChatTitle,
)

SNAPSHOT = Path(__file__).with_name("schema_snapshot.json")
COMMAND = "uv run python -m tests.migrations.snapshot --update"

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
}


def current() -> dict:
    return {name: model.model_json_schema() for name, model in sorted(PERSISTED.items())}


def render(schemas: dict) -> str:
    return json.dumps(schemas, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def main(argv: list[str]) -> int:
    if argv != ["--update"]:
        print(f"usage: python -m tests.migrations.snapshot --update  (rewrites {SNAPSHOT.name})")
        return 2
    SNAPSHOT.write_text(render(current()), encoding="utf-8")
    print(f"wrote {SNAPSHOT}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
