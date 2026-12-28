"""Records timed agent steps (associative lookups, later tools and approvals) into the metrics writer.

Call sites pass the internal user id explicitly and use `record_step`, which does nothing while observability is
off. Recording never raises into the caller; a record that fails validation or a failing sink is only counted.
"""
from __future__ import annotations

import time
from collections.abc import Callable

from src.observability.model_calls import _error_type
from src.observability.records import StepKind, StepOutcome, StepRecord


class StepRecorder:
    """Turns finished steps into records of one process run. `sink` receives each record (for example `MetricsWriter.record`)."""

    def __init__(self, run_id: str, sink: Callable[[StepRecord], object], *, clock: Callable[[], float] = time.time) -> None:
        self.run_id = run_id
        self._sink = sink
        self._clock = clock
        self.sink_errors: dict[str, int] = {}  # sink failures by exception class name only: not recorded
        self.rejected = 0  # records that failed validation (a bug at the caller): not recorded

    def record(
        self, user_id: str, step: StepKind, kind: str, outcome: StepOutcome, duration_ms: float,
        count: int | None = None, error: BaseException | None = None,
    ) -> bool:
        """Store one finished step; False when it was rejected or the sink refused it. Never raises."""
        try:
            record = StepRecord(
                self.run_id, self._clock(), user_id, step, kind, outcome, max(0, round(duration_ms)), count,
                _error_type(error) if outcome is StepOutcome.ERROR and error is not None else None,
            )
        except (ValueError, TypeError):
            self.rejected += 1
            return False
        try:
            return self._sink(record) is not False
        except Exception as exc:  # noqa: BLE001 - observing a step must never break it
            name = _error_type(exc)
            self.sink_errors[name] = self.sink_errors.get(name, 0) + 1
            return False


_ACTIVE: StepRecorder | None = None


def install_step_recorder(recorder: StepRecorder) -> None:
    """Make `recorder` the one `record_step` writes to; the runtime does this at start (one per process)."""
    global _ACTIVE
    _ACTIVE = recorder


def uninstall_step_recorder(recorder: StepRecorder) -> None:
    global _ACTIVE
    if _ACTIVE is recorder:
        _ACTIVE = None


def steps_enabled() -> bool:
    return _ACTIVE is not None


def record_step(
    user_id: str, step: StepKind, kind: str, outcome: StepOutcome, duration_ms: float,
    count: int | None = None, error: BaseException | None = None,
) -> None:
    """Record a finished step while observability is on; a no-op otherwise. Never raises."""
    recorder = _ACTIVE
    if recorder is not None:
        recorder.record(user_id, step, kind, outcome, duration_ms, count, error)
