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
HELD_TASK = json.dumps({"id": "task-0001", "wake": {"state": "held"}}) + "\n"


def snapshot(root: Path) -> dict:
    """Every path under `root` (links not followed) with a content hash, or the link target."""
    result = {}
    for current, dirs, files in os.walk(root, followlinks=False):
        for name in dirs + files:
            path = Path(current) / name
            key = str(path.relative_to(root))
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
        (self.data / "user-a" / ".tasks" / "task-0001.json").write_text(HELD_TASK)
        (self.data / "user-a" / "nova").mkdir()
        self._user(self.outside / "user-x")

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
        self.assertIn("pending", (self.data / "user-a" / ".tasks" / "task-0001.json").read_text())

    def test_relative_link_inside_the_tree_is_allowed(self):
        (self.config / "user-a" / "prefs-link.json").symlink_to("preferences.json")
        self.assertEqual(len(self.run_it().applied), 3)
        self.assertTrue((self.config / "user-a" / "prefs-link.json").is_symlink())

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
        (self.outside / "tasks" / "task-0002.json").write_text(HELD_TASK)
        (tasks / "task-0001.json").unlink()
        tasks.rmdir()
        tasks.symlink_to(self.outside / "tasks")
        self.assert_refused(mention=".tasks")

    def test_linked_task_file_is_refused(self):
        record = self.data / "user-a" / ".tasks" / "task-0001.json"
        (self.outside / "task.json").write_text(HELD_TASK)
        record.unlink()
        record.symlink_to(self.outside / "task.json")
        self.assert_refused(mention="task-0001.json")

    def test_linked_agent_data_folder_is_refused(self):
        agent = self.data / "user-a" / "nova"
        agent.rmdir()
        agent.symlink_to(self.outside)
        self.assert_refused(mention="nova")

    def test_media_inside_agent_data_is_not_inspected(self):
        (self.data / "user-a" / "nova" / "media").mkdir()
        (self.data / "user-a" / "nova" / "media" / "shared").symlink_to(self.outside)
        self.assertEqual(len(self.run_it().applied), 3)


if __name__ == "__main__":
    unittest.main()
