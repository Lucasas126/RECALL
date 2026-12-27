"""GET /api/files/git/diff kind=commit revalidation: weak ETag over the full filtered answer, same pipeline and audit every time."""
from __future__ import annotations

import os
import unittest
from unittest.mock import Mock

os.environ.setdefault("RECALL_SESSION_SECRET", "x")

from tests.files.test_file_panel_api import AGENT, PanelFixture
from tests.files.test_git_projects import GIT, Session, git

DIFF = "/api/files/git/diff"


@unittest.skipUnless(GIT, "git is not installed")
class CommitFileDiffConditionalTests(PanelFixture):
    def setUp(self) -> None:
        super().setUp()
        self.work = self.tmp / "work"
        self.work.mkdir()
        self.audit = self.tmp / "audit.jsonl"
        self.session = Session(self.work, self.audit)
        self.repo = self.work / "proj"
        self.repo.mkdir()
        git(self.repo, "init", "-q", "-b", "main")
        (self.repo / "a.txt").write_text("one\n")
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-q", "-m", "first")
        self.sessions["user-a"] = {"atlas": self.session}
        self.client.post("/api/files/grant", params={"agent": AGENT}, json={"backend": "atlas"})
        (self.repo / "a.txt").write_text("changed\n")
        self.head = self.commit("second")

    def commit(self, message="c"):
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", message)
        return git(self.repo, "rev-parse", "HEAD")

    def get(self, headers=None, **kw):
        kw.setdefault("file", "a.txt")
        kw.setdefault("kind", "commit")
        kw.setdefault("commit", self.head)
        params = {k: v for k, v in kw.items() if v is not None}
        return self.client.get(DIFF, params={"agent": AGENT, "root": "backend:atlas", "path": "proj", **params}, headers=headers or {})

    def runs(self):
        return len(self.audit.read_text().splitlines()) if self.audit.exists() else 0

    def test_same_validator_is_a_304_after_the_whole_pipeline(self) -> None:
        r = self.get()
        self.assertEqual(r.status_code, 200)
        tag = r.headers["ETag"]
        self.assertTrue(tag.startswith('W/"gd1-'))
        self.assertEqual(r.headers["Cache-Control"], "private, no-store")
        before = self.runs()
        again = self.get({"If-None-Match": tag})
        self.assertEqual((again.status_code, again.content), (304, b""))
        self.assertEqual((again.headers["ETag"], again.headers["Cache-Control"]), (tag, "private, no-store"))
        self.assertEqual(self.runs() - before, 3)
        self.assertEqual(self.get({"If-None-Match": 'W/"gd1-other"'}).status_code, 200)

    def test_new_head_changes_the_validator(self) -> None:
        tag = self.get().headers["ETag"]
        (self.repo / "b.txt").write_text("b\n")
        self.commit("third")
        r = self.get({"If-None-Match": tag})
        self.assertEqual(r.status_code, 200)
        self.assertNotEqual(r.headers["ETag"], tag)

    def test_file_parent_and_commit_have_their_own_validator(self) -> None:
        (self.repo / "b.txt").write_text("b\n")
        (self.repo / "a.txt").write_text("again\n")
        other = self.commit("third")
        t1 = self.get().headers["ETag"]
        self.assertNotEqual(self.get(commit=other).headers["ETag"], t1)
        self.assertEqual(self.get({"If-None-Match": t1}, file="a.txt", commit=other).status_code, 200)
        self.assertEqual(self.get({"If-None-Match": t1}, file="b.txt", commit=other).status_code, 200)

    def test_protected_file_and_errors_are_never_304(self) -> None:
        tag = self.get().headers["ETag"]
        self.session.rules = Mock(reason=lambda path, cwd=".": "secret" if "a.txt" in path else None)
        r = self.get({"If-None-Match": tag})
        self.assertEqual(r.status_code, 403)
        self.assertNotIn("ETag", r.headers)
        self.session.rules = None
        r = self.get({"If-None-Match": tag}, commit="0" * 40)
        self.assertGreaterEqual(r.status_code, 400)
        self.assertNotIn("ETag", r.headers)

    def test_revoked_grant_and_unwritable_audit_are_never_304(self) -> None:
        tag = self.get().headers["ETag"]
        self.audit.unlink()
        self.audit.mkdir()
        self.session.backend.run = Mock(side_effect=AssertionError("must not run"))
        r = self.get({"If-None-Match": tag})
        self.assertEqual(r.status_code, 403)
        self.assertNotIn("ETag", r.headers)
        self.grants._grants.clear()
        r = self.get({"If-None-Match": tag})
        self.assertEqual(r.status_code, 403)
        self.assertNotIn("ETag", r.headers)

    def test_other_kinds_keep_no_validator(self) -> None:
        (self.repo / "a.txt").write_text("dirty\n")
        r = self.get(kind="unstaged", commit=None)
        self.assertEqual(r.status_code, 200)
        self.assertNotIn("ETag", r.headers)
        self.assertEqual(r.headers["Cache-Control"], "no-store")


if __name__ == "__main__":
    unittest.main()
