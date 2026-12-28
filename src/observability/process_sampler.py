"""Periodic health samples of this process (memory, CPU, threads, open files) through psutil, portable to Linux, macOS and Windows.

Only the current process is read: never the host, a cgroup or a container. A value the platform does not give is None.
"""
from __future__ import annotations

import threading
import time
from collections.abc import Callable
from typing import Any, Final

import psutil

from src.observability.records import ProcessSample
from src.utils.logger import get_logger

logger = get_logger("observability")

DEFAULT_INTERVAL_S: Final = 60.0
MIN_INTERVAL_S: Final = 10.0
STOP_TIMEOUT_S: Final = 2.0


class ProcessSampler:
    """Reads this process and hands each `ProcessSample` to `record`; a first sample at start and a last one at stop."""

    def __init__(
        self, run_id: str, record: Callable[[ProcessSample], object], *, interval_s: float = DEFAULT_INTERVAL_S,
        process: Any = None, clock: Callable[[], float] = time.time, monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        if interval_s < MIN_INTERVAL_S:
            raise ValueError(f"interval_s must be at least {MIN_INTERVAL_S:g}")
        self._run_id = run_id
        self._record = record
        self._interval = interval_s
        self._process = process if process is not None else psutil.Process()
        self._clock = clock
        self._monotonic = monotonic
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()
        self._previous: tuple[float, float] | None = None  # (cpu seconds, monotonic time) of the last sample
        self._failures = 0

    @property
    def failures(self) -> int:
        """Samples that could not be built or recorded (counted, never raised)."""
        return self._failures

    def _read(self, name: str, *args: Any) -> Any:
        """One psutil call; None when this platform or the permissions do not provide it."""
        try:
            return getattr(self._process, name)(*args)
        except (psutil.Error, AttributeError, NotImplementedError, OSError, ValueError):
            return None

    def _cpu_percent(self) -> float | None:
        times = self._read("cpu_times")
        if times is None:
            return None
        used, now = float(times.user + times.system), self._monotonic()
        previous, self._previous = self._previous, (used, now)
        if previous is None or now <= previous[1]:
            return None
        return max(0.0, (used - previous[0]) / (now - previous[1]) * 100.0)

    def sample(self) -> ProcessSample:
        """Read the process now. The first call has no CPU figure: it needs a previous sample."""
        with self._lock:
            memory = self._read("memory_info")
            fds = self._read("num_fds")
            handles = self._read("num_handles") if fds is None else None  # Windows has handles, not descriptors
            return ProcessSample(
                self._run_id, self._clock(), None if memory is None else int(memory.rss), self._cpu_percent(),
                self._read("num_threads"), fds if fds is not None else handles,
            )

    def take(self) -> bool:
        """Sample and record once. False (counted) on any failure: the sampler never raises."""
        try:
            self._record(self.sample())
            return True
        except Exception:  # noqa: BLE001 - metrics must never break the process
            self._failures += 1
            return False

    def start(self) -> None:
        if self._thread is not None:
            return
        self._thread = threading.Thread(target=self._loop, name="obs-process", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        """Stop the thread and take one last sample so the run's end is covered. Calling it twice does nothing more."""
        if self._stop.is_set():
            return
        self._stop.set()
        if self._thread is not None:
            self._thread.join(STOP_TIMEOUT_S)
        self.take()

    def _loop(self) -> None:
        self.take()
        while not self._stop.wait(self._interval):
            self.take()
