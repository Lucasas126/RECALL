"""GET /api/files/git/status over HTTP with real synthetic repositories: grant, audit, filtering, limits, exclusions."""
from __future__ import annotations

import os
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault("RECALL_SESSION_SECRET", "x")

from src.terminal.backends import Result
from tests.files.test_file_panel_api import AGENT, PanelFixture
from tests.files.test_git_projects import GIT, Session, git

URL = "/api/files/git/status"


@unittest.skipUnless(GIT, "git is not installed")
class StatusApiTests(PanelFixture):
    def setUp(self) -> None:
        super().setUp()
        self.work = self.tmp / "work"
        self.work.mkdir()
        self.audit = self.tmp / "audit.jsonl"
        self.session = Session(self.work, self.audit)
        self.sessions["user-a"] = {"atlas": self.session}
        self.repo = self.work / "proj"
        self.repo.mkdir()
        git(self.repo, "init", "-q", "-b", "main")
        (self.repo / "a.txt").write_text("one\n")
        (self.repo / "b.txt").write_text("two\n")
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-q", "-m", "first")
        self.client.post("/api/files/grant", params={"agent": AGENT}, json={"backend": "atlas"})

    def get(self, path="proj", root="backend:atlas"):
        return self.client.get(URL, params={"agent": AGENT, "root": root, "path": path})

    def test_denied_without_grant_and_nothing_runs(self) -> None:
        self.grants._grants.clear()
        self.session.backend.run = Mock(side_effect=AssertionError("must not run"))
        r = self.get()
        self.assertEqual((r.status_code, r.json()), (403, {"error": "approval_required", "backend": "atlas"}))

    def test_sources_and_unknown_roots_are_refused(self) -> None:
        self.session.backend.run = Mock(side_effect=AssertionError("must not run"))
        self.assertEqual(self.get(root="notes").status_code, 400)
        self.assertEqual(self.get(root="backend:unknown").status_code, 404)

    def test_clean_tree_is_not_called_clean(self) -> None:
        r = self.get()
        self.assertEqual(r.status_code, 200, r.text)
        body = r.json()
        self.assertEqual(body["head"]["branch"], "main")
        self.assertEqual((body["entries"], body["partial"], body["exclusions"]), ([], False, ["submodules"]))
        self.assertNotIn("clean", body)
        self.assertIn("file_panel_git_status", self.audit.read_text())

    def test_staged_unstaged_rename_untracked(self) -> None:
        (self.repo / "a.txt").write_text("one\nmore\n")
        git(self.repo, "add", "a.txt")
        (self.repo / "a.txt").write_text("one\nmore\nagain\n")
        git(self.repo, "mv", "b.txt", "c.txt")
        (self.repo / "dir").mkdir()
        (self.repo / "dir" / "x").write_text("x")
        body = self.get().json()
        by = {e["path"]: e for e in body["entries"]}
        self.assertEqual((by["a.txt"]["staged"], by["a.txt"]["unstaged"]), ("modified", "modified"))
        self.assertEqual((by["c.txt"]["kind"], by["c.txt"]["orig_path"]), ("renamed", "b.txt"))
        self.assertEqual((by["dir"]["kind"], by["dir"]["is_dir"]), ("untracked", True))
        self.assertEqual(len(body["entries"]), 3)

    def test_subfolder_project_paths_are_rooted_at_the_project(self) -> None:
        inner = self.work / "group" / "inner"
        inner.mkdir(parents=True)
        git(inner, "init", "-q", "-b", "main")
        (inner / "n.txt").write_text("n")
        r = self.get("group/inner")
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual([e["path"] for e in r.json()["entries"]], ["n.txt"])

    def test_protected_rename_side_hides_the_entry_and_marks_partial(self) -> None:
        self.session.rules = Mock(reason=lambda path, cwd=".": "secret" if "vault" in path else None)
        (self.repo / "vault").mkdir()
        git(self.repo, "mv", "a.txt", "vault/a.txt")
        git(self.repo, "mv", "b.txt", "pub.txt")
        (self.repo / "vault" / "u").write_text("u")
        r = self.get()
        body = r.json()
        self.assertEqual([e["path"] for e in body["entries"]], ["pub.txt"])
        self.assertTrue(body["partial"])
        self.assertNotIn("vault", r.text)
        self.assertNotIn("a.txt", r.text)

    def test_conflict_unborn_and_detached(self) -> None:
        git(self.repo, "checkout", "-q", "-b", "side")
        (self.repo / "a.txt").write_text("side\n")
        git(self.repo, "commit", "-qam", "side")
        git(self.repo, "checkout", "-q", "main")
        (self.repo / "a.txt").write_text("main\n")
        git(self.repo, "commit", "-qam", "main")
        subprocess_run = __import__("subprocess").run
        subprocess_run([GIT, "merge", "side"], cwd=self.repo, env={**os.environ, "GIT_CONFIG_GLOBAL": "/dev/null",
                        "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid", "GIT_COMMITTER_NAME": "t",
                        "GIT_COMMITTER_EMAIL": "t@example.invalid"}, capture_output=True)
        entry = self.get().json()["entries"][0]
        self.assertEqual((entry["kind"], entry["path"], entry["conflict"]), ("conflict", "a.txt", "UU"))
        git(self.repo, "merge", "--abort")
        git(self.repo, "checkout", "-q", "--detach")
        head = self.get().json()["head"]
        self.assertEqual((head["state"], head["branch"]), ("detached", None))
        fresh = self.work / "fresh"
        fresh.mkdir()
        git(fresh, "init", "-q", "-b", "trunk")
        head = self.get("fresh").json()["head"]
        self.assertEqual((head["state"], head["branch"], head["commit"]), ("unborn", "trunk", None))

    def test_submodule_is_excluded_and_declared(self) -> None:
        sub = self.work / "sub"
        sub.mkdir()
        git(sub, "init", "-q", "-b", "main")
        (sub / "f").write_text("x")
        git(sub, "add", ".")
        git(sub, "commit", "-q", "-m", "s")
        git(self.repo, "-c", "protocol.file.allow=always", "submodule", "add", "-q", str(sub), "mod")
        git(self.repo, "commit", "-q", "-m", "m")
        (self.repo / "mod" / "f").write_text("changed")
        body = self.get().json()
        self.assertEqual(body["entries"], [])
        self.assertEqual(body["exclusions"], ["submodules"])
        self.assertNotIn("clean", body)

    def test_overflow_and_truncation_are_errors(self) -> None:
        for i in range(40):
            (self.repo / f"u{i}.txt").write_text("x")
        with patch("src.service.git_projects.STATUS_RAW_LIMIT", 100):
            r = self.get()
        self.assertEqual((r.status_code, r.json()["code"]), (413, "status_too_large"))
        real = self.session.backend.run

        def cut(command, cwd, timeout, stdin=None):
            out = real(command, cwd, timeout, stdin)
            return Result(out.exit_code, out.stdout, out.stderr, truncated=out.stdout.startswith("@STATUS"))

        self.session.backend.run = cut
        r = self.get()
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.json()["code"], "unsupported_layout")

    def test_too_many_entries_is_413_not_a_parse_error(self) -> None:
        for i in range(6):
            (self.repo / f"u{i}.txt").write_text("x")
        with patch("src.service.git_projects.STATUS_MAX_ENTRIES", 3):
            r = self.get()
        self.assertEqual((r.status_code, r.json()["code"]), (413, "status_too_large"))

    def test_invalid_wire_data_is_a_generic_error(self) -> None:
        real = self.session.backend.run

        def bad(command, cwd, timeout, stdin=None):
            out = real(command, cwd, timeout, stdin)
            if out.stdout.startswith("@STATUS"):
                return Result(out.exit_code, out.stdout.replace("@END\n", "@END"))  # newline lost
            return out

        self.session.backend.run = bad
        r = self.get()
        self.assertEqual((r.status_code, r.json()["code"]), (502, "status_unreadable"))
        self.assertNotIn("@STATUS", r.text)

    def test_wire_ends_with_newline_from_a_real_backend(self) -> None:
        from src.service.git_project_scripts import STATUS, assign
        git_dir = str(self.repo / ".git")
        script = assign(base=str(self.work), root=str(self.repo), gitdir=git_dir, common=git_dir, limit=65536) + STATUS
        out = self.session.backend.run(script, str(self.work), 30)
        self.assertEqual(out.exit_code, 0)
        self.assertTrue(out.stdout.startswith("@STATUS 1\n@BYTES ") and out.stdout.endswith("\n@END\n"))

    def test_partial_clone_is_reported_explicitly(self) -> None:
        cfg = self.repo / ".git" / "config"
        cfg.write_text(cfg.read_text() + "[extensions]\n\tpartialclone = origin\n")
        r = self.get()
        self.assertEqual((r.status_code, r.json()["code"]), (400, "partial_clone_unsupported"))

    def conditional(self, validator, path="proj"):
        return self.client.get(URL, params={"agent": AGENT, "root": "backend:atlas", "path": path},
                               headers={"If-None-Match": validator} if validator is not None else {})

    def test_plain_get_has_a_private_validator_and_the_same_body(self) -> None:
        r = self.get()
        self.assertEqual(r.status_code, 200)
        self.assertRegex(r.headers["etag"], r'^W/"gs1-[0-9a-f]{32}"$')
        self.assertEqual(r.headers["cache-control"], "private, no-store")
        self.assertEqual(set(r.json()), {"root", "path", "head", "upstream", "ahead", "behind", "entries", "partial", "exclusions"})

    def test_unchanged_status_answers_304_without_a_body(self) -> None:
        tag = self.get().headers["etag"]
        before = self.audit.read_text().count("file_panel_git_status")
        r = self.conditional(tag)
        self.assertEqual((r.status_code, r.content), (304, b""))
        self.assertEqual(r.headers["etag"], tag)
        self.assertEqual(r.headers["cache-control"], "private, no-store")
        self.assertEqual(self.audit.read_text().count("file_panel_git_status"), before + 1)

    def test_changed_status_answers_200_with_a_new_validator(self) -> None:
        tag = self.get().headers["etag"]
        (self.repo / "new.txt").write_text("x")
        r = self.conditional(tag)
        self.assertEqual(r.status_code, 200)
        self.assertNotEqual(r.headers["etag"], tag)
        self.assertEqual(self.conditional(r.headers["etag"]).status_code, 304)
        git(self.repo, "add", "new.txt")
        self.assertEqual(self.conditional(r.headers["etag"]).status_code, 200)

    def test_validator_depends_on_the_project_path(self) -> None:
        inner = self.work / "inner"
        inner.mkdir()
        git(inner, "init", "-q", "-b", "main")
        tag = self.get().headers["etag"]
        self.assertNotEqual(self.get("inner").headers["etag"], tag)
        self.assertEqual(self.conditional(tag, "inner").status_code, 200)

    def test_hidden_only_change_keeps_the_public_validator(self) -> None:
        self.session.rules = Mock(reason=lambda path, cwd=".": "secret" if "vault" in path else None)
        tag = self.get().headers["etag"]
        (self.repo / "vault").mkdir()
        (self.repo / "vault" / "u").write_text("u")
        r = self.conditional(tag)
        self.assertEqual(r.status_code, 200)  # partial flips to true: that is public
        (self.repo / "vault" / "v").write_text("v")
        tag = r.headers["etag"]
        self.assertEqual(self.conditional(tag).status_code, 304)
        self.assertNotIn("vault", self.get().text)

    def test_revoked_grant_and_errors_are_never_304(self) -> None:
        tag = self.get().headers["etag"]
        self.grants._grants.clear()
        self.session.backend.run = Mock(side_effect=AssertionError("must not run"))
        r = self.conditional(tag)
        self.assertEqual(r.status_code, 403)
        self.assertNotIn("etag", r.headers)
        self.assertEqual(self.conditional("*").status_code, 403)

    def test_error_from_the_repository_is_never_304(self) -> None:
        (self.work / "plain").mkdir()
        r = self.conditional("*", "plain")
        self.assertEqual((r.status_code, r.json()["code"]), (400, "not_git_repository"))
        self.assertNotIn("etag", r.headers)

    def test_unwritable_audit_blocks_before_a_304(self) -> None:
        tag = self.get().headers["etag"]
        with patch("src.service.files.audit_writable", return_value=False):
            self.assertEqual(self.conditional(tag).status_code, 403)

    def test_malformed_or_other_validators_get_the_full_answer(self) -> None:
        tag = self.get().headers["etag"]
        for bad in ("", "garbage", tag.replace("gs1-", "gs2-"), tag[:-2] + '"', "W/", "," , tag + "x", '"' + "0" * 40 + '"'):
            with self.subTest(bad=bad):
                self.assertEqual(self.conditional(bad).status_code, 200)

    def test_validator_lists_wildcard_and_strong_form_match(self) -> None:
        tag = self.get().headers["etag"]
        self.assertEqual(self.conditional('"other", ' + tag).status_code, 304)
        self.assertEqual(self.conditional(tag[2:]).status_code, 304)
        self.assertEqual(self.conditional("*").status_code, 304)

    def test_response_sizes_of_a_synthetic_status(self) -> None:
        for i in range(200):
            (self.repo / f"file{i:03}.txt").write_text("x")
        full = self.get()
        short = self.conditional(full.headers["etag"])
        self.assertEqual((full.status_code, short.status_code), (200, 304))
        self.assertGreater(len(full.content), 50 * len(short.content) + 1000)

    def test_hostile_inputs(self) -> None:
        self.session.backend.run = Mock(side_effect=AssertionError("must not run"))
        for path in ("../x", "/etc", "a/../../b", "p\x00q", "p\nq"):
            with self.subTest(path=path):
                self.assertIn(self.get(path).status_code, (400, 403, 404))

    def test_not_a_repository_and_not_root(self) -> None:
        (self.work / "plain").mkdir()
        self.assertEqual(self.get("plain").json()["code"], "not_git_repository")
        (self.repo / "sub").mkdir()
        self.assertEqual(self.get("proj/sub").json()["code"], "not_project_root")


if __name__ == "__main__":
    unittest.main()
