import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.admin import users
from src.migrations.registry import Migration
from src.migrations.runner import BACKUPS_DIR
from src.migrations.state import read_state
from tests.migrations.test_runner import add_marker, no_problems


def migrations():
    return [Migration(1, "0001_test", "adds a marker", add_marker("m1"))]


class MigrateCliTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.config, self.data = Path(tmp.name) / "config", Path(tmp.name) / "data"
        (self.config / "user-a").mkdir(parents=True)
        (self.config / "user-a" / "user.yaml").write_text("id: user-a\n")
        self.data.mkdir()
        patches = [patch("src.migrations.runner.discover", migrations),
                   patch("src.migrations.runner.validate_config", no_problems)]
        for item in patches:
            item.start()
            self.addCleanup(item.stop)

    def call(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = users.main(["migrate", *args, "--config-dir", str(self.config), "--data-dir", str(self.data)])
        return code, out.getvalue(), err.getvalue()

    def test_status_lists_pending(self):
        code, out, _ = self.call("status")
        self.assertEqual(code, 0)
        self.assertIn("state version: 0 (latest known: 1)", out)
        self.assertIn("pending: 0001_test - adds a marker", out)

    def test_dry_run_writes_nothing_then_run_applies(self):
        code, out, _ = self.call("run", "--dry-run")
        self.assertEqual(code, 0)
        self.assertIn("dry run: would apply: 0001_test", out)
        self.assertEqual(sorted(p.name for p in self.config.iterdir()), ["user-a"])
        code, out, _ = self.call("run")
        self.assertEqual(code, 0)
        self.assertEqual(read_state(self.config).version, 1)
        self.assertTrue((self.config / BACKUPS_DIR).is_dir())
        self.assertIn("nothing pending", self.call("status")[1])

    def test_newer_state_is_an_error(self):
        self.call("run")
        with patch("src.migrations.runner.discover", lambda: []):
            code, _, err = self.call("run")
            self.assertEqual(code, 1)
            self.assertIn("newer RECALL", err)
            self.assertEqual(self.call("status")[0], 1)

    def test_status_reports_an_unfinished_run_even_when_the_state_is_written(self):
        from src.migrations import journal

        with patch.object(journal.Transaction, "commit", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            self.call("run")
        self.assertEqual(read_state(self.config).version, 1)  # the state is already current: only the journal knows
        before = sorted(str(p) for p in self.config.rglob("*"))
        code, out, err = self.call("status")
        self.assertEqual(code, 1)
        self.assertIn("did not finish", err)
        self.assertIn("journal status: applying", err)
        self.assertIn("migrate run", err)
        self.assertEqual(sorted(str(p) for p in self.config.rglob("*")), before)  # read only
        self.assertEqual(len(journal.unfinished(self.config)), 1)
        self.assertEqual(self.call("run")[0], 0)  # the run recovers it
        self.assertEqual(self.call("status")[0], 0)

    def test_status_reports_unreadable_and_restoring_runs(self):
        from src.migrations import journal

        self.call("run")
        folder = journal.run_folders(self.config, BACKUPS_DIR)[-1]
        record = folder / journal.JOURNAL_DIR / journal.JOURNAL_FILE
        record.write_text("{not json")
        code, _, err = self.call("status")
        self.assertEqual(code, 1)
        self.assertIn("journal status: unreadable", err)
        for wanted in ("preparing", "restoring"):
            record.write_text(json.dumps({"status": wanted}))
            code, _, err = self.call("status")
            self.assertEqual(code, 1, wanted)
            self.assertIn(f"journal status: {wanted}", err)
        self.assertIn("migrate restore", err)


if __name__ == "__main__":
    unittest.main()
