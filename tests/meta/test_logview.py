import contextlib
import io
import json
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from src.utils import logview


def _rec(minutes_ago, level, event, **extra):
    ts = (datetime.now().astimezone() - timedelta(minutes=minutes_ago)).isoformat(timespec="milliseconds")
    return {"ts": ts, "level": level, "run": "web", "component": "agent", "event": event, **extra}


class LogviewTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        rows = [
            _rec(300, "INFO", "old", user_id="user-a"),
            _rec(10, "DEBUG", "debug_one"),
            _rec(9, "WARNING", "warn_one", user_id="user-a", duration_ms=5, args=[1, "<str len=3>"]),
            _rec(8, "ERROR", "err_one", user_id="user-b", exc={"type": "ValueError", "frames": ["src/x.py:1:f", "src/y.py:2:g"]}),
        ]
        (self.dir / "web.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\nnot json\n", encoding="utf-8")
        (self.dir / "web.2020-01-01.jsonl").write_text(json.dumps(_rec(9000, "INFO", "rotated")) + "\n", encoding="utf-8")
        (self.dir / "telegram.jsonl").write_text(json.dumps(_rec(1, "INFO", "other_run")) + "\n", encoding="utf-8")

    def run_cli(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(logview.main([*args, "--dir", str(self.dir)]), 0)
        return out.getvalue().splitlines()

    def test_all_runs_and_bad_lines_skipped(self):
        lines = self.run_cli()
        self.assertEqual(len(lines), 6)

    def test_run_filter_orders_rotated_first(self):
        lines = self.run_cli("web")
        self.assertEqual(len(lines), 5)
        self.assertIn("rotated", lines[0])

    def test_level_filter(self):
        lines = self.run_cli("web", "--level", "WARNING")
        self.assertEqual([line.split()[3] for line in lines], ["warn_one", "err_one"])

    def test_since_filter(self):
        lines = self.run_cli("web", "--since", "1h")
        self.assertEqual(len(lines), 3)

    def test_user_filter(self):
        lines = self.run_cli("web", "--user", "user-b")
        self.assertEqual(len(lines), 1)
        self.assertIn("err_one", lines[0])

    def test_format(self):
        line = self.run_cli("web", "--level", "WARNING", "--user", "user-a")[0]
        self.assertIn("agent warn_one", line)
        self.assertIn("user_id=user-a", line)
        self.assertIn("duration_ms=5", line)
        self.assertIn('args=[1,"<str len=3>"]', line)
        err = self.run_cli("web", "--level", "ERROR")[0]
        self.assertIn("exc=ValueError@src/y.py:2:g", err)

    def test_bad_since(self):
        with self.assertRaises(ValueError):
            logview.parse_since("soon")
        self.assertEqual(logview.parse_since("2h"), timedelta(hours=2))


if __name__ == "__main__":
    unittest.main()
