import multiprocessing
import os
import sqlite3
import tempfile
import threading
import unittest
from contextlib import closing
from pathlib import Path
from unittest import mock

from src.observability import store as obs
from src.observability.store import (
    ObservabilityStore, RunIdentity, StoreBusyError, StoreError, StoreSchemaError,
)


class FakeClock:
    def __init__(self, start: float = 1_800_000_000.0) -> None:
        self.now = start
        self.mono = 100.0
        self.lock = threading.Lock()

    def time(self) -> float:
        with self.lock:
            self.now += 1
            return self.now

    def monotonic(self) -> float:
        return self.mono

    def advance(self, seconds: float) -> None:
        self.now += seconds
        self.mono += seconds


def _process_worker(path: str, role: str, barrier, queue) -> None:
    try:
        barrier.wait(timeout=30)
        store = ObservabilityStore(Path(path), busy_timeout_ms=10000)
        for _ in range(5):
            run = store.start_run(RunIdentity.create(role, "1.0.0", "abc1234"))
            store.end_run(run.run_id)
        queue.put((role, None))
    except BaseException as exc:  # reported to the parent
        queue.put((role, repr(exc)))


class StoreTestCase(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "private" / "obs.sqlite3"
        self.clock = FakeClock()

    def open(self, **kwargs) -> ObservabilityStore:
        return ObservabilityStore(self.path, clock=self.clock.time, monotonic=self.clock.monotonic, **kwargs)

    def ident(self, role="web", version="1.0.0", build="abc1234") -> RunIdentity:
        return RunIdentity.create(role, version, build)


class SetupTests(StoreTestCase):
    def test_creates_private_file_wal_and_schema_version(self) -> None:
        store = self.open()
        self.assertEqual(store.schema_version, obs.SCHEMA_VERSION)
        with closing(sqlite3.connect(self.path)) as conn:
            self.assertEqual(conn.execute("PRAGMA journal_mode").fetchone()[0], "wal")
            self.assertEqual(conn.execute("PRAGMA application_id").fetchone()[0], obs.APPLICATION_ID)
        self.assertEqual(self.path.stat().st_mode & 0o077, 0)
        self.assertEqual(self.path.parent.stat().st_mode & 0o077, 0)

    def test_path_must_be_explicit_file_path(self) -> None:
        for bad in ("obs.db", Path(""), Path(":memory:")):
            with self.assertRaises(ValueError):
                ObservabilityStore(bad)  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            self.open(busy_timeout_ms=0)
        with self.assertRaises(ValueError):
            self.open(busy_timeout_ms=obs.MAX_BUSY_TIMEOUT_MS + 1)

    def test_reopen_is_idempotent_and_keeps_data(self) -> None:
        first = self.open()
        run = first.start_run(self.ident())
        again = self.open()
        self.assertEqual(again.schema_version, obs.SCHEMA_VERSION)
        self.assertEqual([r.run_id for r in again.list_runs()], [run.run_id])

    def test_foreign_sqlite_file_is_refused_untouched(self) -> None:
        self.path.parent.mkdir(parents=True)
        with closing(sqlite3.connect(self.path)) as conn:
            conn.execute("CREATE TABLE other (x)")
            conn.commit()
        with self.assertRaises(StoreSchemaError):
            self.open()
        with closing(sqlite3.connect(self.path)) as conn:
            names = {r[0] for r in conn.execute("SELECT name FROM sqlite_master")}
        self.assertEqual(names, {"other"})

    def _rejected_file_is_untouched(self, make) -> None:
        self.path.parent.mkdir(parents=True)
        with closing(sqlite3.connect(self.path)) as conn:
            conn.execute("PRAGMA journal_mode = DELETE")
            make(conn)
            conn.commit()
        before = self.path.read_bytes()
        with self.assertRaises(StoreSchemaError):
            self.open()
        with closing(sqlite3.connect(self.path)) as conn:
            self.assertEqual(conn.execute("PRAGMA journal_mode").fetchone()[0], "delete")
        self.assertEqual(self.path.read_bytes(), before)
        self.assertFalse(Path(f"{self.path}-wal").exists())

    def test_foreign_database_keeps_journal_mode_and_bytes(self) -> None:
        self._rejected_file_is_untouched(lambda c: c.execute("CREATE TABLE other (a)"))

    def test_too_new_database_keeps_journal_mode_and_bytes(self) -> None:
        def make(conn):
            conn.execute(f"PRAGMA application_id = {obs.APPLICATION_ID}")
            conn.execute(f"PRAGMA user_version = {obs.SCHEMA_VERSION + 1}")

        self._rejected_file_is_untouched(make)

    def test_file_turning_foreign_between_check_and_lock_is_refused(self) -> None:
        real = ObservabilityStore._check_file
        calls = []

        def racing(this, conn):
            calls.append(1)
            if len(calls) == 2:  # the recheck under the write lock sees a file changed meanwhile
                raise StoreSchemaError("changed")
            return real(this, conn)

        with mock.patch.object(ObservabilityStore, "_check_file", racing):
            with self.assertRaises(StoreSchemaError):
                self.open()
        self.assertEqual(len(calls), 2)

    def test_wal_unavailable_is_reported(self) -> None:
        real = ObservabilityStore._connect

        class Proxy:
            def __init__(self, conn):
                self.conn = conn

            def execute(self, sql, *args):
                if sql.startswith("PRAGMA journal_mode"):
                    return self.conn.execute("PRAGMA journal_mode = DELETE")
                return self.conn.execute(sql, *args)

            def close(self):
                self.conn.close()

        with mock.patch.object(ObservabilityStore, "_connect", lambda this: Proxy(real(this))):
            with self.assertRaisesRegex(StoreError, "needs WAL"):
                self.open()

    def test_every_operation_connection_is_synchronous_normal(self) -> None:
        store = self.open()
        with closing(store._connect()) as conn:
            self.assertEqual(conn.execute("PRAGMA synchronous").fetchone()[0], 1)
            self.assertEqual(conn.execute("PRAGMA busy_timeout").fetchone()[0], obs.DEFAULT_BUSY_TIMEOUT_MS)

    def test_symlinked_database_file_is_refused(self) -> None:
        self.path.parent.mkdir(parents=True)
        target = self.path.parent / "elsewhere.sqlite3"
        target.write_bytes(b"")
        self.path.symlink_to(target)
        with self.assertRaises(StoreError):
            self.open()
        self.assertEqual(target.read_bytes(), b"")

    def test_symlinked_private_folder_is_refused(self) -> None:
        real = self.path.parent.parent / "real"
        real.mkdir(parents=True)
        self.path.parent.symlink_to(real)
        with self.assertRaises(StoreError):
            self.open()
        self.assertEqual(list(real.iterdir()), [])

    def test_future_schema_is_refused_and_not_modified(self) -> None:
        self.open()
        with closing(sqlite3.connect(self.path)) as conn:
            conn.execute(f"PRAGMA user_version = {obs.SCHEMA_VERSION + 1}")
            conn.commit()
        with self.assertRaisesRegex(StoreSchemaError, "newer"):
            self.open()
        with closing(sqlite3.connect(self.path)) as conn:
            self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0], obs.SCHEMA_VERSION + 1)

    def test_migration_upgrades_older_schema_keeping_rows(self) -> None:
        old = self.open()
        run = old.start_run(self.ident())
        extra = (("ALTER TABLE runs ADD COLUMN note TEXT",),)
        upgraded = self.open(migrations=obs.MIGRATIONS + extra)
        self.assertEqual(upgraded.schema_version, obs.SCHEMA_VERSION + 1)
        self.assertEqual(upgraded.get_run(run.run_id).run_id, run.run_id)

    def test_failed_migration_rolls_back_whole_step(self) -> None:
        self.open()
        broken = (("CREATE TABLE half (x)", "THIS IS NOT SQL"),)
        with self.assertRaises(sqlite3.OperationalError):
            self.open(migrations=obs.MIGRATIONS + broken)
        with closing(sqlite3.connect(self.path)) as conn:
            names = {r[0] for r in conn.execute("SELECT name FROM sqlite_master")}
            self.assertNotIn("half", names)
            self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0], obs.SCHEMA_VERSION)

    def test_failed_first_setup_leaves_empty_version_zero(self) -> None:
        with self.assertRaises(sqlite3.OperationalError):
            self.open(migrations=(("CREATE TABLE half (x)", "NOT SQL"),))
        with closing(sqlite3.connect(self.path)) as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM sqlite_master").fetchone()[0], 0)
            self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0], 0)
        self.assertEqual(self.open().schema_version, obs.SCHEMA_VERSION)


class IdentityTests(StoreTestCase):
    def test_current_uses_version_module_with_nullable_build(self) -> None:
        with mock.patch.dict(os.environ, {"RECALL_BUILD": "0123456789abcdef"}):
            identity = RunIdentity.current("web")
        self.assertEqual(identity.build, "0123456")
        self.assertTrue(identity.proven)
        with mock.patch.dict(os.environ, {"RECALL_BUILD": ""}):
            unbuilt = RunIdentity.current("telegram")
        self.assertIsNone(unbuilt.build)
        self.assertFalse(unbuilt.proven)
        self.assertNotEqual(identity.run_id, unbuilt.run_id)

    def test_each_identity_has_unique_run_id(self) -> None:
        self.assertEqual(len({self.ident().run_id for _ in range(50)}), 50)

    def test_invalid_role_or_version_rejected(self) -> None:
        for role in ("", "Web", "a b", "1web", "x" * 33):
            with self.assertRaises(ValueError):
                RunIdentity.create(role, "1.0.0", "abc1234")
        with self.assertRaises(ValueError):
            RunIdentity.create("web", "", "abc1234")

    def test_unknown_version_is_not_proven(self) -> None:
        self.assertFalse(RunIdentity.create("web", "unknown", "abc1234").proven)


class RunTests(StoreTestCase):
    def test_start_records_utc_epoch_and_identity(self) -> None:
        store = self.open()
        run = store.start_run(self.ident())
        self.assertIsInstance(run.started_at, float)
        self.assertGreater(run.started_at, 1_800_000_000)
        self.assertEqual((run.role, run.version, run.build, run.state), ("web", "1.0.0", "abc1234", "open"))
        self.assertTrue(obs.utc_iso(run.started_at).endswith("+00:00"))

    def test_clean_stop_records_time_duration_and_reason(self) -> None:
        store = self.open()
        run = store.start_run(self.ident())
        self.clock.advance(90)
        stopped = store.end_run(run.run_id)
        self.assertEqual(stopped.state, "ended")
        self.assertEqual(stopped.stop_reason, "clean")
        self.assertEqual(stopped.duration_s, 90)
        self.assertGreater(stopped.ended_at, stopped.started_at)
        with self.assertRaisesRegex(StoreError, "already ended"):
            store.end_run(run.run_id)

    def test_duration_is_monotonic_not_wall_clock(self) -> None:
        store = self.open()
        run = store.start_run(self.ident())
        self.clock.now -= 3600  # wall clock jumps backwards
        self.clock.mono += 5
        self.assertEqual(store.end_run(run.run_id).duration_s, 5)

    def test_run_ended_by_other_process_has_no_duration(self) -> None:
        run = self.open().start_run(self.ident())
        self.assertIsNone(self.open().end_run(run.run_id).duration_s)

    def test_unknown_run_and_bad_reason(self) -> None:
        store = self.open()
        with self.assertRaises(StoreError):
            store.end_run("missing")
        run = store.start_run(self.ident())
        with self.assertRaises(ValueError):
            store.end_run(run.run_id, "Bad Reason!")

    def test_duplicate_run_id_rejected(self) -> None:
        store = self.open()
        identity = self.ident()
        store.start_run(identity)
        with self.assertRaisesRegex(StoreError, "already recorded"):
            store.start_run(identity)

    def test_run_without_stop_stays_open_unconfirmed(self) -> None:
        run = self.open().start_run(self.ident())
        reopened = self.open()
        self.assertEqual([r.run_id for r in reopened.open_runs()], [run.run_id])
        self.assertIsNone(reopened.get_run(run.run_id).stop_reason)


class DeploymentTests(StoreTestCase):
    def kinds(self, store, role=None) -> list[str]:
        return [r.kind for r in store.list_runs(role)]

    def test_restart_keeps_one_deployment(self) -> None:
        store = self.open()
        for _ in range(3):
            run = store.start_run(self.ident())
            store.end_run(run.run_id)
        self.assertEqual(self.kinds(store), ["first", "restart", "restart"])
        self.assertEqual(len(store.deployments()), 1)

    def test_deploy_then_rollback_keeps_old_runs(self) -> None:
        store = self.open()
        for build in ("aaaaaaa", "bbbbbbb", "aaaaaaa"):
            store.end_run(store.start_run(self.ident(build=build)).run_id)
        self.assertEqual(self.kinds(store), ["first", "deploy", "rollback"])
        runs = store.list_runs()
        self.assertEqual([r.build for r in runs], ["aaaaaaa", "bbbbbbb", "aaaaaaa"])
        self.assertEqual(runs[0].deployment_id, runs[2].deployment_id)
        self.assertNotEqual(runs[0].deployment_id, runs[1].deployment_id)
        self.assertEqual([d.build for d in store.deployments()], ["aaaaaaa", "bbbbbbb"])

    def test_same_build_new_version_is_a_new_deployment(self) -> None:
        store = self.open()
        store.start_run(self.ident(version="1.0.0"))
        store.start_run(self.ident(version="1.0.1"))
        self.assertEqual(self.kinds(store), ["first", "deploy"])

    def test_unknown_build_is_never_a_deployment(self) -> None:
        store = self.open()
        store.start_run(self.ident(build="aaaaaaa"))
        run = store.start_run(self.ident(build=None))
        store.start_run(self.ident(build=None))
        self.assertEqual(run.kind, "unproven")
        self.assertIsNone(run.deployment_id)
        self.assertEqual(len(store.deployments()), 1)
        self.assertEqual(self.kinds(store), ["first", "unproven", "unproven"])

    def test_unproven_run_between_does_not_hide_rollback_or_restart(self) -> None:
        store = self.open()
        store.start_run(self.ident(build="aaaaaaa"))
        store.start_run(self.ident(build=None))
        self.assertEqual(store.start_run(self.ident(build="aaaaaaa")).kind, "rollback")

    def test_roles_are_independent(self) -> None:
        store = self.open()
        store.start_run(self.ident("web", build="aaaaaaa"))
        telegram = store.start_run(self.ident("telegram", build="aaaaaaa"))
        self.assertEqual(telegram.kind, "first")
        self.assertEqual(len(store.deployments()), 1)

    def test_overlapping_builds_are_preserved(self) -> None:
        store = self.open()
        old = store.start_run(self.ident(build="aaaaaaa"))
        new = store.start_run(self.ident(build="bbbbbbb"))
        active = {r.run_id: r.build for r in store.open_runs()}
        self.assertEqual(active, {old.run_id: "aaaaaaa", new.run_id: "bbbbbbb"})
        store.end_run(old.run_id)
        self.assertEqual([r.run_id for r in store.open_runs()], [new.run_id])
        self.assertEqual(store.get_run(old.run_id).build, "aaaaaaa")

    def test_deployment_last_seen_never_goes_back(self) -> None:
        store = self.open()
        store.start_run(self.ident())
        first = store.deployments()[0]
        self.clock.now -= 7200
        store.start_run(self.ident())
        second = store.deployments()[0]
        self.assertEqual(second.first_seen_at, first.first_seen_at)
        self.assertEqual(second.last_seen_at, first.last_seen_at)


class _InterleavingConnection:
    """A connection that runs `hook` once, just before the statement that reads the table count."""

    def __init__(self, conn: sqlite3.Connection, hook) -> None:
        self._conn, self._hook = conn, hook

    def execute(self, sql, *args):
        if self._hook is not None and "sqlite_master" in sql:
            hook, self._hook = self._hook, None
            hook()
        return self._conn.execute(sql, *args)

    def __getattr__(self, name):
        return getattr(self._conn, name)

    def close(self) -> None:
        self._conn.close()


class ConcurrencyTests(StoreTestCase):
    def test_validation_reads_one_snapshot_while_another_store_initializes(self) -> None:
        """Another process finishing its first migration between the validation reads must not look like a foreign file."""
        self.path.parent.mkdir(mode=0o700, parents=True)
        opened = []

        def other_process_initializes() -> None:
            try:
                ObservabilityStore(self.path, busy_timeout_ms=50)
            except StoreBusyError:
                pass  # the validating connection holds its snapshot: the other writer has to wait
            opened.append(True)

        real = ObservabilityStore._connect
        interleave = [True]

        def connect(store):
            conn = real(store)
            if interleave:
                interleave.clear()
                return _InterleavingConnection(conn, other_process_initializes)
            return conn

        with mock.patch.object(ObservabilityStore, "_connect", connect):
            store = self.open()
        self.assertEqual(opened, [True])
        self.assertEqual(store.schema_version, obs.SCHEMA_VERSION)
        with closing(sqlite3.connect(self.path)) as conn:
            self.assertEqual(conn.execute("PRAGMA application_id").fetchone()[0], obs.APPLICATION_ID)

    def test_web_and_telegram_start_concurrently(self) -> None:
        self.open()
        errors: list[BaseException] = []
        barrier = threading.Barrier(8)

        def worker(role: str, build: str) -> None:
            try:
                store = self.open()
                barrier.wait(timeout=10)
                for _ in range(5):
                    store.end_run(store.start_run(self.ident(role, build=build)).run_id)
            except BaseException as exc:
                errors.append(exc)

        threads = [
            threading.Thread(target=worker, args=(role, build))
            for role in ("web", "telegram") for build in ("aaaaaaa", "bbbbbbb")
            for _ in range(2)
        ]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=30)
        self.assertEqual(errors, [])
        store = self.open()
        runs = store.list_runs()
        self.assertEqual(len(runs), 40)
        self.assertEqual(len({r.run_id for r in runs}), 40)
        self.assertEqual(store.open_runs(), [])
        self.assertEqual(len(store.deployments()), 2)
        for role in ("web", "telegram"):
            self.assertEqual(sum(r.kind == "first" for r in runs if r.role == role), 1)

    def test_two_processes_initialize_and_write_concurrently(self) -> None:
        ctx = multiprocessing.get_context("spawn")
        barrier, queue = ctx.Barrier(2), ctx.Queue()
        procs = [ctx.Process(target=_process_worker, args=(str(self.path), role, barrier, queue)) for role in ("web", "telegram")]
        for proc in procs:
            proc.start()
        try:
            results = dict(queue.get(timeout=60) for _ in procs)
            for proc in procs:
                proc.join(timeout=30)
        finally:
            for proc in procs:
                if proc.is_alive():
                    proc.kill()
        self.assertEqual(results, {"web": None, "telegram": None})
        self.assertEqual([proc.exitcode for proc in procs], [0, 0])
        store = self.open()
        runs = store.list_runs()
        self.assertEqual(len(runs), 10)
        self.assertEqual(store.open_runs(), [])
        self.assertEqual(store.schema_version, obs.SCHEMA_VERSION)
        self.assertEqual(len(store.deployments()), 1)

    def test_busy_writer_fails_within_bound(self) -> None:
        store = self.open(busy_timeout_ms=50)
        blocker = sqlite3.connect(self.path, isolation_level=None)
        self.addCleanup(blocker.close)
        blocker.execute("BEGIN IMMEDIATE")
        with self.assertRaises(StoreBusyError):
            store.start_run(self.ident())
        blocker.execute("ROLLBACK")
        self.assertEqual(store.list_runs(), [])
        self.assertEqual(store.start_run(self.ident()).kind, "first")

    def test_busy_during_open_is_reported(self) -> None:
        self.open()
        blocker = sqlite3.connect(self.path, isolation_level=None)
        self.addCleanup(blocker.close)
        blocker.execute("BEGIN IMMEDIATE")
        with self.assertRaises(StoreBusyError):
            self.open(busy_timeout_ms=50)

    def test_readers_are_not_blocked_by_a_writer(self) -> None:
        store = self.open(busy_timeout_ms=50)
        run = store.start_run(self.ident())
        blocker = sqlite3.connect(self.path, isolation_level=None)
        self.addCleanup(blocker.close)
        blocker.execute("BEGIN IMMEDIATE")
        self.assertEqual(store.get_run(run.run_id).run_id, run.run_id)


if __name__ == "__main__":
    unittest.main()
