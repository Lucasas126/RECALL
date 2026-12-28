"""Observed task folders resolved to Git projects, off the hot path, with the viewer's checks."""
from __future__ import annotations

import unittest

from src.service import task_git
from src.service.files import FileError
from tests.files.test_git_projects import GIT, DiscoveryTests, git


class FakeProtected:
    def reason(self, path, cwd=".", *, write=False):
        return "secret" if "secret" in str(path) else None


@unittest.skipUnless(GIT, "git is not installed")
class ResolveTests(DiscoveryTests):
    def resolve(self, folder: str = "proj", previous: dict | None = None) -> dict:
        return task_git.resolve_folder(self.panel, "atlas", folder, "t", previous)

    def test_a_project_root_and_a_folder_inside_it(self) -> None:
        repo = self.repo()
        (repo / "sub").mkdir()
        sha = git(repo, "rev-parse", "HEAD")
        for folder in ("proj", "proj/sub"):
            got = self.resolve(folder)
            self.assertEqual((got["state"], got["project"], got["branch"], got["commit"]), ("ok", "proj", "main", sha))

    def test_the_first_observed_commit_is_kept(self) -> None:
        repo = self.repo()
        first = self.resolve()
        (repo / "b.txt").write_text("b", encoding="utf-8")
        git(repo, "add", ".")
        git(repo, "commit", "-q", "-m", "second")
        again = self.resolve(previous=first)
        self.assertEqual(again["commit"], first["commit"])
        self.assertNotEqual(git(repo, "rev-parse", "HEAD"), again["commit"])

    def test_a_linked_worktree_is_named(self) -> None:
        repo = self.repo()
        git(repo, "worktree", "add", "-q", "-b", "feat/example", str(self.work / "wt"))
        got = self.resolve("wt")
        self.assertEqual((got["state"], got["branch"], got["worktree"]), ("ok", "feat/example", "wt"))

    def test_not_a_repository(self) -> None:
        (self.work / "plain").mkdir()
        self.assertEqual(self.resolve("plain")["state"], "not_git")

    def test_missing_folder_is_not_git_without_details(self) -> None:
        got = self.resolve("gone")
        self.assertEqual(set(got), {"state", "resolved_at"})

    def test_a_protected_folder_is_marked_and_names_nothing(self) -> None:
        self.session.rules = FakeProtected()
        self.repo("secret-proj")
        got = self.resolve("secret-proj")
        self.assertEqual(got, {"state": "protected", "resolved_at": "t"})

    def test_a_revoked_grant_is_no_access(self) -> None:
        self.repo()
        self.panel.grants.drop_session("sid")
        got = self.resolve()
        self.assertEqual(got, {"state": "no_access", "resolved_at": "t"})

    def test_pending_resolves_only_what_is_not_cached(self) -> None:
        self.repo()
        items = [{"backend": "atlas", "folder": "proj", "first_ts": "t", "last_ts": "t", "count": 1},
                 {"backend": "atlas", "folder": "proj", "git": {"state": "not_git"}, "first_ts": "t", "last_ts": "t", "count": 1}]
        self.assertEqual([i for i, _ in task_git.resolve_pending(self.panel, items, "t")], [0])
        self.assertEqual(len(task_git.resolve_pending(self.panel, items, "t", refresh=True)), 2)


class ViewTests(unittest.TestCase):
    def entry(self, folder, count, state="ok", **git):
        return {"backend": "atlas", "folder": folder, "first_ts": "t", "last_ts": "t", "count": count,
                "git": {"state": state, "project": folder, "branch": "main", "worktree": None,
                        "commit": "0123456789abcdef", **git}}

    def test_nothing_observed_has_no_git(self) -> None:
        self.assertIsNone(task_git.view([]))

    def test_primary_is_the_most_used_and_the_rest_are_extra(self) -> None:
        out = task_git.view([self.entry("a", 2), self.entry("b", 9), self.entry("c", 1, state="not_git")])
        self.assertEqual((out["project"], out["commit_short"], out["origin"], out["state"]), ("b", "01234567", "origin" and "observed", "ok"))
        self.assertEqual(out["extra_folders"], [{"backend": "atlas", "project": "a"}])

    def test_unresolved_or_refused_states(self) -> None:
        raw = {"backend": "atlas", "folder": "x", "first_ts": "t", "last_ts": "t", "count": 1}
        self.assertEqual(task_git.view([raw])["state"], "pending")
        self.assertEqual(task_git.view([{**raw, "git": {"state": "protected"}}]), {
            "state": "protected", "origin": "observed", "backend": "atlas", "extra_folders": []})
        self.assertNotIn("folder", task_git.view([{**raw, "git": {"state": "protected"}}]))

    def test_two_folders_of_one_project_are_not_extra(self) -> None:
        out = task_git.view([self.entry("a", 3), self.entry("a", 1)])
        self.assertEqual(out["extra_folders"], [])


if __name__ == "__main__":
    unittest.main()
