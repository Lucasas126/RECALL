"""Gated branch comparison service over real synthetic repositories (no HTTP route exists: history is not granted yet)."""
from __future__ import annotations

import os
import unittest
from unittest.mock import Mock

os.environ.setdefault("RECALL_SESSION_SECRET", "x")

from src.terminal.backends import Result
from src.service.files import FileError, FilePanel, FileGrants
from src.service.git_projects import compare, compare_ref
from tests.files.test_file_panel_api import AGENT, PanelFixture
from tests.files.test_git_projects import GIT, Session, git


@unittest.skipUnless(GIT, "git is not installed")
class CompareServiceTests(PanelFixture):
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
        self.panel = FilePanel("user-a", AGENT, Mock(names=lambda: []), {"atlas": self.session}, FileGrants(), "sid")
        self.panel.grant("atlas")

    def run_compare(self, ref="", path="proj", **kw):
        kw.setdefault("history_access", True)
        return compare(self.panel, "backend:atlas", path, ref, **kw)

    def error(self, **kw):
        with self.assertRaises(FileError) as cm:
            self.run_compare(**kw)
        return cm.exception

    def feature(self):
        git(self.repo, "switch", "-q", "-c", "feat")
        (self.repo / "a.txt").write_text("one\ntwo\nthree\n")
        git(self.repo, "mv", "b.txt", "c.txt")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "w")

    def test_history_is_refused_by_default_and_nothing_runs(self) -> None:
        self.session.backend.run = Mock(side_effect=AssertionError("must not run"))
        with self.assertRaises(FileError) as cm:
            compare(self.panel, "backend:atlas", "proj", "")
        self.assertEqual((cm.exception.status, cm.exception.body["code"]), (403, "history_not_authorized"))
        self.assertFalse(self.audit.exists())

    def test_no_http_route_exposes_history_yet(self) -> None:
        r = self.client.get("/api/files/git/compare", params={"agent": AGENT, "root": "backend:atlas", "path": "proj"})
        self.assertEqual(r.status_code, 404)

    def test_malformed_references_are_refused_before_the_backend(self) -> None:
        self.session.backend.run = Mock(side_effect=AssertionError("must not run"))
        for ref in ("-x", "/main", "a\nb", "a\x00b", "x" * 300, "bad\udcff"):
            with self.subTest(ref=ref[:10]):
                self.assertEqual(self.error(ref=ref).body["code"], "invalid_reference")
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
        body = self.run_compare()
        self.assertEqual((body["reference"], body["merge_base"], body["head"]), (
            {"name": "main", "commit": main}, fork, {"commit": head, "detached": False}))
        by = {f["path"]: f for f in body["files"]}
        self.assertEqual(sorted(by), ["a.txt", "c.txt"])
        self.assertEqual((by["a.txt"]["additions"], by["a.txt"]["deletions"]), (1, 0))
        self.assertEqual((by["c.txt"]["status"], by["c.txt"]["old_path"]), ("renamed", "b.txt"))
        self.assertEqual(body["totals"], {"files": 2, "additions": 1, "deletions": 0, "binary": 0})
        self.assertEqual((body["partial"], body["exclusions"]), (False, ["submodules", "working_tree"]))
        self.assertIn("file_panel_git_compare", self.audit.read_text())
        self.assertNotIn("m.txt", repr(body))

    def test_protected_either_rename_side_is_omitted_before_totals(self) -> None:
        self.feature()
        (self.repo / "ok.txt").write_text("1\n2\n3\n")
        git(self.repo, "add", "."); git(self.repo, "commit", "-q", "-m", "ok")
        for needle in ("b.txt", "c.txt"):
            self.session.rules = Mock(reason=lambda path, cwd=".", n=needle: "secret" if n in path else None)
            body = self.run_compare()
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
        body = self.run_compare(ref="mejora/a\u00f1adir")
        self.assertEqual(body["reference"]["name"], "mejora/a\u00f1adir")
        self.assertEqual([f["path"] for f in body["files"]], ["o.txt"])

    def test_identical_trees_never_say_clean(self) -> None:
        git(self.repo, "switch", "-q", "-c", "feat")
        body = self.run_compare()
        self.assertEqual((body["files"], body["partial"]), ([], False))
        self.assertNotIn("clean", body)

    def test_fixed_errors(self) -> None:
        self.assertEqual((self.error(ref="nope").status, self.error(ref="nope").body["code"]), (404, "reference_not_found"))
        (self.repo / ".git" / "shallow").write_text(git(self.repo, "rev-parse", "HEAD") + "\n")
        self.assertEqual(self.error().body["code"], "shallow_unsupported")
        (self.repo / ".git" / "shallow").unlink()
        git(self.repo, "switch", "-q", "--orphan", "lone")
        git(self.repo, "commit", "-q", "--allow-empty", "-m", "z")
        e = self.error()
        self.assertEqual((e.status, e.body["code"]), (409, "no_common_history"))
        cfg = self.repo / ".git" / "config"
        cfg.write_text(cfg.read_text() + "[extensions]\n\tpartialclone = origin\n")
        self.assertEqual(self.error().body["code"], "partial_clone_unsupported")
        other = self.work / "empty"
        other.mkdir()
        git(other, "init", "-q", "-b", "main")
        e = self.error(path="empty")
        self.assertEqual((e.status, e.body["code"]), (409, "unborn_head"))
        self.assertEqual(self.error(path="missing").body["code"], "not_found")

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
        self.assertEqual((e.status, e.body["code"]), (413, "compare_too_large"))
        gp.COMPARE_MAX_FILES = old
        old_raw = gp.COMPARE_RAW_LIMIT
        gp.COMPARE_RAW_LIMIT = 100
        self.addCleanup(setattr, gp, "COMPARE_RAW_LIMIT", old_raw)
        self.assertEqual(self.error().body["code"], "compare_too_large")

    def test_stderr_and_ids_never_reach_the_error(self) -> None:
        real = self.session.backend.run
        self.session.backend.run = lambda *a, **k: Result(11, "", "fatal: /secret/place")
        e = self.error()
        self.assertEqual(e.body["code"], "git_failed")
        self.assertNotIn("secret", str(e.body) + str(e.args))
        self.session.backend.run = real


if __name__ == "__main__":
    unittest.main()
