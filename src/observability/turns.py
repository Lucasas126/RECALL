"""Records finished turns (one per user or agent turn, from the service's single choke point) into the metrics writer.

Call sites use `record_turn`, which does nothing while observability is off. Recording never raises into the caller.
"""
from __future__ import annotations

import time
from collections.abc import Callable

from src.observability.records import TurnChannel, TurnOutcome, TurnRecord


class TurnRecorder:
    """Turns finished turns into records of one process run. `sink` receives each record (for example `MetricsWriter.record`)."""

    def __init__(self, run_id: str, sink: Callable[[TurnRecord], object], *, clock: Callable[[], float] = time.time) -> None:
        self.run_id = run_id
        self._sink = sink
        self._clock = clock
        self.sink_errors = 0  # sink failures: not recorded
        self.rejected = 0  # records that failed validation (a bug at the caller): not recorded

    def record(self, user_id: str, channel: TurnChannel, outcome: TurnOutcome, duration_ms: float) -> bool:
        """Store one finished turn; False when it was rejected or the sink refused it. Never raises."""
        try:
            record = TurnRecord(self.run_id, self._clock(), user_id, channel, outcome, max(0, round(duration_ms)))
        except (ValueError, TypeError):
            self.rejected += 1
            return False
        try:
            return self._sink(record) is not False
        except Exception:  # noqa: BLE001 - observing a turn must never break it
            self.sink_errors += 1
            return False


_ACTIVE: TurnRecorder | None = None


def install_turn_recorder(recorder: TurnRecorder) -> None:
    """Make `recorder` the one `record_turn` writes to; the runtime does this at start (one per process)."""
    global _ACTIVE
    _ACTIVE = recorder


def uninstall_turn_recorder(recorder: TurnRecorder) -> None:
    global _ACTIVE
    if _ACTIVE is recorder:
        _ACTIVE = None


def turns_enabled() -> bool:
    return _ACTIVE is not None


def record_turn(user_id: str, channel: TurnChannel, outcome: TurnOutcome, duration_ms: float) -> None:
    """Record a finished turn while observability is on; a no-op otherwise. Never raises."""
    recorder = _ACTIVE
    if recorder is not None:
        recorder.record(user_id, channel, outcome, duration_ms)
