import logging
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from src.utils import logger as app_logger


class QuietThirdPartyLoggersTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.saved = {name: logging.getLogger(name).level for name in app_logger.QUIET_LOGGERS}
        self.addCleanup(self._restore)

    def _restore(self):
        for name, level in self.saved.items():
            logging.getLogger(name).setLevel(level)
        for handler in logging.getLogger().handlers:
            handler.close()
        logging.getLogger().handlers.clear()

    def _setup(self, level):
        with mock.patch.object(app_logger, "LOGS_DIR", Path(self.tmp.name)):
            return app_logger.setup_logging("test", level=level)

    def test_url_logging_libraries_stay_at_warning(self):
        run_dir = self._setup(logging.DEBUG)
        for name in app_logger.QUIET_LOGGERS:
            self.assertEqual(logging.getLogger(name).level, logging.WARNING, name)
        logging.getLogger("httpx").info("HTTP Request: POST https://api.example.org/bot123:SECRET/getUpdates")
        logging.getLogger("telegram.ext.ExtBot").debug("Set Bot API URL: https://api.example.org/bot123:SECRET")
        logging.getLogger("httpx").warning("kept warning")  # free text becomes a generic event
        for handler in logging.getLogger().handlers:
            handler.flush()
        text = (run_dir / "test.jsonl").read_text(encoding="utf-8")
        self.assertNotIn("SECRET", text)
        self.assertIn('"component":"httpx","event":"log.warning"', text)
        self.assertNotIn("kept warning", text)

    def test_higher_app_level_is_not_lowered(self):
        self._setup(logging.ERROR)
        self.assertEqual(logging.getLogger("httpx").level, logging.ERROR)


if __name__ == "__main__":
    unittest.main()
