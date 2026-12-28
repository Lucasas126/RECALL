import sqlite3
import tempfile
import threading
import unittest
from collections import namedtuple
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

import psutil

from src.config.models import ObservabilityConfig
from src.observability import runtime as rt
from src.observability import store as obs
from src.observability.charts import validate_chart
from src.observability.dashboard import build_section
from src.observability.network import StoreSource
from src.observability.process_sampler import MIN_INTERVAL_S, ProcessSampler
from src.observability.records import HttpMeasurement, HttpMethod, ProcessSample, RouteGroup
from src.observability.source import MetricsFilter
from src.observability.store import ObservabilityStore, RunIdentity
from src.observability.writer import MetricsWriter

RUN = "c" * 32
NOW = datetime(2026, 12, 20, 12, 0, tzinfo=timezone.utc)
Times = namedtuple("Times", "user system")
Mem = namedtuple("Mem", "rss vms")


class FakeProcess:
    """A psutil.Process stand-in; a value of None for a method name makes it raise AccessDenied."""

    def __init__(self, **over):
        self.values = {"memory_info": Mem(10_000_000, 1), "cpu_times": Times(1.0, 0.5), "num_threads": 4, "num_fds": 12}
        self.values.update(over)

    def __getattr__(self, name):
        if name not in self.values:
            raise AttributeError(name)

        def call():
            value = self.values[name]
            if value is None:
                raise psutil.AccessDenied()
            return value
        return call


class SamplerTests(unittest.TestCase):
    def make(self, process, got=None, **kw):
        self.now = [100.0]
        self.mono = [1000.0]
        got = [] if got is None else got
        return ProcessSampler(RUN, got.append, process=process, clock=lambda: self.now[0], monotonic=lambda: self.mono[0], **kw), got

    def test_first_sample_has_no_cpu_then_percent_of_elapsed_time(self):
        proc = FakeProcess()
        sampler, _ = self.make(proc)
        first = sampler.sample()
        self.assertEqual((first.rss_bytes, first.threads, first.open_files, first.cpu_percent), (10_000_000, 4, 12, None))
        proc.values["cpu_times"] = Times(2.0, 1.0)  # 1.5 s of CPU in 10 s
        self.mono[0] += 10
        self.assertAlmostEqual(sampler.sample().cpu_percent, 15.0)

    def test_no_elapsed_time_gives_none_not_zero_or_error(self):
        sampler, _ = self.make(FakeProcess())
        sampler.sample()
        self.assertIsNone(sampler.sample().cpu_percent)

    def test_unavailable_fields_are_none_never_zero(self):
        sampler, _ = self.make(FakeProcess(memory_info=None, cpu_times=None, num_threads=None, num_fds=None))
        s = sampler.sample()
        self.assertEqual((s.rss_bytes, s.cpu_percent, s.threads, s.open_files), (None, None, None, None))

    def test_missing_method_is_none_and_windows_handles_are_used(self):
        proc = FakeProcess(num_handles=77)
        del proc.values["num_fds"]  # not available on this platform
        sampler, _ = self.make(proc)
        self.assertEqual(sampler.sample().open_files, 77)
        proc = FakeProcess()
        del proc.values["num_fds"]
        sampler, _ = self.make(proc)
        self.assertIsNone(sampler.sample().open_files)

    def test_real_process_gives_this_process_only(self):
        s = ProcessSampler(RUN, lambda _: None).sample()
        self.assertGreater(s.rss_bytes, 0)
        self.assertGreaterEqual(s.threads, 1)
        self.assertIsNone(s.cpu_percent)

    def test_interval_minimum(self):
        with self.assertRaises(ValueError):
            ProcessSampler(RUN, lambda _: None, interval_s=MIN_INTERVAL_S - 1)

    def test_take_never_raises_and_counts(self):
        def boom(_):
            raise RuntimeError("queue gone")
        sampler = ProcessSampler(RUN, boom, process=FakeProcess())
        self.assertFalse(sampler.take())
        self.assertEqual(sampler.failures, 1)

    def test_thread_samples_at_start_and_once_more_at_clean_stop(self):
        sampler, got = self.make(FakeProcess(), interval_s=3600)
        sampler.start()
        for _ in range(200):
            if got:
                break
            threading.Event().wait(0.01)
        self.assertEqual(len(got), 1)  # the start sample; the next is an hour away
        sampler.stop()
        self.assertEqual(len(got), 2)
        sampler.stop()
        self.assertEqual(len(got), 2)
        self.assertFalse(any(t.name == "obs-process" and t.is_alive() for t in threading.enumerate()))


class RecordTests(unittest.TestCase):
    def test_validation(self):
        ProcessSample(RUN, 1.0)
        for bad in ({"run_id": "x"}, {"at": float("nan")}, {"rss_bytes": -1}, {"threads": True}, {"cpu_percent": -0.1},
                    {"cpu_percent": float("inf")}):
            with self.assertRaises(ValueError, msg=str(bad)):
                ProcessSample(**{"run_id": RUN, "at": 1.0, **bad})

    def test_config_minimum(self):
        self.assertEqual(ObservabilityConfig().process_sample_s, 60)
        for bad in (9, 0, "60", 10.5):
            with self.assertRaises(ValueError, msg=str(bad)):
                ObservabilityConfig.model_validate({"process_sample_s": bad})
        ObservabilityConfig.model_validate({"process_sample_s": 10})


class StoreCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.clock = [NOW.timestamp() - 86400 * 3]
        self.store = ObservabilityStore(self.dir / "o" / "obs.db", clock=lambda: self.clock[0])

    def run_for(self, role="web", version="1.0.0", build="aaaaaaa"):
        ident = RunIdentity.create(role, version, build)
        self.store.start_run(ident)
        return ident.run_id


class StoreTests(StoreCase):
    def test_roundtrip_keeps_none(self):
        run = self.run_for()
        self.store.insert_process_samples([ProcessSample(run, 5.0), ProcessSample(run, 6.0, 100, 2.5, 3, 9)])
        got = self.store.list_process_samples(run)
        self.assertEqual((got[0].rss_bytes, got[0].cpu_percent, got[0].threads, got[0].open_files), (None,) * 4)
        self.assertEqual(got[1], ProcessSample(run, 6.0, 100, 2.5, 3, 9))
        self.assertEqual(self.store.count_process_samples(), 2)

    def test_batch_is_atomic(self):
        broken = object.__new__(ProcessSample)
        with self.assertRaises(Exception):
            self.store.insert_process_samples([ProcessSample(RUN, 1.0), broken])
        self.assertEqual(self.store.count_process_samples(), 0)

    def test_migration_from_previous_version_keeps_data(self):
        path = self.dir / "old" / "obs.db"
        old = ObservabilityStore(path, migrations=obs.MIGRATIONS[:3])
        self.assertEqual(old.schema_version, 3)
        ident = RunIdentity.create("web", "1.0.0", "aaaaaaa")
        old.start_run(ident)
        new = ObservabilityStore(path)
        self.assertEqual(new.schema_version, obs.SCHEMA_VERSION)
        self.assertEqual(len(new.list_runs()), 1)
        new.insert_process_samples([ProcessSample(ident.run_id, 1.0, 5)])
        with closing(sqlite3.connect(path)) as conn:
            names = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='index'")}
        self.assertTrue({"process_samples_at", "process_samples_run_at"} <= names)

    def test_failed_migration_rolls_back(self):
        path = self.dir / "bad" / "obs.db"
        ObservabilityStore(path, migrations=obs.MIGRATIONS[:3])
        bad = (*obs.MIGRATIONS[:3], (obs.MIGRATIONS[3][0], "THIS IS NOT SQL"))
        with self.assertRaises(Exception):
            ObservabilityStore(path, migrations=bad)
        self.assertEqual(ObservabilityStore(path, migrations=obs.MIGRATIONS[:3]).schema_version, 3)
        with closing(sqlite3.connect(path)) as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM sqlite_master WHERE name = 'process_samples'").fetchone()[0], 0)

    def test_retention_deletes_old_samples_in_batches(self):
        run = self.run_for()
        now = NOW.timestamp()
        self.store.insert_process_samples(
            [ProcessSample(run, now - 100 * 86400 + i) for i in range(5)] + [ProcessSample(run, now - 86400)]
        )
        retention = rt.SampleRetention(self.store, 90, clock=lambda: now, batch_size=2, pause_s=0.0)
        self.assertEqual(retention.run_once(), 5)
        self.assertEqual(self.store.count_process_samples(), 1)
        self.assertEqual(len(self.store.list_runs()), 1)
        with self.assertRaises(ValueError):
            self.store.delete_process_samples_before(now, 0)


class WriterTests(StoreCase):
    def test_writer_stores_process_samples_with_other_kinds(self):
        run = self.run_for()
        writer = MetricsWriter(self.store)
        writer.start()
        self.assertTrue(writer.record(ProcessSample(run, 1.0, 5)))
        self.assertTrue(writer.stop())
        self.assertEqual(self.store.count_process_samples(), 1)

    def test_sink_without_the_method_is_refused(self):
        class Http:
            def insert_http_samples(self, s):
                return len(s)

        with self.assertRaises(TypeError):
            MetricsWriter(Http()).record(ProcessSample(RUN, 1.0))
        with self.assertRaises(TypeError):
            MetricsWriter(Http()).record("nope")


class RuntimeTests(StoreCase):
    def test_runtime_samples_at_start_and_clean_stop_and_disabled_does_nothing(self):
        runtime = rt.open_runtime("web", self.dir / "data", env={})
        self.assertIsNotNone(runtime)
        self.assertTrue(runtime.start())
        runtime.stop()
        samples = runtime.store.list_process_samples(runtime.run_id)
        self.assertGreaterEqual(len(samples), 2)
        self.assertGreater(samples[0].rss_bytes, 0)
        self.assertIsNone(samples[0].cpu_percent)
        self.assertEqual(runtime.store.get_run(runtime.run_id).stop_reason, "clean")
        off = ObservabilityConfig(enabled=False)
        self.assertIsNone(rt.open_runtime("web", self.dir / "off", config=off, env={}))
        self.assertFalse((self.dir / "off").exists())

    def test_failed_start_starts_no_sampler_thread(self):
        runtime = rt.open_runtime("web", self.dir / "data2", env={})
        runtime.store.start_run(runtime.identity)  # already recorded: start fails
        self.assertFalse(runtime.start())
        self.assertFalse(any(t.name == "obs-process" and t.is_alive() for t in threading.enumerate()))


class SectionTests(StoreCase):
    def fill(self):
        self.t0 = NOW.timestamp() - 86400
        web = self.run_for("web", "1.0.0", "aaaaaaa")
        bot = self.run_for("telegram", "1.0.0", "aaaaaaa")
        rows = [ProcessSample(web, self.t0 + i * 600, 100_000_000 + i, 10.0 + i, 5, 20) for i in range(20)]
        rows += [ProcessSample(bot, self.t0 + i * 600, 50_000_000, None, 3, None) for i in range(5)]
        self.store.insert_process_samples(rows)
        return web, bot

    def test_network_rss_and_cpu_per_role(self):
        self.fill()
        # the network tab draws only when HTTP samples exist
        first = self.store.list_runs()[0].run_id
        self.store.insert_http_samples([HttpMeasurement(first, self.t0, RouteGroup.CHATS, HttpMethod.GET, 200, 1, 2, 0.1)])
        data = StoreSource(self.store).network(MetricsFilter.for_range("7d", now=NOW))
        by_id = {c["id"]: c for c in data["charts"]}
        rss, cpu = by_id["net_rss"], by_id["net_cpu"]
        self.assertEqual({s["key"] for s in rss["series"]}, {"web", "telegram"})
        self.assertEqual(rss["y"]["unit"], "bytes")
        self.assertEqual(cpu["y"]["unit"], "percent")
        self.assertEqual({s["key"] for s in cpu["series"]}, {"web"})  # telegram never had a CPU value: no zero line
        validate_chart(rss)
        validate_chart(cpu)

    def source(self):
        return StoreSource(self.store, process_sample_s=60, clock=lambda: NOW.timestamp())

    def test_stale_run_followed_by_a_newer_one_is_an_unexpected_stop(self):
        base = NOW.timestamp() - 86400 * 3
        self.clock[0] = base
        lost = self.run_for("web", "1.0.0", "aaaaaaa")             # never ended, silent since, then replaced
        self.store.insert_process_samples([ProcessSample(lost, base + 60, 5)])
        self.clock[0] += 3600
        clean = self.run_for("web", "1.0.1", "bbbbbbb")
        self.store.end_run(clean)
        self.clock[0] += 3600
        self.run_for("web", "1.0.2", "ccccccc")                    # open, nothing newer: not listed
        self.run_for("telegram", "1.0.2", "ccccccc")               # open, no newer telegram run
        data = build_section(self.source(), "system", MetricsFilter.for_range("7d", now=NOW))
        rows = data["tables"][0]["rows"]
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0][1], rows[0][2], rows[0][3], rows[0][4]), ("web", "1.0.0", "aaaaaaa", "unexpected stop"))
        self.assertEqual(rows[0][5], "2026-12-17T12:01:00+00:00")
        self.assertNotIn("oom", str(data).lower())
        self.assertEqual(next(k for k in data["kpis"] if k["id"] == "unexpected_stops")["value"], 1)

    def test_overlapping_run_that_keeps_sampling_is_open_not_a_stop(self):
        base = NOW.timestamp() - 3600
        self.clock[0] = base
        old = self.run_for("web", "1.0.0", "aaaaaaa")
        self.clock[0] += 600
        self.run_for("web", "1.0.1", "bbbbbbb")                    # rolling restart: the old process is still alive
        self.store.insert_process_samples([ProcessSample(old, NOW.timestamp() - 30, 5)])
        data = build_section(self.source(), "system", MetricsFilter.for_range("7d", now=NOW))
        rows = data["tables"][0]["rows"]
        self.assertEqual([r[4] for r in rows], ["open (still reporting)"])
        self.assertEqual(next(k for k in data["kpis"] if k["id"] == "unexpected_stops")["value"], 0)

    def test_sample_older_than_three_intervals_but_after_newer_start_is_still_open(self):
        base = NOW.timestamp() - 3600
        self.clock[0] = base
        old = self.run_for("web", "1.0.0", "aaaaaaa")
        self.clock[0] += 600
        self.run_for("web", "1.0.1", "bbbbbbb")
        self.store.insert_process_samples([ProcessSample(old, base + 900, 5)])  # after the newer start, now stale
        rows = build_section(self.source(), "system", MetricsFilter.for_range("7d", now=NOW))["tables"][0]["rows"]
        self.assertEqual(rows[0][4], "open (still reporting)")  # it reported after the newer run began: overlap, not a stop

    def test_run_without_samples_uses_its_start_time(self):
        base = NOW.timestamp() - 3600
        self.clock[0] = base
        self.run_for("web", "1.0.0", "aaaaaaa")                    # no samples, started long before three intervals
        self.clock[0] += 600
        self.run_for("web", "1.0.1", "bbbbbbb")
        rows = build_section(self.source(), "system", MetricsFilter.for_range("7d", now=NOW))["tables"][0]["rows"]
        self.assertEqual((rows[0][4], rows[0][5]), ("unexpected stop", None))
        # a short interval is judged against now: with a long interval the same run is not yet stale
        slow = StoreSource(self.store, process_sample_s=3600, clock=lambda: NOW.timestamp())
        rows = build_section(slow, "system", MetricsFilter.for_range("7d", now=NOW))["tables"][0]["rows"]
        self.assertEqual(rows[0][4], "open (still reporting)")

    def test_system_section_without_data_has_cards_and_no_table(self):
        data = build_section(self.source(), "system", MetricsFilter.for_range("7d", now=NOW))
        self.assertEqual(data["tables"], [])
        self.assertEqual(data["kpis"][0]["value"], 0)
        self.assertTrue(all(c["spec"]["series"] == [] and c["spec"]["empty_reason"] for c in data["charts"]))

    def test_system_charts_per_role(self):
        self.fill()
        data = build_section(self.source(), "system", MetricsFilter.for_range("7d", now=NOW))
        ids = [c["spec"]["id"] for c in data["charts"]]
        self.assertEqual(ids, ["system_rss", "system_cpu"])
        self.assertEqual({s["key"] for s in data["charts"][0]["spec"]["series"]}, {"web", "telegram"})


if __name__ == "__main__":
    unittest.main()
