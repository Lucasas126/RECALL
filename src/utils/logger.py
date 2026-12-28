from __future__ import annotations

import logging
import os
import re
import sys
import time
from datetime import datetime
from logging.handlers import TimedRotatingFileHandler
from pathlib import Path
from typing import Optional

from src.config.settings import LOGGING, LOGS_DIR, parse_log_level
from src.utils.logjson import JsonFormatter

# Third-party loggers that log full request URLs or payloads at INFO/DEBUG. The Telegram Bot API puts
# the bot token in every URL, so these stay at WARNING whatever the app level is.
QUIET_LOGGERS = ("httpx", "httpcore", "telegram", "hpack", "urllib3")

# a rotated file of the current layout: <run>.YYYY-MM-DD.jsonl, or <run>.YYYY-MM-DD.N.jsonl after an early rotation
_ROTATED = re.compile(r"^[A-Za-z0-9_-]+\.\d{4}-\d{2}-\d{2}(\.\d+)?\.jsonl$")
_LIVE = re.compile(r"^[A-Za-z0-9_-]+\.jsonl$")
_MB = 1024 * 1024
_DAY = 86400

_run_dir: Optional[Path] = None


class _RunFileHandler(TimedRotatingFileHandler):
    """`<run>.jsonl`, rotated at local midnight and early above `max_bytes` to `<run>.YYYY-MM-DD[.N].jsonl`."""

    def __init__(self, directory: Path, run: str, max_bytes: int, retention_days: int, max_total_bytes: int) -> None:
        self._directory = directory
        self._run = run
        self._max_bytes = max_bytes
        self._retention_days = retention_days
        self._max_total_bytes = max_total_bytes
        super().__init__(directory / f"{run}.jsonl", when="midnight", utc=False, encoding="utf-8", delay=True)

    def handleError(self, record: logging.LogRecord) -> None:
        """Report a failed write on stderr with the error type only; the default report prints the message and arguments."""
        if logging.raiseExceptions and sys.stderr:
            error = sys.exc_info()[0]
            kind = error.__name__ if error is not None and isinstance(error.__name__, str) and error.__name__.isidentifier() else "Error"
            sys.stderr.write(f"logging error: {kind}\n")

    def shouldRollover(self, record: logging.LogRecord) -> bool:
        if super().shouldRollover(record):
            return True
        if self.stream is None:
            self.stream = self._open()
        return self.stream.tell() >= self._max_bytes

    def doRollover(self) -> None:
        if self.stream:
            self.stream.close()
            self.stream = None  # type: ignore[assignment]
        source = Path(self.baseFilename)
        if source.exists() and source.stat().st_size > 0:
            day = datetime.fromtimestamp(source.stat().st_mtime).strftime("%Y-%m-%d")
            target = self._directory / f"{self._run}.{day}.jsonl"
            number = 1
            while target.exists():
                number += 1
                target = self._directory / f"{self._run}.{day}.{number}.jsonl"
            os.rename(source, target)
        self.stream = self._open()
        self.rolloverAt = self.computeRollover(int(time.time()))
        apply_retention(self._directory, self._retention_days, self._max_total_bytes)


def apply_retention(directory: Path, retention_days: int, max_total_bytes: int, now: Optional[float] = None) -> list[Path]:
    """Delete rotated files of the current layout by age, then oldest first above the size cap.

    Only regular files named `<run>.YYYY-MM-DD[.N].jsonl` directly in `directory` are ever deleted: the live
    `<run>.jsonl`, legacy per-run folders and every other file are left alone. Returns the deleted paths.
    """
    now = time.time() if now is None else now
    try:
        entries = [p for p in directory.iterdir() if p.is_file() and not p.is_symlink()]
    except OSError:
        return []
    rotated = []
    live_size = 0
    for path in entries:
        try:
            stat = path.stat()
        except OSError:
            continue
        if _ROTATED.match(path.name):
            rotated.append((stat.st_mtime, stat.st_size, path))
        elif _LIVE.match(path.name):
            live_size += stat.st_size
    rotated.sort(key=lambda item: item[0])
    removed: list[Path] = []
    keep = []
    for mtime, size, path in rotated:
        if now - mtime > retention_days * _DAY and _delete(path):
            removed.append(path)
        else:
            keep.append((mtime, size, path))
    total = live_size + sum(size for _, size, _ in keep)
    for _, size, path in keep:
        if total <= max_total_bytes:
            break
        if _delete(path):
            removed.append(path)
            total -= size
    return removed


def _delete(path: Path) -> bool:
    try:
        path.unlink()
        return True
    except OSError:
        return False


def setup_logging(run: str = "cli", level: Optional[int] = None) -> Path:
    """Configure process logging: one JSON-lines file `<run>.jsonl` in the logs folder; returns that folder.

    `level` defaults to `logging.level` of settings.yaml, which the RECALL_LOG_LEVEL environment variable overrides.
    Every `recall.<component>` logger just propagates to the one handler on the root logger.
    """
    global _run_dir
    if level is None:
        level = parse_log_level(LOGGING.level, os.environ.get("RECALL_LOG_LEVEL"))
    directory = LOGS_DIR
    directory.mkdir(parents=True, exist_ok=True)
    _run_dir = directory
    max_total = LOGGING.max_total_mb * _MB
    apply_retention(directory, LOGGING.retention_days, max_total)

    root = logging.getLogger()
    root.setLevel(level)
    for old in list(root.handlers):
        root.removeHandler(old)
        old.close()
    handler = _RunFileHandler(directory, run, LOGGING.max_file_mb * _MB, LOGGING.retention_days, max_total)
    handler.setFormatter(JsonFormatter(run))
    root.addHandler(handler)
    for name in QUIET_LOGGERS:
        logging.getLogger(name).setLevel(max(level, logging.WARNING))
    return directory


def get_logger(component: str) -> logging.Logger:
    """Return the logger of a component (`recall.<component>`); it propagates to the process handler."""
    return logging.getLogger(f"recall.{component}")


def run_log_dir() -> Optional[Path]:
    """Return the logs folder, or None when logging was not set up."""
    return _run_dir
