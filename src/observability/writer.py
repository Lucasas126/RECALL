"""Bounded, non-blocking writer for HTTP measurements: one background thread per writer, batched transactional inserts.

`record` never blocks, never raises for storage reasons and never logs; every loss is counted and shown by `health`.
"""
from __future__ import annotations

import threading
import time
from collections import deque
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Final, Protocol

from src.observability.records import (
    HttpMeasurement, ModelCallRecord, ProcessSample, ReplyRecord, SessionHourRecord, StepRecord, TurnRecord,
)

Sample = (
    HttpMeasurement | ModelCallRecord | ProcessSample | StepRecord | TurnRecord | ReplyRecord | SessionHourRecord
)

# Each sample type and the sink method that stores a batch of it; the batches of one type share a transaction.
_KINDS: Final = (
    (HttpMeasurement, "insert_http_samples"),
    (ModelCallRecord, "insert_model_calls"),
    (ProcessSample, "insert_process_samples"),
    (StepRecord, "insert_agent_steps"),
    (TurnRecord, "insert_turns"),
    (ReplyRecord, "insert_replies"),
    (SessionHourRecord, "insert_session_hours"),
)

DEFAULT_CAPACITY: Final = 2048
DEFAULT_BATCH_SIZE: Final = 100
DEFAULT_FLUSH_INTERVAL_S: Final = 1.0
DEFAULT_MAX_ATTEMPTS: Final = 3
DEFAULT_RETRY_DELAY_S: Final = 0.25
DEFAULT_STOP_TIMEOUT_S: Final = 5.0
MAX_CAPACITY: Final = 100_000


class SampleSink(Protocol):
    """What the writer needs from a store: an all-or-nothing batch insert."""

    def insert_http_samples(self, samples: Sequence[HttpMeasurement]) -> int: ...

    def insert_model_calls(self, calls: Sequence[ModelCallRecord]) -> int:
        """Needed only when model call records are queued; a sink without it makes `record` refuse them."""
        ...

    def insert_process_samples(self, samples: Sequence[ProcessSample]) -> int:
        """Needed only when process samples are queued; a sink without it makes `record` refuse them."""
        ...

    def insert_agent_steps(self, steps: Sequence[StepRecord]) -> int:
        """Needed only when agent step records are queued; a sink without it makes `record` refuse them."""
        ...

    def insert_turns(self, turns: Sequence[TurnRecord]) -> int:
        """Needed only when turn records are queued."""
        ...

    def insert_replies(self, replies: Sequence[ReplyRecord]) -> int:
        """Needed only when reply records are queued."""
        ...

    def insert_session_hours(self, hours: Sequence[SessionHourRecord]) -> int:
        """Needed only when session-hour records are queued."""
        ...


@dataclass(frozen=True, slots=True)
class WriterHealth:
    """Counters since the writer was created. `lag_s` is the age of the oldest sample not yet stored (0 when none)."""

    running: bool
    capacity: int
    queued: int
    max_queued: int
    written: int
    dropped_overflow: int
    dropped_failed: int
    dropped_shutdown: int
    unconfirmed_shutdown: int  # in flight at stop: may or may not have been committed, so not a drop
    failed_batches: int
    retries: int
    lag_s: float
    last_error: str | None  # exception class name only, never its text

    @property
    def dropped(self) -> int:
        return self.dropped_overflow + self.dropped_failed + self.dropped_shutdown


class MetricsWriter:
    """Accepts measurements from any thread and stores them in batches from a single background thread."""

    def __init__(
        self, sink: SampleSink, *, capacity: int = DEFAULT_CAPACITY, batch_size: int = DEFAULT_BATCH_SIZE,
        flush_interval_s: float = DEFAULT_FLUSH_INTERVAL_S, max_attempts: int = DEFAULT_MAX_ATTEMPTS,
        retry_delay_s: float = DEFAULT_RETRY_DELAY_S, monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        if not 1 <= capacity <= MAX_CAPACITY:
            raise ValueError(f"capacity must be between 1 and {MAX_CAPACITY}")
        if not 1 <= batch_size <= capacity:
            raise ValueError("batch_size must be between 1 and capacity")
        if flush_interval_s <= 0 or retry_delay_s < 0 or max_attempts < 1:
            raise ValueError("flush_interval_s must be > 0, retry_delay_s >= 0 and max_attempts >= 1")
        self._sink = sink
        self._capacity = capacity
        self._batch_size = batch_size
        self._flush_interval = flush_interval_s
        self._max_attempts = max_attempts
        self._retry_delay = retry_delay_s
        self._monotonic = monotonic
        self._cond = threading.Condition()
        self._queue: deque[tuple[float, Sample]] = deque()
        self._inflight_since: float | None = None  # enqueue time of the oldest sample of the batch being stored
        self._inflight = 0
        self._thread: threading.Thread | None = None
        self._stopping = False
        self._deadline: float | None = None
        self._flush_requested = False
        self._abandoned = False
        self._written = self._overflow = self._failed = self._shutdown = self._unconfirmed = 0
        self._failed_batches = self._retries = self._max_queued = 0
        self._last_error: str | None = None

    # ------------------------------------------------------------ public
    def start(self) -> None:
        """Start the single background thread. Calling it again while running does nothing; a stopped writer stays stopped."""
        with self._cond:
            if self._stopping:
                raise RuntimeError("the writer was stopped")
            if self._thread is not None:
                return
            self._thread = threading.Thread(target=self._run, name="obs-writer", daemon=True)
            self._thread.start()

    def record(self, sample: Sample) -> bool:
        """Queue a sample without blocking. False when it was dropped (queue full or writer stopping); counted.

        One queue, one thread and one set of counters serve every kind; each batch is split by kind and every kind
        is stored in its own all-or-nothing transaction. A sample of another type, or one for a sink that cannot
        store its kind, is a programming error and raises.
        """
        method = next((name for kind, name in _KINDS if isinstance(sample, kind)), None)
        if method is None:
            raise TypeError("sample must be one of the observability record types")
        if not hasattr(self._sink, method):
            raise TypeError(f"this sink cannot store {type(sample).__name__} records ({method} is missing)")
        with self._cond:
            if self._stopping:
                self._shutdown += 1
                return False
            if len(self._queue) >= self._capacity:
                self._overflow += 1
                return False
            self._queue.append((self._monotonic(), sample))
            self._max_queued = max(self._max_queued, len(self._queue))
            if len(self._queue) == 1 or len(self._queue) >= self._batch_size:
                self._cond.notify_all()
            return True

    def flush(self, timeout_s: float = DEFAULT_STOP_TIMEOUT_S) -> bool:
        """Ask for an immediate write and wait up to `timeout_s` until nothing is queued or in flight."""
        deadline = self._monotonic() + timeout_s
        with self._cond:
            self._flush_requested = True
            self._cond.notify_all()
            while self._queue or self._inflight:
                remaining = deadline - self._monotonic()
                if remaining <= 0 or self._thread is None:
                    return False
                self._cond.wait(min(remaining, 0.05))
            return True

    def stop(self, timeout_s: float = DEFAULT_STOP_TIMEOUT_S) -> bool:
        """Stop accepting samples and write what is queued within `timeout_s`.

        Queued samples left over count as dropped; a batch still inside the store call counts as unconfirmed.

        Returns True when everything queued was written. Never blocks longer than the timeout, even on a stuck store.
        """
        with self._cond:
            if not self._stopping:
                self._stopping = True
                self._deadline = self._monotonic() + timeout_s
            thread = self._thread
            self._cond.notify_all()
        if thread is not None:
            thread.join(timeout_s)
        with self._cond:
            clean = not self._queue and not self._inflight
            self._shutdown += len(self._queue)
            self._queue.clear()
            if self._inflight:  # stuck in the store: unconfirmed, late completion changes no counter
                self._abandoned = True
                self._unconfirmed += self._inflight
                self._inflight = 0
                self._inflight_since = None
            self._cond.notify_all()
            return clean

    def health(self) -> WriterHealth:
        with self._cond:
            now = self._monotonic()
            oldest = [t for t in (self._queue[0][0] if self._queue else None, self._inflight_since) if t is not None]
            return WriterHealth(
                running=self._thread is not None and self._thread.is_alive() and not self._stopping,
                capacity=self._capacity, queued=len(self._queue) + self._inflight, max_queued=self._max_queued,
                written=self._written, dropped_overflow=self._overflow, dropped_failed=self._failed,
                dropped_shutdown=self._shutdown, unconfirmed_shutdown=self._unconfirmed,
                failed_batches=self._failed_batches, retries=self._retries,
                lag_s=max(0.0, now - min(oldest)) if oldest else 0.0, last_error=self._last_error,
            )

    # ------------------------------------------------------------ worker
    def _expired(self) -> bool:
        return self._deadline is not None and self._monotonic() >= self._deadline

    def _take_batch(self) -> list[tuple[float, Sample]] | None:
        """Wait for a batch (full, flush interval elapsed, flush requested or stopping); None when it is time to exit."""
        with self._cond:
            while True:
                if self._stopping and (not self._queue or self._expired()):
                    return None
                if self._queue:
                    waited = self._monotonic() - self._queue[0][0]
                    if (
                        len(self._queue) >= self._batch_size or self._flush_requested or self._stopping
                        or waited >= self._flush_interval
                    ):
                        break
                    self._cond.wait(self._flush_interval - waited)
                else:
                    self._flush_requested = False
                    self._cond.wait(self._flush_interval)
            batch = [self._queue.popleft() for _ in range(min(self._batch_size, len(self._queue)))]
            self._inflight = len(batch)
            self._inflight_since = batch[0][0]
            return batch

    def _run(self) -> None:
        while True:
            batch = self._take_batch()
            if batch is None:
                return
            samples = [sample for _, sample in batch]
            results = []
            for kind, method in _KINDS:
                group = [s for s in samples if isinstance(s, kind)]
                if group:
                    results.append((len(group), self._store(getattr(self._sink, method), group)))
            with self._cond:
                if self._abandoned:
                    return
                for size, stored in results:
                    if stored:
                        self._written += size
                    else:
                        self._failed += size
                        self._failed_batches += 1
                self._inflight = 0
                self._inflight_since = None
                self._cond.notify_all()

    def _store(self, insert: Callable[[list], int], samples: list) -> bool:
        """Insert one single-kind batch with bounded attempts. A failure is counted, never raised and never logged."""
        for attempt in range(self._max_attempts):
            try:
                insert(samples)
                return True
            except Exception as exc:  # noqa: BLE001 - the writer must survive any store failure
                with self._cond:
                    if self._abandoned:
                        return False
                    self._last_error = type(exc).__name__
                    last = attempt + 1 >= self._max_attempts or self._expired()
                    if not last:
                        self._retries += 1
                if last:
                    return False
                with self._cond:
                    self._cond.wait(self._retry_delay)
        return False
