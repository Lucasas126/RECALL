"""GET /api/files/git/diff over HTTP with the real route, service and synthetic repositories."""
from __future__ import annotations

import os
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault("RECALL_SESSION_SECRET", "x")

from fastapi.testclient import TestClient

from tests.support.auth_helpers import login
from tests.files.test_file_panel_api import AGENT, PanelFixture
from tests.files.test_git_projects import GIT, Session, git

DIFF = "/api/files/git/diff"
LINES = "".join(f"line {i}\n" for i in range(1, 21))
EDITED = LINES.replace("line 10\n", "ten\n")


@unittest.skipUnless(GIT, "git is not installed")
class FileDiffApiTests(PanelFixture):
    def setUp(self) -> None:
        super().setUp()
        self.work = self.tmp / "work"
        self.work.mkdir()
        self.audit = self.tmp / "audit.jsonl"
        self.session = Session(self.work, self.audit)
        self.repo = self.work / "proj"
        self.repo.mkdir()
        git(self.repo, "init", "-q", "-b", "main")
        (self.repo / "a.txt").write_text(LINES)
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-q", "-m", "first")
        self.sessions["user-a"] = {"atlas": self.session}
        self.client.post("/api/files/grant", params={"agent": AGENT}, json={"backend": "atlas"})

    def request(self, client=None, agent=AGENT, root="backend:atlas", path="proj", **params):
        params = {k: v for k, v in params.items() if v is not None}
        return (client or self.client).get(DIFF, params={"agent": agent, "root": root, "path": path, **params})

    def ok(self, **kw):
        r = self.request(**kw)
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    def error(self, **kw):
        r = self.request(**kw)
        self.assertGreaterEqual(r.status_code, 400, r.text)
        return r.status_code, r.json().get("code") or r.json().get("error"), r

    def commit(self, message="c"):
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", message)
        return git(self.repo, "rev-parse", "HEAD")

    def added(self, body):
        return [ln["text"] for h in body["diff"]["hunks"] for ln in h["lines"] if ln["kind"] == "added"]

    def test_login_isolation_and_grant_before_backend(self) -> None:
        anonymous = TestClient(self.app)
        params = {"agent": AGENT, "root": "backend:atlas", "path": "proj", "file": "a.txt", "kind": "net"}
        self.assertEqual(anonymous.get(DIFF, params=params).status_code, 401)
        other = TestClient(self.app)
        other.__enter__()
        self.addCleanup(other.__exit__, None, None, None)
        login(other, "user-b")
        self.assertEqual(self.request(client=other, file="a.txt", kind="net").status_code, 404)
        self.grants._grants.clear()
        self.session.backend.run = Mock(side_effect=AssertionError("must not run"))
        r = self.request(file="a.txt", kind="net")
        self.assertEqual((r.status_code, r.json()), (403, {"error": "approval_required", "backend": "atlas"}))
        self.assertEqual(r.headers["cache-control"], "no-store")
        self.assertFalse(self.audit.exists())

    def test_open_backend_needs_no_grant_and_sources_are_refused(self) -> None:
        (self.repo / "a.txt").write_text(EDITED)
        self.grants._grants.clear()
        with patch("src.service.files.FILE_PANEL", Mock(max_file_mib=25, max_entries=10, open_backends=["atlas"])):
            self.assertEqual(self.request(file="a.txt", kind="net").status_code, 200)
        self.session.backend.run = Mock(side_effect=AssertionError("must not run"))
        self.assertEqual(self.request(root="notes", file="a.txt", kind="net").status_code, 400)

    def test_worktree_kinds_answer_shape_audit_and_no_store(self) -> None:
        (self.repo / "a.txt").write_text(EDITED)
        r = self.request(file="a.txt", kind="unstaged")
        self.assertEqual((r.status_code, r.headers["cache-control"]), (200, "no-store"))
        body = r.json()
        self.assertEqual((body["kind"], body["file"], body["changed"], self.added(body)), ("unstaged", "a.txt", True, ["ten"]))
        self.assertEqual(self.ok(file="a.txt", kind="staged")["changed"], False)
        git(self.repo, "add", "a.txt")
        self.assertEqual(self.added(self.ok(file="a.txt", kind="staged")), ["ten"])
        self.assertEqual(self.ok(file="a.txt", kind="unstaged")["changed"], False)
        self.assertEqual(self.added(self.ok(file="a.txt", kind="net")), ["ten"])
        self.assertIn("file_panel_git_file_diff", self.audit.read_text())

    def test_branch_and_commit_kinds_with_ref_commit_and_parent(self) -> None:
        git(self.repo, "switch", "-q", "-c", "work")
        (self.repo / "a.txt").write_text(EDITED)
        head = self.commit("edit")
        body = self.ok(file="a.txt", kind="branch")
        self.assertEqual((body["reference"]["name"], self.added(body)), ("main", ["ten"]))
        self.assertEqual(self.ok(file="a.txt", kind="branch", ref="main")["merge_base"], body["merge_base"])
        c = self.ok(file="a.txt", kind="commit", commit=head)
        self.assertEqual((c["commit"], c["parent"], self.added(c)), (head, 1, ["ten"]))
        self.assertEqual(self.ok(file="a.txt", kind="commit", commit=head, parent="1")["parent"], 1)
        self.assertEqual(self.error(file="a.txt", kind="branch", ref="nope")[:2], (404, "reference_not_found"))
        self.assertEqual(self.error(file="a.txt", kind="commit", commit=head, parent="2")[:2], (400, "invalid_parent"))

    def test_merge_commit_parents_differ(self) -> None:
        git(self.repo, "switch", "-q", "-c", "side")
        (self.repo / "a.txt").write_text(EDITED)
        self.commit("side")
        git(self.repo, "switch", "-q", "main")
        (self.repo / "b.txt").write_text("b\n")
        self.commit("main")
        git(self.repo, "merge", "-q", "--no-ff", "-m", "merge", "side")
        merge = git(self.repo, "rev-parse", "HEAD")
        first = self.ok(file="a.txt", kind="commit", commit=merge)
        second = self.ok(file="a.txt", kind="commit", commit=merge, parent="2")
        self.assertEqual((first["parent"], first["changed"], second["parent"], second["changed"]), (1, True, 2, False))

    def test_invalid_inputs_are_refused_before_the_backend(self) -> None:
        self.session.backend.run = Mock(side_effect=AssertionError("must not run"))
        head = "a" * 40
        cases = [{}, {"file": "a.txt"}, {"file": "a.txt", "kind": "other"}, {"file": "", "kind": "net"},
                 {"file": "../a.txt", "kind": "net"}, {"file": "/a.txt", "kind": "net"}, {"file": "a\x00.txt", "kind": "net"},
                 {"file": "a.txt", "kind": "net", "ref": "main"}, {"file": "a.txt", "kind": "net", "commit": head},
                 {"file": "a.txt", "kind": "net", "parent": "1"}, {"file": "a.txt", "kind": "branch", "commit": head},
                 {"file": "a.txt", "kind": "branch", "ref": "-x"}, {"file": "a.txt", "kind": "commit"},
                 {"file": "a.txt", "kind": "commit", "commit": "HEAD"}, {"file": "a.txt", "kind": "commit", "commit": head, "parent": "x"},
                 {"file": "a.txt", "kind": "commit", "commit": head, "ref": "main"}]
        for params in cases:
            with self.subTest(params=params):
                status, code, r = self.error(**params)
                self.assertEqual(status, 400)
                self.assertEqual(r.headers["cache-control"], "no-store")
        self.assertFalse(self.audit.exists())

    def test_the_client_cannot_supply_origin_or_classification(self) -> None:
        git(self.repo, "mv", "a.txt", "b.txt")
        git(self.repo, "commit", "-q", "-m", "rename")
        for extra in ({"old_path": "a.txt"}, {"change": "R"}, {"want": "R"}, {"origin": "a.txt"}, {"head": "a" * 40}):
            with self.subTest(extra=extra):
                body = self.ok(file="b.txt", kind="commit", commit=git(self.repo, "rev-parse", "HEAD"), **extra)
                self.assertEqual((body["change"], body["old_path"]), ("R", "a.txt"))
        self.assertEqual(self.ok(file="b.txt", kind="commit", commit=git(self.repo, "rev-parse", "HEAD"), change="D")["change"], "R")

    def test_protected_file_and_rename_sides_leak_nothing(self) -> None:
        git(self.repo, "mv", "a.txt", "b.txt")
        git(self.repo, "commit", "-q", "-m", "rename")
        head = git(self.repo, "rev-parse", "HEAD")
        (self.repo / "b.txt").write_text(EDITED)
        self.session.rules = Mock(reason=lambda path, cwd=".": "secret" if path.endswith("b.txt") else None)
        real = self.session.backend.run
        scripts = []
        self.session.backend.run = lambda command, *a, **k: (scripts.append(command), real(command, *a, **k))[1]
        r = self.request(file="b.txt", kind="net")
        self.assertFalse([c for c in scripts if "@NETDIFF" in c or "@COMMITFILEDIFF" in c])
        self.assertEqual((r.status_code, r.json().get("code")), (403, "protected_path"))
        self.assertNotIn("ten", r.text)
        self.session.backend.run = real
        self.session.rules = Mock(reason=lambda path, cwd=".": "secret" if path.endswith("a.txt") else None)
        status, code, r = self.error(file="b.txt", kind="commit", commit=head)
        self.assertEqual((status, code), (400, "file_diff_unsupported"))
        self.assertNotIn("a.txt", r.text)
        self.assertNotIn("line", r.text)

    def test_binary_unchanged_and_special_names(self) -> None:
        names = ["sp ace.txt", "uni\u00e9\u65e5.txt", "-dash.txt", "q'uote.txt", "$(x).txt", "semi;colon.txt"]
        for n in names:
            (self.repo / n).write_text("one\n")
        (self.repo / "bin.dat").write_bytes(b"\x00\x01\x02" * 10)
        self.commit("more")
        for n in names:
            (self.repo / n).write_text("two\n")
        (self.repo / "bin.dat").write_bytes(b"\x00\x09\x02" * 10)
        for n in names:
            with self.subTest(name=n):
                body = self.ok(file=n, kind="net")
                self.assertEqual((body["file"], self.added(body)), (n, ["two"]))
        binary = self.ok(file="bin.dat", kind="net")
        self.assertEqual((binary["changed"], binary["diff"]["binary"], binary["diff"]["hunks"]), (True, True, []))
        self.assertEqual(self.ok(file="bin.dat", kind="staged")["changed"], False)
        self.assertEqual(self.error(file="tab\tname.txt", kind="net")[:2], (400, "invalid_path"))
        self.assertEqual(self.error(file="missing.txt", kind="net")[:2], (404, "file_diff_not_found"))
        self.assertNotIn("$(x)", self.request(file="missing.txt", kind="net").text)

    def test_added_deleted_and_unsupported_files(self) -> None:
        (self.repo / "new.txt").write_text("n\n")
        git(self.repo, "add", "new.txt")
        body = self.ok(file="new.txt", kind="staged")
        self.assertEqual((body["change"], body["old_oid"], self.added(body)), ("A", None, ["n"]))
        (self.repo / "a.txt").unlink()
        self.assertEqual(self.ok(file="a.txt", kind="unstaged")["change"], "D")
        (self.repo / "u.txt").write_text("u\n")
        self.assertEqual(self.error(file="u.txt", kind="net")[:2], (404, "file_diff_not_found"))
        (self.repo / "link").symlink_to("a.txt")
        git(self.repo, "add", "link")
        self.assertEqual(self.error(file="link", kind="staged")[:2], (400, "file_diff_unsupported"))

    def test_stale_pair_is_refused(self) -> None:
        git(self.repo, "switch", "-q", "-c", "work")
        (self.repo / "new.txt").write_text("n\n")
        self.commit("add")
        real = self.session.backend.run
        calls = []

        def moving(command, *a, **kw):
            if "want=A" in command and not calls:
                calls.append(1)
                (self.repo / "other.txt").write_text("o\n")
                self.commit("move")
            return real(command, *a, **kw)

        self.session.backend.run = moving
        status, code, r = self.error(file="new.txt", kind="branch")
        self.assertEqual((status, code), (409, "file_diff_stale"))
        self.assertEqual(r.headers["cache-control"], "no-store")

    def test_large_response_and_fixed_errors(self) -> None:
        import src.service.git_projects as gp
        (self.repo / "a.txt").write_text(EDITED)
        old = gp.FILE_DIFF_RAW_LIMIT
        gp.FILE_DIFF_RAW_LIMIT = 100
        self.addCleanup(setattr, gp, "FILE_DIFF_RAW_LIMIT", old)
        status, code, r = self.error(file="a.txt", kind="net")
        self.assertEqual((status, code, r.headers["cache-control"]), (413, "file_diff_too_large", "no-store"))
        gp.FILE_DIFF_RAW_LIMIT = old
        real = self.session.backend.run
        from src.terminal.backends import Result
        self.session.backend.run = lambda *a, **k: Result(11, "", "fatal: /secret/place")
        status, code, r = self.error(file="a.txt", kind="net")
        self.assertEqual((code, "secret" in r.text), ("git_failed", False))
        self.session.backend.run = real

    def test_no_cache_validators_and_unborn_head(self) -> None:
        (self.repo / "a.txt").write_text(EDITED)
        r = self.request(file="a.txt", kind="net")
        self.assertNotIn("etag", r.headers)
        self.assertNotIn("last-modified", r.headers)
        empty = self.work / "empty"
        empty.mkdir()
        git(empty, "init", "-q", "-b", "main")
        self.assertEqual(self.error(path="empty", file="a.txt", kind="net")[:2], (409, "unborn_head"))


if __name__ == "__main__":
    unittest.main()
