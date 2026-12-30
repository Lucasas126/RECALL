"""The run applies only its own changes on top of what it saw; anything else that changed meanwhile is respected or
stops the run (fictional trees only)."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.migrations import delta, journal, recovery, runner
from src.migrations.errors import MigrationError
from src.migrations.runner import run_pending
from src.migrations.state import STATE_FILE, read_state
from tests.migrations.test_isolation import snapshot
from tests.migrations.test_runner import make

TASK = '{"wake": {"state": "held"}}\n'
NOVA = "id: nova\n"
RESERVED = (runner.LOCK_FILE, runner.BACKUPS_DIR, journal.JOURNAL_DIR, STATE_FILE)


class DriftTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.config, self.data = self.base / "config", self.base / "data"
        (self.config / "user-a" / "agents").mkdir(parents=True)
        (self.config / "user-a" / "user.yaml").write_text("id: user-a\n")
        self.nova = self.config / "user-a" / "agents" / "nova.yaml"
        self.nova.write_text(NOVA)
        (self.config / "user-a" / "notes.txt").write_text("keep")
        (self.config / "user-a" / "old.txt").write_text("old")
        self.task = self.data / "user-a" / "nova" / "chat.task.json"
        self.task.parent.mkdir(parents=True)
        self.task.write_text(TASK)
        self.other = self.data / "user-a" / "nova" / "other.task.json"
        self.other.write_text("{}")
        self.during = lambda: None
        self.migrations = [make(1, self.apply)]

    def apply(self, ctx):
        ctx.read_json(self.task)
        ctx.write_json(self.task, {"wake": {"state": "pending"}})
        ctx.write_text(ctx.config_dir / "user-a" / "agents" / "nova.yaml", "id: nova\nname: Nova\n")
        ctx.write_text(ctx.config_dir / "user-a" / "added.txt", "new")
        (ctx.config_dir / "user-a" / "old.txt").unlink()
        return {}

    def validate(self, config_dir, data_dir):
        self.during()
        return []

    def run_it(self, **kwargs):
        return run_pending(self.config, self.data, migrations=self.migrations, validate=self.validate, **kwargs)

    def runs(self):
        return journal.run_folders(self.config, runner.BACKUPS_DIR)

    def record(self):
        return json.loads((self.runs()[-1] / journal.JOURNAL_DIR / journal.JOURNAL_FILE).read_text())

    def assert_untouched_by_the_run(self):
        """No run folder, no staging, no state, none of the planned changes were applied."""
        self.assertEqual(self.runs(), [])
        self.assertEqual(list(self.config.glob(".migrating-*")), [])
        self.assertFalse((self.config / STATE_FILE).exists())
        self.assertFalse((self.config / "user-a" / "added.txt").exists())
        self.assertTrue((self.config / "user-a" / "old.txt").exists())

    # ------------------------------------------------------------------ unrelated changes survive

    def test_a_file_added_while_validating_is_kept(self):
        def during():
            (self.config / "user-a" / "concurrent.txt").write_text("someone")
            (self.config / "newuser").mkdir()
            (self.config / "newuser" / "x.txt").write_text("x")
            (self.data / "user-a" / "nova" / "media.bin").write_bytes(b"\0\1")
        self.during = during
        self.run_it()
        self.assertEqual((self.config / "user-a" / "concurrent.txt").read_text(), "someone")
        self.assertEqual((self.config / "newuser" / "x.txt").read_text(), "x")
        self.assertEqual((self.data / "user-a" / "nova" / "media.bin").read_bytes(), b"\0\1")
        self.assertEqual(read_state(self.config).version, 1)
        self.assertEqual(self.nova.read_text(), "id: nova\nname: Nova\n")
        self.assertFalse((self.config / "user-a" / "old.txt").exists())

    def test_an_unrelated_edit_or_deletion_while_validating_is_kept(self):
        def during():
            (self.config / "user-a" / "notes.txt").write_text("edited meanwhile")
            self.other.unlink()
        self.during = during
        self.run_it()
        self.assertEqual((self.config / "user-a" / "notes.txt").read_text(), "edited meanwhile")
        self.assertFalse(self.other.exists())
        self.assertEqual(read_state(self.config).version, 1)

    def test_an_unrelated_folder_removed_while_validating_stays_removed(self):
        (self.config / "user-a" / "extra").mkdir()
        (self.config / "user-a" / "extra" / "f.txt").write_text("f")
        import shutil
        self.during = lambda: shutil.rmtree(self.config / "user-a" / "extra")
        self.run_it()
        self.assertFalse((self.config / "user-a" / "extra").exists())

    # ------------------------------------------------------------------ affected changes abort before anything is written

    def abort_when(self, change, mention=None):
        self.during = change
        before_other = {k: v for k, v in snapshot(self.config).items() if not k.startswith(runner.LOCK_FILE)}
        with self.assertRaises(MigrationError) as caught:
            self.run_it()
        if mention:
            self.assertIn(mention, str(caught.exception))
        self.assert_untouched_by_the_run()
        return before_other

    def test_a_changed_config_target_aborts(self):
        self.abort_when(lambda: self.nova.write_text("id: nova\nname: Someone else\n"))
        self.assertEqual(self.nova.read_text(), "id: nova\nname: Someone else\n")

    def test_a_deleted_config_target_aborts(self):
        self.abort_when(lambda: self.nova.unlink())
        self.assertFalse(self.nova.exists())

    def test_a_config_file_deleted_by_the_run_but_edited_meanwhile_aborts(self):
        self.abort_when(lambda: (self.config / "user-a" / "old.txt").write_text("edited"))
        self.assertEqual((self.config / "user-a" / "old.txt").read_text(), "edited")

    def test_a_concurrently_created_file_where_the_run_adds_one_aborts(self):
        def during():
            (self.config / "user-a" / "added.txt").write_text("theirs")
        self.during = during
        with self.assertRaises(MigrationError):
            self.run_it()
        self.assertEqual((self.config / "user-a" / "added.txt").read_text(), "theirs")
        self.assertEqual(self.runs(), [])
        self.assertFalse((self.config / STATE_FILE).exists())

    def test_a_changed_task_aborts(self):
        self.abort_when(lambda: self.task.write_text('{"wake": {"state": "held"}, "late": 1}\n'))
        self.assertIn("late", self.task.read_text())
        self.assertFalse(list(self.data.rglob("*.bak-*")))

    def test_a_deleted_task_aborts(self):
        self.abort_when(lambda: self.task.unlink())
        self.assertFalse(self.task.exists())

    def test_a_task_replaced_by_a_link_aborts(self):
        def during():
            self.task.unlink()
            os.symlink(self.other.name, self.task)
        self.abort_when(during)
        self.assertTrue(self.task.is_symlink())

    def test_a_target_replaced_by_a_link_aborts(self):
        def during():
            self.nova.unlink()
            os.symlink("../notes.txt", self.nova)
        self.abort_when(during)
        self.assertTrue(self.nova.is_symlink())

    def test_a_folder_on_the_path_replaced_by_a_link_aborts(self):
        def during():
            moved = self.data / "user-a" / "nova-moved"
            (self.data / "user-a" / "nova").rename(moved)
            os.symlink("nova-moved", self.data / "user-a" / "nova")
        self.during = during
        with self.assertRaises(MigrationError):
            self.run_it()
        self.assertEqual(self.runs(), [])
        self.assertEqual((self.data / "user-a" / "nova-moved" / "chat.task.json").read_text(), TASK)

    def test_a_changed_state_file_aborts(self):
        theirs = '{"version": 0, "applied": [], "x": 1}'
        self.during = lambda: (self.config / STATE_FILE).write_text(theirs)
        with self.assertRaises(MigrationError):
            self.run_it()
        self.assertEqual((self.config / STATE_FILE).read_text(), theirs)
        self.assertEqual(self.runs(), [])
        self.assertTrue((self.config / "user-a" / "old.txt").exists())

    def test_a_bak_file_appearing_aborts(self):
        self.abort_when(lambda: self.task.with_name("chat.task.json.bak-m0001").write_text("theirs"))
        self.assertEqual(self.task.with_name("chat.task.json.bak-m0001").read_text(), "theirs")

    def test_a_task_changed_after_the_first_read_but_before_the_write_aborts(self):
        """The original is the content the migration read, even if the file changed again before it wrote."""
        def apply(ctx):
            ctx.read_json(self.task)
            self.task.write_text('{"wake": {"state": "held"}, "late": 2}\n')  # changes after the migration's read
            ctx.write_json(self.task, {"wake": {"state": "pending"}})
            return {}
        self.migrations = [make(1, apply)]
        with self.assertRaises(MigrationError):
            self.run_it()
        self.assertIn("late", self.task.read_text())
        self.assertEqual(self.runs(), [])

    # ------------------------------------------------------------------ drift in the middle of applying

    def test_drift_between_two_writes_stops_the_run_and_keeps_the_other_value(self):
        real = os.replace
        calls = []

        def replace(source, target):
            real(source, target)
            if ".migrating-" not in str(source) or ".migrating-" in str(target):
                return  # only the swap of a staged file into the live tree
            calls.append(target)
            if len(calls) == 1:  # after the first file was swapped in, someone edits another planned file
                self.nova.write_text("third value")

        with patch.object(delta.os, "replace", replace), self.assertRaises(MigrationError):
            self.run_it()
        self.assertEqual(self.nova.read_text(), "third value")
        self.assertTrue((self.config / "user-a" / "added.txt").exists())
        self.assertEqual(self.record()["status"], journal.APPLYING)
        self.assertFalse((self.config / STATE_FILE).exists())

    def test_task_drift_between_the_check_and_the_write_stops_before_the_state(self):
        real = runner.MigrationContext.apply_data_writes

        def late(ctx, plan, originals):
            self.task.write_text('{"wake": {"state": "held"}, "late": 3}\n')
            return real(ctx, plan, originals)

        with patch.object(runner.MigrationContext, "apply_data_writes", late), self.assertRaises(MigrationError):
            self.run_it()
        self.assertIn("late", self.task.read_text())
        self.assertFalse((self.config / STATE_FILE).exists())
        self.assertEqual(self.record()["status"], journal.APPLYING)

    def test_state_drift_before_the_state_write_stops_the_run(self):
        real = runner.MigrationContext.apply_data_writes

        def late(ctx, plan, originals):
            count = real(ctx, plan, originals)
            (self.config / STATE_FILE).write_text('{"version": 0, "applied": []}')
            return count

        with patch.object(runner.MigrationContext, "apply_data_writes", late), self.assertRaises(MigrationError):
            self.run_it()
        self.assertEqual((self.config / STATE_FILE).read_text(), '{"version": 0, "applied": []}')

    # ------------------------------------------------------------------ recovery

    def crash(self):
        with patch.object(runner, "write_state", side_effect=OSError("disk full")), self.assertRaises(MigrationError):
            self.run_it()

    def recover(self, data=None):
        return recovery.recover(
            self.config, data or self.data, self.migrations, backups_dir=runner.BACKUPS_DIR, state_file=STATE_FILE,
            reserved=RESERVED,
        )

    def test_recovery_does_not_overwrite_a_value_that_changed_after_its_check(self):
        self.crash()
        real = recovery._put_back
        calls = []

        def meddling(item, root):
            calls.append(item.relative)
            if len(calls) == 1:  # after every file was verified, someone writes a third value to the others
                for name in ("user-a/agents/nova.yaml", "user-a/old.txt", "user-a/added.txt"):
                    if name != item.relative:
                        (self.config / name).write_text("third value")
            return real(item, root)

        with patch.object(recovery, "_put_back", meddling), self.assertRaises(MigrationError):
            self.recover()
        survivors = [n for n in ("user-a/agents/nova.yaml", "user-a/old.txt", "user-a/added.txt") if n != calls[0]]
        for name in survivors:
            self.assertEqual((self.config / name).read_text(), "third value")
        self.assertEqual(self.record()["status"], journal.APPLYING)

    def test_put_back_checks_again_right_before_its_own_write(self):
        self.crash()
        real_write = recovery.write_bytes
        target = self.config / "user-a" / "old.txt"

        def write(path, data, mode=None, guard=None):
            if path == target:
                target.write_text("third value")  # lands between the check and the write
            return real_write(path, data, mode, guard=guard)

        with patch.object(recovery, "write_bytes", write):
            with self.assertRaises(MigrationError):
                self.recover()
        self.assertEqual(target.read_text(), "third value")

    def test_recovery_with_a_missing_data_folder(self):
        config_only = [make(1, lambda ctx: ctx.write_text(ctx.config_dir / "order.txt", "m1") or {})]
        missing = self.base / "no-data"
        self.migrations = config_only
        with patch.object(runner, "write_state", side_effect=OSError("disk full")), self.assertRaises(MigrationError):
            run_pending(self.config, missing, migrations=config_only, validate=lambda c, d: [])
        done = self.recover(missing)
        self.assertEqual(done.removed.count("order.txt"), 1)
        self.assertFalse(missing.exists())
        self.assertEqual(self.record()["status"], journal.ROLLED_BACK)

    # ------------------------------------------------------------------ a preparing journal is validated before deletion

    def prepare(self):
        with patch.object(journal, "fsync_tree", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            self.run_it()
        return self.runs()[0]

    def rewrite(self, folder, **changes):
        path = folder / journal.JOURNAL_DIR / journal.JOURNAL_FILE
        record = json.loads(path.read_text())
        for key, value in changes.items():
            if value is KeyError:
                record.pop(key)
            else:
                record[key] = value
        path.write_text(json.dumps(record))

    def test_a_malformed_preparing_journal_is_kept_and_refused(self):
        for changes in (
            {"format": 1}, {"backup": "pre-v0-other"}, {"from_version": "0"}, {"migrations": ["9999_unknown"]},
            {"to_version": 7}, {"config": {}}, {"state": {}}, {"started_at": KeyError},
        ):
            with self.subTest(changes=changes):
                folder = self.prepare()
                self.rewrite(folder, **changes)
                before = snapshot(self.config)
                with self.assertRaises(MigrationError):
                    self.run_it()
                self.assertTrue(folder.exists())
                self.assertEqual(snapshot(self.config), before)
                import shutil
                shutil.rmtree(folder)

    def test_a_preparing_run_with_a_link_in_its_journal_is_kept_and_refused(self):
        folder = self.prepare()
        os.symlink("/", folder / journal.JOURNAL_DIR / "x")
        with self.assertRaises(MigrationError):
            self.recover()
        self.assertTrue(folder.exists())

    def test_a_valid_preparing_journal_is_still_removed(self):
        folder = self.prepare()
        self.assertEqual(self.recover().status, journal.PREPARING)
        self.assertFalse(folder.exists())

    # ------------------------------------------------------------------ entries that change nothing

    def test_a_data_file_rewritten_with_the_same_text_does_not_break_recovery(self):
        def apply(ctx):
            ctx.write_text(self.other, self.other.read_text())
            ctx.write_text(ctx.config_dir / "order.txt", "m1")
            return {}
        self.migrations = [make(1, apply)]
        self.crash()
        self.assertEqual(self.recover().status, journal.APPLYING)


if __name__ == "__main__":
    unittest.main()
