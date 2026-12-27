import contextlib
import io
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


if __name__ == "__main__":
    unittest.main()
