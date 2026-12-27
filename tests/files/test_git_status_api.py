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

    # ------------------------------------------------------------------ active file state (header, same single poll)
    HEADER = "x-git-file-state"
    DIFF = "/api/files/git/diff"

    def poll(self, file="a.txt", kind="unstaged", validator=None, path="proj"):
        params = {"agent": AGENT, "root": "backend:atlas", "path": path}
        if file is not None:
            params["file"] = file
        if kind is not None:
            params["kind"] = kind
        return self.client.get(URL, params=params, headers={"If-None-Match": validator} if validator else {})

    def state(self, **kw):
        r = self.poll(**kw)
        self.assertEqual(r.status_code, 200, r.text)
        return r.headers[self.HEADER]

    def edit(self, text, name="a.txt"):
        (self.repo / name).write_text(text)

    def test_plain_status_has_no_file_state(self) -> None:
        self.assertNotIn(self.HEADER, self.get().headers)

    def test_file_state_header_is_opaque_and_versioned(self) -> None:
        self.edit("one\nmore\n")
        tag = self.state()
        self.assertRegex(tag, r"^fs1-[0-9a-f]{32}$")
        oids = git(self.repo, "rev-parse", "HEAD", "HEAD:a.txt").split()
        for secret in (*oids, "a.txt", "proj"):
            self.assertNotIn(secret, tag)

    def test_repeated_edits_with_the_same_status_change_only_the_file_state(self) -> None:
        self.edit("one\nx\n")
        first = self.poll()
        self.edit("one\ny\n")  # same size, same ` M` code
        second = self.poll(validator=first.headers["etag"])
        self.assertEqual(second.status_code, 304)  # the list did not change
        self.assertEqual(second.headers["etag"], first.headers["etag"])
        self.assertNotEqual(second.headers[self.HEADER], first.headers[self.HEADER])  # header present on a 304

    def test_unchanged_file_keeps_the_same_state(self) -> None:
        self.edit("one\nx\n")
        self.assertEqual(self.state(), self.state())

    def test_diff_response_is_the_baseline_of_the_poll(self) -> None:
        self.edit("one\nx\n")
        git(self.repo, "add", "a.txt")
        self.edit("one\nx\ny\n")
        for kind in ("staged", "unstaged", "net"):
            with self.subTest(kind=kind):
                d = self.client.get(self.DIFF, params={"agent": AGENT, "root": "backend:atlas", "path": "proj", "file": "a.txt", "kind": kind})
                self.assertEqual(d.status_code, 200, d.text)
                self.assertNotIn("file_state", d.text)
                self.assertEqual(d.headers[self.HEADER], self.state(kind=kind))

    def test_an_edit_after_the_diff_read_is_seen_by_the_next_poll(self) -> None:
        self.edit("one\nx\n")
        d = self.client.get(self.DIFF, params={"agent": AGENT, "root": "backend:atlas", "path": "proj", "file": "a.txt", "kind": "unstaged"})
        self.edit("one\ny\n")
        self.assertNotEqual(d.headers[self.HEADER], self.state())

    def test_other_kinds_and_branch_diffs_have_no_file_state(self) -> None:
        self.edit("one\nx\n")
        git(self.repo, "checkout", "-q", "-b", "topic")
        git(self.repo, "commit", "-q", "-am", "t")
        d = self.client.get(self.DIFF, params={"agent": AGENT, "root": "backend:atlas", "path": "proj", "file": "a.txt", "kind": "branch", "ref": "main"})
        self.assertNotIn(self.HEADER, d.headers)

    def test_modes_are_distinct_and_follow_their_own_inputs(self) -> None:
        self.edit("one\nx\n")
        git(self.repo, "add", "a.txt")
        staged, unstaged, net = (self.state(kind=k) for k in ("staged", "unstaged", "net"))
        self.assertEqual(len({staged, unstaged, net}), 3)
        self.edit("one\nxy\n")  # the working tree only
        self.assertEqual(self.state(kind="staged"), staged)
        self.assertNotEqual(self.state(kind="unstaged"), unstaged)
        self.assertNotEqual(self.state(kind="net"), net)
        git(self.repo, "add", "a.txt")  # the index only
        self.assertNotEqual(self.state(kind="staged"), staged)

    def test_disappearance_and_untracked_files_have_a_state(self) -> None:
        self.edit("one\nx\n")
        before = self.state()
        (self.repo / "a.txt").unlink()
        gone = self.state()
        self.assertNotEqual(gone, before)
        self.edit("one\nx\n")
        self.assertNotEqual(self.state(), gone)
        self.assertNotEqual(self.state(file="new.txt"), self.state(file="a.txt"))
        (self.repo / "new.txt").write_text("1")
        first = self.state(file="new.txt")
        (self.repo / "new.txt").write_text("2")
        self.assertNotEqual(self.state(file="new.txt"), first)

    def _tree(self) -> None:
        (self.repo / "d" / "sub").mkdir(parents=True)
        (self.repo / "d" / "x.txt").write_text("x")
        (self.repo / "d" / "sub" / "y.txt").write_text("y")
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-q", "-m", "tree")

    def test_a_directory_path_ignores_every_descendant(self) -> None:
        self._tree()
        for kind in ("staged", "unstaged", "net"):
            with self.subTest(kind=kind):
                before = self.state(file="d", kind=kind)
                (self.repo / "d" / "x.txt").write_text("changed")
                (self.repo / "d" / "sub" / "y.txt").write_text("changed too")
                (self.repo / "d" / "new.txt").write_text("n")
                git(self.repo, "add", "-A")
                self.assertEqual(self.state(file="d", kind=kind), before)
                git(self.repo, "reset", "-q", "--hard")
                git(self.repo, "clean", "-fdq")

    def test_descendants_with_control_characters_never_look_like_the_directory(self) -> None:
        self._tree()
        oid = git(self.repo, "rev-parse", "HEAD:d/x.txt").strip()
        forged = f"z\n100644 {oid} 0\td"  # a legal name whose tail reads like a record of `d`
        names = ["s\td", "t\tu\td", forged, "n\nm"]
        for kind in ("staged", "unstaged", "net"):
            with self.subTest(kind=kind):
                before = self.state(file="d", kind=kind)
                for i, n in enumerate(names):
                    (self.repo / "d" / n).write_text(str(i))
                git(self.repo, "add", "-A")
                self.assertEqual(self.state(file="d", kind=kind), before)
                git(self.repo, "commit", "-q", "-m", "ctl")
                for n in names:
                    (self.repo / "d" / n).write_text("changed")
                git(self.repo, "add", "-A")
                self.assertEqual(self.state(file="d", kind=kind), before)
                git(self.repo, "reset", "-q", "--hard", "HEAD~1")
                git(self.repo, "clean", "-fdq")

    def test_a_file_named_like_a_record_tail_keeps_its_own_state(self) -> None:
        (self.repo / "f").write_text("1")
        (self.repo / "q\tf").write_text("1")  # its record ends with `<TAB>f`
        git(self.repo, "add", ".")
        before = self.state(file="f", kind="staged")
        (self.repo / "q\tf").write_text("22")
        git(self.repo, "add", ".")
        self.assertEqual(self.state(file="f", kind="staged"), before)
        (self.repo / "f").write_text("22")
        git(self.repo, "add", ".")
        self.assertNotEqual(self.state(file="f", kind="staged"), before)

    def test_the_first_and_last_child_of_an_empty_directory_never_move_its_token(self) -> None:
        (self.repo / "e").mkdir()  # an existing empty directory (git does not track it)
        for kind in ("staged", "unstaged", "net"):
            with self.subTest(kind=kind):
                before = self.state(file="e", kind=kind)
                (self.repo / "e" / "k.txt").write_text("1")
                git(self.repo, "add", "e/k.txt")  # first child, staged
                self.assertEqual(self.state(file="e", kind=kind), before)
                git(self.repo, "commit", "-q", "-m", "first child")  # then committed
                self.assertEqual(self.state(file="e", kind=kind), before)
                git(self.repo, "rm", "-q", "--cached", "e/k.txt")  # last child, staged away (the directory stays on disk)
                self.assertEqual(self.state(file="e", kind=kind), before)
                git(self.repo, "commit", "-q", "-m", "last child")
                self.assertEqual(self.state(file="e", kind=kind), before)

    def test_exact_regular_file_transitions_still_move_the_token(self) -> None:
        for kind in ("staged", "net"):
            with self.subTest(kind=kind):
                absent = self.state(file="n.txt", kind=kind)
                (self.repo / "n.txt").write_text("1")
                git(self.repo, "add", "n.txt")
                added = self.state(file="n.txt", kind=kind)
                self.assertNotEqual(added, absent)
                git(self.repo, "commit", "-q", "-m", "add n")
                committed = self.state(file="n.txt", kind=kind)
                self.assertNotEqual(committed, added)
                git(self.repo, "rm", "-q", "-f", "n.txt")
                self.assertNotEqual(self.state(file="n.txt", kind=kind), committed)
                git(self.repo, "reset", "-q", "--hard", "HEAD~1")

    def test_an_indexed_directory_absent_on_disk_ignores_its_children(self) -> None:
        self._tree()
        import shutil
        shutil.rmtree(self.repo / "d")
        before = {k: self.state(file="d", kind=k) for k in ("staged", "unstaged", "net")}
        git(self.repo, "rm", "-q", "-r", "--cached", "d/sub")
        git(self.repo, "reset", "-q", "--hard", "HEAD")
        shutil.rmtree(self.repo / "d")
        git(self.repo, "rm", "-q", "--cached", "d/x.txt")
        for k, v in before.items():
            self.assertEqual(self.state(file="d", kind=k), v, k)

    def test_a_directory_state_is_stable_and_not_a_file_state(self) -> None:
        self._tree()
        self.assertEqual(self.state(file="d", kind="net"), self.state(file="d", kind="net"))
        self.assertNotEqual(self.state(file="d", kind="net"), self.state(file="a.txt", kind="net"))

    def test_a_file_replaced_by_a_directory_is_a_stable_marker(self) -> None:
        (self.repo / "a.txt").unlink()
        (self.repo / "a.txt").mkdir()
        (self.repo / "a.txt" / "c").write_text("1")
        before = self.state(kind="net")
        (self.repo / "a.txt" / "c").write_text("22")
        (self.repo / "a.txt" / "e").write_text("3")
        self.assertEqual(self.state(kind="net"), before)
        self.assertNotEqual(before, self.state(file="b.txt", kind="net"))

    def test_a_directory_replaced_by_a_file_is_a_file_state(self) -> None:
        self._tree()
        import shutil
        shutil.rmtree(self.repo / "d")
        (self.repo / "d").write_text("1")
        first = self.state(file="d")
        (self.repo / "d").write_text("22")
        self.assertNotEqual(self.state(file="d"), first)

    def test_symlinks_are_exact_and_do_not_follow(self) -> None:
        (self.repo / "real").mkdir()
        (self.repo / "real" / "f").write_text("1")
        (self.repo / "ln").symlink_to("real")
        (self.repo / "fl").symlink_to("a.txt")
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-q", "-m", "links")
        for name in ("ln", "fl", "ln/f"):
            with self.subTest(name=name):
                before = self.state(file=name, kind="net")
                (self.repo / "real" / "f").write_text("22")
                self.edit("one\nmore\n")
                self.assertEqual(self.state(file=name, kind="net"), before)

    def test_pathspec_magic_is_literal(self) -> None:
        self._tree()
        for name in ("*", "d/*", ":(top)d", "d/x.tx?", "[a].txt"):
            with self.subTest(name=name):
                before = self.state(file=name, kind="net")
                self.edit("one\nmore\n")
                (self.repo / "d" / "x.txt").write_text("changed")
                self.assertEqual(self.state(file=name, kind="net"), before)
                git(self.repo, "reset", "-q", "--hard")

    def test_a_large_directory_is_bounded_and_does_not_fail(self) -> None:
        (self.repo / "big").mkdir()
        for i in range(600):
            (self.repo / "big" / ("n" * 80 + str(i))).write_text("1")
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-q", "-m", "big")
        before = self.state(file="big", kind="net")
        (self.repo / "big" / ("n" * 80 + "5")).write_text("22")
        self.assertEqual(self.state(file="big", kind="net"), before)

    def test_a_conflicted_file_state_follows_its_own_stages(self) -> None:
        git(self.repo, "checkout", "-q", "-b", "other")
        self.edit("other\n")
        git(self.repo, "commit", "-q", "-am", "o")
        git(self.repo, "checkout", "-q", "main")
        self.edit("main\n")
        git(self.repo, "commit", "-q", "-am", "m")
        try:
            git(self.repo, "merge", "other")
        except Exception:
            pass
        self.assertRegex(self.state(kind="net"), r"^fs1-")

    def test_a_change_to_another_file_does_not_change_the_state(self) -> None:
        self.edit("one\nx\n")
        before = self.state()
        self.edit("two\nx\n", "b.txt")
        self.assertEqual(self.state(), before)

    def test_protected_file_is_refused_and_a_hidden_edit_is_invisible(self) -> None:
        self.session.rules = Mock(reason=lambda path, cwd=".": "secret" if "vault" in path else None)
        (self.repo / "vault").mkdir()
        (self.repo / "vault" / "u").write_text("u")
        r = self.poll(file="vault/u")  # the project is resolved first (that is what says the path is protected), nothing more runs
        self.assertEqual((r.status_code, r.json()["code"]), (403, "protected_path"))
        self.assertNotIn(self.HEADER, r.headers)
        self.assertNotIn("file_panel_git_status", self.audit.read_text())
        d = self.client.get(self.DIFF, params={"agent": AGENT, "root": "backend:atlas", "path": "proj", "file": "vault/u", "kind": "net"})
        self.assertEqual(d.status_code, 403)
        self.assertNotIn("file_panel_git_file_state", self.audit.read_text())

    def _diff(self, file="a.txt", kind="net"):
        return self.client.get(self.DIFF, params={"agent": AGENT, "root": "backend:atlas", "path": "proj", "file": file, "kind": kind})

    def _runs(self, call) -> list[str]:
        before = self.audit.read_text().splitlines() if self.audit.exists() else []
        call()
        return [line for line in self.audit.read_text().splitlines()[len(before):]]

    def test_a_local_diff_read_is_three_runs_with_the_baseline_in_the_diff_script(self) -> None:
        self.edit("one\nx\n")
        git(self.repo, "add", "a.txt")
        self.edit("one\nx\ny\n")
        for kind in ("staged", "unstaged", "net"):
            with self.subTest(kind=kind):
                lines = self._runs(lambda: self.assertEqual(self._diff(kind=kind).status_code, 200))
                self.assertEqual(len(lines), 3, lines)  # project root, common dir, the diff: as before any baseline
                self.assertEqual(sum("file_panel_git_file_diff" in line for line in lines), 1)
                self.assertFalse(any("file_panel_git_file_state" in line for line in lines))

    def test_a_refused_local_diff_has_no_state_and_no_extra_runs(self) -> None:
        (self.repo / "new.txt").write_text("1")  # untracked: nothing to diff
        for kind in ("staged", "unstaged", "net"):
            with self.subTest(kind=kind):
                holder = []
                lines = self._runs(lambda: holder.append(self._diff(file="new.txt", kind=kind)))
                self.assertNotEqual(holder[0].status_code, 200)
                self.assertNotIn(self.HEADER, holder[0].headers)
                self.assertLessEqual(len(lines), 3, lines)

    def test_baselines_of_deletions_and_additions_equal_the_poll(self) -> None:
        git(self.repo, "rm", "-q", "b.txt")
        (self.repo / "c.txt").write_text("c")
        git(self.repo, "add", "c.txt")
        for name, kind in (("b.txt", "staged"), ("b.txt", "net"), ("c.txt", "staged"), ("c.txt", "net"), ("c.txt", "unstaged")):
            with self.subTest(file=name, kind=kind):
                d = self._diff(file=name, kind=kind)
                if d.status_code == 200:
                    self.assertEqual(d.headers[self.HEADER], self.state(file=name, kind=kind))

    def test_a_poll_is_the_same_three_audited_runs_as_a_plain_status(self) -> None:
        self.get()
        plain = self.audit.read_text().count("\n")
        self.poll()
        self.assertEqual(self.audit.read_text().count("\n") - plain, plain)
        self.assertEqual(self.audit.read_text().count("file_panel_git_status"), 2)

    def test_bad_pairs_kinds_and_paths_are_400_before_any_backend(self) -> None:
        self.session.backend.run = Mock(side_effect=AssertionError("must not run"))
        cases = [dict(file="a.txt", kind=None), dict(file=None, kind="net"), dict(file="a.txt", kind="branch"),
                 dict(file="a.txt", kind="commit"), dict(file="a.txt", kind="bogus"), dict(file="../x", kind="net"),
                 dict(file="/etc/passwd", kind="net"), dict(file=".git/config", kind="net"), dict(file="a\nb", kind="net")]
        for case in cases:
            with self.subTest(case=case):
                r = self.poll(**case)
                self.assertEqual(r.status_code, 400, r.text)
                self.assertNotIn(self.HEADER, r.headers)

    def test_revoked_grant_error_and_audit_failure_have_no_state_and_no_304(self) -> None:
        self.edit("one\nx\n")
        r = self.poll()
        with patch("src.service.files.audit_writable", return_value=False):
            blocked = self.poll(validator=r.headers["etag"])
        self.assertEqual(blocked.status_code, 403)
        self.assertNotIn(self.HEADER, blocked.headers)
        (self.work / "plain").mkdir()
        self.assertEqual(self.poll(path="plain", validator="*").status_code, 400)
        self.grants._grants.clear()
        denied = self.poll(validator=r.headers["etag"])
        self.assertEqual(denied.status_code, 403)
        self.assertNotIn(self.HEADER, denied.headers)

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
