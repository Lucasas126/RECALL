"""Saved Git project shortcuts of a user: only the identity (agent, backend, folder), never access, refs or Git state."""
from __future__ import annotations

import re
import unicodedata
from pathlib import Path
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from src.utils.files import atomic_write_text, exclusive_file_lock
from src.utils.i18n import UserMessageError

MAX_PINS = 50
MAX_PATH = 4096
_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")
_BACKEND = re.compile(r"[a-z][a-z0-9_-]{0,31}")

PinAgent = Annotated[str, Field(strict=True, pattern="^" + _ID.pattern + "$")]
PinBackend = Annotated[str, Field(strict=True, pattern="^" + _BACKEND.pattern + "$")]


class GitPinsError(UserMessageError, RuntimeError):
    """Git project shortcuts could not be read, validated or saved."""


class GitPinsFull(UserMessageError, RuntimeError):
    """The user already saved the maximum number of Git project shortcuts."""

    code = "git_pins_full"


def _has_control(text: str) -> bool:
    """Control characters (C0, DEL, C1) and Unicode line or paragraph separators."""
    return any(unicodedata.category(c) in ("Cc", "Zl", "Zp") for c in text)


def _valid_path(path: str) -> str:
    """A normalized folder relative to the backend's working folder ('' is that folder), without control characters."""
    if not isinstance(path, str) or len(path) > MAX_PATH or _has_control(path):
        raise ValueError("invalid project path")
    if path and (path.startswith(("/", "~", "\\")) or any(part in ("", ".", "..") for part in path.split("/"))):
        raise ValueError("project path must be normalized and relative")
    return path


def validate_pin(backend: str, path: str) -> tuple[str, str]:
    """(backend, normalized folder) of a shortcut from raw input; ValueError when either is malformed.

    The backend name follows the terminal backend schema; the folder is trimmed and its `.` and empty parts dropped.
    """
    if not isinstance(backend, str) or not _BACKEND.fullmatch(backend):
        raise ValueError("invalid backend name")
    if not isinstance(path, str) or len(path) > MAX_PATH or _has_control(path):
        raise ValueError("invalid project path")
    if path.strip().startswith(("/", "~", "\\")):
        raise ValueError("project path must be relative")
    folder = "/".join(part for part in path.strip().split("/") if part not in ("", "."))
    return backend, _valid_path(folder)


class _Pin(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    agent: PinAgent
    backend: PinBackend
    path: str

    def model_post_init(self, _context) -> None:
        _valid_path(self.path)


class _Pins(BaseModel):
    model_config = ConfigDict(extra="forbid")

    pins: list[_Pin] = Field(max_length=MAX_PINS)


class GitProjectPins:
    """Per-user list of project shortcuts with atomic writes under an interprocess lock.

    A shortcut is a (agent, backend, folder) triple; it grants nothing and is rechecked against the live grants when opened.
    """

    def __init__(self, root: Path) -> None:
        self.root = root.resolve()

    def _path(self, user_id: str) -> Path:
        if not _ID.fullmatch(user_id):
            raise ValueError("invalid user id for git project pins")
        user_root = self.root / user_id
        path = (user_root / "git-project-pins.json").resolve()
        if not path.is_relative_to(user_root) or not user_root.is_dir():
            raise ValueError("git project pins require an existing user configuration directory")
        return path

    @staticmethod
    def _load(path: Path) -> _Pins:
        try:
            return _Pins.model_validate_json(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return _Pins(pins=[])
        except (OSError, UnicodeError, ValidationError, ValueError) as exc:
            raise GitPinsError("Could not read Git project shortcuts; check the user's git-project-pins.json.") from exc

    @staticmethod
    def _identity(agent: str, backend: str, path: str) -> _Pin:
        try:
            return _Pin(agent=agent, backend=backend, path=path)
        except (ValidationError, ValueError) as exc:
            raise ValueError("invalid Git project shortcut") from exc

    def list(self, user_id: str, agent: str) -> list[tuple[str, str]]:
        """The (backend, folder) shortcuts of one agent, in saved order."""
        self._identity(agent, "x", "")
        return [(p.backend, p.path) for p in self._load(self._path(user_id)).pins if p.agent == agent]

    def add(self, user_id: str, agent: str, backend: str, path: str) -> bool:
        """Save a shortcut; False when it was already saved. `GitPinsFull` at the limit."""
        pin = self._identity(agent, backend, path)
        return self._change(user_id, pin, add=True)

    def remove(self, user_id: str, agent: str, backend: str, path: str) -> bool:
        """Forget a shortcut; False when it was not saved."""
        pin = self._identity(agent, backend, path)
        return self._change(user_id, pin, add=False)

    def _change(self, user_id: str, pin: _Pin, *, add: bool) -> bool:
        file = self._path(user_id)
        lock_path = file.with_suffix(".lock").resolve()
        if not lock_path.is_relative_to(file.parent):
            raise ValueError("git project pins lock must stay inside the user's configuration directory")
        try:
            with exclusive_file_lock(lock_path):
                data = self._load(file)
                present = pin in data.pins
                if present == add:
                    return False
                if add:
                    if len(data.pins) >= MAX_PINS:
                        raise GitPinsFull("You can save at most {limit} Git projects.", limit=MAX_PINS)
                    data.pins.append(pin)
                else:
                    data.pins = [p for p in data.pins if p != pin]
                atomic_write_text(file, data.model_dump_json(indent=2) + "\n")
                return True
        except OSError as exc:
            raise GitPinsError(
                "Could not save Git project shortcuts; check configuration directory permissions "
                "and whether another process is holding the lock."
            ) from exc
