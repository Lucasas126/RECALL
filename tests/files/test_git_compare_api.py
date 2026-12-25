"""GET /api/files/git/compare over HTTP with real synthetic repositories: auth, grants, audit, filtering, limits, errors."""
from __future__ import annotations

import os
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault("RECALL_SESSION_SECRET", "x")

from fastapi.testclient import TestClient

from src.service.git_projects import compare_ref
from src.terminal.backends import Result
from tests.support.auth_helpers import login
from tests.files.test_file_panel_api import AGENT, PanelFixture
from tests.files.test_git_projects import GIT, Session, git


URL = "/api/files/git/compare"


@unittest.skipUnless(GIT, "git is not installed")
class CompareApiTests(PanelFixture):
    def setUp(self) -> None:
        super().setUp()
        self.work = self.tmp / "work"
        self.work.mkdir()
        self.audit = self.tmp / "audit.jsonl"
        self.session = Session(self.work, self.audit)
        self.repo = self.work / "proj"
        self.repo.mkdir()
        git(self.repo, "init", "-q", "-b", "main")
        (self.repo / "a.txt").write_text("one\ntwo\n")
        (self.repo / "b.txt").write_text("".join(f"l{i}\n" for i in range(20)))
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-q", "-m", "first")
        self.sessions["user-a"] = {"atlas": self.session}
        self.client.post("/api/files/grant", params={"agent": AGENT}, json={"backend": "atlas"})

    def get(self, path="proj", ref=None, root="backend:atlas", client=None, agent=AGENT):
        params = {"agent": agent, "root": root, "path": path}
        if ref is not None:
            params["ref"] = ref
        return (client or self.client).get(URL, params=params)

    def ok(self, **kw):
        r = self.get(**kw)
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    def error(self, **kw):
        r = self.get(**kw)
        self.assertGreaterEqual(r.status_code, 400, r.text)
        return r.status_code, r.json().get("code") or r.json().get("error"), r

    def feature(self):
        git(self.repo, "switch", "-q", "-c", "feat")
        (self.repo / "a.txt").write_text("one\ntwo\nthree\n")
        git(self.repo, "mv", "b.txt", "c.txt")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "w")

    def test_login_required_and_isolation(self) -> None:
        self.session.backend.run = Mock(side_effect=AssertionError("must not run"))
        anonymous = TestClient(self.app)
        self.assertEqual(anonymous.get(URL, params={"agent": AGENT, "root": "backend:atlas", "path": "proj"}).status_code, 401)
        other = TestClient(self.app)
        other.__enter__()
        self.addCleanup(other.__exit__, None, None, None)
        login(other, "user-b")
        self.assertEqual(self.get(client=other).status_code, 404)  # the other user has no such backend
        self.assertIn(self.get(agent="nova").status_code, (403, 404))  # an agent this user does not have

    def test_denied_without_grant_and_nothing_runs(self) -> None:
        self.grants._grants.clear()
        self.session.backend.run = Mock(side_effect=AssertionError("must not run"))
        r = self.get()
        self.assertEqual((r.status_code, r.json()), (403, {"error": "approval_required", "backend": "atlas"}))
        self.assertFalse(self.audit.exists())

    def test_open_backend_needs_no_grant(self) -> None:
        self.grants._grants.clear()
        with patch("src.service.files.FILE_PANEL", Mock(max_file_mib=25, max_entries=10, open_backends=["atlas"])):
            self.assertEqual(self.get().status_code, 200)

    def test_sources_are_refused(self) -> None:
        self.session.backend.run = Mock(side_effect=AssertionError("must not run"))
        self.assertEqual(self.get(root="notes").status_code, 400)

    def test_malformed_references_are_refused_before_the_backend(self) -> None:
        self.session.backend.run = Mock(side_effect=AssertionError("must not run"))
        for ref in ("-x", "/main", "a\nb", "a\x00b", "x" * 300):
            with self.subTest(ref=ref[:10]):
                self.assertEqual(self.error(ref=ref)[1], "invalid_reference")
        self.assertEqual(compare_ref(""), "main")
        self.assertEqual(compare_ref("mejora/a\u00f1adir"), "mejora/a\u00f1adir")

    def test_answer_with_main_advancing_and_working_changes_excluded(self) -> None:
        fork = git(self.repo, "rev-parse", "HEAD")
        self.feature()
        head = git(self.repo, "rev-parse", "HEAD")
        git(self.repo, "switch", "-q", "main")
        (self.repo / "m.txt").write_text("m")
        git(self.repo, "add", "."); git(self.repo, "commit", "-q", "-m", "m")
        main = git(self.repo, "rev-parse", "HEAD")
        git(self.repo, "switch", "-q", "feat")
        (self.repo / "a.txt").write_text("dirty\n")
        (self.repo / "untracked.txt").write_text("u")
        body = self.ok()
        self.assertEqual((body["reference"], body["merge_base"], body["head"]), (
            {"name": "main", "commit": main}, fork, {"commit": head, "detached": False}))
        by = {f["path"]: f for f in body["files"]}
        self.assertEqual(sorted(by), ["a.txt", "c.txt"])
        self.assertEqual((by["a.txt"]["additions"], by["a.txt"]["deletions"]), (1, 0))
        self.assertEqual((by["c.txt"]["status"], by["c.txt"]["old_path"]), ("renamed", "b.txt"))
        self.assertEqual(body["totals"], {"files": 2, "additions": 1, "deletions": 0, "binary": 0})
        self.assertEqual((body["partial"], body["exclusions"]), (False, ["submodule_contents", "working_tree"]))
        self.assertIn("file_panel_git_compare", self.audit.read_text())
        self.assertNotIn("m.txt", repr(body))

    def test_protected_either_rename_side_is_omitted_before_totals(self) -> None:
        self.feature()
        (self.repo / "ok.txt").write_text("1\n2\n3\n")
        git(self.repo, "add", "."); git(self.repo, "commit", "-q", "-m", "ok")
        for needle in ("b.txt", "c.txt"):
            self.session.rules = Mock(reason=lambda path, cwd=".", n=needle: "secret" if n in path else None)
            body = self.ok()
            self.assertEqual(sorted(f["path"] for f in body["files"]), ["a.txt", "ok.txt"])
            self.assertEqual((body["totals"]["files"], body["totals"]["additions"], body["partial"]), (2, 4, True))
            self.assertNotIn(needle, repr(body))

    def test_unicode_branch_and_paths(self) -> None:
        git(self.repo, "switch", "-q", "-c", "mejora/a\u00f1adir")
        (self.repo / "caf\u00e9 \u65e5\u672c.txt").write_text("x\n")
        git(self.repo, "add", "."); git(self.repo, "commit", "-q", "-m", "u")
        git(self.repo, "switch", "-q", "-c", "other", "main")
        (self.repo / "o.txt").write_text("o")
        git(self.repo, "add", "."); git(self.repo, "commit", "-q", "-m", "o")
        body = self.ok(ref="mejora/a\u00f1adir")
        self.assertEqual(body["reference"]["name"], "mejora/a\u00f1adir")
        self.assertEqual([f["path"] for f in body["files"]], ["o.txt"])

    def test_gitlink_is_listed_without_counts_and_contents_are_declared_excluded(self) -> None:
        sub = self.work / "sub"
        sub.mkdir()
        git(sub, "init", "-q", "-b", "main")
        (sub / "f").write_text("x")
        git(sub, "add", "."); git(sub, "commit", "-q", "-m", "s")
        git(self.repo, "switch", "-q", "-c", "feat")
        git(self.repo, "-c", "protocol.file.allow=always", "submodule", "add", "-q", str(sub), "mod")
        git(self.repo, "commit", "-q", "-m", "m")
        body = self.ok()
        mod = next(f for f in body["files"] if f["path"] == "mod")
        self.assertEqual((mod["submodule"], mod["additions"], mod["deletions"], mod["binary"], mod["new_mode"]), (True, None, None, False, "160000"))
        self.assertNotIn("mod/f", repr(body))
        self.assertIn("submodule_contents", body["exclusions"])
        self.assertEqual(body["totals"]["binary"], 0)

    def test_identical_trees_never_say_clean(self) -> None:
        git(self.repo, "switch", "-q", "-c", "feat")
        body = self.ok()
        self.assertEqual((body["files"], body["partial"]), ([], False))
        self.assertNotIn("clean", body)

    def test_fixed_errors(self) -> None:
        self.assertEqual(self.error(ref="nope")[:2], (404, "reference_not_found"))
        (self.repo / ".git" / "shallow").write_text(git(self.repo, "rev-parse", "HEAD") + "\n")
        self.assertEqual(self.error()[1], "shallow_unsupported")
        (self.repo / ".git" / "shallow").unlink()
        git(self.repo, "switch", "-q", "--orphan", "lone")
        git(self.repo, "commit", "-q", "--allow-empty", "-m", "z")
        e = self.error()
        self.assertEqual(e[:2], (409, "no_common_history"))
        cfg = self.repo / ".git" / "config"
        cfg.write_text(cfg.read_text() + "[extensions]\n\tpartialclone = origin\n")
        self.assertEqual(self.error()[1], "partial_clone_unsupported")
        other = self.work / "empty"
        other.mkdir()
        git(other, "init", "-q", "-b", "main")
        e = self.error(path="empty")
        self.assertEqual(e[:2], (409, "unborn_head"))
        self.assertEqual(self.error(path="missing")[1], "not_found")

    def test_too_many_files_and_unreadable_data_use_fixed_codes(self) -> None:
        import src.service.git_projects as gp
        git(self.repo, "switch", "-q", "-c", "feat")
        for i in range(5):
            (self.repo / f"f{i}.txt").write_text("x\n")
        git(self.repo, "add", "."); git(self.repo, "commit", "-q", "-m", "many")
        old = gp.COMPARE_MAX_FILES
        gp.COMPARE_MAX_FILES = 3
        self.addCleanup(setattr, gp, "COMPARE_MAX_FILES", old)
        e = self.error()
        self.assertEqual(e[:2], (413, "compare_too_large"))
        gp.COMPARE_MAX_FILES = old
        old_raw = gp.COMPARE_RAW_LIMIT
        gp.COMPARE_RAW_LIMIT = 100
        self.addCleanup(setattr, gp, "COMPARE_RAW_LIMIT", old_raw)
        self.assertEqual(self.error()[1], "compare_too_large")

    def test_stderr_and_ids_never_reach_the_error(self) -> None:
        real = self.session.backend.run
        self.session.backend.run = lambda *a, **k: Result(11, "", "fatal: /secret/place")
        status, code, r = self.error()
        self.assertEqual(code, "git_failed")
        self.assertNotIn("secret", r.text)
        self.session.backend.run = real


if __name__ == "__main__":
    unittest.main()
