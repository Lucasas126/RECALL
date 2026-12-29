"""The state file `<config_dir>/.state-version.json`: the global version of the persisted state."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from src.migrations.errors import MigrationError
from src.migrations.durable import write_text

STATE_FILE = ".state-version.json"


@dataclass
class State:
    """`version` is the number of the newest applied migration; 0 is an install older than the migrations."""

    version: int = 0
    applied: list[dict] = field(default_factory=list)
    exists: bool = False  # False when no state file was found on disk

    def to_json(self) -> str:
        return json.dumps({"version": self.version, "applied": self.applied}, indent=2) + "\n"


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def read_state(config_dir: Path) -> State:
    """The state on disk; a missing file is version 0. A damaged file raises MigrationError."""
    path = config_dir / STATE_FILE
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return State()
    except (OSError, UnicodeError) as exc:
        raise MigrationError(f"Cannot read {path}: {exc}") from exc
    try:
        data = json.loads(text)
        version, applied = data["version"], data.get("applied", [])
        if not isinstance(version, int) or isinstance(version, bool) or version < 0 or not isinstance(applied, list):
            raise ValueError("unexpected content")
    except (ValueError, KeyError, TypeError) as exc:
        raise MigrationError(
            f"{path} is damaged ({exc}). Restore it from a backup in {config_dir / '.backups'} or fix it by hand."
        ) from exc
    return State(version=version, applied=applied, exists=True)


def write_state(config_dir: Path, state: State, guard: Callable[[], None] | None = None) -> None:
    write_text(config_dir / STATE_FILE, state.to_json(), guard=guard)
