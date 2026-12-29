"""The transaction journal and the protected original backup of a migration run (fictional trees only)."""

import hashlib
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.migrations import delta, journal, runner
from src.migrations.errors import MigrationError
from src.migrations.runner import run_pending
from src.migrations.state import read_state
from tests.migrations.test_isolation import snapshot
from tests.migrations.test_runner import make, no_problems

TASK = '{"wake": {"state": "held"}}'


def touch_task(task: Path):
    def apply(ctx):
        ctx.write_json(task, {"wake": {"state": "pending"}})
        ctx.write_json(task.with_name("new.task.json"), {"new": True})
        ctx.write_text(ctx.config_dir / "order.txt", "m1")
        return {"tasks": 1}
    return apply


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class JournalTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.config, self.data = self.base / "config", self.base / "data"
        (self.config / "user-a" / "agents").mkdir(parents=True)
        (self.config / "user-a" / "user.yaml").write_text("id: user-a\n")
        (self.config / "user-a" / "agents" / "nova.yaml").write_text("id: nova\n")
        self.task = self.data / "user-a" / "nova" / "chat.task.json"
        self.task.parent.mkdir(parents=True)
        self.task.write_text(TASK)
        self.migrations = [make(1, touch_task(self.task))]

    def run_it(self, migrations=None, **kwargs):
        kwargs.setdefault("validate", no_problems)
        return run_pending(self.config, self.data, migrations=migrations or self.migrations, **kwargs)

    def journals(self):
        return journal.run_folders(self.config, runner.BACKUPS_DIR)

    def record(self, folder=None):
        folder = folder or self.journals()[-1]
        return json.loads((folder / journal.JOURNAL_DIR / journal.JOURNAL_FILE).read_text())

    def crash_in_state_write(self):
        return patch.object(runner, "write_state", side_effect=OSError("disk full"))

    # ------------------------------------------------------------------ a successful run

    def test_success_records_a_committed_journal(self):
        before = sha(self.config / "user-a" / "user.yaml")
        result = self.run_it()
        record = self.record()
        self.assertEqual(record["status"], journal.COMMITTED)
        self.assertEqual((record["from_version"], record["to_version"]), (0, 1))
        self.assertEqual(record["migrations"], ["0001_test"])
        self.assertEqual(record["backup"], result.backup.name)
        self.assertEqual(sha(result.backup / "user-a" / "user.yaml"), before)
        self.assertTrue(record["committed_at"])

    def test_journal_lists_config_and_data_changes_with_fingerprints(self):
        original = self.task.read_bytes()
        self.run_it()
        record = self.record()
        order = record["config"]["order.txt"]  # created by the migration: absent before
        self.assertIsNone(order["before"])
        self.assertEqual(order["after"]["sha256"], sha(self.config / "order.txt"))
        self.assertNotIn("user-a/user.yaml", record["config"])  # untouched files are not listed
        key = "user-a/nova/chat.task.json"
        entry = record["data"][key]
        self.assertEqual(entry["before"]["sha256"], hashlib.sha256(original).hexdigest())
        self.assertEqual(entry["after"]["sha256"], sha(self.task))
        self.assertEqual(entry["migration"], "0001_test")
        self.assertIsNone(record["data"]["user-a/nova/new.task.json"]["before"])  # absence is recorded
        self.assertEqual(record["state"]["before"], None)
        self.assertEqual(record["state"]["after_version"], 1)

    def test_originals_are_protected_and_paths_are_relative(self):
        original = self.task.read_bytes()
        result = self.run_it()
        folder = self.journals()[-1]
        self.assertEqual((folder / journal.JOURNAL_DIR / journal.DATA_DIR / "user-a" / "nova" / "chat.task.json").read_bytes(), original)
        self.assertFalse((folder / journal.JOURNAL_DIR / journal.DATA_DIR / "user-a" / "nova" / "new.task.json").exists())
        text = (folder / journal.JOURNAL_DIR / journal.JOURNAL_FILE).read_text()
        for private in (str(self.base), str(self.config), str(self.data)):
            self.assertNotIn(private, text)
        self.assertTrue(result.backup.is_dir())

    def test_no_full_data_tree_is_copied(self):
        other = self.data / "user-a" / "nova" / "big.bin"
        other.write_bytes(b"x" * 100)
        self.run_it()
        self.assertEqual([p.name for p in (self.journals()[-1] / journal.JOURNAL_DIR / journal.DATA_DIR).rglob("*") if p.is_file()],
                         ["chat.task.json"])

    def test_after_fingerprints_match_the_live_files(self):
        self.run_it()
        record = self.record()
        for relative, entry in record["config"].items():
            self.assertEqual(entry["after"], journal.fingerprint(self.config / relative), relative)
        for relative, entry in record["data"].items():
            self.assertEqual(entry["after"], journal.fingerprint(self.data / relative), relative)

    def test_journal_files_are_synced(self):
        synced = []
        real = os.fsync
        with patch("os.fsync", side_effect=lambda fd: (synced.append(fd), real(fd))[1]):
            self.run_it()
        self.assertGreater(len(synced), 5)

    # ------------------------------------------------------------------ failures keep the originals

    def assert_originals_protected(self, original_config: dict, original_task: bytes):
        folder = self.journals()[-1]
        self.assertEqual(self.record(folder)["status"], journal.APPLYING)
        for relative, digest in original_config.items():
            self.assertEqual(sha(folder / relative), digest, relative)
        self.assertEqual((folder / journal.JOURNAL_DIR / journal.DATA_DIR / "user-a" / "nova" / "chat.task.json").read_bytes(), original_task)

    def original_config(self):
        return {str(p.relative_to(self.config)): sha(p) for p in self.config.rglob("*")
                if p.is_file() and p.relative_to(self.config).parts[0] not in (runner.BACKUPS_DIR, runner.LOCK_FILE)}

    def test_state_write_failure_keeps_originals_and_leaves_the_run_unfinished(self):
        original, task = self.original_config(), self.task.read_bytes()
        with self.crash_in_state_write(), self.assertRaises(MigrationError) as caught:
            self.run_it()
        self.assertIn("halfway", str(caught.exception))
        self.assert_originals_protected(original, task)
        self.assertEqual(read_state(self.config).version, 0)
        self.assertNotIn("committed_at", self.record())

    def test_swap_failure_keeps_originals(self):
        original, task = self.original_config(), self.task.read_bytes()
        with patch.object(delta, "apply_config", side_effect=OSError("boom")), self.assertRaises(MigrationError):
            self.run_it()
        self.assert_originals_protected(original, task)

    def test_a_crash_after_the_state_write_is_not_committed(self):
        original, task = self.original_config(), self.task.read_bytes()
        with patch.object(journal.Transaction, "commit", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            self.run_it()
        self.assertEqual(read_state(self.config).version, 1)
        self.assert_originals_protected(original, task)

    def test_unfinished_run_refuses_dry_run_without_writing(self):
        with self.crash_in_state_write(), self.assertRaises(MigrationError):
            self.run_it()
        before = (snapshot(self.config), snapshot(self.data))
        with self.assertRaises(MigrationError) as caught:
            self.run_it(dry_run=True)
        self.assertIn("did not finish", str(caught.exception))
        self.assertIn(self.record()["backup"], str(caught.exception))
        self.assertEqual((snapshot(self.config), snapshot(self.data)), before)

    def test_dry_run_refuses_before_fresh_stamping_and_the_current_version_return(self):
        with self.crash_in_state_write(), self.assertRaises(MigrationError):
            self.run_it()
        (self.config / "user-a" / "user.yaml").unlink()  # no users left: would be stamped as a fresh install
        with self.assertRaises(MigrationError):
            self.run_it(dry_run=True)
        self.assertFalse((self.config / ".state-version.json").exists())
        (self.config / ".state-version.json").write_text('{"version": 1, "applied": []}')  # current version
        with self.assertRaises(MigrationError):
            self.run_it(dry_run=True)

    def test_a_retry_after_recovery_never_overwrites_the_original_backup(self):
        with self.crash_in_state_write(), self.assertRaises(MigrationError):
            self.run_it()
        folder = self.journals()[-1]
        fingerprints = {p: sha(p) for p in folder.rglob("*") if p.is_file() and p.name != journal.JOURNAL_FILE}
        self.run_it()  # recovers the unfinished run, then migrates for real
        self.assertEqual({p: sha(p) for p in fingerprints}, fingerprints)
        self.assertEqual([self.record(f)["status"] for f in self.journals()], [journal.ROLLED_BACK, journal.COMMITTED])

    def test_begin_refuses_an_existing_run(self):
        backups = self.config / runner.BACKUPS_DIR
        journal.begin(backups, "pre-v0-1", from_version=0, to_version=1, migrations=["0001_test"], app_version="x")
        with self.assertRaises(MigrationError):
            journal.begin(backups, "pre-v0-1", from_version=0, to_version=1, migrations=["0001_test"], app_version="x")

    def test_failure_before_the_first_live_change_aborts_cleanly(self):
        before = (snapshot(self.config), snapshot(self.data))
        real = runner._copy_tree
        calls = []
        def failing(source, target, **kwargs):
            calls.append(target)
            if len(calls) == 2:  # the backup copy, after the staging copy
                raise OSError("no space")
            real(source, target, **kwargs)
        with patch.object(runner, "_copy_tree", failing), self.assertRaises(MigrationError) as caught:
            self.run_it()
        self.assertIn("Nothing was changed", str(caught.exception))
        self.assertEqual(self.journals(), [])  # the partial run folder is gone
        self.assertEqual(snapshot(self.data), before[1])
        self.assertEqual(read_state(self.config).version, 0)
        result = self.run_it()  # an aborted run does not block a retry
        self.assertEqual(result.to_version, 1)
        self.assertEqual([self.record(f)["status"] for f in self.journals()], [journal.COMMITTED])
        self.assertEqual(len(self.journals()), 1)

    def test_a_crash_while_preparing_is_unfinished_until_recovered(self):
        with patch.object(journal, "fsync_tree", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            self.run_it()
        self.assertEqual(self.record()["status"], journal.PREPARING)
        self.assertEqual(self.task.read_text(), TASK)
        with self.assertRaises(MigrationError):
            self.run_it(dry_run=True)
        self.run_it()  # no live file was touched: the partial folder goes, the migration runs
        self.assertEqual([self.record(f)["status"] for f in self.journals()], [journal.COMMITTED])

    def test_unreadable_or_missing_journal_counts_as_unfinished(self):
        self.run_it()
        folder = self.journals()[-1]
        (folder / journal.JOURNAL_DIR / journal.JOURNAL_FILE).write_text("{not json")
        with self.assertRaises(MigrationError):
            self.run_it()
        (folder / journal.JOURNAL_DIR / journal.JOURNAL_FILE).unlink()
        with self.assertRaises(MigrationError):
            self.run_it()

    def lose_the_journal(self):
        folder = self.journals()[-1]
        shutil.rmtree(folder / journal.JOURNAL_DIR)
        return folder

    def test_losing_the_whole_journal_folder_is_not_a_finished_legacy_backup(self):
        for crash, version in (("state", 0), ("commit", 1)):  # the task is written; the state is old, then current
            with self.subTest(crash=crash):
                self.setUp()
                patcher = self.crash_in_state_write() if crash == "state" else patch.object(journal.Transaction, "commit", side_effect=KeyboardInterrupt)
                with patcher, self.assertRaises((MigrationError, KeyboardInterrupt)):
                    self.run_it()
                folder = self.lose_the_journal()
                self.assertIn("pending", self.task.read_text())  # the migrated task is already on disk
                self.assertEqual(read_state(self.config).version, version)
                self.assertEqual(journal.status_of(folder), "unreadable")
                self.assertEqual(journal.unfinished(self.config), [(folder.name, "unreadable")])
                before = (snapshot(self.config), snapshot(self.data))
                for kwargs in ({"dry_run": True}, {}):
                    with self.assertRaises(MigrationError) as caught:
                        self.run_it(**kwargs)
                    self.assertIn(folder.name, str(caught.exception))
                    self.assertEqual((snapshot(self.config), snapshot(self.data)), before)
                self.assertTrue(folder.is_dir())

    def test_a_run_folder_that_lost_its_journal_is_never_rotated_or_restored(self):
        for number in range(1, 5):
            self.run_it([make(n) for n in range(1, number + 1)])
        lost = self.lose_the_journal()  # the newest committed run
        runner._rotate_backups(self.config)
        self.assertTrue(lost.is_dir())
        with self.assertRaises(MigrationError) as caught:
            runner.restore_backup(self.config, self.data, lost.name, writers_stopped=True, migrations=[make(n) for n in range(1, 5)])
        self.assertIn("unreadable", str(caught.exception))
        self.assertEqual(runner.list_backups(self.config)[0][-1].status, "unreadable")

    def test_a_folder_with_neither_marker_nor_journal_is_still_a_legacy_backup(self):
        legacy = self.config / runner.BACKUPS_DIR / "pre-v0-20200101T000000000000"
        legacy.mkdir(parents=True)
        self.assertEqual(journal.status_of(legacy), "legacy")
        self.assertEqual(journal.unfinished(self.config), [])
        self.assertTrue((self.journals()[0] / journal.RUN_MARKER).exists() is False)
        self.run_it()
        self.assertTrue((self.journals()[-1] / journal.RUN_MARKER).is_file())

    def test_unfinished_lists_the_runs(self):
        self.assertEqual(journal.unfinished(self.config), [])
        with self.crash_in_state_write(), self.assertRaises(MigrationError):
            self.run_it()
        [(run, status)] = journal.unfinished(self.config)
        self.assertEqual((run, status), (self.record()["backup"], journal.APPLYING))

    # ------------------------------------------------------------------ rotation

    def test_keeps_the_last_three_successful_backups_with_their_journals(self):
        for number in range(1, 6):
            self.run_it([make(n) for n in range(1, number + 1)])
        backups = self.config / runner.BACKUPS_DIR
        self.assertEqual(len(list(backups.iterdir())), 3)
        self.assertTrue(all(self.record(f)["status"] == journal.COMMITTED for f in self.journals()))

    def test_rotation_never_removes_an_unfinished_backup(self):
        for number in range(1, 5):
            self.run_it([make(n) for n in range(1, number + 1)])
        backups = self.config / runner.BACKUPS_DIR
        old = backups / "pre-v0-20200101T000000000000"  # oldest by name, but never finished
        journal.begin(backups, old.name, from_version=0, to_version=1, migrations=["0001_test"], app_version="x")
        runner._rotate_backups(self.config)
        self.assertTrue(old.is_dir())
        self.assertTrue((old / journal.JOURNAL_DIR / journal.JOURNAL_FILE).is_file())
        committed = [f for f in self.journals() if self.record(f)["status"] == journal.COMMITTED]
        self.assertEqual(len(committed), 3)

    def test_backups_made_before_the_journal_existed_still_rotate(self):
        backups = self.config / runner.BACKUPS_DIR
        for stamp in ("20200101T000000000000", "20200102T000000000000"):
            (backups / f"pre-v0-{stamp}").mkdir(parents=True)
        for number in range(1, 3):
            self.run_it([make(n) for n in range(1, number + 1)])
        self.assertFalse((backups / "pre-v0-20200101T000000000000").exists())

    # ------------------------------------------------------------------ reserved names and links

    def test_bookkeeping_is_not_copied_staged_or_swapped(self):
        self.run_it()
        before = snapshot(self.config / runner.BACKUPS_DIR)
        def apply(ctx):
            self.assertFalse((ctx.config_dir / runner.BACKUPS_DIR).exists())
            (ctx.config_dir / "user-a" / "extra.txt").write_text("x")
        self.run_it([self.migrations[0], make(2, apply)])
        self.assertTrue(set(before) <= set(snapshot(self.config / runner.BACKUPS_DIR)))

    def test_linked_journal_pieces_are_refused(self):
        self.run_it()
        outside = self.base / "outside.json"
        outside.write_text("{}")
        folder = self.journals()[-1]
        journal_file = folder / journal.JOURNAL_DIR / journal.JOURNAL_FILE
        saved = journal_file.read_text()
        journal_file.unlink()
        journal_file.symlink_to(outside)
        for dry_run in (True, False):
            with self.subTest(dry_run=dry_run), self.assertRaises(MigrationError) as caught:
                self.run_it([make(1), make(2)], dry_run=dry_run)
            self.assertIn("symbolic link", str(caught.exception))
        journal_file.unlink()
        journal_file.write_text(saved)
        moved = folder / "moved"
        (folder / journal.JOURNAL_DIR).rename(moved)
        (folder / journal.JOURNAL_DIR).symlink_to(moved)
        with self.assertRaises(MigrationError) as caught:
            self.run_it([make(1), make(2)])
        self.assertIn("symbolic link", str(caught.exception))
        self.assertEqual(outside.read_text(), "{}")

    def test_linked_original_inside_the_data_backup_is_refused(self):
        self.run_it()
        folder = self.journals()[-1]
        original = folder / journal.JOURNAL_DIR / journal.DATA_DIR / "user-a" / "nova" / "chat.task.json"
        original.unlink()
        original.symlink_to(self.base / "elsewhere")
        with self.assertRaises(MigrationError) as caught:
            self.run_it([make(1), make(2)])
        self.assertIn("symbolic link", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
