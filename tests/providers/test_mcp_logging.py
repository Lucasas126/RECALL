from __future__ import annotations

import json
import logging
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.providers.mcp import McpError, McpManager
from src.utils import logger as app_logger
from tests.providers.test_mcp import _settings
from tests.support.fake_mcp_server import AUTH_CANARY, STDERR_CANARY

_FORBIDDEN = ("CANARY", "example.test", "/srv/example", "tokens.json", "mcp_fake", "Fake")


class McpLoggingTests(unittest.TestCase):
    """MCP server and sign-in output is discarded; only fixed events with vetted fields reach the JSONL log."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "data"
        self.logs = Path(self.tmp.name) / "logs"
        self.logs.mkdir()
        saved = logging.getLogger().level
        patcher = patch.object(app_logger, "LOGS_DIR", self.logs)
        patcher.start()
        self.addCleanup(patcher.stop)
        env = patch.dict(os.environ, {"RECALL_TEST_SHARED": "shared"})
        env.start()
        self.addCleanup(env.stop)
        app_logger.setup_logging("test", level=logging.INFO)
        self.addCleanup(self._reset, saved)
        self.manager = McpManager(_settings(), self.root)
        self.addCleanup(self.manager.close)

    @staticmethod
    def _reset(level: int) -> None:
        for handler in list(logging.getLogger().handlers):
            handler.close()
            logging.getLogger().removeHandler(handler)
        logging.getLogger().setLevel(level)

    def _connect(self, user_id: str) -> None:
        token = self.root / user_id / "mcp" / "fake" / "tokens.json"
        token.parent.mkdir(parents=True, exist_ok=True)
        token.write_text("{}", encoding="utf-8")

    def _records(self) -> list[dict]:
        for handler in logging.getLogger().handlers:
            handler.flush()
        return [json.loads(line) for line in (self.logs / "test.jsonl").read_text(encoding="utf-8").splitlines()]

    def _assert_clean(self) -> list[dict]:
        self.assertEqual(sorted(p.name for p in self.logs.iterdir()), ["test.jsonl"])
        text = (self.logs / "test.jsonl").read_text(encoding="utf-8")
        for needle in _FORBIDDEN:
            self.assertNotIn(needle, text)
        return [r for r in self._records() if r.get("component") == "mcp"]

    def test_stdio_stderr_is_discarded_and_start_is_logged_as_an_event(self) -> None:
        self._connect("user-one")
        (self.root / "user-one" / "mcp" / "fake" / "stderr.flag").write_text("", encoding="utf-8")
        self.assertTrue(self.manager.list_tools("user-one", "fake"))
        records = self._assert_clean()
        started = [r for r in records if r["event"] == "mcp.server.started"]
        self.assertEqual(len(started), 1)
        self.assertEqual(started[0]["user_id"], "user-one")
        self.assertGreaterEqual(started[0]["count"], 1)
        self.assertIn("duration_ms", started[0])
        self.assertNotIn(STDERR_CANARY, json.dumps(records))

    def test_failed_start_logs_a_category_and_no_message(self) -> None:
        manager = McpManager(_settings(args=[str(Path(self.tmp.name) / "missing_server.py")]), self.root)
        self.addCleanup(manager.close)
        self._connect("user-one")
        with self.assertRaises(McpError):
            manager.list_tools("user-one", "fake")
        records = self._assert_clean()
        failed = [r for r in records if r["event"] == "mcp.server.start_failed"]
        self.assertEqual(len(failed), 1)
        self.assertEqual(failed[0]["user_id"], "user-one")
        self.assertIn("error_type", failed[0])
        self.assertNotIn("missing_server", json.dumps(records))

    def test_sign_in_keeps_the_url_in_memory_and_writes_no_output(self) -> None:
        self.manager.start_auth("user-one", "fake")
        flow = self.manager._auth[("user-one", "fake")]
        self.assertEqual(flow.url, "https://example.test/consent?state=1")
        self.assertTrue(flow.finished.wait(30))
        self.assertTrue(self.manager.status("user-one", "fake")["connected"])
        records = self._assert_clean()
        done = [r for r in records if r["event"] == "mcp.auth.completed"]
        self.assertEqual(len(done), 1)
        self.assertEqual(done[0]["user_id"], "user-one")
        self.assertIn("duration_ms", done[0])
        self.assertNotIn(AUTH_CANARY, json.dumps(records))

    def test_sign_in_url_printed_on_stderr_is_still_found_and_not_persisted(self) -> None:
        folder = self.root / "user-one" / "mcp" / "fake"
        folder.mkdir(parents=True)
        (folder / "auth_url_on_stderr.flag").write_text("", encoding="utf-8")
        self.manager.start_auth("user-one", "fake")
        flow = self.manager._auth[("user-one", "fake")]
        self.assertEqual(flow.url, "https://example.test/consent?state=1")
        self.assertTrue(flow.finished.wait(30))
        records = self._assert_clean()
        self.assertNotIn(AUTH_CANARY, json.dumps(records))

    def test_failed_sign_in_logs_the_exit_code_only(self) -> None:
        folder = self.root / "user-one" / "mcp" / "fake"
        folder.mkdir(parents=True)
        (folder / "auth_fail.flag").write_text("", encoding="utf-8")
        self.manager.start_auth("user-one", "fake")
        flow = self.manager._auth[("user-one", "fake")]
        self.assertTrue(flow.finished.wait(30))
        self.assertFalse(self.manager.status("user-one", "fake")["connected"])
        records = self._assert_clean()
        failed = [r for r in records if r["event"] == "mcp.auth.failed"]
        self.assertEqual(len(failed), 1)
        self.assertEqual(failed[0]["user_id"], "user-one")
        self.assertEqual(failed[0]["error_code"], 3)

    def test_legacy_log_files_are_left_alone(self) -> None:
        legacy = self.logs / "mcp_fake_user-one.log"
        legacy.write_text("old", encoding="utf-8")
        self._connect("user-one")
        self.manager.list_tools("user-one", "fake")
        self.assertEqual(legacy.read_text(encoding="utf-8"), "old")
        self.assertEqual(sorted(p.name for p in self.logs.iterdir()), ["mcp_fake_user-one.log", "test.jsonl"])


if __name__ == "__main__":
    unittest.main()
