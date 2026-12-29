"""Observed task folders resolved to Git projects, off the hot path, with the viewer's checks."""
from __future__ import annotations

import unittest
from unittest.mock import patch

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

    def test_a_transient_failure_is_raised_and_not_cached_as_no_access(self) -> None:
        self.repo()
        for status, code in ((504, None), (500, "git_failed")):
            error = FileError(status, "timed out", **({"code": code} if code else {}))
            with patch("src.service.git_projects.discover", side_effect=error):
                with self.assertRaises(FileError):
                    self.resolve()

    def test_pending_resolves_only_what_is_not_cached(self) -> None:
        self.repo()
        items = [{"backend": "atlas", "folder": "proj", "first_ts": "t", "last_ts": "t", "count": 1},
                 {"backend": "atlas", "folder": "proj", "git": {"state": "not_git"}, "first_ts": "t", "last_ts": "t", "count": 1}]
        self.assertEqual([i for i, _ in task_git.resolve_pending(self.panel, items, "t")], [0])
        self.assertEqual(len(task_git.resolve_pending(self.panel, items, "t", refresh=True)), 2)

    def entries(self, *folders):
        return [{"backend": "atlas", "folder": f, "first_ts": "t", "last_ts": "t", "count": 1} for f in folders]

    def answers(self, observed, **kw):
        return dict(task_git.resolve_pending(self.panel, observed, "t", **kw))

    def test_a_cached_answer_is_not_resolved_again_but_is_checked_without_git(self) -> None:
        self.repo()
        observed = self.entries("proj")
        observed[0]["git"] = self.answers(observed)[0]
        with patch("src.service.git_projects.discover", side_effect=AssertionError("git")):
            self.assertEqual(self.answers(observed), {})

    def test_a_revoked_grant_hides_a_cached_answer_and_is_not_stored(self) -> None:
        self.repo()
        observed = self.entries("proj")
        observed[0]["git"] = self.answers(observed)[0]
        self.panel.grants.drop_session("sid")
        self.assertEqual(self.answers(observed)[0]["state"], "no_access")
        self.assertEqual(observed[0]["git"]["state"], "ok")  # the record is not touched here
        self.assertEqual(set(self.answers(observed)[0]), {"state", "resolved_at"})

    def test_a_protected_rule_added_later_hides_cached_primary_and_extra(self) -> None:
        self.repo()
        self.repo("other")
        observed = self.entries("proj", "other")
        for index, git_ in self.answers(observed).items():
            observed[index]["git"] = git_
        self.session.rules = FakeProtected()
        self.assertEqual({i: g["state"] for i, g in self.answers(observed).items()}, {})
        self.repo("secret-proj")
        observed += self.entries("secret-proj")
        observed[2]["git"] = {"state": "ok", "project": "secret-proj", "branch": "main", "commit": "x"}
        self.assertEqual(self.answers(observed)[2]["state"], "protected")

    def test_a_cached_project_whose_gitdir_is_protected_is_hidden(self) -> None:
        self.repo()
        observed = self.entries("proj")
        observed[0]["git"] = self.answers(observed)[0]
        self.session.rules = FakeProtected()
        with patch("src.service.git_projects._guard", side_effect=FileError(403, "protected path", code="protected_path")):
            self.assertEqual(self.answers(observed)[0]["state"], "protected")

    def test_an_old_cached_refusal_is_asked_again(self) -> None:
        self.repo()
        observed = self.entries("proj")
        observed[0]["git"] = {"state": "no_access", "resolved_at": "old"}
        self.assertEqual(self.answers(observed)[0]["state"], "ok")

    def test_the_first_observed_sha_is_kept_on_refresh(self) -> None:
        repo = self.repo()
        observed = self.entries("proj")
        observed[0]["git"] = self.answers(observed)[0]
        first = observed[0]["git"]["commit"]
        (repo / "b.txt").write_text("b", encoding="utf-8")
        git(repo, "add", ".")
        git(repo, "commit", "-q", "-m", "second")
        self.assertEqual(self.answers(observed, refresh=True)[0]["commit"], first)


class ViewTests(unittest.TestCase):
    def entry(self, folder, count, state="ok", **git):
        return {"backend": "atlas", "folder": folder, "first_ts": "t", "last_ts": "t", "count": count,
                "git": {"state": state, "project": folder, "branch": "main", "worktree": None,
                        "commit": "0123456789abcdef", **git}}

    def test_nothing_observed_has_no_git(self) -> None:
        self.assertIsNone(task_git.resolved_view([]))
        self.assertIsNone(task_git.view([]))

    def test_primary_is_the_most_used_and_the_rest_are_extra(self) -> None:
        out = task_git.resolved_view([self.entry("a", 2), self.entry("b", 9), self.entry("c", 1, state="not_git")])
        self.assertEqual((out["project"], out["commit_short"], out["origin"], out["state"]), ("b", "01234567", "origin" and "observed", "ok"))
        self.assertEqual(out["extra_folders"], [{"backend": "atlas", "project": "a"}])

    def test_unresolved_or_refused_states(self) -> None:
        raw = {"backend": "atlas", "folder": "x", "first_ts": "t", "last_ts": "t", "count": 1}
        self.assertEqual(task_git.resolved_view([raw])["state"], "pending")
        self.assertEqual(task_git.resolved_view([raw])["pending"], True)
        self.assertEqual(task_git.resolved_view([{**raw, "git": {"state": "protected"}}]), {
            "state": "protected", "origin": "observed", "backend": "atlas", "extra_folders": [], "pending": False, "folders": 1, "rev": 0})
        self.assertNotIn("folder", task_git.resolved_view([{**raw, "git": {"state": "protected"}}]))

    def raw(self, folder="new"):
        return {"backend": "atlas", "folder": folder, "first_ts": "t", "last_ts": "t", "count": 1}

    def test_a_new_folder_after_a_refused_one_is_pending_not_refused(self) -> None:
        for refused in ("not_git", "protected", "no_access"):
            out = task_git.resolved_view([{**self.raw("old"), "git": {"state": refused}}, self.raw()])
            self.assertEqual((out["state"], out["pending"], out["folders"]), ("pending", True, 2), refused)

    def test_a_new_folder_next_to_a_project_keeps_it_and_flags_pending(self) -> None:
        out = task_git.resolved_view([self.entry("a", 3), self.raw()])
        self.assertEqual((out["state"], out["project"], out["pending"], out["folders"]), ("ok", "a", True, 2))

    def test_everything_resolved_is_not_pending(self) -> None:
        out = task_git.resolved_view([self.entry("a", 3)])
        self.assertEqual((out["pending"], out["folders"]), (False, 1))
        out = task_git.resolved_view([{**self.raw("old"), "git": {"state": "not_git"}}])
        self.assertEqual((out["state"], out["pending"]), ("not_git", False))

    def test_the_view_names_no_folder_of_a_refused_or_pending_entry(self) -> None:
        out = task_git.resolved_view([{**self.raw("secret-dir"), "git": {"state": "protected"}}, self.raw("other-dir")])
        self.assertNotIn("secret-dir", repr(out))
        self.assertNotIn("other-dir", repr(out))

    def test_two_folders_of_one_project_are_not_extra(self) -> None:
        out = task_git.resolved_view([self.entry("a", 3), self.entry("a", 1)])
        self.assertEqual(out["extra_folders"], [])

    def test_the_ordinary_view_is_a_hint_without_names_or_metadata(self) -> None:
        raw = [self.entry("secret-a", 3), self.entry("secret-b", 1, state="protected")]
        self.assertEqual(task_git.view(raw), {"state": "pending", "origin": "observed", "extra_folders": [],
                                              "pending": True, "folders": 2, "rev": 0})
        for word in ("secret", "atlas", "main", "0123"):
            self.assertNotIn(word, repr(task_git.view(raw)))


if __name__ == "__main__":
    unittest.main()
