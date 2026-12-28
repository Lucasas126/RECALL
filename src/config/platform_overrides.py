"""Administrator overrides of the platform auxiliary models, stored beside the user configuration.

One JSON file (`platform-models.json` in the configuration directory) maps a setting id to a model reference. It
never holds secrets: the key variable names stay in settings.yaml. Readers cache by file modification time, so the
web and Telegram processes both see a change at their next call without a restart.
"""

from __future__ import annotations

import logging
import json
import threading
from pathlib import Path

from src.config import settings
from src.config.model_refs import model_name, prefix_of
from src.utils.files import atomic_write_text, exclusive_file_lock
from src.utils.i18n import InputError, UserMessageError
from src.utils.logger import get_logger
from src.utils.logjson import log_event

logger = get_logger("config")

FILE_NAME = "platform-models.json"
# setting id -> the settings.yaml key it overrides
EDITABLE: dict[str, str] = {
    "chat_naming": "chat_naming.model",
    "approval_review": "approval_review.model",
    "approval_explain": "approval_explain.model",
    "associative_query": "associative_memory.query_model",
    "orchestrator": "orchestrator.model",
}
_MAX_REFERENCE = 256


class PlatformOverridesError(UserMessageError, RuntimeError):
    """The platform model overrides could not be read or saved."""


_cache: dict[Path, tuple[tuple[int, int] | None, dict[str, str]]] = {}
_cache_lock = threading.Lock()


def path() -> Path:
    return Path(settings.CONFIG_DIR) / FILE_NAME


def validate_reference(setting_id: str, value: object) -> str:
    """The model reference as stored: `<provider>:<model>` or a bare model id; raises InputError otherwise."""
    if (
        not isinstance(value, str) or not value or len(value) > _MAX_REFERENCE or model_name(value) == ""
        or any(char.isspace() or not char.isprintable() for char in value)
    ):
        raise InputError(
            "Invalid model for {setting}: use provider:model or a model id without spaces.", setting=setting_id,
        )
    return value


def _read(file: Path) -> dict[str, str]:
    try:
        data = json.loads(file.read_text(encoding="utf-8"))
        overrides = data["overrides"]
        if not isinstance(overrides, dict):
            raise TypeError("overrides must be an object")
        return {key: validate_reference(key, value) for key, value in overrides.items() if key in EDITABLE}
    except FileNotFoundError:
        return {}
    except (OSError, UnicodeError, ValueError, KeyError, TypeError) as exc:
        raise PlatformOverridesError(f"Could not read {FILE_NAME}; fix or delete the file in the configuration directory.") from exc


def load() -> dict[str, str]:
    """The stored overrides (setting id -> reference), re-read only when the file changed."""
    file = path()
    try:
        stat = file.stat()
        stamp: tuple[int, int] | None = (stat.st_mtime_ns, stat.st_size)
    except FileNotFoundError:
        stamp = None
    with _cache_lock:
        cached = _cache.get(file)
        if cached is not None and cached[0] == stamp:
            return dict(cached[1])
    overrides = {} if stamp is None else _read(file)
    with _cache_lock:
        _cache[file] = (stamp, overrides)
    return dict(overrides)


def effective_model(setting_id: str, default: str | None) -> str | None:
    """The model in force for a setting: the administrator's override, else the settings.yaml value."""
    return load().get(setting_id) or default


def update(changes: dict[str, str | None], *, actor: str) -> dict[str, str]:
    """Apply overrides (None clears one) atomically; unknown ids and invalid references raise InputError."""
    unknown = sorted(set(changes) - set(EDITABLE))
    if unknown:
        raise InputError("Unknown platform model setting: {setting}.", setting=", ".join(unknown))
    checked = {key: None if value is None else validate_reference(key, value) for key, value in changes.items()}
    if not checked:
        return load()
    file = path()
    try:
        file.parent.mkdir(parents=True, exist_ok=True)
        with exclusive_file_lock(file.with_suffix(".lock")):
            current = _read(file) if file.exists() else {}
            updated = dict(current)
            for key, value in checked.items():
                if value is None:
                    updated.pop(key, None)
                else:
                    updated[key] = value
            if updated != current:
                atomic_write_text(file, json.dumps({"overrides": updated}, indent=2, sort_keys=True) + "\n")
    except OSError as exc:
        raise PlatformOverridesError("Could not save the platform models; check configuration directory permissions.") from exc
    for key, value in checked.items():
        if current.get(key) != value:
            log_event(logger, logging.INFO, "config.platform_model.changed")
    return updated
