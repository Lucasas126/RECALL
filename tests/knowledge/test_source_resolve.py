from __future__ import annotations

import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from src.core.sources.base import Source


class ResolveTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.base = Path(directory.name).resolve()
        (self.base / "outside").mkdir()
        (self.base / "outside" / "secret.txt").write_text("x", encoding="utf-8")
        self.source = Source("test", self.base / "root", readable=True, writable=True, indexed=False)

    def test_a_plain_name_resolves_under_the_root(self) -> None:
        self.assertEqual(self.source.resolve("a.jsonl"), self.source.root.resolve() / "a.jsonl")

    def test_traversal_is_still_refused(self) -> None:
        for bad in ("..", "../outside/secret.txt", "sub/../../outside"):
            with self.assertRaises(ValueError, msg=bad):
                self.source.resolve(bad)

    @unittest.skipIf(os.name == "nt", "symlinks need privileges on Windows")
    def test_a_link_leaving_the_root_is_refused(self) -> None:
        (self.source.root / "link").symlink_to(self.base / "outside" / "secret.txt")
        with self.assertRaises(ValueError):
            self.source.resolve("link")
