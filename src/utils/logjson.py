"""JSON-lines log records with a default-deny boundary.

The message of a record is never written: the `event` is either a fixed name registered in `src/utils/logevents.py`
or a generic `log.<level>`; the component is a registered name or `external`/`unknown`. A record also carries
safe arguments (kinds and sizes), a few allowlisted fields with strict shapes and, for exceptions, the type and the
frames (never the message). Nothing a user, a model or a tool wrote can reach a line through the message, the
logger name, arguments, extras or exception text.
"""
from __future__ import annotations

import json
import logging
import math
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

from src.utils.logevents import COMPONENTS, EVENTS, EXTERNAL_COMPONENTS, PROVIDERS

ALLOWED_FIELDS = (
    "user_id", "incident_id", "error_type", "error_code", "status_code", "provider", "model", "tool",
    "duration_ms", "count", "size_bytes", "attempt", "version", "build",
)
REDACTED = "<redacted>"
MAX_STR = 120
MAX_FRAMES = 15
MAX_ARGS = 16       # positional arguments shown per record
MAX_NUMBER = 10**15
_SAFE_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_.]{0,79}$")
_USER_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_TOKEN = re.compile(r"^[A-Za-z0-9_]{1,40}$")
_VERSION = re.compile(r"^[A-Za-z0-9][A-Za-z0-9.+_-]{0,31}$")
_MODEL = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:@+-]*(/[A-Za-z0-9][A-Za-z0-9._:@+-]*){0,2}$")
_TOOL = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")
_RUN = re.compile(r"^[A-Za-z0-9_-]{1,32}$")
_FRAME_FILE = re.compile(r"^[A-Za-z0-9_./-]{1,150}$")
_FRAME_FUNC = re.compile(r"^[A-Za-z0-9_<>.]{1,80}$")
_MODULE = re.compile(r"^src(\.[a-z0-9_]{1,40}){1,6}$")
_REPO_ROOT = Path(__file__).resolve().parents[2]
_STANDARD = frozenset(logging.LogRecord("n", 0, "p", 0, "m", (), None).__dict__) | {"message", "asctime", "taskName"}
_LEVELS = ((logging.CRITICAL, "CRITICAL"), (logging.ERROR, "ERROR"), (logging.WARNING, "WARNING"), (logging.INFO, "INFO"), (logging.DEBUG, "DEBUG"))


def _number(value: Any) -> int | float | None:
    """An exact int or finite float within bounds, as a plain builtin; None for anything else (bool included)."""
    if type(value) is int or (isinstance(value, int) and not isinstance(value, bool)):
        number: int | float = int.__index__(value)
    elif isinstance(value, float):
        number = float.__float__(value)
        if not math.isfinite(number):
            return None
    else:
        return None
    return number if abs(number) <= MAX_NUMBER else None


def _text(value: Any, pattern: re.Pattern, limit: int = MAX_STR) -> str | None:
    """A plain `str` copy of a value that fully matches a token pattern, else None."""
    if not isinstance(value, str):
        return None
    text = str.__str__(value)
    return text if len(text) <= limit and pattern.match(text) else None


def _f_user_id(value: Any) -> Any:
    return _text(value, _USER_ID, 64)


def _f_token(value: Any) -> Any:
    return _text(value, _TOKEN, 40)


def _f_type(value: Any) -> Any:
    return _text(value, _SAFE_NAME, 80)


def _f_provider(value: Any) -> Any:
    text = _text(value, _TOKEN, 40)
    return text if text in PROVIDERS else None


def _f_model(value: Any) -> Any:
    text = _text(value, _MODEL, 80)
    return text if text is not None and ".." not in text else None


def _f_tool(value: Any) -> Any:
    text = _text(value, _TOOL, 64)
    if text is not None and text.startswith("mcp__"):
        return "mcp_tool"
    return text


def _f_version(value: Any) -> Any:
    return _text(value, _VERSION, 32)


def _f_error_code(value: Any) -> Any:
    number = _number(value)
    return number if number is not None else _text(value, _TOKEN, 40)


def _f_count(value: Any) -> Any:
    number = _number(value)
    return number if number is not None and number >= 0 else None


def _f_status(value: Any) -> Any:
    return value if type(value) is int and 100 <= value <= 599 else None


def _f_attempt(value: Any) -> Any:
    return _f_count(value)


_FIELD_RULES = {
    "user_id": _f_user_id, "incident_id": _f_token, "error_type": _f_type, "error_code": _f_error_code,
    "status_code": _f_status, "provider": _f_provider, "model": _f_model, "tool": _f_tool,
    "duration_ms": _f_count, "count": _f_count, "size_bytes": _f_count, "attempt": _f_attempt,
    "version": _f_version, "build": _f_version,
}


def safe_field(name: str, value: Any) -> Any:
    """The value of an allowlisted field if it fits that field's strict shape, else the redaction marker.

    `None` stays `None`. No field takes free text: identifiers and names are short tokens, providers a closed set.
    """
    if value is None:
        return None
    result = _FIELD_RULES[name](value)
    return REDACTED if result is None else result


def safe_value(value: Any) -> Any:
    """A generic scalar: None, bool, a finite bounded number or a short plain token; anything else is redacted."""
    if value is None or isinstance(value, bool):
        return value
    number = _number(value)
    if number is not None:
        return number
    text = _text(value, _TOOL)
    return REDACTED if text is None else text


def _type_name(value: Any) -> str:
    name = type(value).__name__
    return name if isinstance(name, str) and _SAFE_NAME.match(name) else "object"


def safe_arg(value: Any) -> str:
    """A log argument reduced to its kind (and a size for text and containers); its value is never kept."""
    if value is None:
        return "<none>"
    if isinstance(value, bool):
        return "<bool>"
    if isinstance(value, int):
        return "<int>"
    if isinstance(value, float):
        return "<float>"
    if isinstance(value, str):
        return f"<str len={str.__len__(value)}>"
    if isinstance(value, bytes):
        return f"<bytes len={bytes.__len__(value)}>"
    if isinstance(value, bytearray):
        return f"<bytes len={bytearray.__len__(value)}>"
    if isinstance(value, dict):
        return f"<dict n={dict.__len__(value)}>"
    if isinstance(value, list):
        return f"<list n={list.__len__(value)}>"
    if isinstance(value, tuple):
        return f"<list n={tuple.__len__(value)}>"
    if isinstance(value, set):
        return f"<list n={set.__len__(value)}>"
    if isinstance(value, frozenset):
        return f"<list n={frozenset.__len__(value)}>"
    return "<other>"


def safe_args(args: Any) -> list | None:
    """The record's arguments in safe form (at most MAX_ARGS, then a count of the rest), or None when there are none."""
    if args is None or (isinstance(args, tuple) and not args):
        return None
    if isinstance(args, tuple):
        total = tuple.__len__(args)
        out = [safe_arg(item) for item in args[:MAX_ARGS]]
        if total > MAX_ARGS:
            out.append(f"<more n={total - MAX_ARGS}>")
        return out
    return [safe_arg(args)]
    if isinstance(args, tuple):
        return [safe_arg(item) for item in args]
    return [safe_arg(args)]


def _frame_path(filename: Any) -> str:
    """A repository-relative or site-packages-relative path; any other location is `<external>`."""
    if not isinstance(filename, str):
        return "<external>"
    path = Path(filename)
    try:
        text = path.resolve().relative_to(_REPO_ROOT).as_posix()
        if ".venv" not in text.split("/"):
            return text if _FRAME_FILE.match(text) else "<external>"
    except (ValueError, OSError):
        pass
    posix = path.as_posix()
    for marker in ("/site-packages/", "/dist-packages/"):
        if marker in posix:
            text = posix.split(marker, 1)[1]
            return text if _FRAME_FILE.match(text) and ".." not in text else "<external>"
    return "<external>"


def _frames(tb: Any) -> list[str]:
    out: list[str] = []
    while tb is not None:
        code = tb.tb_frame.f_code
        name = code.co_name if isinstance(code.co_name, str) and _FRAME_FUNC.match(code.co_name) else "<function>"
        out.append(f"{_frame_path(code.co_filename)}:{tb.tb_lineno if type(tb.tb_lineno) is int else 0}:{name}")
        tb = tb.tb_next
    return out[-MAX_FRAMES:]


def exc_info_summary(exc_info: Any) -> dict | None:
    """`{"type", "frames", "chain"}` for an exception: type names and code locations, never a message."""
    if not exc_info or not isinstance(exc_info, tuple) or len(exc_info) != 3 or exc_info[1] is None:
        return None
    exc = exc_info[1]
    out: dict[str, Any] = {"type": _type_name(exc), "frames": _frames(exc_info[2])}
    chain: list[str] = []
    seen = {id(exc)}
    current = exc
    while len(chain) < 10:
        current = getattr(current, "__cause__", None) or getattr(current, "__context__", None)
        if current is None or id(current) in seen:
            break
        seen.add(id(current))
        chain.append(_type_name(current))
    if chain:
        out["chain"] = chain
    return out


def _level_name(levelno: Any) -> str:
    number = levelno if type(levelno) is int else logging.INFO
    for threshold, name in _LEVELS:
        if number >= threshold:
            return name
    return "DEBUG"


def safe_component(name: Any) -> str:
    """A bounded component name: a registered `recall.<component>`, a known third-party library, a loaded `src` module."""
    if not isinstance(name, str):
        return "unknown"
    if name.startswith("recall."):
        part = name[len("recall."):]
        return part if part in COMPONENTS else "unknown"
    if name == "root":
        return "root"
    if name.startswith("src.") and _MODULE.match(name) and name in sys.modules:
        return name
    top = name.split(".", 1)[0]
    return top if top in EXTERNAL_COMPONENTS else "external"


def safe_event(msg: Any, levelno: Any) -> str:
    """The message when it is exactly a registered fixed event, else a generic `log.<level>` event."""
    if type(msg) is str and msg in EVENTS:
        return msg
    return f"log.{_level_name(levelno).lower()}"


def build_record(record: logging.LogRecord, run: str) -> dict:
    """The JSON object of one log record, keys in a fixed order."""
    when = datetime.fromtimestamp(record.created).astimezone()
    out: dict[str, Any] = {
        "ts": when.isoformat(timespec="milliseconds"),
        "level": _level_name(record.levelno),
        "run": run if _text(run, _RUN, 32) else "unknown",
        "component": safe_component(record.name),
        "event": safe_event(record.msg, record.levelno),
    }
    args = safe_args(record.args)
    if args is not None:
        out["args"] = args
    dropped = 0
    for key, value in record.__dict__.items():
        if key in _STANDARD:
            continue
        if key in _FIELD_RULES:
            out[key] = safe_field(key, value)
        else:
            dropped += 1
    if dropped:
        out["dropped_fields"] = dropped
    exc = exc_info_summary(record.exc_info)
    if exc is not None:
        out["exc"] = exc
    return out


def _dump(data: dict) -> str:
    return json.dumps(data, ensure_ascii=True, separators=(",", ":"), allow_nan=False)


class JsonFormatter(logging.Formatter):
    """One JSON object per record; see `build_record` for what it contains."""

    def __init__(self, run: str) -> None:
        super().__init__()
        self.run = run

    def format(self, record: logging.LogRecord) -> str:
        try:
            return _dump(build_record(record, self.run))
        except Exception as exc:  # a hostile record must not leak through the failure path either
            return _dump({
                "ts": datetime.now().astimezone().isoformat(timespec="milliseconds"), "level": "ERROR",
                "run": self.run if _text(self.run, _RUN, 32) else "unknown", "component": "logging",
                "event": "log.format_failed", "error_type": _type_name(exc),
            })


def log_event(logger: logging.Logger, level: int, event: str, *, exc_info: Any = None, **fields: Any) -> None:
    """Log a registered fixed event plus allowlisted fields; other fields are dropped (and counted) by the formatter.

    `exc_info=True` (or an exception) attaches the traceback; the formatter keeps only the type and the frames.
    """
    if logger.isEnabledFor(level):
        logger.log(level, event, extra=fields, exc_info=exc_info, stacklevel=2)
