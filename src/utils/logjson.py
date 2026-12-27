"""JSON-lines log records with a default-deny allowlist.

A record carries only technical data: a message template, safe arguments, a few allowlisted fields and, for
exceptions, the type and the frames (never the message). Nothing a user, a model or a tool wrote can reach a log
line through arguments, extras or exception text. See docs/reference/logging.md.
"""
from __future__ import annotations

import json
import logging
import math
import re
import traceback
from datetime import datetime
from pathlib import Path
from typing import Any

ALLOWED_FIELDS = (
    "user_id", "incident_id", "error_type", "error_code", "status_code", "provider", "model", "tool",
    "duration_ms", "count", "size_bytes", "attempt", "version", "build",
)
REDACTED = "<redacted>"
MAX_STR = 120
MAX_EVENT = 200      # a template is short; a longer "template" is most likely an interpolated string
MAX_FRAMES = 15
_SAFE_STR = re.compile(r"^[A-Za-z0-9_.:/@+-]*$")
_SAFE_NAME = re.compile(r"^[A-Za-z0-9_.]{1,80}$")
_REPO_ROOT = Path(__file__).resolve().parents[2]
_STANDARD = frozenset(logging.LogRecord("n", 0, "p", 0, "m", (), None).__dict__) | {"message", "asctime", "taskName"}


def safe_value(value: Any) -> Any:
    """An allowlisted field value: a number, bool or None, or a short plain token; anything else is redacted."""
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else REDACTED
    if isinstance(value, str) and len(value) <= MAX_STR and _SAFE_STR.match(value):
        return value
    return REDACTED


def _type_name(value: Any) -> str:
    name = type(value).__name__
    return name if _SAFE_NAME.match(name) else "object"


def safe_arg(value: Any) -> Any:
    """A log argument rendered without its content: numbers keep their value, the rest only its kind and size."""
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value if not isinstance(value, float) or math.isfinite(value) else REDACTED
    if isinstance(value, str):
        return f"<str len={len(value)}>"
    if isinstance(value, (bytes, bytearray)):
        return f"<bytes len={len(value)}>"
    if isinstance(value, dict):
        return f"<dict n={len(value)}>"
    if isinstance(value, (list, tuple, set, frozenset)):
        return f"<list n={len(value)}>"
    return f"<{_type_name(value)}>"


def safe_args(args: Any) -> list | None:
    """The record's arguments in safe form, or None when there are none."""
    if args is None or args == ():
        return None
    if isinstance(args, dict):
        return [safe_arg(args)]
    if isinstance(args, tuple):
        return [safe_arg(item) for item in args]
    return [safe_arg(args)]


def _frame_path(filename: str) -> str:
    path = Path(filename)
    try:
        return path.resolve().relative_to(_REPO_ROOT).as_posix()
    except (ValueError, OSError):
        pass
    text = path.as_posix()
    for marker in ("/site-packages/", "/dist-packages/"):
        if marker in text:
            return text.split(marker, 1)[1]
    return path.name


def exc_info_summary(exc_info: Any) -> dict | None:
    """`{"type", "frames", "chain"}` for an exception: type names and code locations, never a message."""
    if not exc_info or not isinstance(exc_info, tuple) or exc_info[1] is None:
        return None
    exc = exc_info[1]
    frames = [
        f"{_frame_path(item.filename)}:{item.lineno}:{item.name}"
        for item in traceback.extract_tb(exc_info[2])[-MAX_FRAMES:]
    ]
    out: dict[str, Any] = {"type": _type_name(exc), "frames": frames}
    chain: list[str] = []
    seen = {id(exc)}
    current = exc
    while len(chain) < 10:
        current = current.__cause__ or current.__context__
        if current is None or id(current) in seen:
            break
        seen.add(id(current))
        chain.append(_type_name(current))
    if chain:
        out["chain"] = chain
    return out


def _event(msg: Any) -> str:
    if isinstance(msg, str):
        return msg if len(msg) <= MAX_EVENT else msg[:MAX_EVENT] + "..."
    return f"<{_type_name(msg)}>"


def build_record(record: logging.LogRecord, run: str) -> dict:
    """The JSON object of one log record, keys in a fixed order."""
    when = datetime.fromtimestamp(record.created).astimezone()
    name = record.name
    out: dict[str, Any] = {
        "ts": when.isoformat(timespec="milliseconds"),
        "level": record.levelname,
        "run": run,
        "component": name[len("recall."):] if name.startswith("recall.") else name,
        "event": _event(record.msg),
    }
    args = safe_args(record.args)
    if args is not None:
        out["args"] = args
    dropped = 0
    for key, value in record.__dict__.items():
        if key in _STANDARD:
            continue
        if key in ALLOWED_FIELDS:
            out[key] = safe_value(value)
        else:
            dropped += 1
    if dropped:
        out["dropped_fields"] = dropped
    exc = exc_info_summary(record.exc_info)
    if exc is not None:
        out["exc"] = exc
    return out


class JsonFormatter(logging.Formatter):
    """One JSON object per record; see `build_record` for what it contains."""

    def __init__(self, run: str) -> None:
        super().__init__()
        self.run = run

    def format(self, record: logging.LogRecord) -> str:
        return json.dumps(build_record(record, self.run), ensure_ascii=True, separators=(",", ":"))


def log_event(logger: logging.Logger, level: int, event: str, **fields: Any) -> None:
    """Log a template plus allowlisted fields; other fields are dropped (and counted) by the formatter."""
    if logger.isEnabledFor(level):
        logger.log(level, event, extra=fields, stacklevel=2)
