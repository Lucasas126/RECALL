"""Branch-scoped history, commit and patch reads over HTTP against real Git."""
from __future__ import annotations

import unittest
from unittest.mock import Mock

from tests.files.test_file_panel_api import AGENT, PanelFixture
from tests.files.test_git_projects import GIT, Session, git


@unittest.skipUnless(GIT, "git is not installed")
class BranchHistoryApiTests(PanelFixture):
    def setUp(self):
        super().setUp()
        self.repo = self.tmp / "project"
        self.repo.mkdir()
        git(self.repo, "init", "-q", "-b", "main")
        self.session = Session(self.tmp, self.tmp / "audit.jsonl")
        self.sessions["user-a"] = {"atlas": self.session}
        self.client.post("/api/files/grant", params={"agent": AGENT}, json={"backend": "atlas"})

    def commit(self, file, text):
        (self.repo / file).write_text(text)
        git(self.repo, "add", "--", file)
        git(self.repo, "commit", "-qm", text.strip())
        return git(self.repo, "rev-parse", "HEAD")

    def read(self, endpoint, *, tag=None, **query):
        if endpoint == "diff":
            query = {"kind": "commit", "file": "topic.txt", **query}
        return self.client.get(f"/api/files/git/{endpoint}",
                               params={"agent": AGENT, "root": "backend:atlas", "path": "project", **query},
                               headers={"If-None-Match": tag} if tag else {})

    def expect(self, endpoint, status=200, code=None, **query):
        response = self.read(endpoint, **query)
        self.assertEqual(response.status_code, status, response.text)
        body = response.json()
        if code:
            self.assertEqual(body.get("code") or body.get("error"), code)
        return body

    def test_unrelated_branch_paging_and_classified_rename_leave_checkout_untouched(self):
        main = self.commit("main.txt", "main\n")
        branch = "topic/caf\u00e9"
        git(self.repo, "switch", "-q", "--orphan", branch)
        first = self.commit("old.txt", "topic\n")
        git(self.repo, "mv", "old.txt", "topic.txt")
        git(self.repo, "commit", "-qm", "rename")
        tip = git(self.repo, "rev-parse", "HEAD")
        git(self.repo, "switch", "-q", "main")
        page = self.expect("history", history_branch=branch, count="1")
        self.assertEqual((page["tip"], page["history_tip"], page["history_branch"]), (tip, tip, branch))
        self.assertEqual([row["commit"] for row in page["commits"]], [tip])
        git(self.repo, "switch", "-q", branch)
        later = self.commit("topic.txt", "later\n")
        git(self.repo, "switch", "-q", "main")
        (self.repo / "main.txt").write_text("staged\n")
        git(self.repo, "add", "main.txt")
        (self.repo / "main.txt").write_text("unstaged\n")
        index = (self.repo / ".git/index").read_bytes()
        refs = git(self.repo, "show-ref")
        page = self.expect("history", history_branch=branch, tip=tip, skip=str(page["next_skip"]), count="1")
        self.assertEqual([row["commit"] for row in page["commits"]], [first])
        for endpoint in ("commit", "diff"):
            query = {"history_branch": branch, "history_tip": tip}
            parsed = self.expect(endpoint, commit=tip, **query)
            self.assertEqual((parsed["history_branch"], parsed["history_tip"], parsed["head"]),
                             (branch, tip, {"commit": main, "detached": False}))
            self.expect(endpoint, 404, "commit_not_found", commit=later, **query)
            self.expect(endpoint, 404, "commit_not_found", commit=main, **query)
        self.assertEqual((parsed["change"], parsed["old_path"]), ("R", "old.txt"))
        self.assertEqual(git(self.repo, "symbolic-ref", "HEAD"), "refs/heads/main")
        self.assertEqual(git(self.repo, "show-ref"), refs)
        self.assertEqual((self.repo / ".git/index").read_bytes(), index)
        self.assertEqual((self.repo / "main.txt").read_text(), "unstaged\n")
        self.assertFalse((self.repo / "topic.txt").exists())
        self.session.rules = Mock(reason=lambda path, cwd=".": "protected" if path.endswith("/old.txt") else None)
        self.assertTrue(self.expect("commit", commit=tip, **query)["partial"])
        self.expect("diff", 400, "file_diff_unsupported", commit=tip, **query)

    def test_conditional_scope_deleted_stale_and_revoked(self):
        first = self.commit("topic.txt", "first\n")
        tip = self.commit("topic.txt", "next\n")
        for branch in ("topic", "alias"):
            git(self.repo, "branch", branch)
        query = {"history_branch": "topic", "history_tip": tip, "commit": tip}
        tags = {}
        for endpoint in ("commit", "diff"):
            tags[endpoint] = self.read(endpoint, **query).headers["etag"]
            self.assertEqual(self.read(endpoint, tag=tags[endpoint], **query).status_code, 304)
            self.assertEqual(self.read(endpoint, tag=tags[endpoint], **{**query, "history_branch": "alias"}).status_code, 200)
        git(self.repo, "branch", "-f", "topic", first)
        self.expect("history", 409, "stale_history", history_branch="topic", tip=tip)
        for endpoint in tags:
            self.expect(endpoint, 409, "stale_history", tag=tags[endpoint], **query)
        git(self.repo, "tag", "topic", tip)
        git(self.repo, "branch", "-D", "topic")
        self.expect("history", 404, "reference_not_found", history_branch="topic", tip=tip)
        for endpoint in tags:
            self.expect(endpoint, 404, "reference_not_found", tag=tags[endpoint], **query)
        git(self.repo, "branch", "topic", tip)
        self.grants._grants.clear()
        self.session.backend.run = Mock(side_effect=AssertionError("must not run"))
        for endpoint in tags:
            self.expect(endpoint, 403, "approval_required", tag=tags[endpoint], **query)

    def test_real_head_when_unborn_or_detached(self):
        tip = self.commit("topic.txt", "topic\n")
        git(self.repo, "branch", "topic")
        git(self.repo, "switch", "-q", "--orphan", "empty")
        for head in ({"commit": None, "detached": False}, {"commit": tip, "detached": True}):
            self.assertEqual(self.expect("history", history_branch="topic")["head"], head)
            for endpoint in ("commit", "diff"):
                self.assertEqual(self.expect(endpoint, history_branch="topic", history_tip=tip, commit=tip)["head"], head)
            git(self.repo, "switch", "-q", "--detach", tip)

    def test_invalid_queries_rejected_before_backend(self):
        self.session.backend.run = Mock(side_effect=AssertionError("must not run"))
        for name in ("", "refs/heads/main", "main~1", "main^", "@{-1}", "x//y", "x\n", "x" * 256):
            with self.subTest(name=name):
                self.expect("history", 400, "invalid_reference", history_branch=name)
        for endpoint in ("commit", "diff"):
            self.expect(endpoint, 400, "invalid_history_tip", history_branch="topic", commit="a" * 40)
            self.expect(endpoint, 400, "invalid_history_tip", history_branch="topic", history_tip="topic", commit="a" * 40)
            self.expect(endpoint, 400, "invalid_history_tip", history_tip="a" * 40, commit="a" * 40)
        self.expect("diff", 400, "invalid_file_diff_request", kind="branch", history_branch="topic")

    def test_scoped_decoders_reject_mismatched_branch_and_tip(self):
        tip = self.commit("topic.txt", "topic\n")
        git(self.repo, "branch", "topic")
        run = self.session.backend.run

        def wrong_scope(*args, **kwargs):
            result = run(*args, **kwargs)
            if result.stdout.startswith("@HISTORYBRANCH "):
                result.stdout = result.stdout.replace(*rewrite, 1)
            return result

        self.session.backend.run = wrong_scope
        for rewrite in (("@HISTORYBRANCH topic\n", "@HISTORYBRANCH other\n"),
                        (f"@HISTORYTIP {tip}\n", f"@HISTORYTIP {'a' * len(tip)}\n")):
            self.expect("history", 502, "history_unreadable", history_branch="topic")
            self.expect("commit", 502, "commit_unreadable", history_branch="topic", history_tip=tip, commit=tip)
            self.expect("diff", 502, "file_diff_unreadable", history_branch="topic", history_tip=tip, commit=tip)

    def test_classification_retry_rechecks_branch_after_metadata_read(self):
        self.commit("base.txt", "base\n")
        tip = self.commit("topic.txt", "added\n")
        git(self.repo, "branch", "topic")
        run = self.session.backend.run

        def delete_after_classification(*args, **kwargs):
            result = run(*args, **kwargs)
            if "\n@COMMIT 1\n" in result.stdout:
                git(self.repo, "branch", "-D", "topic")
            return result

        self.session.backend.run = delete_after_classification
        self.expect("diff", 404, "reference_not_found", history_branch="topic", history_tip=tip, commit=tip)
