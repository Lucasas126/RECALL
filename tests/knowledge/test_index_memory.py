from __future__ import annotations

import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from src.core import index as index_module
from src.core.index import _store_for, close_index, index_stats
from src.utils import memory


class IdleReleaseTests(unittest.TestCase):
    def test_idle_store_gives_back_its_client_and_reopens_on_use(self) -> None:
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "index"
            store = _store_for(path, "memory")
            try:
                with store.session():
                    pass
                self.assertTrue(store.is_open())
                opened = index_stats()["open"]
                self.assertGreaterEqual(opened, 1)
                self.assertFalse(store.release_if_idle(3600))  # recently used
                self.assertTrue(store.is_open())
                store.last_used = time.monotonic() - 10
                self.assertTrue(store.release_if_idle(5))
                self.assertFalse(store.is_open())
                self.assertEqual(index_stats()["open"], opened - 1)
                with store.session():  # next use reopens it
                    self.assertTrue(store.is_open())
            finally:
                close_index(path)

    def test_store_in_use_is_not_released(self) -> None:
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "index"
            store = _store_for(path, "memory")
            try:
                with store.session():
                    store.last_used = time.monotonic() - 10_000
                    self.assertFalse(store.release_if_idle(5))
                    self.assertTrue(store.is_open())
            finally:
                close_index(path)


class MemoryHelpersTests(unittest.TestCase):
    def test_environment_setting_wins_over_the_default_cap(self) -> None:
        with patch.dict("os.environ", {"MALLOC_ARENA_MAX": "4"}):
            self.assertFalse(memory.limit_malloc_arenas())

    def test_describe_reports_rss_and_stores(self) -> None:
        text = memory.describe()
        self.assertIn("rss=", text)
        self.assertIn("index_stores=", text)
        self.assertGreater(index_module.INDEX_IDLE_RELEASE_SECONDS, 0)


if __name__ == "__main__":
    unittest.main()
