"""Offline admin restore of a committed migration run (fictional trees only)."""

import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.admin import users
from src.migrations import journal, recovery, restore, runner
from src.migrations.errors import MigrationError
from src.migrations.runner import BACKUPS_DIR, run_pending
from src.migrations.state import STATE_FILE, read_state
from tests.migrations.test_isolation import snapshot
from tests.migrations.test_recovery import BINARY, TASK, apply_changes, tree_bytes
from tests.migrations.test_runner import make, no_problems


class RestoreBase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        self.config, self.data = base / "config", base / "data"
        (self.config / "user-a" / "agents").mkdir(parents=True)
        (self.config / "user-a" / "user.yaml").write_text("id: user-a\n")
        (self.config / "user-a" / "agents" / "nova.yaml").write_bytes(b"id: nova\r\n")
        (self.config / "user-a" / "gone.bin").write_bytes(BINARY)
        self.task = self.data / "user-a" / "nova" / "chat.task.json"
        self.task.parent.mkdir(parents=True)
        self.task.write_bytes(TASK.encode())
        self.migrations = [make(1, apply_changes(self.task))]
        self.config_before, self.data_before = tree_bytes(self.config), tree_bytes(self.data)
        run_pending(self.config, self.data, migrations=self.migrations, validate=no_problems)
        self.backup = journal.run_folders(self.config, BACKUPS_DIR)[-1].name
        self.migrated = (tree_bytes(self.config), tree_bytes(self.data))

    def restore(self, backup=None, stopped=True, migrations=None):
        return runner.restore_backup(self.config, self.data, self.backup if backup is None else backup, writers_stopped=stopped,
                                     migrations=migrations or self.migrations)

    def preview(self, backup=None):
        return runner.preview_restore(self.config, self.data, backup or self.backup, migrations=self.migrations)

    def state(self):
        return (snapshot(self.config), snapshot(self.data))

    def record(self):
        return json.loads((self.config / BACKUPS_DIR / self.backup / journal.JOURNAL_DIR / journal.JOURNAL_FILE).read_text())

    def refused(self, mention, *args, **kwargs):
        before = self.state()
        with self.assertRaises(MigrationError) as caught:
            self.restore(*args, **kwargs)
        self.assertIn(mention, str(caught.exception))
        self.assertEqual(self.state(), before)


class RestoreTests(RestoreBase):
    # ------------------------------------------------------------------ roundtrip

    def test_roundtrip_restores_every_original_and_keeps_the_backup(self):
        done = self.restore()
        self.assertEqual(done.run, self.backup)
        self.assertEqual(tree_bytes(self.config), self.config_before)
        self.assertEqual(tree_bytes(self.data), self.data_before)
        self.assertEqual(read_state(self.config).version, 0)
        self.assertFalse((self.config / STATE_FILE).exists())
        self.assertEqual(self.record()["status"], journal.RESTORED)
        self.assertTrue((self.config / BACKUPS_DIR / self.backup / "user-a" / "gone.bin").is_file())  # backup kept

    def test_restore_does_not_migrate_again_and_a_later_run_still_can(self):
        self.restore()
        self.assertEqual(read_state(self.config).version, 0)
        run_pending(self.config, self.data, migrations=self.migrations, validate=no_problems)
        self.assertEqual(read_state(self.config).version, 1)
        self.assertEqual(self.record()["status"], journal.RESTORED)

    def test_unrelated_and_later_added_files_survive(self):
        (self.config / "user-a" / "extra.txt").write_text("added later")
        (self.data / "user-a" / "nova" / "media.bin").write_bytes(b"1")
        self.restore()
        self.assertEqual((self.config / "user-a" / "extra.txt").read_text(), "added later")
        self.assertEqual((self.data / "user-a" / "nova" / "media.bin").read_bytes(), b"1")

    def test_a_dangling_lock_link_creates_nothing_on_a_confirmed_restore(self):
        target = self.config.parent / "absent-target"
        lock = self.config / runner.LOCK_FILE
        lock.unlink(missing_ok=True)
        lock.symlink_to(target)
        before = self.state()
        with self.assertRaises(MigrationError) as caught:
            self.restore()
        self.assertIn("symbolic link", str(caught.exception))
        self.assertFalse(target.exists())
        self.assertEqual(self.state(), before)

    def test_restore_needs_the_writers_confirmation(self):
        self.refused("stopped", stopped=False)

    def test_preview_writes_nothing_and_lists_the_plan(self):
        before = self.state()
        plan = self.preview()
        self.assertEqual(self.state(), before)
        self.assertIn("user-a/gone.bin", plan.restore)
        self.assertIn("order.txt", plan.remove)
        self.assertEqual((plan.from_version, plan.to_version), (0, 1))
        self.assertFalse(plan.resuming)

    # ------------------------------------------------------------------ drift: never clobber later edits

    def test_a_later_edit_of_a_migrated_config_file_blocks_the_restore(self):
        (self.config / "user-a" / "agents" / "nova.yaml").write_text("id: nova\nname: Edited\n")
        self.refused("changed since")

    def test_a_later_edit_of_a_data_file_blocks_the_restore(self):
        self.task.write_text('{"wake": {"state": "done"}}')
        self.refused("changed since")

    def test_a_changed_state_file_blocks_the_restore(self):
        (self.config / STATE_FILE).write_text('{"version": 1, "applied": [], "x": 1}')
        self.refused("changed since")

    def test_restoring_an_older_run_after_a_newer_one_is_refused(self):
        newer = [*self.migrations, make(2, lambda ctx: ctx.write_text(ctx.config_dir / "two.txt", "2") or {})]
        run_pending(self.config, self.data, migrations=newer, validate=no_problems)
        with self.assertRaises(MigrationError):
            self.restore(migrations=newer)
        self.assertEqual(read_state(self.config).version, 2)

    def test_a_damaged_protected_original_blocks_the_restore(self):
        (self.config / BACKUPS_DIR / self.backup / "user-a" / "gone.bin").write_bytes(b"x")
        self.refused("damaged")

    def test_a_missing_data_original_blocks_the_restore(self):
        (self.config / BACKUPS_DIR / self.backup / journal.JOURNAL_DIR / journal.DATA_DIR / "user-a" / "nova" / "chat.task.json").unlink()
        self.refused("damaged")

    # ------------------------------------------------------------------ trust of the id and the journal

    def test_unsafe_ids_are_refused(self):
        for bad in ("../x", "..", "/etc", "pre-v0-1", "pre-v0-20260101T000000000000/../..", "", "pre-v0-20260101T000000000000\n", "%s/x" % self.backup):
            with self.subTest(bad=bad):
                self.refused("backup id", bad)

    def test_unknown_id_is_refused(self):
        self.refused("does not exist", "pre-v9-20260101T000000000000")

    def test_a_link_as_backup_folder_is_refused(self):
        real = self.config / BACKUPS_DIR / self.backup
        link = self.config / BACKUPS_DIR / "pre-v5-20260101T000000000000"
        link.symlink_to(real)
        self.refused("symbolic link", "pre-v5-20260101T000000000000")

    def test_a_link_inside_the_backup_is_refused(self):
        run = self.config / BACKUPS_DIR / self.backup
        (run / journal.JOURNAL_DIR / journal.DATA_DIR / "user-a" / "nova" / "link").symlink_to(self.task)
        self.refused("symbolic link")

    def test_a_link_on_a_live_path_is_refused(self):
        outside = self.config.parent / "elsewhere"
        outside.mkdir()
        (self.config / "user-a" / "added").rename(outside / "added")
        (self.config / "user-a" / "added").symlink_to(outside / "added")
        with self.assertRaises(MigrationError):
            self.restore()
        self.assertTrue((outside / "added").is_dir())

    def test_a_journal_naming_another_backup_is_refused(self):
        run = self.config / BACKUPS_DIR / self.backup
        record = self.record()
        record["backup"] = "pre-v0-20200101T000000000000"
        (run / journal.JOURNAL_DIR / journal.JOURNAL_FILE).write_text(json.dumps(record))
        self.refused("does not belong")

    def test_unsafe_paths_in_the_journal_are_refused(self):
        run = self.config / BACKUPS_DIR / self.backup
        for relative in ("../outside", "/abs", "a/../b", ".backups/x"):
            with self.subTest(relative=relative):
                record = self.record()
                record["data"][relative] = record["data"].pop(next(iter(record["data"])))
                (run / journal.JOURNAL_DIR / journal.JOURNAL_FILE).write_text(json.dumps(record))
                self.refused("unsafe")
                (run / journal.JOURNAL_DIR / journal.JOURNAL_FILE).write_text(json.dumps(self.record() | {"data": {}}))
                break

    def test_a_journal_for_unknown_migrations_is_refused(self):
        self.refused("does not know", migrations=[make(1), make(2)][:0] or [make(5)])

    def test_unreadable_and_legacy_backups_are_refused(self):
        run = self.config / BACKUPS_DIR / self.backup
        (run / journal.JOURNAL_DIR / journal.JOURNAL_FILE).write_text("{not json")
        self.refused("unreadable")
        legacy = self.config / BACKUPS_DIR / "pre-v0-20200101T000000000000"
        legacy.mkdir()
        self.refused("before journals", "pre-v0-20200101T000000000000")

    def test_non_committed_runs_are_refused(self):
        for status in (journal.ROLLED_BACK, journal.RESTORED):
            with self.subTest(status=status):
                path = self.config / BACKUPS_DIR / self.backup / journal.JOURNAL_DIR / journal.JOURNAL_FILE
                path.write_text(json.dumps(self.record() | {"status": status}))
                self.refused(status)

    def test_another_unfinished_run_makes_it_ambiguous(self):
        other = self.config / BACKUPS_DIR / "pre-v0-20200101T000000000000"
        (other / journal.JOURNAL_DIR).mkdir(parents=True)
        (other / journal.JOURNAL_DIR / journal.JOURNAL_FILE).write_text(json.dumps({"status": "applying"}))
        self.refused("ambiguous")

    # ------------------------------------------------------------------ interruption

    def interrupt_after(self, count):
        real = recovery._put_back
        calls = []
        def dying(item, root):
            calls.append(item.relative)
            if len(calls) == count:
                raise KeyboardInterrupt
            return real(item, root)
        return patch.object(recovery, "_put_back", dying)

    def test_an_interrupted_restore_blocks_the_runner_and_resumes(self):
        with self.interrupt_after(3), self.assertRaises(KeyboardInterrupt):
            self.restore()
        self.assertEqual(self.record()["status"], journal.RESTORING)
        self.assertNotEqual(tree_bytes(self.config), self.migrated[0])  # partly restored
        with self.assertRaises(MigrationError) as caught:  # nothing starts or migrates on top of it
            run_pending(self.config, self.data, migrations=self.migrations, validate=no_problems)
        self.assertIn("migrate restore", str(caught.exception))
        self.assertTrue(self.preview().resuming)
        self.restore()
        self.assertEqual(tree_bytes(self.config), self.config_before)
        self.assertEqual(tree_bytes(self.data), self.data_before)
        self.assertEqual(self.record()["status"], journal.RESTORED)

    def test_an_edit_made_while_a_restore_is_interrupted_is_not_overwritten(self):
        with self.interrupt_after(len(self.record()["config"]) + len(self.record()["data"]) + 1), self.assertRaises(KeyboardInterrupt):
            self.restore()
        self.assertEqual(self.record()["status"], journal.RESTORING)
        state = self.config / STATE_FILE  # the state file is the last one: it still holds the run's state
        edited = self.config / "user-a" / "agents" / "nova.yaml"
        edited.write_text("id: nova\nname: Mine\n")
        with self.assertRaises(MigrationError):
            self.restore()
        self.assertEqual(edited.read_text(), "id: nova\nname: Mine\n")
        self.assertTrue(state.exists())

    def test_recovery_alone_never_finishes_a_restore(self):
        with self.interrupt_after(2), self.assertRaises(KeyboardInterrupt):
            self.restore()
        with self.assertRaises(MigrationError):
            recovery.recover(self.config, self.data, self.migrations, backups_dir=BACKUPS_DIR, state_file=STATE_FILE,
                             reserved=runner._RESERVED)

    def test_a_write_failure_in_restore_is_resumable(self):
        real = recovery.write_bytes
        def failing(path, *a, **k):
            if path.name == "gone.bin":
                raise OSError("disk full")
            return real(path, *a, **k)
        with patch.object(recovery, "write_bytes", failing), self.assertRaises(MigrationError) as caught:
            self.restore()
        self.assertIn("disk full", str(caught.exception))  # a short line, not a traceback
        self.assertEqual(self.record()["status"], journal.RESTORING)
        self.restore()
        self.assertEqual(tree_bytes(self.config), self.config_before)


class RestoreCliTests(RestoreBase):
    """The same fixtures through `python -m src.admin migrate`."""

    def call(self, *args):
        out, err = io.StringIO(), io.StringIO()
        patches = [patch("src.migrations.runner.discover", lambda: self.migrations),
                   patch("src.migrations.restore.discover", lambda: self.migrations)]
        with contextlib.ExitStack() as stack:
            for item in patches:
                stack.enter_context(item)
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = users.main(["migrate", *args, "--config-dir", str(self.config), "--data-dir", str(self.data)])
        return code, out.getvalue(), err.getvalue()

    def test_backups_lists_the_run_read_only(self):
        before = self.state()
        code, out, _ = self.call("backups")
        self.assertEqual(code, 0)
        self.assertIn(self.backup, out)
        self.assertIn("committed", out)
        self.assertIn("v0 -> v1", out)
        self.assertIn("[restorable]", out)
        self.assertEqual(self.state(), before)

    def test_backups_marks_other_states_and_ignores_odd_names(self):
        (self.config / BACKUPS_DIR / "notes").mkdir()
        (self.config / BACKUPS_DIR / "pre-v0-20200101T000000000000").mkdir()
        (self.config / BACKUPS_DIR / "pre-v0-20200102T000000000000").symlink_to(self.config / BACKUPS_DIR / self.backup)
        _, out, _ = self.call("backups")
        self.assertIn("pre-v0-20200101T000000000000  legacy", out)
        self.assertIn("pre-v0-20200102T000000000000  unsafe", out)
        self.assertIn("1 entry in the backups folder ignored", out)

    def test_backups_without_any(self):
        self.assertEqual(self.call("backups")[0], 0)
        import shutil
        shutil.rmtree(self.config / BACKUPS_DIR)
        self.assertIn("no migration backups", self.call("backups")[1])

    def test_restore_dry_run_then_real_restore(self):
        before = self.state()
        code, out, _ = self.call("restore", self.backup, "--dry-run")
        self.assertEqual((code, self.state()), (0, before))
        self.assertIn("would restore: user-a/gone.bin", out)
        self.assertIn("nothing was written", out)
        code, out, _ = self.call("restore", self.backup, "--confirm-writers-stopped")
        self.assertEqual(code, 0)
        self.assertIn("pin the previous version", out)
        self.assertEqual(tree_bytes(self.config), self.config_before)

    def test_restore_without_confirmation_fails_and_writes_nothing(self):
        before = self.state()
        code, _, err = self.call("restore", self.backup)
        self.assertEqual((code, self.state()), (1, before))
        self.assertIn("stopped", err)

    def test_dry_run_refuses_drift_too(self):
        self.task.write_text("{}")
        code, _, err = self.call("restore", self.backup, "--dry-run")
        self.assertEqual(code, 1)
        self.assertIn("changed since", err)

    def test_output_never_shows_file_contents(self):
        (self.config / "user-a" / "gone.bin").write_text("SECRET-TOKEN-VALUE")
        _, out, err = self.call("restore", self.backup, "--dry-run")
        self.assertNotIn("SECRET-TOKEN-VALUE", out + err)

    def test_config_dir_and_data_dir_are_required_by_the_flags_not_the_defaults(self):
        code, _, err = self.call("restore", "../x", "--confirm-writers-stopped")
        self.assertEqual(code, 1)
        self.assertIn("backup id", err)


if __name__ == "__main__":
    unittest.main()
