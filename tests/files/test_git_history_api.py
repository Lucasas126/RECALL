"""GET /api/files/git/history and /api/files/git/commit over HTTP with synthetic repositories."""
from __future__ import annotations

import os
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault("RECALL_SESSION_SECRET", "x")

from fastapi.testclient import TestClient

from tests.support.auth_helpers import login
from tests.files.test_file_panel_api import AGENT, PanelFixture
from tests.files.test_git_projects import GIT, Session, git

HISTORY = "/api/files/git/history"
COMMIT = "/api/files/git/commit"
EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"


@unittest.skipUnless(GIT, "git is not installed")
class HistoryApiTests(PanelFixture):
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

    def commit(self, message=None, name=None, body=""):
        self.n += 1
        (self.repo / (name or f"f{self.n}.txt")).write_text(f"{self.n}\n")
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-q", "-m", message or f"c{self.n}", *(["-m", body] if body else []))
        return git(self.repo, "rev-parse", "HEAD")

    def request(self, url, client=None, agent=AGENT, root="backend:atlas", path="proj", **params):
        params = {k: v for k, v in params.items() if v is not None}
        return (client or self.client).get(url, params={"agent": agent, "root": root, "path": path, **params})

    def hist(self, **kw):
        r = self.request(HISTORY, **kw)
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    def det(self, **kw):
        r = self.request(COMMIT, **kw)
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    def error(self, url, **kw):
        r = self.request(url, **kw)
        self.assertGreaterEqual(r.status_code, 400, r.text)
        return r.status_code, r.json().get("code") or r.json().get("error"), r

    def merge(self):
        self.commit("root")
        git(self.repo, "switch", "-q", "-c", "side")
        side = self.commit("side", name="side.txt")
        git(self.repo, "switch", "-q", "main")
        main = self.commit("main", name="main.txt")
        git(self.repo, "merge", "-q", "--no-ff", "-m", "merge side", "side")
        return main, side, git(self.repo, "rev-parse", "HEAD")

    def test_login_isolation_and_denial_before_backend(self) -> None:
        self.commit()
        head = git(self.repo, "rev-parse", "HEAD")
        anonymous = TestClient(self.app)
        self.assertEqual(anonymous.get(HISTORY, params={"agent": AGENT, "root": "backend:atlas", "path": "proj"}).status_code, 401)
        self.assertEqual(anonymous.get(COMMIT, params={"agent": AGENT, "root": "backend:atlas", "path": "proj", "commit": head}).status_code, 401)
        other = TestClient(self.app)
        other.__enter__()
        self.addCleanup(other.__exit__, None, None, None)
        login(other, "user-b")
        self.assertEqual(self.request(HISTORY, client=other).status_code, 404)
        self.assertEqual(self.request(COMMIT, client=other, commit=head).status_code, 404)
        self.grants._grants.clear()
        self.session.backend.run = Mock(side_effect=AssertionError("must not run"))
        for url, extra in ((HISTORY, {}), (COMMIT, {"commit": head})):
            r = self.request(url, **extra)
            self.assertEqual((r.status_code, r.json()), (403, {"error": "approval_required", "backend": "atlas"}))
        self.assertFalse(self.audit.exists())

    def test_open_backend_needs_no_grant_and_sources_are_refused(self) -> None:
        self.commit()
        self.grants._grants.clear()
        with patch("src.service.files.FILE_PANEL", Mock(max_file_mib=25, max_entries=10, open_backends=["atlas"])):
            self.assertEqual(self.request(HISTORY).status_code, 200)
        self.session.backend.run = Mock(side_effect=AssertionError("must not run"))
        self.assertEqual(self.request(HISTORY, root="notes").status_code, 400)

    def test_invalid_inputs_are_refused_before_the_backend(self) -> None:
        self.session.backend.run = Mock(side_effect=AssertionError("must not run"))
        head = "a" * 40
        cases = [(HISTORY, {"count": "0"}, "invalid_count"), (HISTORY, {"count": "201"}, "invalid_count"),
                 (HISTORY, {"count": "x"}, "invalid_count"), (HISTORY, {"count": "-1"}, "invalid_count"),
                 (HISTORY, {"count": "\u0661"}, "invalid_count"), (HISTORY, {"skip": "-1"}, "invalid_skip"),
                 (HISTORY, {"skip": "10000000", "tip": head}, "invalid_skip"), (HISTORY, {"skip": "1"}, "invalid_skip"),
                 (HISTORY, {"tip": "HEAD"}, "invalid_tip"), (HISTORY, {"tip": head.upper()}, "invalid_tip"),
                 (HISTORY, {"skip": "1", "tip": "main"}, "invalid_tip"),
                 (COMMIT, {}, "invalid_commit"), (COMMIT, {"commit": "HEAD"}, "invalid_commit"),
                 (COMMIT, {"commit": head[:12]}, "invalid_commit"), (COMMIT, {"commit": head, "parent": "0"}, "invalid_parent"),
                 (COMMIT, {"commit": head, "parent": "1000"}, "invalid_parent"), (COMMIT, {"commit": head, "parent": "x"}, "invalid_parent"),
                 (COMMIT, {"commit": head, "parent": head}, "invalid_parent")]
        for url, params, code in cases:
            with self.subTest(url=url, params=params):
                self.assertEqual(self.error(url, **params)[:2], (400, code))
        self.assertFalse(self.audit.exists())

    def test_pagination_stays_anchored_when_new_commits_arrive(self) -> None:
        ids = [self.commit(f"c{i}") for i in range(5)]
        one = self.hist(count="2")
        self.assertEqual(([c["commit"] for c in one["commits"]], one["more"], one["next_skip"], one["tip"]),
                         (ids[:-3:-1], True, 2, ids[4]))
        self.assertEqual(one["head"], {"commit": ids[4], "detached": False})
        new = self.commit("later")
        two = self.hist(count="2", skip=str(one["next_skip"]), tip=one["tip"])
        self.assertEqual(([c["commit"] for c in two["commits"]], two["tip"], two["head"]["commit"]), ([ids[2], ids[1]], ids[4], new))
        three = self.hist(count="2", skip=str(two["next_skip"]), tip=one["tip"])
        self.assertEqual(([c["commit"] for c in three["commits"]], three["more"], three["next_skip"]), ([ids[0]], False, None))
        self.assertEqual(self.hist(count="2")["commits"][0]["commit"], new)
        empty = self.hist(count="2", skip="5", tip=one["tip"])
        self.assertEqual((empty["commits"], empty["more"]), ([], False))

    def test_fields_unicode_tab_and_no_body_or_email(self) -> None:
        self.n += 1
        (self.repo / "u.txt").write_text("x")
        git(self.repo, "add", ".")
        import subprocess
        from tests.files.test_git_projects import ENV
        env = {**os.environ, **ENV, "GIT_AUTHOR_NAME": "Jos\u00e9 \u00d1and\u00fa", "GIT_AUTHOR_EMAIL": "who@example.invalid"}
        subprocess.run([GIT, "commit", "-q", "-m", "caf\u00e9\t\u65e5\u672c", "-m", "body-marker"], cwd=self.repo, env=env, check=True)
        body = self.hist()
        c = body["commits"][0]
        self.assertEqual((c["author"], c["subject"], c["parents"]), ("Jos\u00e9 \u00d1and\u00fa", "caf\u00e9\t\u65e5\u672c", []))
        self.assertEqual(set(c), {"commit", "parents", "author", "time", "subject"})
        for marker in ("body-marker", "example.invalid", "who@"):
            self.assertNotIn(marker, self.request(HISTORY).text)
        self.assertIn("file_panel_git_history", self.audit.read_text())

    def test_stale_tip_unborn_and_detached(self) -> None:
        e = self.error(HISTORY)
        self.assertEqual(e[:2], (409, "unborn_head"))
        a = self.commit()
        b = self.commit()
        git(self.repo, "reset", "-q", "--hard", a)
        e = self.error(HISTORY, skip="1", tip=b)
        self.assertEqual(e[:2], (409, "stale_history"))
        git(self.repo, "checkout", "-q", "--detach")
        self.assertTrue(self.hist()["head"]["detached"])
        self.assertEqual(self.error(HISTORY, skip="1", tip="a" * 64)[:2], (400, "invalid_tip"))

    def test_history_fixed_errors_and_limits(self) -> None:
        import src.service.git_projects as gp
        self.commit("x" * 3000)
        old = gp.HISTORY_RAW_LIMIT
        gp.HISTORY_RAW_LIMIT = 100
        self.addCleanup(setattr, gp, "HISTORY_RAW_LIMIT", old)
        self.assertEqual(self.error(HISTORY)[:2], (413, "history_too_large"))
        gp.HISTORY_RAW_LIMIT = old
        cfg = self.repo / ".git" / "config"
        cfg.write_text(cfg.read_text() + "[extensions]\n\tpartialclone = origin\n")
        self.assertEqual(self.error(HISTORY)[1], "partial_clone_unsupported")
        real = self.session.backend.run
        from src.terminal.backends import Result
        self.session.backend.run = lambda *a, **k: Result(11, "", "fatal: /secret/place")
        status, code, r = self.error(HISTORY)
        self.assertEqual((code, "secret" in r.text), ("git_failed", False))
        self.session.backend.run = real

    def test_commit_normal_root_and_empty_tree(self) -> None:
        first = self.commit("one")
        second = self.commit("two", body="body-marker")
        body = self.det(commit=second)
        self.assertEqual((body["parent"], body["base"], body["commit"]["parents"], body["commit"]["subject"]), (1, first, [first], "two"))
        self.assertEqual([f["path"] for f in body["files"]], ["f2.txt"])
        self.assertEqual((body["partial"], body["exclusions"]), (False, ["submodule_contents", "patches"]))
        for marker in ("body-marker", "@@", "example.invalid"):
            self.assertNotIn(marker, str(body))
        root = self.det(commit=first)
        self.assertEqual((root["parent"], root["base"], root["commit"]["parents"]), (None, EMPTY_TREE, []))
        self.assertEqual(self.error(COMMIT, commit=first, parent="1")[:2], (400, "invalid_parent"))
        self.assertIn("file_panel_git_commit", self.audit.read_text())

    def test_merge_parents_give_different_results_and_default_is_first(self) -> None:
        main, side, merge = self.merge()
        default = self.det(commit=merge)
        first = self.det(commit=merge, parent="1")
        second = self.det(commit=merge, parent="2")
        self.assertEqual((default["parent"], default["base"], default["commit"]["parents"]), (1, main, [main, side]))
        self.assertEqual(default["files"], first["files"])
        self.assertEqual(([f["path"] for f in first["files"]], [f["path"] for f in second["files"]]), (["side.txt"], ["main.txt"]))
        self.assertEqual((second["parent"], second["base"]), (2, side))
        self.assertEqual(self.error(COMMIT, commit=merge, parent="3")[:2], (400, "invalid_parent"))

    def test_unreachable_commit_and_non_commit_objects(self) -> None:
        self.commit()
        git(self.repo, "switch", "-q", "-c", "other")
        stray = self.commit("stray", name="stray.txt")
        git(self.repo, "switch", "-q", "main")
        git(self.repo, "branch", "-q", "-D", "other")
        for commit in (stray, git(self.repo, "rev-parse", "HEAD^{tree}"), "0" * 40, "a" * 64):
            with self.subTest(commit=commit[:8]):
                code = self.error(COMMIT, commit=commit)[:2]
                self.assertIn(code, ((404, "commit_not_found"), (400, "invalid_commit")))
        self.assertEqual(self.error(COMMIT, commit=stray)[:2], (404, "commit_not_found"))

    def test_protected_either_rename_side_before_totals(self) -> None:
        self.commit("a", name="a.txt")
        (self.repo / "b.txt").write_text("".join(f"l{i}\n" for i in range(20)))
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-q", "-m", "b")
        git(self.repo, "mv", "b.txt", "c.txt")
        (self.repo / "ok.txt").write_text("1\n2\n")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "rename")
        head = git(self.repo, "rev-parse", "HEAD")
        for needle in ("b.txt", "c.txt"):
            self.session.rules = Mock(reason=lambda path, cwd=".", n=needle: "secret" if n in path else None)
            body = self.det(commit=head)
            self.assertEqual(([f["path"] for f in body["files"]], body["totals"]["files"], body["partial"]), (["ok.txt"], 1, True))
            self.assertNotIn(needle, str(body))

    def test_submodule_is_metadata_only(self) -> None:
        sub = self.work / "sub"
        sub.mkdir()
        git(sub, "init", "-q", "-b", "main")
        (sub / "f").write_text("x")
        git(sub, "add", ".")
        git(sub, "commit", "-q", "-m", "s")
        self.commit()
        git(self.repo, "-c", "protocol.file.allow=always", "submodule", "add", "-q", str(sub), "mod")
        git(self.repo, "commit", "-q", "-m", "m")
        body = self.det(commit=git(self.repo, "rev-parse", "HEAD"))
        mod = next(f for f in body["files"] if f["path"] == "mod")
        self.assertEqual((mod["submodule"], mod["additions"], mod["new_mode"]), (True, None, "160000"))

    def test_commit_limits_and_fixed_errors(self) -> None:
        import src.service.git_projects as gp
        for i in range(4):
            (self.repo / f"n{i}.txt").write_text("x")
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-q", "-m", "many")
        head = git(self.repo, "rev-parse", "HEAD")
        old = gp.COMPARE_MAX_FILES
        gp.COMPARE_MAX_FILES = 2
        self.addCleanup(setattr, gp, "COMPARE_MAX_FILES", old)
        self.assertEqual(self.error(COMMIT, commit=head)[:2], (413, "compare_too_large"))
        gp.COMPARE_MAX_FILES = old
        old_raw = gp.COMPARE_RAW_LIMIT
        gp.COMPARE_RAW_LIMIT = 50
        self.addCleanup(setattr, gp, "COMPARE_RAW_LIMIT", old_raw)
        self.assertEqual(self.error(COMMIT, commit=head)[:2], (413, "commit_too_large"))
        gp.COMPARE_RAW_LIMIT = old_raw
        from src.terminal.backends import Result
        real = self.session.backend.run
        self.session.backend.run = lambda *a, **k: Result(11, "", "fatal: /secret/place")
        status, code, r = self.error(COMMIT, commit=head)
        self.assertEqual((code, "secret" in r.text), ("git_failed", False))
        self.session.backend.run = real


if __name__ == "__main__":
    unittest.main()
