"""What a migration gets to work with: raw files of the config and data trees, written safely."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Iterator

import yaml

from src.migrations.durable import write_bytes
from src.migrations.errors import MigrationError
from src.utils.files import atomic_write_text

_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")  # same rule as user and agent ids everywhere else


class _Dumper(yaml.SafeDumper):
    pass


_Dumper.add_representer(
    str,
    lambda dumper, data: dumper.represent_scalar("tag:yaml.org,2002:str", data, style="|" if "\n" in data else None),
)


class MigrationContext:
    """Raw access to the files a migration changes; migrations never use the current pydantic models.

    `config_dir` is the staging copy of the configuration while the runner works, so config writes are plain atomic
    writes (the original stays untouched until validation passes). Writes under `data_dir` are held back: the
    runner applies them after the configuration validated, saving `<file>.bak-mNNNN` first. A read sees the held
    content, so a migration can write a data file and read it again.
    """

    def __init__(
        self, config_dir: Path, data_dir: Path, migration_id: str = "",
        held: dict[Path, tuple[str, str]] | None = None,
    ) -> None:
        self.config_dir = config_dir
        self.data_dir = data_dir
        self.migration_id = migration_id
        # data file -> (new text, id of the migration that first wrote it); shared by all migrations of one run
        self.held = held if held is not None else {}

    # ------------------------------------------------------------------ discovery

    def users(self) -> list[str]:
        """Ids of the users and spaces that have a `user.yaml`, sorted."""
        if not self.config_dir.is_dir():
            return []
        return sorted(d.name for d in self.config_dir.iterdir() if _ID_RE.match(d.name) and (d / "user.yaml").is_file())

    def user_file(self, user_id: str) -> Path:
        return self.config_dir / user_id / "user.yaml"

    def agent_files(self, user_id: str) -> list[Path]:
        """The agent yaml files of a user, sorted by name."""
        agents = self.config_dir / user_id / "agents"
        return sorted(agents.glob("*.yaml")) if agents.is_dir() else []

    def preferences_file(self, user_id: str) -> Path:
        return self.config_dir / user_id / "preferences.json"

    def agent_data_dirs(self) -> Iterator[Path]:
        """`<data_dir>/<user>/<agent>` folders that exist."""
        if not self.data_dir.is_dir():
            return
        for user in sorted(self.data_dir.iterdir()):
            if user.is_dir() and _ID_RE.match(user.name):
                for agent in sorted(user.iterdir()):
                    if agent.is_dir() and _ID_RE.match(agent.name):
                        yield agent

    # ------------------------------------------------------------------ reading

    def _is_data(self, path: Path) -> bool:
        return path.is_relative_to(self.data_dir) and not path.is_relative_to(self.config_dir)

    def read_text(self, path: Path) -> str:
        if path in self.held:
            return self.held[path][0]
        return path.read_text(encoding="utf-8")

    def read_yaml(self, path: Path) -> object:
        try:
            return yaml.safe_load(self.read_text(path))
        except yaml.YAMLError as exc:
            raise MigrationError(f"{path} is not valid YAML: {exc}") from exc

    def read_json(self, path: Path) -> object:
        try:
            return json.loads(self.read_text(path))
        except ValueError as exc:
            raise MigrationError(f"{path} is not valid JSON: {exc}") from exc

    # ------------------------------------------------------------------ writing

    def write_text(self, path: Path, text: str) -> None:
        if self._is_data(path):
            first = self.held[path][1] if path in self.held else self.migration_id
            self.held[path] = (text, first)
        else:
            atomic_write_text(path, text)

    def write_yaml(self, path: Path, data: object) -> None:
        """Write YAML keeping the key order of `data`; comments of the old file are not kept."""
        self.write_text(path, yaml.dump(data, Dumper=_Dumper, sort_keys=False, allow_unicode=True))

    def write_json(self, path: Path, data: object) -> None:
        self.write_text(path, json.dumps(data, indent=2, ensure_ascii=False) + "\n")

    def apply_data_writes(self) -> int:
        """Write the held data files, each after a byte-exact `<file>.bak-mNNNN` copy of its current content."""
        for path, (text, migration_id) in self.held.items():
            backup = path.with_name(f"{path.name}.bak-m{migration_id.split('_', 1)[0]}")
            if path.exists() and not backup.exists():
                write_bytes(backup, path.read_bytes(), path.stat().st_mode)
            write_bytes(path, text.encode("utf-8"), path.stat().st_mode if path.exists() else None)
        count = len(self.held)
        self.held.clear()
        return count
