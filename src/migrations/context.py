"""What a migration gets to work with: raw files of the config and data trees, written safely."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Iterator

import yaml

from src.migrations import delta, journal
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
        held: dict[Path, tuple[str, str]] | None = None, seen: dict[Path, dict | None] | None = None,
        reads: set[str] | None = None,
    ) -> None:
        self.config_dir = config_dir
        self.data_dir = data_dir
        self.migration_id = migration_id
        # data file -> (new text, id of the migration that first wrote it); shared by all migrations of one run
        self.held = held if held is not None else {}
        # data file -> its fingerprint at the first time a migration read or wrote it (None: it did not exist): the
        # original every later check compares with, whatever the file became since
        self.seen = seen if seen is not None else {}
        self.reads = reads if reads is not None else set()  # config files (relative) a migration read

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
        if self._is_data(path):
            try:
                data = path.read_bytes()
            except FileNotFoundError:
                self.seen.setdefault(path, None)
                raise
            self.seen.setdefault(path, journal.fingerprint_bytes(data))  # the bytes the migration decided on
            return data.decode("utf-8")
        if path.is_relative_to(self.config_dir):
            self.reads.add(path.relative_to(self.config_dir).as_posix())
        return path.read_bytes().decode("utf-8")  # exact: no newline translation, so a CRLF file stays CRLF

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
            self.seen.setdefault(path, journal.fingerprint(path))
            first = self.held[path][1] if path in self.held else self.migration_id
            bak = path.with_name(f"{path.name}.bak-m{first.split('_', 1)[0]}")
            self.seen.setdefault(bak, journal.fingerprint(bak))  # the copy slot as the run first saw it
            self.held[path] = (text, first)
        else:
            atomic_write_text(path, text)

    def write_yaml(self, path: Path, data: object) -> None:
        """Write YAML keeping the key order of `data`; comments of the old file are not kept."""
        self.write_text(path, yaml.dump(data, Dumper=_Dumper, sort_keys=False, allow_unicode=True))

    def write_json(self, path: Path, data: object) -> None:
        self.write_text(path, json.dumps(data, indent=2, ensure_ascii=False) + "\n")

    def apply_data_writes(self, plan: dict[str, dict], originals: Path) -> int:
        """Write the held data files of the journal's data plan; returns how many.

        Each file is preceded by a byte-exact `<file>.bak-mNNNN` copy of the protected original (an existing `.bak` is
        kept). Every path is checked against the plan immediately before it is written: a file that is no longer what
        the run saw stops the run (the journal lets the next start roll back what was already written).
        """
        count = 0
        for path, (text, _migration_id) in self.held.items():
            relative = path.relative_to(self.data_dir).as_posix()
            entry = plan.get(relative)
            if entry is None:  # the migration wrote what the file already held
                continue
            bak = entry.get("bak")
            mode = path.stat().st_mode if path.exists() else None
            if bak is not None and bak["before"] is None:
                delta.expect(self.data_dir, bak["path"], None)
                write_bytes(
                    self.data_dir / bak["path"], (originals / relative).read_bytes(), mode,
                    guard=lambda b=bak: delta.expect(self.data_dir, b["path"], None),
                )
            delta.expect(self.data_dir, relative, entry["before"])
            write_bytes(
                path, text.encode("utf-8"), mode,
                guard=lambda r=relative, e=entry: delta.expect(self.data_dir, r, e["before"]),
            )
            count += 1
        self.held.clear()
        return count
