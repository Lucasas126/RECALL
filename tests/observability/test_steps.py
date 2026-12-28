"""Agent step records: validation, store (v5), writer, retention and the recorder."""
from __future__ import annotations

import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from src.observability import runtime as rt
from src.observability import steps
from src.observability import store as obs
from src.observability.records import StepKind, StepOutcome, StepRecord
from src.observability.steps import StepRecorder, record_step
from src.observability.store import ObservabilityStore, RunIdentity
from src.observability.writer import MetricsWriter

RUN = "d" * 32
NOW = 1_800_000_000.0
DAY = 86400.0


def step(at=NOW, kind="parallel", outcome=StepOutcome.FOUND, count=2, **kw) -> StepRecord:
    kw.setdefault("step", StepKind.ASSOCIATIVE)
    kw.setdefault("duration_ms", 120)
    return StepRecord(RUN, at, "user-a", kind=kind, outcome=outcome, count=count, **kw)


class RecordTests(unittest.TestCase):
    def test_valid_associative_outcomes(self) -> None:
        for outcome, count in (("declined", None), ("discarded", None), ("no_match", 0), ("found", 3),
                               ("cancelled", None)):
            step(outcome=StepOutcome(outcome), count=count)
        step(outcome=StepOutcome.ERROR, count=None, error_type="RuntimeError")

    def test_count_rules(self) -> None:
        for outcome, count in (("declined", 0), ("discarded", 1), ("no_match", None), ("no_match", 2),
                               ("found", None), ("found", 0)):
            with self.subTest(outcome=outcome, count=count), self.assertRaises(ValueError):
                step(outcome=StepOutcome(outcome), count=count)
        with self.assertRaises(ValueError):
            step(outcome=StepOutcome.FOUND, count=True)

    def test_unknown_or_foreign_values_are_rejected(self) -> None:
        for kwargs in (
            {"kind": "free text"}, {"kind": "mcp"}, {"outcome": StepOutcome.USER_APPROVED},
            {"outcome": "found"}, {"step": "associative"}, {"duration_ms": -1}, {"duration_ms": None},
            {"outcome": StepOutcome.CANCELLED, "error_type": "X"},
        ):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                step(**{"count": None, "outcome": StepOutcome.CANCELLED, **kwargs})
        with self.assertRaises(ValueError):
            step(outcome=StepOutcome.ERROR, count=None)
        with self.assertRaises(ValueError):
            step(outcome=StepOutcome.ERROR, count=None, error_type="bad type text")

    def test_search_and_use_steps(self) -> None:
        step(step=StepKind.ASSOCIATIVE_SEARCH, outcome=StepOutcome.OK, count=7)
        step(step=StepKind.ASSOCIATIVE_SEARCH, outcome=StepOutcome.CANCELLED, count=None)
        step(step=StepKind.ASSOCIATIVE_USE, outcome=StepOutcome.LATE, count=None)
        for kwargs in (
            {"step": StepKind.ASSOCIATIVE_SEARCH, "outcome": StepOutcome.OK, "count": None},
            {"step": StepKind.ASSOCIATIVE_SEARCH, "outcome": StepOutcome.CANCELLED, "count": 1},
            {"step": StepKind.ASSOCIATIVE_USE, "outcome": StepOutcome.USED, "count": 1},
            {"step": StepKind.ASSOCIATIVE_USE, "outcome": StepOutcome.FOUND, "count": None},
        ):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                step(**kwargs)

    def test_tool_and_approval_kinds_are_closed(self) -> None:
        from src.agent.tools import TOOL_ORDER

        name = TOOL_ORDER[0]
        step(step=StepKind.TOOL, kind=name, outcome=StepOutcome.OK, count=None)
        step(step=StepKind.TOOL, kind="mcp", outcome=StepOutcome.ERROR, count=None, error_type="OSError")
        step(step=StepKind.APPROVAL, kind="reviewer", outcome=StepOutcome.ESCALATED, count=None)
        for kind in ("server__tool", "parallel", ""):
            with self.assertRaises(ValueError):
                step(step=StepKind.TOOL, kind=kind, outcome=StepOutcome.OK, count=None)
        with self.assertRaises(ValueError):
            step(step=StepKind.APPROVAL, kind="my-box", outcome=StepOutcome.DENIED, count=None)


class StoreTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.store = ObservabilityStore(self.dir / "o" / "obs.sqlite3", clock=lambda: NOW)

    def test_round_trip_keeps_null_count_distinct_from_zero(self) -> None:
        rows = [step(outcome=StepOutcome.DECLINED, count=None), step(outcome=StepOutcome.NO_MATCH, count=0),
                step(outcome=StepOutcome.FOUND, count=4)]
        self.assertEqual(self.store.insert_agent_steps(rows), 3)
        self.assertEqual(self.store.list_agent_steps(), rows)
        self.assertEqual(self.store.count_agent_steps(RUN), 3)
        self.assertEqual(self.store.count_agent_steps("e" * 32), 0)
        self.assertEqual(self.store.insert_agent_steps([]), 0)

    def test_batch_is_atomic(self) -> None:
        broken = object.__new__(StepRecord)
        with self.assertRaises(Exception):
            self.store.insert_agent_steps([step(), broken])
        self.assertEqual(self.store.count_agent_steps(), 0)

    def test_migration_from_v4_is_transactional_and_keeps_data(self) -> None:
        path = self.dir / "old" / "obs.db"
        old = ObservabilityStore(path, migrations=obs.MIGRATIONS[:4])
        self.assertEqual(old.schema_version, 4)
        ident = RunIdentity.create("web", "1.0.0", "aaaaaaa")
        old.start_run(ident)
        new = ObservabilityStore(path)
        self.assertEqual((new.schema_version, obs.SCHEMA_VERSION), (5, 5))
        self.assertEqual(len(new.list_runs()), 1)
        new.insert_agent_steps([step()])
        with closing(sqlite3.connect(path)) as conn:
            names = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='index'")}
        self.assertTrue({"agent_steps_at", "agent_steps_user_at", "agent_steps_run_at"} <= names)

    def test_failed_v5_migration_rolls_back_to_v4(self) -> None:
        path = self.dir / "bad" / "obs.db"
        ObservabilityStore(path, migrations=obs.MIGRATIONS[:4])
        bad = (*obs.MIGRATIONS[:4], (obs.MIGRATIONS[4][0], "THIS IS NOT SQL"))
        with self.assertRaises(Exception):
            ObservabilityStore(path, migrations=bad)
        self.assertEqual(ObservabilityStore(path, migrations=obs.MIGRATIONS[:4]).schema_version, 4)
        with closing(sqlite3.connect(path)) as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM sqlite_master WHERE name = 'agent_steps'").fetchone()[0], 0)

    def test_retention_deletes_old_steps_in_batches(self) -> None:
        self.store.start_run(RunIdentity.create("web", "1.0.0", "abc123"))
        self.store.insert_agent_steps(
            [step(at=NOW - 100 * DAY + i) for i in range(5)] + [step(at=NOW - 89 * DAY), step(at=NOW)]
        )
        retention = rt.SampleRetention(self.store, 90, clock=lambda: NOW, batch_size=2, pause_s=0.0)
        self.assertEqual(retention.run_once(), 5)
        self.assertEqual([s.at for s in self.store.list_agent_steps()], [NOW - 89 * DAY, NOW])
        self.assertEqual(len(self.store.list_runs()), 1)
        with self.assertRaises(ValueError):
            self.store.delete_agent_steps_before(NOW, 0)

    def test_writer_stores_steps_beside_other_kinds(self) -> None:
        writer = MetricsWriter(self.store)
        writer.start()
        self.assertTrue(writer.record(step()))
        self.assertTrue(writer.flush())
        writer.stop()
        self.assertEqual(self.store.count_agent_steps(), 1)

    def test_writer_refuses_steps_for_a_sink_without_the_method(self) -> None:
        class Sink:
            def insert_http_samples(self, samples): return 0

        with self.assertRaises(TypeError):
            MetricsWriter(Sink()).record(step())


class RecorderTests(unittest.TestCase):
    def setUp(self) -> None:
        self.rows: list = []
        self.recorder = StepRecorder(RUN, self.rows.append, clock=lambda: NOW)

    def test_records_and_rounds(self) -> None:
        self.assertTrue(self.recorder.record("user-a", StepKind.ASSOCIATIVE, "parallel", StepOutcome.FOUND, 12.6, 2))
        self.assertEqual((self.rows[0].duration_ms, self.rows[0].at, self.rows[0].count), (13, NOW, 2))

    def test_error_type_is_the_class_name_only(self) -> None:
        self.recorder.record("user-a", StepKind.ASSOCIATIVE, "parallel", StepOutcome.ERROR, 1, None, ValueError("secret text"))
        self.assertEqual(self.rows[0].error_type, "ValueError")
        self.assertNotIn("secret", repr(self.rows))

    def test_bad_record_and_failing_sink_never_raise(self) -> None:
        self.assertFalse(self.recorder.record("user-a", StepKind.ASSOCIATIVE, "other", StepOutcome.FOUND, 1, 1))
        self.assertFalse(self.recorder.record("bad user!", StepKind.ASSOCIATIVE, "parallel", StepOutcome.DECLINED, 1))
        self.assertEqual(self.recorder.rejected, 2)

        def boom(record):
            raise OSError("disk text")

        failing = StepRecorder(RUN, boom)
        self.assertFalse(failing.record("user-a", StepKind.ASSOCIATIVE, "parallel", StepOutcome.DECLINED, 1))
        self.assertEqual(failing.sink_errors, {"OSError": 1})

    def test_negative_duration_is_clamped(self) -> None:
        self.recorder.record("user-a", StepKind.ASSOCIATIVE, "parallel", StepOutcome.DECLINED, -5)
        self.assertEqual(self.rows[0].duration_ms, 0)

    def test_disabled_is_a_no_op(self) -> None:
        self.assertFalse(steps.steps_enabled())
        record_step("user-a", StepKind.ASSOCIATIVE, "parallel", StepOutcome.DECLINED, 1)  # nothing installed: no error

    def test_installed_recorder_is_used_and_uninstalled(self) -> None:
        steps.install_step_recorder(self.recorder)
        self.addCleanup(steps.uninstall_step_recorder, self.recorder)
        record_step("user-a", StepKind.ASSOCIATIVE, "parallel", StepOutcome.DECLINED, 1)
        steps.uninstall_step_recorder(self.recorder)
        record_step("user-a", StepKind.ASSOCIATIVE, "parallel", StepOutcome.DECLINED, 1)
        self.assertEqual(len(self.rows), 1)

    def test_runtime_installs_and_uninstalls_with_its_lifecycle(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        runtime = rt.open_runtime("web", Path(tmp.name), env={})
        self.assertIsNotNone(runtime)
        self.assertFalse(steps.steps_enabled())
        runtime.start()
        self.assertTrue(steps.steps_enabled())
        record_step("user-a", StepKind.ASSOCIATIVE, "sequential", StepOutcome.NO_MATCH, 5, 0)
        runtime.stop()
        self.assertFalse(steps.steps_enabled())
        self.assertEqual([s.outcome for s in runtime.store.list_agent_steps()], [StepOutcome.NO_MATCH])


if __name__ == "__main__":
    unittest.main()
