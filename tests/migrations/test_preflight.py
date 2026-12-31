"""Permission preflight: unusable files are reported before anything is written (fictional trees only)."""

import os
import tempfile
import unittest
from pathlib import Path

from src.migrations import journal, runner
from src.migrations.errors import MigrationError
from src.migrations.runner import run_pending
from tests.migrations.test_runner import make, no_problems

def snapshot(root: Path) -> set:
    """Every path under `root` (names only: unreadable files cannot be hashed); the lock file may exist."""
    return {str(p.relative_to(root)) for p in root.rglob("*") if p.name != runner.LOCK_FILE}


ROOT = os.geteuid() == 0
RECORD = "0123456789ab.json"


@unittest.skipIf(ROOT, "permission bits do not apply to root")
class PreflightTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.config, self.data = Path(tmp.name) / "config", Path(tmp.name) / "data"
        (self.config / "user-a" / "agents").mkdir(parents=True)
        (self.config / "user-a" / "user.yaml").write_text("id: user-a\n")
        (self.config / "user-a" / "agents" / "nova.yaml").write_text("id: nova\n")
        (self.data / "user-a" / ".tasks").mkdir(parents=True)
        self.migrations = [make(1)]

    def lock(self, path: Path, mode: int = 0) -> None:
        path.chmod(mode)
        self.addCleanup(lambda: path.chmod(0o700 if path.is_dir() else 0o600))

    def run_it(self, **kw):
        return run_pending(self.config, self.data, migrations=self.migrations, validate=no_problems, **kw)

    def refused(self, **kw) -> str:
        before = snapshot(self.config)
        with self.assertRaises(MigrationError) as caught:
            self.run_it(**kw)
        self.assertEqual(snapshot(self.config), before)  # no lock file, staging, backup or state
        return str(caught.exception)

    def test_unreadable_file(self):
        leftover = self.config / "user-a" / "agents" / "nova.yaml.bak-x"
        leftover.write_text("secret: value\n")
        self.lock(leftover)
        text = self.refused()
        self.assertIn("config/user-a/agents/nova.yaml.bak-x", text)
        self.assertIn(f"chown -R {os.geteuid()}:{os.getegid()} {self.config}", text)
        self.assertIn("remove leftover files", text)
        self.assertNotIn("secret", text)
        self.assertFalse(any(n.startswith((".backups", ".migrating")) for n in snapshot(self.config)))

    def test_unreadable_folder_and_untraversable_folder(self):
        for name, mode in (("a", 0), ("b", 0o444)):
            folder = self.config / "user-a" / name
            folder.mkdir()
            self.lock(folder, mode)
        text = self.refused()
        self.assertIn("2 file(s)", text)
        self.assertIn("config/user-a/a", text)
        self.assertIn("config/user-a/b", text)

    def test_unwritable_task_record(self):
        record = self.data / "user-a" / ".tasks" / RECORD
        record.write_text("{}")
        self.lock(record, 0o444)
        text = self.refused()
        self.assertIn(f"data/user-a/.tasks/{RECORD}", text)
        self.assertIn(str(self.data), text)

    def test_unwritable_folders_a_run_writes_into(self):
        for folder, label in (
            (self.config / "user-a" / "agents", "config/user-a/agents"),
            (self.config / "user-a", "config/user-a"),
            (self.data / "user-a" / ".tasks", "data/user-a/.tasks"),
        ):
            with self.subTest(label):
                self.lock(folder, 0o555)
                self.assertIn(label, self.refused())
                folder.chmod(0o700)

    def test_unwritable_config_root_and_backups(self):
        backups = self.config / runner.BACKUPS_DIR
        backups.mkdir()
        self.lock(backups, 0o555)
        self.assertIn(f"config/{runner.BACKUPS_DIR}", self.refused())
        backups.chmod(0o700)
        self.lock(self.config, 0o555)
        self.assertIn("config/.", self.refused())

    def test_other_task_folder_files_are_not_checked(self):
        stray = self.data / "user-a" / ".tasks" / "stray.txt"
        stray.write_text("x")
        self.lock(stray)
        self.assertTrue(self.run_it().applied)

    def test_skip_rules(self):
        for name in (runner.BACKUPS_DIR, ".migrating-20260101T000000", journal.JOURNAL_DIR):
            folder = self.config / name
            folder.mkdir()
            (folder / "inside").write_text("x")
            self.lock(folder / "inside")
        self.assertTrue(self.run_it().applied)

    def test_dry_run_refuses_too(self):
        leftover = self.config / "user-a" / "x.bak"
        leftover.write_text("x")
        self.lock(leftover)
        self.assertIn("x.bak", self.refused(dry_run=True))

    def test_truncates_after_five(self):
        for number in range(8):
            leftover = self.config / "user-a" / f"f{number}.bak"
            leftover.write_text("x")
            self.lock(leftover)
        text = self.refused()
        self.assertIn("8 file(s)", text)
        self.assertIn("and 3 more", text)
        self.assertNotIn("f7.bak", text)

    def test_current_install_is_not_walked(self):
        self.run_it()
        leftover = self.config / "user-a" / "late.bak"
        leftover.write_text("x")
        self.lock(leftover)
        self.assertFalse(self.run_it().applied)
