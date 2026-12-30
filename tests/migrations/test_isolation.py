"""The runner must never write outside the trees it was given: links that leave them are refused before any write."""

import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path

from src.migrations import runner
from src.migrations.errors import MigrationError
from src.migrations.registry import discover
from src.migrations.runner import run_pending
from src.migrations.state import STATE_FILE

LEGACY_PREFS = json.dumps({"accent": "gold", "background_color": "#101010"}) + "\n"
LEGACY_AGENT = "id: nova\ndream:\n  enabled: false\n  daily_at: '22:00'\n"
HELD_TASK = json.dumps({"id": "a1b2c3d4e5f6", "status": "done", "created_at": "2026-01-01T10:00:00+00:00", "parent": {"agent_id": "nova", "chat_id": "c1"}, "child": {"agent_id": "nova", "chat_id": None}, "wake": {"state": "held"}}) + "\n"


def snapshot(root: Path) -> dict:
    """Every path under `root` (links not followed) with a content hash, or the link target."""
    result = {}
    skip = {".migrate.lock"}  # the runner may create its own lock file before it refuses
    for current, dirs, files in os.walk(root, followlinks=False):
        for name in dirs + files:
            path = Path(current) / name
            key = str(path.relative_to(root))
            if key in skip:
                continue
            if path.is_symlink():
                result[key] = "-> " + os.readlink(path)
            elif path.is_file():
                result[key] = hashlib.sha256(path.read_bytes()).hexdigest()
            else:
                result[key] = "dir"
    return result


class IsolationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.config = self.base / "config"
        self.data = self.base / "data"
        self.outside = self.base / "outside"  # a tree that is not ours: it must never change
        self._user(self.config / "user-a")
        (self.data / "user-a" / ".tasks").mkdir(parents=True)
        (self.data / "user-a" / ".tasks" / "a1b2c3d4e5f6.json").write_text(HELD_TASK)
        (self.data / "user-a" / "nova").mkdir()
        self._user(self.outside / "user-x")
        self.outside_before = snapshot(self.outside)

    @staticmethod
    def _user(folder: Path) -> None:
        (folder / "agents").mkdir(parents=True)
        (folder / "user.yaml").write_text("id: user-a\nagents: [nova]\n")
        (folder / "agents" / "nova.yaml").write_text(LEGACY_AGENT)
        (folder / "preferences.json").write_text(LEGACY_PREFS)

    def run_it(self, dry_run=False):
        return run_pending(self.config, self.data, migrations=discover(), validate=lambda c, d: [], dry_run=dry_run)

    def assert_refused(self, *, mention):
        for dry_run in (True, False):
            with self.subTest(dry_run=dry_run):
                before = (snapshot(self.config), snapshot(self.data), snapshot(self.outside))
                with self.assertRaises(MigrationError) as caught:
                    self.run_it(dry_run=dry_run)
                self.assertIn(mention, str(caught.exception))
                self.assertIn("Nothing was changed", str(caught.exception))
                self.assertEqual((snapshot(self.config), snapshot(self.data), snapshot(self.outside)), before)

    # ------------------------------------------------------------------ ordinary trees

    def test_ordinary_tree_migrates_and_dry_run_writes_nothing(self):
        before = (snapshot(self.config), snapshot(self.data))
        result = self.run_it(dry_run=True)
        self.assertEqual(len(result.applied), 3)
        self.assertEqual((snapshot(self.config), snapshot(self.data)), before)
        self.run_it()
        self.assertNotIn("gold", (self.config / "user-a" / "preferences.json").read_text())
        self.assertIn("pending", (self.data / "user-a" / ".tasks" / "a1b2c3d4e5f6.json").read_text())

    def test_root_folders_may_be_links(self):
        real = self.base / "real-config"
        self.config.rename(real)
        self.config.symlink_to(real)
        self.assertEqual(len(self.run_it().applied), 3)
        self.assertNotIn("gold", (real / "user-a" / "preferences.json").read_text())

    def test_nothing_pending_ignores_links(self):
        self.run_it()
        (self.config / "user-a" / "agents-link").symlink_to(self.outside / "user-x" / "agents")
        self.assertEqual(self.run_it().applied, [])

    # ------------------------------------------------------------------ config tree

    def test_absolute_link_to_a_user_folder_is_refused(self):
        (self.config / "user-a" / "user.yaml").unlink()
        os.replace(self.config / "user-a", self.base / "moved")
        (self.config / "user-a").symlink_to(self.outside / "user-x")
        self.assert_refused(mention="user-a")

    def test_absolute_link_to_an_agents_folder_is_refused(self):
        agents = self.config / "user-a" / "agents"
        (agents / "nova.yaml").unlink()
        agents.rmdir()
        agents.symlink_to(self.outside / "user-x" / "agents")
        self.assert_refused(mention="agents")

    def test_relative_alias_of_a_user_folder_is_refused(self):
        (self.config / "user-b").symlink_to("user-a")
        self.assert_refused(mention="user-b")

    def test_relative_alias_of_agents_folder_is_refused(self):
        (self.config / "user-a" / "agents-old").symlink_to("agents")
        self.assert_refused(mention="agents-old")

    def test_relative_link_to_a_migrated_file_is_refused(self):
        (self.config / "user-a" / "agents" / "sage.yaml").symlink_to("nova.yaml")
        self.assert_refused(mention="sage.yaml")

    def test_link_through_a_folder_link_is_refused(self):
        (self.config / "user-a" / "docs").mkdir()
        (self.config / "user-a" / "docs" / "note.txt").write_text("x")
        (self.config / "user-a" / "d2").symlink_to("docs")
        (self.config / "user-a" / "note-link.txt").symlink_to("d2/note.txt")
        self.assert_refused(mention="d2")

    def test_link_to_the_state_file_is_refused(self):
        (self.config / "user-a" / "note.txt").symlink_to("../" + STATE_FILE)
        (self.config / STATE_FILE).write_text('{"version": 0, "applied": []}\n')
        self.assert_refused(mention="note.txt")

    def test_link_into_backups_is_refused(self):
        (self.config / runner.BACKUPS_DIR).mkdir()
        (self.config / runner.BACKUPS_DIR / "x.txt").write_text("x")
        (self.config / "user-a" / "note.txt").symlink_to("../" + runner.BACKUPS_DIR + "/x.txt")
        self.assert_refused(mention="note.txt")

    def test_relative_link_to_a_plain_unmigrated_file_is_allowed(self):
        (self.config / "user-a" / "notes.txt").write_text("x")
        (self.config / "user-a" / "notes-link.txt").symlink_to("notes.txt")
        self.assertEqual(len(self.run_it().applied), 3)

    def test_link_to_a_file_is_refused(self):
        prefs = self.config / "user-a" / "preferences.json"
        prefs.unlink()
        prefs.symlink_to(self.outside / "user-x" / "preferences.json")
        self.assert_refused(mention="preferences.json")

    def test_link_to_an_agent_file_is_refused(self):
        agent = self.config / "user-a" / "agents" / "nova.yaml"
        agent.unlink()
        agent.symlink_to(self.outside / "user-x" / "agents" / "nova.yaml")
        self.assert_refused(mention="nova.yaml")

    def test_relative_link_leaving_the_tree_is_refused(self):
        (self.config / "user-a" / "agents" / "sage.yaml").symlink_to("../../../outside/user-x/agents/nova.yaml")
        self.assert_refused(mention="sage.yaml")

    def test_absolute_link_inside_the_tree_is_refused(self):
        (self.config / "user-a" / "prefs-link.json").symlink_to(self.config / "user-a" / "preferences.json")
        self.assert_refused(mention="prefs-link.json")

    def test_dangling_absolute_link_is_refused(self):
        (self.config / "user-a" / "gone.json").symlink_to(self.base / "does-not-exist.json")
        self.assert_refused(mention="gone.json")

    # ------------------------------------------------------------------ bookkeeping and recovery paths

    def test_linked_lock_file_is_refused(self):
        (self.config / runner.LOCK_FILE).symlink_to(self.outside / "lock")
        self.assert_refused(mention=runner.LOCK_FILE)
        self.assertFalse((self.outside / "lock").exists())

    def test_linked_state_file_is_refused(self):
        (self.config / STATE_FILE).symlink_to(self.outside / "state.json")
        self.assert_refused(mention=STATE_FILE)
        self.assertFalse((self.outside / "state.json").exists())

    def test_linked_state_file_is_refused_on_a_fresh_install_too(self):
        for path in sorted(self.config.rglob("*"), reverse=True):
            path.rmdir() if path.is_dir() else path.unlink()
        (self.config / STATE_FILE).symlink_to(self.outside / "state.json")
        with self.assertRaises(MigrationError):
            self.run_it()
        self.assertFalse((self.outside / "state.json").exists())

    def test_linked_backups_folder_is_refused(self):
        (self.config / runner.BACKUPS_DIR).symlink_to(self.outside)
        self.assert_refused(mention=runner.BACKUPS_DIR)

    def test_linked_old_backup_is_refused(self):
        (self.config / runner.BACKUPS_DIR).mkdir()
        (self.config / runner.BACKUPS_DIR / "pre-v0-20260101T000000").symlink_to(self.outside)
        self.assert_refused(mention="pre-v0-20260101T000000")

    def test_leftover_staging_link_is_refused(self):
        (self.config / f"{runner.STAGING_PREFIX}20260101T000000").symlink_to(self.outside)
        self.assert_refused(mention=runner.STAGING_PREFIX)

    # ------------------------------------------------------------------ data tree

    def test_linked_data_user_folder_is_refused(self):
        os.replace(self.data / "user-a", self.base / "moved-data")
        (self.data / "user-a").symlink_to(self.base / "moved-data")
        self.assert_refused(mention="user-a")

    def test_linked_tasks_folder_is_refused(self):
        tasks = self.data / "user-a" / ".tasks"
        (self.outside / "tasks").mkdir()
        (self.outside / "tasks" / "0f1e2d3c4b5a.json").write_text(HELD_TASK)
        (tasks / "a1b2c3d4e5f6.json").unlink()
        tasks.rmdir()
        tasks.symlink_to(self.outside / "tasks")
        self.assert_refused(mention=".tasks")

    def test_linked_task_file_is_refused(self):
        record = self.data / "user-a" / ".tasks" / "a1b2c3d4e5f6.json"
        (self.outside / "task.json").write_text(HELD_TASK)
        record.unlink()
        record.symlink_to(self.outside / "task.json")
        self.assert_refused(mention="a1b2c3d4e5f6.json")

    def test_linked_agent_data_folder_is_refused(self):
        agent = self.data / "user-a" / "nova"
        agent.rmdir()
        agent.symlink_to(self.outside)
        self.assert_refused(mention="nova")

    def test_non_user_data_entries_are_skipped_like_the_migration_does(self):
        (self.data / "not a user").mkdir()
        (self.data / "not a user" / ".tasks").symlink_to(self.outside)
        (self.data / "user-a" / ".tasks" / "notes.txt").symlink_to(self.outside)
        self.assertEqual(len(self.run_it().applied), 3)
        self.assertEqual(snapshot(self.outside), self.outside_before)

    def test_task_traversal_is_the_guarded_one(self):
        from src.migrations.isolation import task_files
        (self.data / "not a user" / ".tasks").mkdir(parents=True)
        (self.data / "not a user" / ".tasks" / "0f1e2d3c4b5a.json").write_text("{}")
        self.assertEqual([p.name for p in task_files(self.data)], ["a1b2c3d4e5f6.json"])

    def test_task_traversal_skips_files_that_are_not_task_records(self):
        folder = self.data / "user-a" / ".tasks"
        for name in (".state.json", "notes.json", "task-0001.json", "A1B2C3D4E5F6.json", "a1b2c3d4e5f.json",
                     "a1b2c3d4e5f6.run.lock", "a1b2c3d4e5f6.cmd.jsonl", "0f1e2d3c4b5a.json.bak-m0003"):
            (folder / name).write_text("{}")
        (folder / "123456789abc.json").write_text("{}")
        from src.migrations.isolation import task_files
        self.assertEqual([p.name for p in task_files(self.data)], ["123456789abc.json", "a1b2c3d4e5f6.json"])

    def test_link_is_refused_again_after_the_migrations_ran(self):
        # a link created while the staging copy was being migrated must still stop the real swap
        def validate(config_dir, data_dir):
            (self.config / "user-a" / "late.json").symlink_to(self.outside / "user-x" / "preferences.json")
            return []
        before = snapshot(self.outside)
        with self.assertRaises(MigrationError):
            run_pending(self.config, self.data, migrations=discover(), validate=validate)
        self.assertEqual(snapshot(self.outside), before)
        self.assertFalse((self.config / runner.BACKUPS_DIR).exists())

    def test_media_inside_agent_data_is_not_inspected(self):
        (self.data / "user-a" / "nova" / "media").mkdir()
        (self.data / "user-a" / "nova" / "media" / "shared").symlink_to(self.outside)
        self.assertEqual(len(self.run_it().applied), 3)


if __name__ == "__main__":
    unittest.main()


class PartialRestoreTests(unittest.TestCase):
    """No state and no user is a fresh install only when nothing recognizable is there; else fail closed."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.config = self.base / "config"
        self.data = self.base / "data"
        self.config.mkdir()
        self.data.mkdir()

    def run_it(self, dry_run=False):
        return run_pending(self.config, self.data, migrations=discover(), validate=lambda c, d: [], dry_run=dry_run)

    def assert_refused(self, *, create_config=True):
        if not create_config:
            self.config.rmdir()
        for dry_run in (True, False):
            with self.subTest(dry_run=dry_run):
                before = (snapshot(self.config), snapshot(self.data)) if self.config.exists() else None
                with self.assertRaises(MigrationError) as caught:
                    self.run_it(dry_run=dry_run)
                self.assertIn("partly restored", str(caught.exception))
                self.assertIn("Nothing was changed", str(caught.exception))
                self.assertFalse((self.config / STATE_FILE).exists())
                if before is None:
                    self.assertFalse(self.config.exists())
                else:
                    self.assertEqual((snapshot(self.config), snapshot(self.data)), before)

    def task(self):
        folder = self.data / "user-a" / ".tasks"
        folder.mkdir(parents=True)
        (folder / "a1b2c3d4e5f6.json").write_text(HELD_TASK)

    def test_task_records_without_config_are_refused(self):
        self.task()
        self.assert_refused()

    def test_task_records_with_a_missing_config_folder_are_refused(self):
        self.task()
        self.assert_refused(create_config=False)

    def test_agent_data_without_users_is_refused(self):
        (self.data / "user-a" / "nova").mkdir(parents=True)
        (self.data / "user-a" / "nova" / "notes.md").write_text("hello\n")
        self.assert_refused()

    def test_orphan_config_without_user_yaml_is_refused(self):
        (self.config / "user-a" / "agents").mkdir(parents=True)
        (self.config / "user-a" / "agents" / "nova.yaml").write_text(LEGACY_AGENT)
        self.assert_refused()

    def test_orphan_preferences_are_refused(self):
        (self.config / "user-a").mkdir()
        (self.config / "user-a" / "preferences.json").write_text(LEGACY_PREFS)
        self.assert_refused()

    def test_link_is_refused_before_discovery(self):
        outside = self.base / "outside"
        (outside / "user-x").mkdir(parents=True)
        (outside / "user-x" / "user.yaml").write_text("id: user-x\n")
        (self.config / "user-x").symlink_to(outside / "user-x")
        for dry_run in (True, False):
            with self.assertRaises(MigrationError) as caught:
                self.run_it(dry_run=dry_run)
            self.assertIn("symbolic link", str(caught.exception))
        self.assertFalse((self.config / STATE_FILE).exists())

    def test_observability_and_empty_folders_alone_are_a_fresh_install(self):
        (self.data / ".observability").mkdir()
        (self.data / ".observability" / "events.jsonl").write_text("{}\n")
        (self.data / "user-a" / "nova").mkdir(parents=True)
        (self.data / "user-a" / ".tasks").mkdir()
        (self.data / "user-a" / ".tasks" / ".state.json").write_text("{}")
        self.assertTrue(self.run_it(dry_run=True).fresh)
        self.assertTrue(self.run_it().fresh)
        self.assertTrue((self.config / STATE_FILE).exists())

    def test_empty_installation_is_fresh_with_or_without_folders(self):
        self.assertTrue(self.run_it(dry_run=True).fresh)
        self.config.rmdir()
        self.data.rmdir()
        self.assertTrue(self.run_it().fresh)
