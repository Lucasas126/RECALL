"""One observability runtime per process: store, run record, batched writer and bounded retention.

It fails open: when the store cannot be opened or started the process keeps working without metrics.
"""
from __future__ import annotations

import os
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from src.observability.model_calls import CallRecorder, install_recorder, uninstall_recorder
from src.observability.process_sampler import DEFAULT_INTERVAL_S, ProcessSampler
from src.observability.records import HttpMeasurement
from src.observability.sessions import SessionTicker, SessionTracker
from src.observability.turns import TurnRecorder, install_turn_recorder, uninstall_turn_recorder
from src.observability.steps import StepRecorder, install_step_recorder, uninstall_step_recorder
from src.observability.store import ObservabilityStore, RunIdentity, StoreError
from src.observability.writer import MetricsWriter, WriterHealth
from src.utils.logger import get_logger

logger = get_logger("observability")

ENV_VAR: Final = "RECALL_OBSERVABILITY"
DB_DIR_NAME: Final = ".observability"
DB_FILE_NAME: Final = "obs.sqlite3"
RETENTION_BATCH: Final = 500
RETENTION_MAX_BATCHES: Final = 100  # per pass: a huge backlog is worked off over several passes
RETENTION_PAUSE_S: Final = 0.05
RETENTION_INTERVAL_S: Final = 3600.0
RETENTION_FIRST_DELAY_S: Final = 60.0
_DAY_S: Final = 86400


def default_db_path(data_dir: Path) -> Path:
    """The store lives beside the per-user folders, never inside one (user ids cannot start with a dot)."""
    return Path(data_dir) / DB_DIR_NAME / DB_FILE_NAME


@dataclass(frozen=True, slots=True)
class RetentionHealth:
    passes: int
    deleted: int
    failures: int
    last_error: str | None  # exception class name only


class SampleRetention:
    """Deletes HTTP samples, model calls, agent steps, process samples, turns, replies and session hours older than `detail_days` in small batches; runs are never touched."""

    def __init__(
        self, store: ObservabilityStore, detail_days: int, *, clock: Callable[[], float] = time.time,
        batch_size: int = RETENTION_BATCH, max_batches: int = RETENTION_MAX_BATCHES, pause_s: float = RETENTION_PAUSE_S,
        interval_s: float = RETENTION_INTERVAL_S, first_delay_s: float = RETENTION_FIRST_DELAY_S,
    ) -> None:
        if detail_days < 1 or batch_size < 1 or max_batches < 1 or pause_s < 0 or interval_s <= 0 or first_delay_s < 0:
            raise ValueError("detail_days, batch_size, max_batches and interval_s must be positive; delays not negative")
        self._store = store
        self._days = detail_days
        self._clock = clock
        self._batch = batch_size
        self._max_batches = max_batches
        self._pause = pause_s
        self._interval = interval_s
        self._first_delay = first_delay_s
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()
        self._passes = self._deleted = self._failures = 0
        self._last_error: str | None = None

    def run_once(self) -> int:
        """One bounded pass: batches of short transactions with a pause between them; returns the rows deleted."""
        cutoff = self._clock() - self._days * _DAY_S
        total = 0
        try:
            for delete in (
                self._store.delete_http_samples_before, self._store.delete_model_calls_before,
                self._store.delete_agent_steps_before, self._store.delete_process_samples_before,
                self._store.delete_turns_before, self._store.delete_replies_before, self._store.delete_session_hours_before,
            ):
                for _ in range(self._max_batches):
                    removed = delete(cutoff, self._batch)
                    total += removed
                    if removed < self._batch or self._stop.wait(self._pause):
                        break
        except StoreError as exc:  # busy or broken store: counted, the next pass tries again
            with self._lock:
                self._failures += 1
                self._last_error = type(exc).__name__
        with self._lock:
            self._passes += 1
            self._deleted += total
        return total

    def start(self) -> None:
        if self._thread is not None:
            return
        self._thread = threading.Thread(target=self._loop, name="obs-retention", daemon=True)
        self._thread.start()

    def stop(self, timeout_s: float = 5.0) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout_s)

    def health(self) -> RetentionHealth:
        with self._lock:
            return RetentionHealth(self._passes, self._deleted, self._failures, self._last_error)

    def _loop(self) -> None:
        delay = self._first_delay
        while not self._stop.wait(delay):
            self.run_once()
            delay = self._interval


class ObservabilityRuntime:
    """Store, run identity, writer and retention of this process. Also the recorder the HTTP middleware writes to."""

    def __init__(
        self, store: ObservabilityStore, identity: RunIdentity, writer: MetricsWriter, retention: SampleRetention,
        process_sample_s: float = DEFAULT_INTERVAL_S,
    ) -> None:
        self.store = store
        self.identity = identity
        self.writer = writer
        self.retention = retention
        self.calls = CallRecorder(identity.run_id, writer.record)  # records every provider call made while active
        self.steps = StepRecorder(identity.run_id, writer.record)  # records agent steps while active
        self.sessions = SessionTracker(identity.run_id, writer.record)  # session-hours and reads after a reply (web)
        self._session_ticker = SessionTicker(self.sessions)
        self.turns = TurnRecorder(identity.run_id, writer.record)  # records finished turns while active
        self.process_sample_s = process_sample_s
        self.process = ProcessSampler(identity.run_id, writer.record, interval_s=process_sample_s)
        self._lock = threading.Lock()
        self._active = False
        self._ended = False

    @property
    def run_id(self) -> str:
        return self.identity.run_id

    @property
    def active(self) -> bool:
        return self._active

    def start(self) -> bool:
        """Record the run and start the writer and retention threads. False (logged once) when the store fails."""
        with self._lock:
            if self._active or self._ended:
                return self._active
            try:
                self.store.start_run(self.identity)
            except (StoreError, OSError):
                logger.warning("observability.unavailable", exc_info=True)
                return False
            self.writer.start()
            self.retention.start()
            self.process.start()
            self._session_ticker.start()
            install_recorder(self.calls)
            install_step_recorder(self.steps)
            install_turn_recorder(self.turns)
            self._active = True
            return True

    def record(self, sample: HttpMeasurement) -> bool:
        """Recorder for the HTTP middleware: False (not counted) before start and after stop."""
        return self._active and self.writer.record(sample)

    def stop(self) -> None:
        """Clean shutdown: stop accepting samples, flush the writer, stop retention, then record the clean stop."""
        with self._lock:
            if self._ended:
                return
            self._ended = True
            was_active, self._active = self._active, False
        if not was_active:
            return
        uninstall_recorder(self.calls)
        uninstall_step_recorder(self.steps)
        uninstall_turn_recorder(self.turns)
        self._session_ticker.stop()
        self.sessions.stop()  # flushes the running hour (partial) and open reply windows before the writer stops
        self.retention.stop()
        self.process.stop()  # its last sample goes through the writer, so it stops before the writer
        self.writer.stop()
        try:
            self.store.end_run(self.identity.run_id, "clean")
        except (StoreError, OSError):
            logger.warning("observability.stop_failed", exc_info=True)

    def health(self) -> WriterHealth:
        return self.writer.health()


def writer_health(runtime: ObservabilityRuntime | None) -> WriterHealth | None:
    """Writer counters for a later admin API; None when metrics are off."""
    return None if runtime is None else runtime.health()


def open_runtime(
    role: str, data_dir: Path, *, config=None, env: dict[str, str] | None = None,
    clock: Callable[[], float] = time.time,
) -> ObservabilityRuntime | None:
    """The runtime for this process, or None when metrics are off or the store cannot be opened (logged, fail open).

    Off means nothing touches the disk: no folder, no file. `config` defaults to `settings.yaml`.
    """
    from src.config.settings import OBSERVABILITY, parse_observability_enabled

    config = config or OBSERVABILITY
    source = os.environ if env is None else env
    if not parse_observability_enabled(config.enabled, source.get(ENV_VAR)):
        return None
    path = Path(config.db_path) if config.db_path else default_db_path(data_dir)
    try:
        store = ObservabilityStore(path, clock=clock)
    except (StoreError, OSError):
        logger.warning("observability.unavailable", exc_info=True)
        return None
    identity = RunIdentity.current(role)
    writer = MetricsWriter(store, capacity=config.writer_capacity, batch_size=config.writer_batch_size)
    return ObservabilityRuntime(
        store, identity, writer, SampleRetention(store, config.detail_days, clock=clock),
        process_sample_s=config.process_sample_s,
    )
