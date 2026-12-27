"""Read the JSON-lines logs in a human-friendly form.

    python -m src.utils.logview [run] [--level WARNING] [--since 2h] [--user ID] [--follow]
"""
from __future__ import annotations

import argparse
import json
import logging
import re
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Iterable, Iterator, Optional

_SINCE = re.compile(r"^(\d+)([smhd])$")
_UNITS = {"s": 1, "m": 60, "h": 3600, "d": 86400}
_CORE = ("ts", "level", "run", "component", "event", "args", "exc")


def parse_since(text: str) -> timedelta:
    """`30m`, `2h`, `1d` or `45s` as a time span."""
    match = _SINCE.match(text.strip())
    if not match:
        raise ValueError(f"--since must look like 30m, 2h or 1d, got {text!r}")
    return timedelta(seconds=int(match.group(1)) * _UNITS[match.group(2)])


def _level_number(name: str) -> int:
    number = logging.getLevelName(name.upper())
    if not isinstance(number, int):
        raise ValueError(f"unknown level {name!r}")
    return number


def parse_line(line: str) -> Optional[dict]:
    try:
        data = json.loads(line)
    except ValueError:
        return None
    return data if isinstance(data, dict) and "ts" in data and "level" in data else None


def matches(record: dict, min_level: int = 0, since: Optional[datetime] = None, user: Optional[str] = None) -> bool:
    number = logging.getLevelName(str(record.get("level", "")))
    if not isinstance(number, int) or number < min_level:
        return False
    if user is not None and record.get("user_id") != user:
        return False
    if since is not None:
        try:
            if datetime.fromisoformat(str(record["ts"])) < since:
                return False
        except (ValueError, KeyError):
            return False
    return True


def format_record(record: dict) -> str:
    """`ts level component event key=value ...` on one line."""
    extras = [f"{key}={value}" for key, value in record.items() if key not in _CORE]
    if record.get("args"):
        extras.insert(0, "args=" + json.dumps(record["args"], separators=(",", ":")))
    exc = record.get("exc")
    if exc:
        where = exc["frames"][-1] if exc.get("frames") else "?"
        extras.append(f"exc={exc.get('type')}@{where}")
    return " ".join([str(record.get("ts", "")), f"{record.get('level', ''):<8}", str(record.get("component", "")), str(record.get("event", "")), *extras]).rstrip()


def log_files(directory: Path, run: Optional[str] = None) -> list[Path]:
    """Rotated and live files of the current layout, oldest first (the live file is last for each run)."""
    prefix = f"{run}." if run else ""
    files = [p for p in directory.glob("*.jsonl") if p.is_file() and p.name.startswith(prefix)]
    live = lambda p: p.name.count(".") == 1
    return sorted(files, key=lambda p: (live(p), p.stat().st_mtime))


def read_records(files: Iterable[Path]) -> Iterator[dict]:
    for path in files:
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            for line in handle:
                record = parse_line(line)
                if record is not None:
                    yield record


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m src.utils.logview", description="Show RECALL JSON logs.")
    parser.add_argument("run", nargs="?", help="web, telegram or cli (default: all)")
    parser.add_argument("--level", default="DEBUG", help="minimum level (default DEBUG)")
    parser.add_argument("--since", help="only records newer than this span, e.g. 30m, 2h, 1d")
    parser.add_argument("--user", help="only records of this user id")
    parser.add_argument("--follow", action="store_true", help="keep reading the live file")
    parser.add_argument("--dir", help="logs folder (default: logs_dir of settings.yaml)")
    args = parser.parse_args(argv)
    try:
        min_level = _level_number(args.level)
        since = datetime.now().astimezone() - parse_since(args.since) if args.since else None
    except ValueError as error:
        parser.error(str(error))
    if args.dir:
        directory = Path(args.dir)
    else:
        from src.config.settings import LOGS_DIR
        directory = LOGS_DIR
    for record in read_records(log_files(directory, args.run)):
        if matches(record, min_level, since, args.user):
            print(format_record(record))
    if args.follow:
        live = directory / f"{args.run}.jsonl" if args.run else None
        if live is None:
            parser.error("--follow needs a run (web, telegram or cli)")
        _follow(live, min_level, args.user)
    return 0


def _follow(path: Path, min_level: int, user: Optional[str]) -> None:
    try:
        handle = open(path, "r", encoding="utf-8", errors="replace")
    except OSError as error:
        sys.exit(f"cannot follow {path.name}: {error.strerror}")
    with handle:
        handle.seek(0, 2)
        try:
            while True:
                line = handle.readline()
                if not line:
                    time.sleep(0.5)
                    continue
                record = parse_line(line)
                if record is not None and matches(record, min_level, None, user):
                    print(format_record(record), flush=True)
        except KeyboardInterrupt:
            return


if __name__ == "__main__":
    sys.exit(main())
