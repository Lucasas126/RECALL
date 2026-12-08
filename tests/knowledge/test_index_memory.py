from __future__ import annotations

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from src.core.index import _store_for, close_index, index_stats
from src.utils import memory


class MemoryHelpersTests(unittest.TestCase):
    def test_environment_setting_wins_over_the_default_cap(self) -> None:
        with patch.dict("os.environ", {"MALLOC_ARENA_MAX": "4"}):
            self.assertFalse(memory.limit_malloc_arenas())

    def test_describe_reports_rss_and_stores(self) -> None:
        text = memory.describe()
        self.assertIn("rss=", text)
        self.assertIn("index_stores=", text)

    def test_stats_count_open_clients(self) -> None:
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "index"
            store = _store_for(path, "memory")
            try:
                before = index_stats()
                self.assertFalse(store.is_open())
                with store.session():
                    pass
                self.assertTrue(store.is_open())
                self.assertEqual(index_stats()["open"], before["open"] + 1)
            finally:
                close_index(path)


if __name__ == "__main__":
    unittest.main()
