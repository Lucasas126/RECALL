import json
import logging
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from src.utils import logger as app_logger

SECRET = "sk-test-CANARY123"
USER_TEXT = "USER-CANARY-TEXT"


class _LoggerCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        self.saved = {name: logging.getLogger(name).level for name in app_logger.QUIET_LOGGERS}
        self.saved_root = logging.getLogger().level
        self.addCleanup(self._restore)
        patcher = mock.patch.object(app_logger, "LOGS_DIR", self.dir)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _restore(self):
        for name, level in self.saved.items():
            logging.getLogger(name).setLevel(level)
        for handler in list(logging.getLogger().handlers):
            handler.close()
            logging.getLogger().removeHandler(handler)
        logging.getLogger().setLevel(self.saved_root)

    def lines(self, name="test.jsonl"):
        for handler in logging.getLogger().handlers:
            handler.flush()
        return [json.loads(line) for line in (self.dir / name).read_text(encoding="utf-8").splitlines()]


class OneFilePerProcessTest(_LoggerCase):
    def test_single_file_no_duplicates(self):
        app_logger.setup_logging("test", level=logging.INFO)
        app_logger.get_logger("agent").info("llm request")
        app_logger.get_logger("sources").info("free text is not an event")
        logging.getLogger("other.lib").warning("third")
        self.assertEqual([p.name for p in self.dir.iterdir()], ["test.jsonl"])
        self.assertEqual([r["event"] for r in self.lines()], ["llm request", "log.info", "log.warning"])
        self.assertEqual([r["component"] for r in self.lines()], ["agent", "sources", "external"])

    def test_setup_twice_keeps_one_handler(self):
        app_logger.setup_logging("test", level=logging.INFO)
        app_logger.setup_logging("test", level=logging.INFO)
        app_logger.get_logger("agent").info("once")
        self.assertEqual(len(self.lines()), 1)

    def test_run_log_dir_is_logs_dir(self):
        self.assertEqual(app_logger.setup_logging("web", level=logging.INFO), self.dir)
        self.assertEqual(app_logger.run_log_dir(), self.dir)

    def test_debug_suppressed_at_info(self):
        app_logger.setup_logging("test", level=logging.INFO)
        app_logger.get_logger("agent").debug("llm response")
        app_logger.get_logger("agent").info("llm request")
        self.assertEqual([r["event"] for r in self.lines()], ["llm request"])

    def test_canary_files(self):
        app_logger.setup_logging("test", level=logging.DEBUG)
        log = app_logger.get_logger("agent")
        for emit in (log.debug, log.info, log.warning, log.error):
            emit("call %s %s", SECRET, USER_TEXT, extra={"user_id": "user-a"})
        try:
            raise ValueError(f"{SECRET} {USER_TEXT}")
        except ValueError:
            log.exception("failed %s", {"k": USER_TEXT})
        logging.getLogger("httpx").error("x %s", SECRET)
        self.lines()
        text = "".join(p.read_text(encoding="utf-8") for p in self.dir.iterdir())
        self.assertNotIn("CANARY", text)
        self.assertIn('"user_id":"user-a"', text)


class LevelSettingTest(_LoggerCase):
    def test_default_level_from_settings(self):
        with mock.patch.dict(os.environ, {}, clear=False), mock.patch.object(app_logger, "LOGGING", mock.Mock(
            level="WARNING", retention_days=14, max_total_mb=500, max_file_mb=50,
        )):
            os.environ.pop("RECALL_LOG_LEVEL", None)
            app_logger.setup_logging("test")
        self.assertEqual(logging.getLogger().level, logging.WARNING)

    def test_env_overrides_settings(self):
        with mock.patch.dict(os.environ, {"RECALL_LOG_LEVEL": "debug"}):
            app_logger.setup_logging("test")
        self.assertEqual(logging.getLogger().level, logging.DEBUG)

    def test_bad_env_level_fails(self):
        with mock.patch.dict(os.environ, {"RECALL_LOG_LEVEL": "loud"}):
            with self.assertRaises(ValueError):
                app_logger.setup_logging("test")


class RotationTest(_LoggerCase):
    def test_size_rotation(self):
        with mock.patch.object(app_logger, "LOGGING", mock.Mock(level="INFO", retention_days=14, max_total_mb=500, max_file_mb=1)):
            with mock.patch.object(app_logger, "_MB", 400):
                app_logger.setup_logging("test", level=logging.INFO)
                log = app_logger.get_logger("agent")
                for _ in range(20):
                    log.info("line %s", "x" * 50)
        names = sorted(p.name for p in self.dir.iterdir())
        self.assertGreater(len(names), 1, names)
        self.assertIn("test.jsonl", names)
        self.assertTrue(all(n == "test.jsonl" or n.startswith("test.") and n.endswith(".jsonl") for n in names), names)
        total = sum(len((self.dir / n).read_text().splitlines()) for n in names)
        self.assertEqual(total, 20)


if __name__ == "__main__":
    unittest.main()
