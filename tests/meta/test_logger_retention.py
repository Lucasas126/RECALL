import os
import tempfile
import time
import unittest
from pathlib import Path

from src.utils.logger import apply_retention

DAY = 86400


class RetentionTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        self.now = time.time()

    def make(self, name, size=10, age_days=0.0):
        path = self.dir / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"x" * size)
        stamp = self.now - age_days * DAY
        os.utime(path, (stamp, stamp))
        return path

    def names(self):
        return sorted(p.name for p in self.dir.iterdir())

    def test_old_rotated_removed_by_age(self):
        self.make("web.jsonl")
        self.make("web.2026-01-01.jsonl", age_days=20)
        self.make("web.2026-01-02.2.jsonl", age_days=15)
        self.make("web.2026-01-03.jsonl", age_days=3)
        removed = apply_retention(self.dir, 14, 10**9, now=self.now)
        self.assertEqual(sorted(p.name for p in removed), ["web.2026-01-01.jsonl", "web.2026-01-02.2.jsonl"])
        self.assertEqual(self.names(), ["web.2026-01-03.jsonl", "web.jsonl"])

    def test_total_size_removes_oldest_first(self):
        self.make("web.jsonl", size=100)
        self.make("web.2026-01-01.jsonl", size=100, age_days=3)
        self.make("web.2026-01-02.jsonl", size=100, age_days=2)
        self.make("web.2026-01-03.jsonl", size=100, age_days=1)
        apply_retention(self.dir, 14, 250, now=self.now)
        self.assertEqual(self.names(), ["web.2026-01-03.jsonl", "web.jsonl"])

    def test_live_file_never_deleted_even_when_over_cap(self):
        self.make("web.jsonl", size=1000, age_days=100)
        apply_retention(self.dir, 1, 10, now=self.now)
        self.assertEqual(self.names(), ["web.jsonl"])

    def test_legacy_folders_and_other_files_untouched(self):
        legacy = self.make("20250101_101010+0000_web/recall.log", size=500, age_days=300)
        self.make("20250101_101010+0000_web/sources.log", size=500, age_days=300)
        other = [
            self.make("notes.txt", age_days=300),
            self.make("web.2026-01-01.log", age_days=300),
            self.make("web.jsonl.bak", age_days=300),
            self.make("mcp_server_user-a.log", age_days=300),
            self.make("sub/web.2026-01-01.jsonl", age_days=300),
        ]
        self.make("web.2026-01-01.jsonl", size=500, age_days=300)
        apply_retention(self.dir, 14, 1, now=self.now)
        self.assertTrue(legacy.exists())
        self.assertTrue(legacy.parent.joinpath("sources.log").exists())
        for path in other:
            self.assertTrue(path.exists(), path)
        self.assertFalse((self.dir / "web.2026-01-01.jsonl").exists())

    def test_symlink_not_followed(self):
        target = self.make("keep.txt", age_days=300)
        link = self.dir / "web.2026-01-01.jsonl"
        link.symlink_to(target)
        apply_retention(self.dir, 1, 1, now=self.now)
        self.assertTrue(target.exists())
        self.assertTrue(link.is_symlink())

    def test_missing_folder_is_fine(self):
        self.assertEqual(apply_retention(self.dir / "nope", 14, 10), [])


if __name__ == "__main__":
    unittest.main()
