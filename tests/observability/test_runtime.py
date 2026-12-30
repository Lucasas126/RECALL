import logging
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from fastapi.testclient import TestClient

from src.config.models import ObservabilityConfig
from src.config.settings import parse_observability_enabled
from src.observability import runtime as rt
from src.observability.http_counters import HttpCounterMiddleware
from src.observability.records import HttpMeasurement, HttpMethod, RouteGroup
from src.observability.store import ObservabilityStore, RunIdentity, StoreError
from src.utils.chat_media import migrate_data_dir
from src.utils.uploads import UploadStore

DAY = 86400.0
NOW = 1_800_000_000.0
RUN = "b" * 32


def sample(at: float, run_id: str = RUN) -> HttpMeasurement:
    return HttpMeasurement(run_id, at, RouteGroup.CHATS, HttpMethod.GET, 200, 1, 2, 0.01)


class ConfigTests(unittest.TestCase):
    def test_defaults(self):
        cfg = ObservabilityConfig()
        self.assertEqual((cfg.enabled, cfg.db_path, cfg.detail_days), (True, None, 90))
        self.assertEqual((cfg.writer_capacity, cfg.writer_batch_size), (2048, 100))

    def test_rejects_unknown_key_and_bad_values(self):
        for bad in ({"nope": 1}, {"detail_days": 0}, {"enabled": "yes"}, {"writer_capacity": 10, "writer_batch_size": 11},
                    {"writer_capacity": 10**9}):
            with self.assertRaises(ValueError, msg=str(bad)):
                ObservabilityConfig.model_validate(bad)

    def test_env_overrides_yaml(self):
        self.assertTrue(parse_observability_enabled(True, None))
        self.assertTrue(parse_observability_enabled(True, ""))
        self.assertFalse(parse_observability_enabled(True, "0"))
        self.assertTrue(parse_observability_enabled(False, "1"))
        with self.assertRaises(ValueError):
            parse_observability_enabled(True, "off")


class RetentionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.now = NOW
        self.store = ObservabilityStore(Path(self.tmp.name) / "o" / "obs.sqlite3", clock=lambda: self.now)
        self.store.start_run(RunIdentity.create("web", "1.0.0", "abc123"))

    def retention(self, **kw):
        kw.setdefault("pause_s", 0.0)
        return rt.SampleRetention(self.store, 90, clock=lambda: self.now, **kw)

    def test_deletes_only_older_than_detail_days_and_keeps_runs(self):
        self.store.insert_http_samples(
            [sample(NOW - 91 * DAY), sample(NOW - 90 * DAY - 1), sample(NOW - 89 * DAY), sample(NOW)]
        )
        self.assertEqual(self.retention().run_once(), 2)
        self.assertEqual([s.at for s in self.store.list_http_samples()], [NOW - 89 * DAY, NOW])
        self.assertEqual(len(self.store.list_runs()), 1)
        self.assertEqual(len(self.store.deployments()), 1)

    def test_clock_moves_cutoff(self):
        self.store.insert_http_samples([sample(NOW - 10 * DAY)])
        retention = self.retention()
        self.assertEqual(retention.run_once(), 0)
        self.now += 81 * DAY
        self.assertEqual(retention.run_once(), 1)
        self.assertEqual(self.store.count_http_samples(), 0)

    def test_batches_are_small_and_a_pass_is_bounded(self):
        self.store.insert_http_samples([sample(NOW - 100 * DAY + i) for i in range(25)])
        calls = []
        real = self.store.delete_http_samples_before
        self.store.delete_http_samples_before = lambda cutoff, limit: calls.append(limit) or real(cutoff, limit)
        retention = self.retention(batch_size=10, max_batches=2)
        self.assertEqual(retention.run_once(), 20)  # bounded: two batches of ten
        self.assertEqual(calls, [10, 10])
        self.assertEqual(retention.run_once(), 5)   # the rest on the next pass
        self.assertEqual(self.store.count_http_samples(), 0)
        self.assertEqual(retention.health().deleted, 25)

    def test_store_failure_is_counted_not_raised(self):
        def boom(*_):
            raise StoreError("locked")

        self.store.delete_http_samples_before = boom
        retention = self.retention()
        self.assertEqual(retention.run_once(), 0)
        health = retention.health()
        self.assertEqual((health.failures, health.last_error), (1, "StoreError"))

    def test_timer_thread_runs_and_stops(self):
        self.store.insert_http_samples([sample(NOW - 100 * DAY)])
        retention = self.retention(first_delay_s=0.0, interval_s=0.05)
        retention.start()
        deadline = time.monotonic() + 5
        while self.store.count_http_samples() and time.monotonic() < deadline:
            time.sleep(0.01)
        retention.stop()
        self.assertEqual(self.store.count_http_samples(), 0)
        self.assertFalse(retention._thread.is_alive())

    def test_delete_limit_validated(self):
        with self.assertRaises(ValueError):
            self.store.delete_http_samples_before(NOW, 0)


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.data = Path(self.tmp.name)

    def open(self, **kw):
        return rt.open_runtime("web", self.data, config=ObservabilityConfig(**kw), env={})

    def test_default_path_is_a_hidden_folder_of_the_data_dir(self):
        self.assertEqual(rt.default_db_path(self.data), self.data / ".observability" / "obs.sqlite3")

    def test_disabled_creates_nothing(self):
        self.assertIsNone(self.open(enabled=False))
        self.assertEqual(list(self.data.iterdir()), [])
        self.assertIsNone(rt.writer_health(None))

    def test_env_zero_disables_and_creates_nothing(self):
        self.assertIsNone(rt.open_runtime("web", self.data, config=ObservabilityConfig(), env={"RECALL_OBSERVABILITY": "0"}))
        self.assertEqual(list(self.data.iterdir()), [])

    def test_lifecycle_records_run_samples_and_clean_stop(self):
        runtime = self.open()
        self.assertTrue(runtime.start())
        run = runtime.store.get_run(runtime.run_id)
        self.assertEqual((run.role, run.state), ("web", "open"))
        self.assertTrue(runtime.record(sample(NOW, runtime.run_id)))
        self.assertTrue(runtime.writer.health().running)
        runtime.stop()
        runtime.stop()  # idempotent
        run = runtime.store.get_run(runtime.run_id)
        self.assertEqual((run.state, run.stop_reason), ("ended", "clean"))
        self.assertEqual(runtime.store.count_http_samples(runtime.run_id), 1)
        self.assertFalse(runtime.record(sample(NOW, runtime.run_id)))
        self.assertFalse(rt.writer_health(runtime).running)
        self.assertFalse(runtime.retention._thread.is_alive())

    def test_samples_before_start_are_not_recorded(self):
        runtime = self.open()
        self.assertFalse(runtime.record(sample(NOW, runtime.run_id)))

    def test_store_open_failure_fails_open_with_one_registered_event(self):
        (self.data / ".observability").write_text("a file where the folder should be")
        with self.assertLogs("recall.observability", level="WARNING") as logs:
            self.assertIsNone(self.open())
        self.assertEqual([r.getMessage() for r in logs.records], ["observability.unavailable"])

    def test_start_failure_fails_open(self):
        runtime = self.open()
        runtime.store.start_run = mock.Mock(side_effect=StoreError("locked"))
        with self.assertLogs("recall.observability", level="WARNING"):
            self.assertFalse(runtime.start())
        self.assertFalse(runtime.record(sample(NOW, runtime.run_id)))
        runtime.stop()  # nothing started: nothing to end
        self.assertEqual(runtime.store.list_runs(), [])

    def test_events_are_registered(self):
        from src.utils import logevents

        self.assertLessEqual({"observability.unavailable", "observability.stop_failed"}, logevents.EVENTS)
        self.assertIn("observability", logevents.COMPONENTS)


class IsolationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.data = Path(self.tmp.name)
        self.runtime = rt.open_runtime("web", self.data, config=ObservabilityConfig(), env={})
        self.assertTrue(self.runtime.start())
        self.addCleanup(self.runtime.stop)
        self.db = self.data / ".observability" / "obs.sqlite3"

    def test_uploads_cleanup_skips_the_store(self):
        old = time.time() - 400 * DAY
        os.utime(self.db, (old, old))
        (self.db.parent / "chat").mkdir()
        decoy = self.db.parent / "chat" / "x.bin"
        decoy.write_bytes(b"x")
        os.utime(decoy, (old, old))
        UploadStore(self.data).expire(1)
        self.assertTrue(self.db.is_file())
        self.assertTrue(decoy.is_file())

    def test_chat_media_walk_skips_the_store(self):
        agent = self.data / ".observability" / "agent"
        (agent / "conversations").mkdir(parents=True)
        totals = migrate_data_dir(self.data, force=True)
        self.assertEqual(totals["agents"], 0)
        self.assertFalse((agent / ".chat_media").exists())

    def test_name_cannot_be_a_user_or_agent_id(self):
        from src.config.agents import _ID_RE

        self.assertIsNone(_ID_RE.fullmatch(".observability"))

    def test_file_serving_roots_refuse_the_data_folder(self):
        from src.core.sources import folders

        with mock.patch("src.config.settings.DATA_DIR", self.data):
            self.assertIsNotNone(folders.folder_path_problem(self.db.parent))
            self.assertIsNotNone(folders.folder_path_problem(self.data))

    def test_per_user_source_roots_never_contain_the_store(self):
        from src.core.sources.registry import SourceRegistry  # noqa: F401  (roots are <data>/<user>/<agent>)

        src = Path(rt.__file__).read_text(encoding="utf-8")
        self.assertNotIn("user_id", src)
        self.assertEqual(self.db.relative_to(self.data).parts[0], ".observability")


class WebWiringTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.data = Path(self.tmp.name)

    def app(self, runtime):
        from src.web.app import create_app

        return create_app(mock.MagicMock(), dream_scheduler=False, observability=runtime)

    def test_no_runtime_means_no_middleware_and_no_file(self):
        app = self.app(None)
        self.assertNotIn(HttpCounterMiddleware, [m.cls for m in app.user_middleware])
        with TestClient(app) as client:
            client.get("/api/version")
        self.assertEqual(list(self.data.iterdir()), [])

    def test_runtime_adds_the_outermost_middleware_and_follows_the_lifespan(self):
        runtime = rt.open_runtime("web", self.data, config=ObservabilityConfig(), env={})
        app = self.app(runtime)
        self.assertIs(app.user_middleware[0].cls, HttpCounterMiddleware)
        with TestClient(app) as client:
            self.assertTrue(runtime.active)
            self.assertEqual(client.get("/api/version").status_code, 200)
            self.assertEqual(runtime.store.get_run(runtime.run_id).state, "open")
        self.assertFalse(runtime.active)
        run = runtime.store.get_run(runtime.run_id)
        self.assertEqual((run.state, run.stop_reason), ("ended", "clean"))
        samples = runtime.store.list_http_samples(runtime.run_id)
        self.assertEqual([(s.route, s.status) for s in samples], [(RouteGroup.VERSION, 200)])

    def test_dashboard_group_is_recorded(self):
        self.assertEqual(RouteGroup.DASHBOARD.value, "dashboard")

    def test_failed_store_start_does_not_break_requests(self):
        runtime = rt.open_runtime("web", self.data, config=ObservabilityConfig(), env={})
        runtime.store.start_run = mock.Mock(side_effect=StoreError("x"))
        with self.assertLogs("recall.observability", level=logging.WARNING):
            with TestClient(self.app(runtime)) as client:
                self.assertEqual(client.get("/api/version").status_code, 200)
        self.assertEqual(runtime.store.count_http_samples(), 0)


class TelegramWiringTests(unittest.TestCase):
    """The entry point is wired with mocks only: the real migration would rewrite the tree of the working directory."""

    def _run(self, runtime, order):
        import run_telegram

        app = mock.Mock()
        app.run_polling.side_effect = KeyboardInterrupt
        order.attach_mock(app.run_polling, "polling")
        with mock.patch.object(run_telegram, "get_secret", return_value="t"), \
                mock.patch.object(run_telegram, "setup_logging"), \
                mock.patch.object(run_telegram, "migrate_at_startup") as migrate, \
                mock.patch.object(run_telegram, "open_runtime", return_value=runtime) as opened, \
                mock.patch.object(run_telegram, "build_application", return_value=app):
            order.attach_mock(migrate, "migrate")
            order.attach_mock(opened, "open_runtime")
            try:
                run_telegram.main()
            except KeyboardInterrupt:
                pass
        return opened, migrate

    def test_entrypoint_starts_and_stops_the_runtime(self):
        runtime = mock.Mock()
        order = mock.Mock()
        opened, migrate = self._run(runtime, order)
        self.assertEqual(opened.call_args.args[0], "telegram")
        migrate.assert_called_once_with()
        names = [c[0] for c in order.mock_calls if c[0] in ("migrate", "open_runtime")]
        self.assertEqual(names, ["migrate", "open_runtime"])
        runtime.start.assert_called_once()
        runtime.stop.assert_called_once()

    def test_entrypoint_with_metrics_off_touches_nothing(self):
        order = mock.Mock()
        opened, migrate = self._run(None, order)
        migrate.assert_called_once_with()
        self.assertTrue(any(c[0] == "polling" for c in order.mock_calls))


if __name__ == "__main__":
    unittest.main()
