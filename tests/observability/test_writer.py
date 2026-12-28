import dataclasses
import sqlite3
import tempfile
import threading
import time
import unittest
from contextlib import closing
from pathlib import Path

from src.observability import store as obs
from src.observability.records import HttpMeasurement, HttpMethod, RouteGroup
from src.observability.store import ObservabilityStore
from src.observability.writer import MetricsWriter

RUN = "a" * 32


def sample(n: int = 0, **kw) -> HttpMeasurement:
    base = dict(
        run_id=RUN, at=1_800_000_000.0 + n, route=RouteGroup.CHATS, method=HttpMethod.POST, status=200,
        request_bytes=10, response_bytes=20, duration_s=0.01,
    )
    base.update(kw)
    return HttpMeasurement(**base)


class FakeSink:
    def __init__(self) -> None:
        self.batches: list[list[HttpMeasurement]] = []
        self.fail = 0  # number of upcoming calls that raise
        self.gate: threading.Event | None = None
        self.entered = threading.Event()
        self.error: Exception = sqlite3.OperationalError("database is locked: secret text")

    def insert_http_samples(self, samples) -> int:
        self.entered.set()
        if self.gate is not None:
            self.gate.wait(10)
        if self.fail:
            self.fail -= 1
            raise self.error
        self.batches.append(list(samples))
        return len(samples)

    @property
    def total(self) -> int:
        return sum(len(b) for b in self.batches)


def writer(sink, **kw) -> MetricsWriter:
    kw.setdefault("flush_interval_s", 0.02)
    kw.setdefault("retry_delay_s", 0.01)
    return MetricsWriter(sink, **kw)


def wait_for(cond, timeout=5.0) -> bool:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.005)
    return False


class RecordTests(unittest.TestCase):
    def test_record_is_immutable_and_slotted(self) -> None:
        m = sample()
        with self.assertRaises(dataclasses.FrozenInstanceError):
            m.status = 500  # type: ignore[misc]
        with self.assertRaises((AttributeError, TypeError)):
            m.extra = 1  # type: ignore[attr-defined]

    def test_unknown_is_distinct_from_zero(self) -> None:
        a = sample(request_bytes=None, response_bytes=0, status=None)
        self.assertIsNone(a.request_bytes)
        self.assertEqual(a.response_bytes, 0)
        self.assertIsNone(a.status)

    def test_invalid_values_rejected(self) -> None:
        for bad in (
            dict(run_id="not-a-run"), dict(route="/api/chats/123"), dict(method="GET"), dict(status=99),
            dict(status=600), dict(status=True), dict(request_bytes=-1), dict(response_bytes=1.5),
            dict(request_bytes=True), dict(duration_s=-0.1), dict(duration_s=float("nan")),
            dict(at=float("inf")), dict(incomplete=1), dict(stream="yes"),
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                sample(**bad)

    def test_route_enum_is_bounded_and_has_dashboard(self) -> None:
        self.assertIn("dashboard", {r.value for r in RouteGroup})
        self.assertLess(len(RouteGroup), 32)

    def test_method_normalizes_unknown_to_other(self) -> None:
        self.assertIs(HttpMethod.normalize("get"), HttpMethod.GET)
        self.assertIs(HttpMethod.normalize("PROPFIND"), HttpMethod.OTHER)

    def test_fields_hold_no_free_text(self) -> None:
        types = {f.name: f.type for f in dataclasses.fields(HttpMeasurement)}
        self.assertNotIn("str", {t for n, t in types.items() if n != "run_id"})


class WriterBehaviourTests(unittest.TestCase):
    def test_batches_are_written_in_order(self) -> None:
        sink = FakeSink()
        w = writer(sink, batch_size=5, flush_interval_s=30)
        w.start()
        for i in range(12):
            self.assertTrue(w.record(sample(i)))
        self.assertTrue(w.flush(5))
        self.assertEqual([s.at for b in sink.batches for s in b], [1_800_000_000.0 + i for i in range(12)])
        self.assertTrue(all(len(b) <= 5 for b in sink.batches))
        h = w.health()
        self.assertEqual((h.written, h.queued, h.dropped, h.failed_batches), (12, 0, 0, 0))
        self.assertTrue(w.stop(2))

    def test_interval_flushes_a_partial_batch(self) -> None:
        sink = FakeSink()
        w = writer(sink, batch_size=50, flush_interval_s=0.03)
        w.start()
        w.record(sample())
        self.assertTrue(wait_for(lambda: sink.total == 1))
        w.stop(2)

    def test_record_without_start_only_queues(self) -> None:
        sink = FakeSink()
        w = writer(sink, capacity=3, batch_size=1)
        results = [w.record(sample(i)) for i in range(5)]
        self.assertEqual(results, [True, True, True, False, False])
        h = w.health()
        self.assertEqual((h.queued, h.dropped_overflow, h.running), (3, 2, False))

    def test_overflow_under_slow_store_is_bounded_and_nonblocking(self) -> None:
        sink = FakeSink()
        sink.gate = threading.Event()
        w = writer(sink, capacity=50, batch_size=10, flush_interval_s=0.01)
        w.start()
        w.record(sample())
        self.assertTrue(sink.entered.wait(5))
        started = time.monotonic()
        accepted = sum(w.record(sample(i)) for i in range(10_000))
        self.assertLess(time.monotonic() - started, 2.0)
        h = w.health()
        self.assertEqual(accepted, 50)
        self.assertEqual(h.dropped_overflow, 10_000 - 50)
        self.assertLessEqual(h.max_queued, 50)
        self.assertEqual(h.queued, 51)  # 50 waiting + 1 in flight
        self.assertGreater(h.lag_s, 0)
        sink.gate.set()
        self.assertTrue(w.flush(5))
        self.assertEqual(sink.total, 51)
        self.assertEqual(w.health().lag_s, 0)
        w.stop(2)

    def test_lag_uses_the_injected_clock(self) -> None:
        now = [10.0]
        w = writer(FakeSink(), monotonic=lambda: now[0])
        w.record(sample())
        now[0] = 17.5
        self.assertEqual(w.health().lag_s, 7.5)

    def test_failing_store_retries_then_counts_a_failed_batch(self) -> None:
        sink = FakeSink()
        sink.fail = 100
        w = writer(sink, batch_size=4, max_attempts=3)
        w.start()
        for i in range(4):
            w.record(sample(i))
        self.assertTrue(w.flush(5))
        h = w.health()
        self.assertEqual((h.failed_batches, h.dropped_failed, h.written, h.retries), (1, 4, 0, 2))
        self.assertEqual(h.last_error, "OperationalError")
        self.assertNotIn("secret", repr(h))
        sink.fail = 0
        w.record(sample(9))
        self.assertTrue(w.flush(5))  # the writer survived
        self.assertEqual(w.health().written, 1)
        w.stop(2)

    def test_transient_error_is_retried_without_loss(self) -> None:
        sink = FakeSink()
        sink.fail = 2
        w = writer(sink, batch_size=3, max_attempts=3)
        w.start()
        for i in range(3):
            w.record(sample(i))
        self.assertTrue(w.flush(5))
        h = w.health()
        self.assertEqual((h.written, h.failed_batches, h.retries), (3, 0, 2))
        w.stop(2)

    def test_non_sqlite_errors_never_reach_the_caller_or_logs(self) -> None:
        sink = FakeSink()
        sink.fail = 100
        sink.error = RuntimeError("boom")
        w = writer(sink, max_attempts=1)
        w.start()
        with self.assertNoLogs(level="DEBUG"):
            self.assertTrue(w.record(sample()))
            w.flush(5)
        self.assertEqual(w.health().failed_batches, 1)
        w.stop(2)

    def test_stop_flushes_queued_samples(self) -> None:
        sink = FakeSink()
        w = writer(sink, batch_size=10, flush_interval_s=60)
        w.start()
        for i in range(25):
            w.record(sample(i))
        self.assertTrue(w.stop(5))
        self.assertEqual(sink.total, 25)
        self.assertFalse(w.health().running)

    def test_after_stop_samples_are_dropped_and_counted(self) -> None:
        w = writer(FakeSink())
        w.start()
        w.stop(2)
        self.assertFalse(w.record(sample()))
        self.assertEqual(w.health().dropped_shutdown, 1)
        with self.assertRaises(RuntimeError):
            w.start()

    def test_stop_is_bounded_with_a_stuck_store(self) -> None:
        sink = FakeSink()
        sink.gate = threading.Event()
        w = writer(sink, batch_size=2)
        w.start()
        for i in range(5):
            w.record(sample(i))
        self.assertTrue(sink.entered.wait(5))
        started = time.monotonic()
        self.assertFalse(w.stop(0.2))
        self.assertLess(time.monotonic() - started, 2.0)
        h = w.health()
        self.assertEqual((h.dropped_shutdown, h.unconfirmed_shutdown, h.dropped, h.queued), (3, 2, 3, 0))
        before = w.health()
        sink.gate.set()
        self.assertTrue(wait_for(lambda: sink.total == 2))  # the late insert did commit
        w._thread.join(5)
        self.assertEqual(w.health(), before)  # but no counter moved: never written, failed or dropped as well
        self.assertEqual((before.written, before.dropped_failed, before.failed_batches), (0, 0, 0))

    def test_stop_gives_up_retrying_at_the_deadline(self) -> None:
        sink = FakeSink()
        sink.fail = 10_000
        w = writer(sink, batch_size=1, max_attempts=10_000, retry_delay_s=0.01)
        w.start()
        w.record(sample())
        self.assertTrue(wait_for(lambda: w.health().retries > 0))
        started = time.monotonic()
        w.stop(0.2)
        self.assertLess(time.monotonic() - started, 2.0)

    def test_stop_before_start_and_twice(self) -> None:
        w = writer(FakeSink())
        w.record(sample())
        self.assertFalse(w.stop(0.1))
        self.assertEqual(w.health().dropped_shutdown, 1)
        w.stop(0.1)

    def test_single_background_thread(self) -> None:
        w = writer(FakeSink())
        w.start()
        w.start()
        self.assertEqual(sum(t.name == "obs-writer" for t in threading.enumerate()), 1)
        w.stop(2)
        self.assertEqual(sum(t.name == "obs-writer" for t in threading.enumerate()), 0)

    def test_concurrent_producers_lose_nothing_within_capacity(self) -> None:
        sink = FakeSink()
        w = writer(sink, capacity=5000, batch_size=100)
        w.start()

        def produce() -> None:
            for i in range(250):
                w.record(sample(i))

        threads = [threading.Thread(target=produce) for _ in range(8)]
        [t.start() for t in threads]
        [t.join() for t in threads]
        self.assertTrue(w.stop(5))
        self.assertEqual(sink.total, 2000)

    def test_invalid_configuration(self) -> None:
        for kw in (dict(capacity=0), dict(batch_size=0), dict(capacity=5, batch_size=6), dict(max_attempts=0),
                   dict(flush_interval_s=0)):
            with self.subTest(kw=kw), self.assertRaises(ValueError):
                MetricsWriter(FakeSink(), **kw)


class RealStoreTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "private" / "obs.sqlite3"

    def test_samples_persist_across_reopen(self) -> None:
        store = ObservabilityStore(self.path)
        w = writer(store, batch_size=10)
        w.start()
        items = [sample(i, request_bytes=None if i % 2 else 0, status=None if i == 3 else 200,
                        incomplete=i == 4, stream=i == 5, route=RouteGroup.DASHBOARD if i == 6 else RouteGroup.CHATS)
                 for i in range(20)]
        for m in items:
            w.record(m)
        self.assertTrue(w.stop(5))
        reopened = ObservabilityStore(self.path)
        self.assertEqual(reopened.list_http_samples(RUN), items)
        self.assertEqual(reopened.count_http_samples(), 20)

    def test_batch_is_all_or_nothing(self) -> None:
        store = ObservabilityStore(self.path)
        with closing(sqlite3.connect(self.path)) as conn:
            conn.execute(
                "CREATE TRIGGER reject BEFORE INSERT ON http_samples WHEN NEW.status = 418"
                " BEGIN SELECT RAISE(ABORT, 'rejected'); END"
            )
        with self.assertRaises(sqlite3.DatabaseError):
            store.insert_http_samples([sample(0), sample(1, status=418)])
        self.assertEqual(store.count_http_samples(), 0)

    def test_locked_database_fails_the_batch_not_the_caller(self) -> None:
        store = ObservabilityStore(self.path, busy_timeout_ms=50)
        w = writer(store, batch_size=2, max_attempts=2)
        w.start()
        blocker = sqlite3.connect(self.path, isolation_level=None)
        self.addCleanup(blocker.close)
        blocker.execute("BEGIN IMMEDIATE")
        self.assertTrue(w.record(sample(0)))
        self.assertTrue(w.record(sample(1)))
        self.assertTrue(w.flush(5))
        h = w.health()
        self.assertEqual((h.failed_batches, h.dropped_failed, h.last_error), (1, 2, "StoreBusyError"))
        blocker.execute("ROLLBACK")
        w.record(sample(2))
        self.assertTrue(w.flush(5))
        self.assertEqual(store.count_http_samples(), 1)
        w.stop(2)

    def test_migration_from_v1_keeps_runs_and_adds_samples(self) -> None:
        v1 = obs.MIGRATIONS[:1]
        old = ObservabilityStore(self.path, migrations=v1)
        run = old.start_run(obs.RunIdentity.create("web", "1.0.0", "abc1234"))
        self.assertEqual(old.schema_version, 1)
        new = ObservabilityStore(self.path)
        self.assertEqual(new.schema_version, obs.SCHEMA_VERSION)
        self.assertGreaterEqual(obs.SCHEMA_VERSION, 6)
        self.assertEqual(new.get_run(run.run_id).run_id, run.run_id)
        self.assertEqual(new.deployments()[0].build, "abc1234")
        self.assertEqual(new.insert_http_samples([sample()]), 1)
        with closing(sqlite3.connect(self.path)) as conn:
            cols = {r[1] for r in conn.execute("PRAGMA table_info(http_samples)")}
        self.assertEqual(cols, {"id", "run_id", "at", "route", "method", "status", "request_bytes",
                                "response_bytes", "duration_s", "incomplete", "stream", "template", "encoding",
                                "body_bytes_pre", "kind"})

    def test_unknown_stays_null_in_the_database(self) -> None:
        store = ObservabilityStore(self.path)
        store.insert_http_samples([sample(request_bytes=None, response_bytes=0, status=None)])
        with closing(sqlite3.connect(self.path)) as conn:
            row = conn.execute("SELECT request_bytes, response_bytes, status FROM http_samples").fetchone()
        self.assertEqual(row, (None, 0, None))


if __name__ == "__main__":
    unittest.main()
