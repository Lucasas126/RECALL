"""Saved Git project shortcuts: user-scoped storage, identity, bounds, atomic and concurrent writes."""
from __future__ import annotations

import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from src.config.git_pins import MAX_PINS, GitPinsError, GitPinsFull, GitProjectPins

AGENT = "example_agent"


class GitProjectPinsTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        for user in ("user-a", "user-b"):
            (self.root / user).mkdir()
        self.store = GitProjectPins(self.root)
        self.path = self.root / "user-a" / "git-project-pins.json"

    def test_new_user_has_no_pins_and_no_file(self) -> None:
        self.assertEqual(self.store.list("user-a", AGENT), [])
        self.assertFalse(self.path.exists())

    def test_add_is_idempotent_and_keeps_order(self) -> None:
        self.assertTrue(self.store.add("user-a", AGENT, "atlas", "b"))
        self.assertTrue(self.store.add("user-a", AGENT, "atlas", "a"))
        self.assertFalse(self.store.add("user-a", AGENT, "atlas", "b"))
        self.assertEqual(self.store.list("user-a", AGENT), [("atlas", "b"), ("atlas", "a")])

    def test_identity_is_agent_backend_and_path(self) -> None:
        self.store.add("user-a", AGENT, "atlas", "p")
        self.store.add("user-a", AGENT, "other", "p")
        self.store.add("user-a", "second_agent", "atlas", "p")
        self.assertEqual(self.store.list("user-a", AGENT), [("atlas", "p"), ("other", "p")])
        self.assertEqual(self.store.list("user-a", "second_agent"), [("atlas", "p")])

    def test_the_working_folder_itself_is_a_valid_project(self) -> None:
        self.assertTrue(self.store.add("user-a", AGENT, "atlas", ""))
        self.assertEqual(self.store.list("user-a", AGENT), [("atlas", "")])

    def test_remove_is_idempotent(self) -> None:
        self.store.add("user-a", AGENT, "atlas", "p")
        self.assertTrue(self.store.remove("user-a", AGENT, "atlas", "p"))
        self.assertFalse(self.store.remove("user-a", AGENT, "atlas", "p"))
        self.assertFalse(self.store.remove("user-a", AGENT, "atlas", "missing"))
        self.assertEqual(self.store.list("user-a", AGENT), [])

    def test_removing_without_a_file_creates_none(self) -> None:
        self.assertFalse(self.store.remove("user-a", AGENT, "atlas", "p"))
        self.assertFalse(self.path.exists())

    def test_users_are_isolated_and_survive_new_instances(self) -> None:
        self.store.add("user-a", AGENT, "atlas", "p")
        reopened = GitProjectPins(self.root)
        self.assertEqual(reopened.list("user-a", AGENT), [("atlas", "p")])
        self.assertEqual(reopened.list("user-b", AGENT), [])
        self.assertFalse(reopened.remove("user-b", AGENT, "atlas", "p"))
        self.assertEqual(reopened.list("user-a", AGENT), [("atlas", "p")])

    def test_file_holds_only_the_identity(self) -> None:
        self.store.add("user-a", AGENT, "atlas", "p")
        text = self.path.read_text(encoding="utf-8").replace(" ", "").replace("\n", "")
        self.assertEqual(text, '{"pins":[{"agent":"example_agent","backend":"atlas","path":"p"}]}')

    def test_the_number_of_pins_is_bounded(self) -> None:
        for number in range(MAX_PINS):
            self.store.add("user-a", AGENT, "atlas", f"p{number}")
        with self.assertRaises(GitPinsFull):
            self.store.add("user-a", AGENT, "atlas", "one-more")
        self.assertFalse(self.store.add("user-a", AGENT, "atlas", "p0"))  # already saved: not a new entry
        self.assertEqual(len(self.store.list("user-a", AGENT)), MAX_PINS)
        self.store.remove("user-a", AGENT, "atlas", "p0")
        self.assertTrue(self.store.add("user-a", AGENT, "atlas", "one-more"))

    def test_invalid_identity_is_refused(self) -> None:
        bad = [
            ("../user-a", AGENT, "atlas", "p"), ("user-a", "bad agent", "atlas", "p"),
            ("user-a", AGENT, "Bad Name", "p"), ("user-a", AGENT, "atlas", "/abs"),
            ("user-a", AGENT, "atlas", "a\nb"), ("user-a", AGENT, "atlas", "x" * 4097),
            ("user-a", AGENT, "atlas", "../up"), ("user-a", AGENT, "atlas", "a//b"),
            ("user-a", AGENT, "atlas", "./a"), ("user-a", AGENT, "atlas", "a/"),
            ("user-a", AGENT, "atlas", "a\tb"), ("user-a", AGENT, "atlas", "a\x85b"), ("user-a", AGENT, "atlas", "a\u2028b"),
            ("user-a", AGENT, "", "p"),
        ]
        for args in bad:
            with self.subTest(args=args), self.assertRaises(ValueError):
                self.store.add(*args)
        self.assertFalse(self.path.exists())

    def test_unknown_user_directory_is_refused(self) -> None:
        with self.assertRaises(ValueError):
            self.store.list("not-configured", AGENT)

    def test_invalid_file_is_not_overwritten(self) -> None:
        for content in ('{bad', '{}', '{"pins": [{"agent": "a", "backend": "b"}]}', '{"pins": [], "x": 1}',
                        '{"pins": [{"agent": "a", "backend": "b", "path": "/abs"}]}'):
            with self.subTest(content=content):
                self.path.write_text(content, encoding="utf-8")
                with self.assertRaises(GitPinsError):
                    self.store.list("user-a", AGENT)
                with self.assertRaises(GitPinsError):
                    self.store.add("user-a", AGENT, "atlas", "p")
                with self.assertRaises(GitPinsError):
                    self.store.remove("user-a", AGENT, "atlas", "p")
                self.assertEqual(self.path.read_text(encoding="utf-8"), content)

    def test_failed_write_keeps_the_old_file_and_leaves_no_temporary(self) -> None:
        self.store.add("user-a", AGENT, "atlas", "old")
        with patch("src.utils.files.Path.replace", side_effect=PermissionError("denied")):
            with self.assertRaisesRegex(GitPinsError, "permissions"):
                self.store.add("user-a", AGENT, "atlas", "new")
        self.assertEqual(self.store.list("user-a", AGENT), [("atlas", "old")])
        self.assertEqual(sorted(p.name for p in self.path.parent.iterdir() if p.suffix != ".lock"),
                         ["git-project-pins.json"])

    def test_concurrent_adds_do_not_lose_pins(self) -> None:
        names = [f"p{number}" for number in range(20)]
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(lambda name: self.store.add("user-a", AGENT, "atlas", name), names))
        self.assertCountEqual([path for _, path in self.store.list("user-a", AGENT)], names)

    def test_other_files_are_never_rewritten(self) -> None:
        other = self.root / "user-a" / "preferences.json"
        other.write_text('{"language": "es"}', encoding="utf-8")
        self.store.add("user-a", AGENT, "atlas", "p")
        self.assertEqual(other.read_text(encoding="utf-8"), '{"language": "es"}')


if __name__ == "__main__":
    unittest.main()
