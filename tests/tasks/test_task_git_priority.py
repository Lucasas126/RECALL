"""Which observed Git project is the primary one: edit, then explicit folder, then literal hint, then use."""
from __future__ import annotations

import unittest

from src.service import task_git


def entry(folder, count=1, backend="atlas", project=None, **signals):
    out = {"backend": backend, "folder": folder, "first_ts": "2026-01-01T00:00:00", "last_ts": "2026-01-01T00:00:00", "count": count,
           "git": {"state": "ok", "project": project or folder, "branch": "main", "worktree": None, "commit": "abc", "resolved_at": "t"}}
    out.update({f"{k}_ts": v for k, v in signals.items()})
    return out


def primary(*entries):
    return task_git.pick(list(entries))[0]["folder"]


class PriorityTests(unittest.TestCase):
    def test_old_records_keep_the_frequency_rule(self) -> None:
        self.assertEqual(primary(entry("a", 1), entry("b", 5)), "b")

    def test_an_edit_beats_a_busier_folder_and_later_reads(self) -> None:
        self.assertEqual(primary(entry("a", 1, edit="2026-01-01T00:00:01"), entry("b", 50, cwd="2026-01-01T00:00:09")), "a")

    def test_a_later_edit_in_another_project_switches(self) -> None:
        self.assertEqual(primary(entry("a", edit="2026-01-01T00:00:01"), entry("b", edit="2026-01-01T00:00:05")), "b")

    def test_the_last_command_place_wins_by_cwd_or_hint(self) -> None:
        self.assertEqual(primary(entry("a", 9), entry("b", 1, cwd="2026-01-01T00:00:01"), entry("c", 3, cwd="2026-01-01T00:00:02")), "c")
        self.assertEqual(primary(entry("a", 9, cwd="2026-01-01T00:00:02"), entry("b", 1, hint="2026-01-01T00:00:05")), "b")  # `cd b && ...` later
        self.assertEqual(primary(entry("a", 1, hint="2026-01-01T00:00:01"), entry("b", 9, cwd="2026-01-01T00:00:03")), "b")
        self.assertEqual(primary(entry("a", 9), entry("b", 1, hint="2026-01-01T00:00:01")), "b")

    def test_an_edit_still_beats_a_later_command_elsewhere(self) -> None:
        self.assertEqual(primary(entry("a", 1, edit="2026-01-01T00:00:01"), entry("b", 9, hint="2026-01-01T00:00:09", cwd="2026-01-01T00:00:08")), "a")

    def test_two_folders_of_one_project_count_as_one(self) -> None:
        got, others = task_git.pick([entry("p", 1, project="p", hint="2026-01-01T00:00:01"), entry("p/sub", 4, project="p", hint="2026-01-01T00:00:02")])
        self.assertIsNotNone(got)

    def test_a_signal_on_an_unresolved_or_refused_folder_is_ignored(self) -> None:
        refused = entry("a", edit="2026-01-01T00:00:09")
        refused["git"] = {"state": "protected", "resolved_at": "t"}
        pending = entry("c", edit="2026-01-01T00:00:08")
        del pending["git"]
        self.assertEqual(primary(refused, pending, entry("b", 1)), "b")

    def test_others_exclude_the_primary(self) -> None:
        got, others = task_git.pick([entry("a", 1, edit="2026-01-01T00:00:01"), entry("b", 7)])
        self.assertEqual((got["folder"], [o["folder"] for o in others]), ("a", ["b"]))


class RecordTests(unittest.TestCase):
    def test_signals_merge_into_the_entry_and_keep_the_latest(self) -> None:
        items: list[dict] = []
        task_git.record_folder(items, "atlas", "a", "t1", "t1", 1, {"edit": "t1"})
        task_git.record_folder(items, "atlas", "a", "t1", "t3", 1, {"edit": "t3", "cwd": "t2"})
        task_git.record_folder(items, "atlas", "a", "t1", "t2", 1, {"edit": "t2"})
        self.assertEqual((items[0]["edit_ts"], items[0]["cwd_ts"], items[0]["count"]), ("t3", "t2", 3))
        self.assertNotIn("hint_ts", items[0])

    def test_a_plain_record_has_the_old_shape(self) -> None:
        items: list[dict] = []
        task_git.record_folder(items, "atlas", "a", "t", "t")
        self.assertEqual(set(items[0]), {"backend", "folder", "first_ts", "last_ts", "count"})

    def test_leaders_change_only_when_a_signal_moves_folder(self) -> None:
        items: list[dict] = []
        task_git.record_folder(items, "atlas", "a", "t", "t", 1, {"edit": "t1"})
        before = task_git.leaders(items)
        task_git.record_folder(items, "atlas", "a", "t", "t", 1, {"edit": "t2"})
        self.assertEqual(task_git.leaders(items), before)
        task_git.record_folder(items, "atlas", "b", "t", "t", 1, {"edit": "t3"})
        self.assertNotEqual(task_git.leaders(items), before)

    def test_the_view_carries_the_revision(self) -> None:
        self.assertEqual(task_git.view([entry("a")], 3)["rev"], 3)
        self.assertEqual(task_git.resolved_view([entry("a")], 3)["rev"], 3)
        self.assertIsNone(task_git.view([], 3))


if __name__ == "__main__":
    unittest.main()
