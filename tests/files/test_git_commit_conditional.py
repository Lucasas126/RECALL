"""GET /api/files/git/commit revalidation: weak ETag over the full filtered answer, same pipeline and audit on every request."""
from __future__ import annotations

import os
import unittest
from unittest.mock import Mock

os.environ.setdefault("RECALL_SESSION_SECRET", "x")

from tests.files.test_file_panel_api import AGENT, PanelFixture
from tests.files.test_git_projects import GIT, Session, git

COMMIT = "/api/files/git/commit"


@unittest.skipUnless(GIT, "git is not installed")
class CommitConditionalTests(PanelFixture):
    def setUp(self) -> None:
        super().setUp()
        self.work = self.tmp / "work"
        self.work.mkdir()
        self.audit = self.tmp / "audit.jsonl"
        self.session = Session(self.work, self.audit)
        self.repo = self.work / "proj"
        self.repo.mkdir()
        git(self.repo, "init", "-q", "-b", "main")
        self.n = 0
        self.sessions["user-a"] = {"atlas": self.session}
        self.client.post("/api/files/grant", params={"agent": AGENT}, json={"backend": "atlas"})
        self.first = self.commit()
        self.second = self.commit()

    def commit(self, name=None):
        self.n += 1
        (self.repo / (name or f"f{self.n}.txt")).write_text(f"{self.n}\n")
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-q", "-m", f"c{self.n}")
        return git(self.repo, "rev-parse", "HEAD")

    def get(self, headers=None, **kw):
        kw.setdefault("commit", self.first)
        params = {k: v for k, v in kw.items() if v is not None}
        return self.client.get(COMMIT, params={"agent": AGENT, "root": "backend:atlas", "path": "proj", **params},
                               headers=headers or {})

    def runs(self):
        return len(self.audit.read_text().splitlines()) if self.audit.exists() else 0

    def test_headers_and_same_validator_gives_304_after_the_whole_pipeline(self) -> None:
        r = self.get()
        self.assertEqual(r.status_code, 200)
        tag = r.headers["ETag"]
        self.assertTrue(tag.startswith('W/"gc1-'))
        self.assertEqual(r.headers["Cache-Control"], "private, no-store")
        before = self.runs()
        again = self.get({"If-None-Match": tag})
        self.assertEqual((again.status_code, again.content), (304, b""))
        self.assertEqual((again.headers["ETag"], again.headers["Cache-Control"]), (tag, "private, no-store"))
        self.assertEqual(self.runs() - before, 3)  # a 304 is the same three audited runs as a 200
        self.assertEqual(self.get({"If-None-Match": 'W/"gc1-other"'}).status_code, 200)

    def test_new_head_changes_the_validator_of_the_same_commit(self) -> None:
        tag = self.get().headers["ETag"]
        self.commit()
        r = self.get({"If-None-Match": tag})
        self.assertEqual(r.status_code, 200)
        self.assertNotEqual(r.headers["ETag"], tag)

    def test_detached_head_changes_the_validator(self) -> None:
        tag = self.get().headers["ETag"]
        git(self.repo, "checkout", "-q", "--detach")
        r = self.get({"If-None-Match": tag})
        self.assertEqual(r.status_code, 200)

    def test_protection_change_changes_the_validator(self) -> None:
        self.n += 1
        (self.repo / "vault").mkdir()
        (self.repo / "vault" / "k").write_text("k")
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-q", "-m", "v")
        c = git(self.repo, "rev-parse", "HEAD")
        r = self.get(commit=c)
        tag = r.headers["ETag"]
        self.assertFalse(r.json()["partial"])
        self.session.rules = Mock(reason=lambda path, cwd=".": "secret" if "vault" in path else None)
        r2 = self.get({"If-None-Match": tag}, commit=c)
        self.assertEqual(r2.status_code, 200)
        self.assertTrue(r2.json()["partial"])
        self.assertNotIn("vault", r2.text)
        self.assertNotEqual(r2.headers["ETag"], tag)

    def test_parent_selection_has_its_own_validator(self) -> None:
        git(self.repo, "checkout", "-q", "-b", "side", self.first)
        self.commit(name="side.txt")
        git(self.repo, "checkout", "-q", "main")
        git(self.repo, "merge", "-q", "--no-ff", "side", "-m", "merge")
        m = git(self.repo, "rev-parse", "HEAD")
        t1 = self.get(commit=m, parent="1").headers["ETag"]
        r2 = self.get({"If-None-Match": t1}, commit=m, parent="2")
        self.assertEqual(r2.status_code, 200)
        self.assertNotEqual(r2.headers["ETag"], t1)

    def test_revoked_grant_and_errors_are_never_304(self) -> None:
        tag = self.get().headers["ETag"]
        for kw in ({"commit": "0" * 40}, {"commit": "xyz"}):
            r = self.get({"If-None-Match": tag}, **kw)
            self.assertGreaterEqual(r.status_code, 400)
            self.assertNotIn("ETag", r.headers)
        self.grants._grants.clear()
        self.session.backend.run = Mock(side_effect=AssertionError("must not run"))
        r = self.get({"If-None-Match": tag})
        self.assertEqual(r.status_code, 403)
        self.assertNotIn("ETag", r.headers)

    def test_unwritable_audit_is_never_304(self) -> None:
        tag = self.get().headers["ETag"]
        self.session.backend.run = Mock(side_effect=AssertionError("must not run"))
        self.audit.unlink()
        self.audit.mkdir()
        r = self.get({"If-None-Match": tag})
        self.assertEqual(r.status_code, 403)
        self.assertNotIn("ETag", r.headers)


if __name__ == "__main__":
    unittest.main()
