"""Process memory helpers: cap glibc malloc arenas and report RSS next to the index stores.

Chroma's Rust code and sqlite allocate from many threads. glibc gives each thread its own malloc
arena (64 MB regions), so a long-running web process fragments and keeps growing even when little
is live. Capping the arenas keeps the footprint close to what is in use.
"""
from __future__ import annotations

import logging
import ctypes
import os
import sys
import threading
import time

from src.utils.logger import get_logger
from src.utils.logjson import log_event

logger = get_logger("memory")

ARENA_MAX = 2
_M_ARENA_MAX = -8  # glibc mallopt parameter
REPORT_SECONDS = 60.0


def limit_malloc_arenas(count: int = ARENA_MAX) -> bool:
    """Cap glibc malloc arenas for this process; call before other threads exist. False when not applicable.

    An explicit MALLOC_ARENA_MAX in the environment wins, and non-glibc systems are left alone.
    """
    if not sys.platform.startswith("linux") or os.environ.get("MALLOC_ARENA_MAX"):
        return False
    try:
        return bool(ctypes.CDLL("libc.so.6").mallopt(_M_ARENA_MAX, count))
    except (OSError, AttributeError):  # musl or a libc without mallopt
        log_event(logger, logging.DEBUG, "memory.malloc_cap_failed", exc_info=True)
        return False


def rss_mb() -> float:
    """Resident memory of this process in MB (0 when /proc is not available)."""
    try:
        with open("/proc/self/status", encoding="ascii") as handle:
            for line in handle:
                if line.startswith("VmRSS:"):
                    return int(line.split()[1]) / 1024
    except OSError:
        pass
    return 0.0


def describe() -> str:
    from src.core.index import index_stats

    stats = index_stats()
    return (
        f"rss={rss_mb():.0f}MB threads={threading.active_count()} "
        f"index_stores={stats['stores']} index_clients_open={stats['open']}"
    )


def start_reporter(interval: float = REPORT_SECONDS) -> threading.Thread:
    """Log `describe()` at debug level every `interval` seconds (daemon thread)."""
    def run() -> None:
        while True:
            time.sleep(interval)
            log_event(logger, logging.DEBUG, "memory.report", size_bytes=int(rss_mb() * 1048576), count=threading.active_count())

    thread = threading.Thread(target=run, name="memory-report", daemon=True)
    thread.start()
    return thread
