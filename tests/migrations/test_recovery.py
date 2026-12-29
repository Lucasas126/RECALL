"""Automatic resumable recovery of an unfinished migration run (fictional trees only)."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.migrations import delta, journal, recovery, runner
from src.migrations.errors import MigrationError
from src.migrations.runner import run_pending
from src.migrations.state import STATE_FILE, read_state
from tests.migrations.test_isolation import snapshot
from tests.migrations.test_runner import make, no_problems

TASK = '{"wake": {"state": "held"}}\r\n'  # CRLF: the originals must come back byte for byte
BINARY = bytes(range(256))


def apply_changes(task: Path):
    def apply(ctx):
        ctx.write_json(task, {"wake": {"state": "pending"}})
        ctx.write_json(task.with_name("new.task.json"), {"new": True})
        ctx.write_text(ctx.config_dir / "order.txt", "m1")
        (ctx.config_dir / "user-a" / "added").mkdir()
        (ctx.config_dir / "user-a" / "added" / "f.txt").write_text("n")
        (ctx.config_dir / "user-a" / "agents" / "nova.yaml").write_text("id: nova\nname: Nova\n")
        (ctx.config_dir / "user-a" / "gone.bin").unlink()
        return {}
    return apply


def tree_bytes(root: Path, skip=(runner.BACKUPS_DIR, runner.LOCK_FILE)) -> dict:
    return {
        p.relative_to(root).as_posix(): p.read_bytes() for p in sorted(root.rglob("*"))
        if p.is_file() and not p.is_symlink() and p.relative_to(root).parts[0] not in skip
    }


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.config, self.data = self.base / "config", self.base / "data"
        (self.config / "user-a" / "agents").mkdir(parents=True)
        (self.config / "user-a" / "user.yaml").write_text("id: user-a\n")
        (self.config / "user-a" / "agents" / "nova.yaml").write_bytes(b"id: nova\r\n")
        (self.config / "user-a" / "gone.bin").write_bytes(BINARY)
        self.task = self.data / "user-a" / "nova" / "chat.task.json"
        self.task.parent.mkdir(parents=True)
        self.task.write_bytes(TASK.encode())
        self.migrations = [make(1, apply_changes(self.task))]
        self.config_before, self.data_before = tree_bytes(self.config), tree_bytes(self.data)

    def run_it(self, migrations=None, **kwargs):
        kwargs.setdefault("validate", no_problems)
        return run_pending(self.config, self.data, migrations=migrations or self.migrations, **kwargs)

    def runs(self):
        return journal.run_folders(self.config, runner.BACKUPS_DIR)

    def record(self, folder=None):
        folder = folder or self.runs()[-1]
        return json.loads((folder / journal.JOURNAL_DIR / journal.JOURNAL_FILE).read_text())

    def write_record(self, record, folder=None):
        folder = folder or self.runs()[-1]
        (folder / journal.JOURNAL_DIR / journal.JOURNAL_FILE).write_text(json.dumps(record))

    def crash(self, where="write_state"):
        """Leave an `applying` run with every live change done (the state write failed)."""
        with patch.object(runner, where, side_effect=OSError("disk full")), self.assertRaises(MigrationError):
            self.run_it()

    def assert_original(self):
        self.assertEqual(tree_bytes(self.config), self.config_before)
        self.assertEqual(tree_bytes(self.data), self.data_before)
        self.assertFalse((self.config / "user-a" / "added").exists())
        self.assertFalse(list(self.data.rglob("*.bak-*")))

    def assert_refused_without_writes(self, mention=None):
        before = (snapshot(self.config), snapshot(self.data))
        with self.assertRaises(MigrationError) as caught:
            self.run_it()
        if mention:
            self.assertIn(mention, str(caught.exception))
        self.assertEqual((snapshot(self.config), snapshot(self.data)), before)

    # ------------------------------------------------------------------ recovery restores everything

    def test_state_write_failure_is_recovered_and_the_retry_migrates(self):
        self.crash()
        self.assertTrue((self.config / "user-a" / "added").is_dir())  # the swap really happened
        self.run_it()
        runs = self.runs()
        self.assertEqual([self.record(f)["status"] for f in runs], [journal.ROLLED_BACK, journal.COMMITTED])
        self.assertEqual(read_state(self.config).version, 1)
        self.assertIn("pending", self.task.read_text())

    def test_recovery_alone_restores_every_original_byte_for_byte(self):
        self.crash()
        done = recovery.recover(
            self.config, self.data, self.migrations, backups_dir=runner.BACKUPS_DIR, state_file=STATE_FILE,
            reserved=(runner.LOCK_FILE, runner.BACKUPS_DIR, journal.JOURNAL_DIR, STATE_FILE),
        )
        self.assertIn("order.txt", done.removed)
        self.assertIn("user-a/gone.bin", done.restored)
        self.assert_original()
        self.assertFalse((self.config / STATE_FILE).exists())  # absence of the state file is restored too
        self.assertEqual(self.record()["status"], journal.ROLLED_BACK)

    def test_state_written_but_commit_failed_is_rolled_back_and_retried(self):
        with patch.object(journal.Transaction, "commit", side_effect=OSError("io")), self.assertRaises(MigrationError):
            self.run_it()
        self.assertEqual(read_state(self.config).version, 1)  # the state was already written
        self.run_it()
        self.assertEqual([self.record(f)["status"] for f in self.runs()], [journal.ROLLED_BACK, journal.COMMITTED])
        self.assertEqual(read_state(self.config).version, 1)

    def test_a_previous_state_file_comes_back(self):
        self.run_it([make(1)])
        old_state = (self.config / STATE_FILE).read_bytes()
        second = [make(1), make(2, apply_changes(self.task))]
        with patch.object(runner, "write_state", side_effect=OSError("x")), self.assertRaises(MigrationError):
            self.run_it(second)
        recovery.recover(
            self.config, self.data, second, backups_dir=runner.BACKUPS_DIR, state_file=STATE_FILE,
            reserved=(runner.LOCK_FILE, runner.BACKUPS_DIR, journal.JOURNAL_DIR, STATE_FILE),
        )
        self.assertEqual((self.config / STATE_FILE).read_bytes(), old_state)

    def test_crash_during_the_swap_is_recovered(self):
        real = delta.apply_config
        def half(*args):
            real(*args)
            raise KeyboardInterrupt
        with patch.object(delta, "apply_config", half), self.assertRaises(KeyboardInterrupt):
            self.run_it()
        self.run_it()
        self.assertEqual(read_state(self.config).version, 1)

    def test_crash_between_data_files_is_recovered(self):
        real = runner.MigrationContext.apply_data_writes
        def partial(ctx, *args):
            first = next(iter(ctx.held))
            text, migration_id = ctx.held.pop(first)
            held = dict(ctx.held)
            ctx.held.clear()
            ctx.held[first] = (text, migration_id)
            real(ctx, *args)
            ctx.held.update(held)
            raise KeyboardInterrupt
        with patch.object(runner.MigrationContext, "apply_data_writes", partial), self.assertRaises(KeyboardInterrupt):
            self.run_it()
        self.run_it()
        self.assertEqual(read_state(self.config).version, 1)

    def test_files_the_run_did_not_touch_are_preserved(self):
        self.crash()
        (self.config / "user-a" / "extra.txt").write_text("someone added me")
        (self.data / "user-a" / "nova" / "media.bin").write_bytes(b"1")
        self.run_it()
        self.assertEqual((self.config / "user-a" / "extra.txt").read_text(), "someone added me")
        self.assertEqual((self.data / "user-a" / "nova" / "media.bin").read_bytes(), b"1")

    def test_data_bak_bytes_are_exact_and_recorded(self):
        self.run_it()
        entry = self.record()["data"]["user-a/nova/chat.task.json"]
        bak = self.task.with_name("chat.task.json.bak-m0001")
        self.assertEqual(bak.read_bytes(), TASK.encode())
        self.assertEqual(entry["bak"]["after"], journal.fingerprint(bak))
        self.assertIsNone(entry["bak"]["before"])

    def test_state_after_fingerprint_is_exactly_the_written_state(self):
        self.run_it()
        record = self.record()
        self.assertEqual(record["state"]["after"], journal.fingerprint(self.config / STATE_FILE))
        self.assertIsNone(record["state"]["before"])
        self.assertIn("user-a/added", record["dirs_created"])

    # ------------------------------------------------------------------ resumable

    def test_interrupted_recovery_resumes(self):
        self.crash()
        real = recovery._put_back
        calls = []
        def dying(item, root):
            calls.append(item.relative)
            if len(calls) == 3:
                raise KeyboardInterrupt
            return real(item, root)
        with patch.object(recovery, "_put_back", dying), self.assertRaises(KeyboardInterrupt):
            self.run_it()
        self.assertEqual(self.record()["status"], journal.APPLYING)  # still unfinished
        self.assertNotEqual(tree_bytes(self.config), self.config_before)  # partly restored
        self.run_it()  # resumes: files already restored are recognized, the rest is restored, then it migrates
        self.assertEqual([self.record(f)["status"] for f in self.runs()], [journal.ROLLED_BACK, journal.COMMITTED])
        self.assertEqual(read_state(self.config).version, 1)

    def test_interruption_at_every_restore_step_resumes(self):
        for stop in range(1, 12):
            with self.subTest(stop=stop):
                self.tearDown_trees()
                self.crash()
                real, calls = recovery._put_back, []
                def dying(item, root):
                    calls.append(1)
                    if len(calls) == stop:
                        raise KeyboardInterrupt
                    return real(item, root)
                try:
                    with patch.object(recovery, "_put_back", dying):
                        self.run_it()
                except KeyboardInterrupt:
                    pass
                self.run_it()
                self.assertEqual(read_state(self.config).version, 1)
                self.assertIn("pending", self.task.read_text())

    def tearDown_trees(self):
        import shutil
        shutil.rmtree(self.config)
        shutil.rmtree(self.data)
        for root, files in ((self.config, self.config_before), (self.data, self.data_before)):
            for relative, content in files.items():
                (root / relative).parent.mkdir(parents=True, exist_ok=True)
                (root / relative).write_bytes(content)

    def test_rolled_back_run_is_not_recovered_again(self):
        self.crash()
        self.run_it()
        self.assertIsNone(recovery.recover(
            self.config, self.data, self.migrations, backups_dir=runner.BACKUPS_DIR, state_file=STATE_FILE, reserved=(),
        ))

    # ------------------------------------------------------------------ refusals leave everything untouched

    def test_drift_in_a_live_data_file_stops_recovery(self):
        self.crash()
        self.task.write_text("edited by someone else")
        self.assert_refused_without_writes("neither the original nor what the run wrote")
        self.assertEqual(self.record()["status"], journal.APPLYING)

    def test_drift_in_a_config_file_or_the_state_file_stops_recovery(self):
        self.crash()
        (self.config / STATE_FILE).write_text('{"version": 0, "applied": []}')
        self.assert_refused_without_writes(STATE_FILE)
        (self.config / STATE_FILE).unlink()
        (self.config / "user-a" / "agents" / "nova.yaml").write_text("id: other\n")
        self.assert_refused_without_writes("nova.yaml")

    def test_drift_is_checked_before_anything_is_restored(self):
        self.crash()
        self.task.write_text("edited")  # the data file is restored after config files: nothing may be restored first
        self.assert_refused_without_writes()
        self.assertTrue((self.config / "order.txt").exists())

    def test_missing_or_corrupt_original_stops_recovery(self):
        self.crash()
        folder = self.runs()[-1]
        original = folder / journal.JOURNAL_DIR / journal.DATA_DIR / "user-a" / "nova" / "chat.task.json"
        original.write_text("corrupt")
        self.assert_refused_without_writes("missing or damaged")
        original.unlink()
        self.assert_refused_without_writes("missing or damaged")
        (folder / "user-a" / "gone.bin").write_bytes(b"x")
        original.parent.mkdir(parents=True, exist_ok=True)
        original.write_bytes(TASK.encode())
        self.assert_refused_without_writes("missing or damaged")

    def test_corrupt_journal_stops_recovery(self):
        self.crash()
        (self.runs()[-1] / journal.JOURNAL_DIR / journal.JOURNAL_FILE).write_text("{nope")
        self.assert_refused_without_writes("missing or damaged")

    def test_two_unfinished_runs_are_ambiguous(self):
        self.crash()
        second = self.config / runner.BACKUPS_DIR / "pre-v0-29990101T000000000000"
        journal.begin(second.parent, second.name, from_version=0, to_version=1, migrations=["0001_test"], app_version="x")
        self.assert_refused_without_writes("Several migration runs")

    def test_incompatible_versions_stop_recovery(self):
        self.crash()
        for change in ({"migrations": ["0001_other"]}, {"to_version": 5}, {"from_version": 1}, {"format": 99}):
            with self.subTest(change=change):
                record = self.record()
                self.write_record({**record, **change})
                self.assert_refused_without_writes()
                self.write_record(record)

    def test_unsafe_or_malformed_journal_paths_stop_recovery(self):
        self.crash()
        record = self.record()
        for key, bad in (("config", "../outside"), ("config", "/abs"), ("data", "a/../../b"), ("config", ".backups/x"),
                         ("config", STATE_FILE), ("data", "")):
            with self.subTest(key=key, bad=bad):
                tampered = json.loads(json.dumps(record))
                tampered[key][bad] = {"before": None, "after": {"sha256": "0" * 64, "size": 1}}
                self.write_record(tampered)
                self.assert_refused_without_writes()
        tampered = json.loads(json.dumps(record))
        tampered["state"]["after"] = {"sha256": "zz", "size": 1}
        self.write_record(tampered)
        self.assert_refused_without_writes()
        self.write_record(record)

    def test_links_in_the_run_folder_or_on_live_paths_stop_recovery(self):
        self.crash()
        outside = self.base / "outside"
        outside.mkdir()
        original = self.runs()[-1] / journal.JOURNAL_DIR / journal.DATA_DIR / "user-a" / "nova" / "chat.task.json"
        saved = original.read_bytes()
        original.unlink()
        original.symlink_to(outside / "x")
        self.assert_refused_without_writes("symbolic link")
        original.unlink()
        original.write_bytes(saved)
        shown = self.data / "user-a" / "nova"
        moved = self.data / "user-a" / "moved"
        shown.rename(moved)
        shown.symlink_to(moved)
        self.assert_refused_without_writes()
        self.assertEqual(list(outside.iterdir()), [])

    def test_dry_run_never_recovers_or_writes(self):
        self.crash()
        before = (snapshot(self.config), snapshot(self.data))
        with self.assertRaises(MigrationError):
            self.run_it(dry_run=True)
        self.assertEqual((snapshot(self.config), snapshot(self.data)), before)
        self.assertEqual(self.record()["status"], journal.APPLYING)

    def test_startup_recovers_and_migrates(self):
        self.crash()
        with patch("src.config.settings.CONFIG_DIR", self.config), patch("src.config.settings.DATA_DIR", self.data), \
                patch("src.migrations.runner.discover", lambda: self.migrations), \
                patch("src.migrations.runner.validate_config", no_problems):
            runner.migrate_at_startup()
        self.assertEqual(read_state(self.config).version, 1)

    # ------------------------------------------------------------------ preparing and rotation

    def test_preparing_run_is_removed_without_touching_live_files(self):
        with patch.object(journal, "fsync_tree", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            self.run_it()
        folder = self.runs()[0]
        live = {k: v for k, v in snapshot(self.config).items() if not k.startswith(runner.BACKUPS_DIR)}
        self.assertEqual(live.keys(), {k for k in snapshot(self.config) if not k.startswith(runner.BACKUPS_DIR)})
        done = recovery.recover(
            self.config, self.data, self.migrations, backups_dir=runner.BACKUPS_DIR, state_file=STATE_FILE, reserved=(),
        )
        self.assertEqual(done.status, journal.PREPARING)
        self.assertFalse(folder.exists())
        self.assertEqual({k: v for k, v in snapshot(self.config).items() if not k.startswith(runner.BACKUPS_DIR)}, live)
        self.assert_original()

    def test_repeated_failures_keep_the_first_original_and_stay_bounded(self):
        originals = None
        for attempt in range(8):
            with patch.object(runner, "write_state", side_effect=OSError("disk full")), self.assertRaises(MigrationError):
                self.run_it()
            self.assertLessEqual(len(self.runs()), runner.KEEP_BACKUPS + 1)
            if attempt == 0:
                folder = self.runs()[0]
                originals = {p: p.read_bytes() for p in folder.rglob("*") if p.is_file() and p.name != journal.JOURNAL_FILE}
        # the next real run recovers the last one
        self.run_it()
        names = [f.name for f in self.runs()]
        rolled = [f for f in self.runs() if self.record(f)["status"] == journal.ROLLED_BACK]
        self.assertLessEqual(len(rolled), runner.KEEP_BACKUPS)
        self.assertEqual(len(names), len(rolled) + 1)
        self.assertEqual(read_state(self.config).version, 1)
        # every kept original equals the true original state of that moment: the first attempt's copy was the real one
        for path, data in originals.items():
            if path.exists():
                self.assertEqual(path.read_bytes(), data)

    def test_committed_backups_are_not_displaced_by_rolled_back_ones(self):
        for number in range(1, 4):
            self.run_it([make(n) for n in range(1, number + 1)])
        committed = [f.name for f in self.runs()]
        for _ in range(5):
            with patch.object(runner, "write_state", side_effect=OSError("x")), self.assertRaises(MigrationError):
                self.run_it([make(n) for n in range(1, 5)])
        self.run_it([make(n) for n in range(1, 5)])
        kept = [f.name for f in self.runs() if self.record(f)["status"] == journal.COMMITTED]
        self.assertTrue(set(committed[1:]) <= set(kept))


if __name__ == "__main__":
    unittest.main()
