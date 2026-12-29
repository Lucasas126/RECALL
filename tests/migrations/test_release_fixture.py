"""Upgrade test: a tree written by the RECALL 0.14.0 writers is stamped by the migrations without changing a byte."""

import shutil
import tempfile
import unittest
from pathlib import Path

from src.migrations.registry import discover
from src.migrations.runner import run_pending
from src.migrations.state import read_state
from src.migrations.validate import validate_config

FIXTURE = Path(__file__).parent / "fixtures" / "v0_14"


def _files(root: Path) -> dict[str, bytes]:
    return {str(p.relative_to(root)): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


class ReleaseFixtureTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.config, self.data = Path(tmp.name) / "config", Path(tmp.name) / "data"
        shutil.copytree(FIXTURE / "config", self.config)
        shutil.copytree(FIXTURE / "data", self.data)
        (self.data / ".observability").mkdir()  # 0.14.0 keeps its metrics store here; any bytes stand in for it
        (self.data / ".observability" / "obs.sqlite3").write_bytes(b"placeholder")
        self.before_config, self.before_data = _files(self.config), _files(self.data)

    def test_dry_run_writes_nothing(self):
        result = run_pending(self.config, self.data, dry_run=True)
        self.assertEqual([item["id"] for item in result.applied], [m.id for m in discover()])
        self.assertEqual((_files(self.config), _files(self.data)), (self.before_config, self.before_data))

    def test_apply_stamps_without_changing_a_value(self):
        result = run_pending(self.config, self.data)
        self.assertEqual((result.from_version, result.fresh, result.data_files), (0, False, 0))
        self.assertEqual(read_state(self.config).version, len(discover()))
        self.assertEqual(validate_config(self.config, self.data), [])
        after = _files(self.config)
        for name, content in self.before_config.items():
            self.assertEqual(after[name], content, name)
        self.assertEqual(_files(self.data), self.before_data)  # task record, observability store: untouched

    def test_second_run_has_nothing_pending(self):
        run_pending(self.config, self.data)
        again = run_pending(self.config, self.data)
        self.assertEqual(again.applied, [])
        self.assertEqual(_files(self.data), self.before_data)


if __name__ == "__main__":
    unittest.main()
