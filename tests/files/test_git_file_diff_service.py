"""Internal single-file diff service (`FilePanel.git_file_diff`): scope, grants, protected paths, validation, real repositories."""
from __future__ import annotations

import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

os.environ.setdefault("RECALL_SESSION_SECRET", "x")

from src.service.files import FileError, FileGrants, FilePanel
from src.service.git_projects import FILE_DIFF_KINDS
from src.terminal.backends import Result
from tests.files.test_file_panel_api import AGENT
from tests.files.test_git_projects import GIT, Session, git

LINES = "".join(f"line {i}\n" for i in range(1, 21))


@unittest.skipUnless(GIT, "git is not installed")
class FileDiffServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.work = self.tmp / "work"
        self.work.mkdir()
        self.audit = self.tmp / "audit.jsonl"
        self.session = Session(self.work, self.audit)
        self.panel = FilePanel("user-a", AGENT, Mock(names=lambda: []), {"atlas": self.session}, FileGrants(), "sid")
        self.panel.grant("atlas")
        self.repo = self.work / "proj"
        self.repo.mkdir()
        git(self.repo, "init", "-q", "-b", "main")
        (self.repo / "a.txt").write_text(LINES)
        (self.repo / "secret.txt").write_text(LINES)
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-q", "-m", "first")

    def diff(self, kind="net", file="a.txt", path="proj", root="backend:atlas", panel=None, **kw):
        return (panel or self.panel).git_file_diff(root, path, file, kind, **kw)

    def refused(self, *args, **kw) -> FileError:
        with self.assertRaises(FileError) as caught:
            self.diff(*args, **kw)
        return caught.exception

    def code(self, *args, **kw):
        err = self.refused(*args, **kw)
        return err.status, err.body.get("code")

    def never_runs(self):
        self.session.backend.run = Mock(side_effect=AssertionError("must not run"))

    def edit(self, text=None):
        (self.repo / "a.txt").write_text(text or LINES.replace("line 10\n", "ten\n"))

    def commit(self, message="c"):
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", message)
        return git(self.repo, "rev-parse", "HEAD")

    def added(self, body):
        return [line["text"] for h in body["diff"]["hunks"] for line in h["lines"] if line["kind"] == "added"]

    # ------------------------------------------------------------------ supported kinds
    def test_worktree_kinds(self) -> None:
        self.edit()
        body = self.diff("unstaged")
        self.assertEqual((body["kind"], body["file"], body["changed"], self.added(body)), ("unstaged", "a.txt", True, ["ten"]))
        self.assertEqual(body["head"], git(self.repo, "rev-parse", "HEAD"))
        self.assertNotIn("limitations", body)
        self.assertEqual(self.diff("staged", **{})["changed"], False)  # nothing staged yet
        git(self.repo, "add", "a.txt")
        staged = self.diff("staged")
        self.assertEqual((staged["changed"], staged["old_mode"], staged["new_mode"], self.added(staged)), (True, "100644", "100644", ["ten"]))
        self.assertEqual(staged["head"], git(self.repo, "rev-parse", "HEAD"))
        net = self.diff("net")
        self.assertEqual((net["head"], self.added(net)), (git(self.repo, "rev-parse", "HEAD"), ["ten"]))
        self.assertEqual(len(net["diff"]["hunks"][0]["lines"]), 8)  # 3 lines of context

    def test_branch_kind_is_merge_base_to_head_and_ignores_uncommitted_changes(self) -> None:
        base = git(self.repo, "rev-parse", "HEAD")
        git(self.repo, "branch", "topic")
        self.edit()
        head = self.commit()
        (self.repo / "a.txt").write_text("dirty\n")
        body = self.diff("branch", ref="topic")
        self.assertEqual((body["reference"], body["merge_base"], body["head"], self.added(body)), ({"name": "topic", "commit": base}, base, head, ["ten"]))
        self.assertEqual(self.diff("branch", ref="topic", file="secret.txt")["changed"], False)
        self.assertEqual(self.diff("branch")["reference"]["name"], "main")  # the default reference

    def test_commit_kind_default_first_and_second_parent_and_root(self) -> None:
        root = git(self.repo, "rev-parse", "HEAD")
        git(self.repo, "switch", "-q", "-c", "side")
        (self.repo / "a.txt").write_text(LINES.replace("line 2\n", "side\n"))
        side = self.commit("side")
        git(self.repo, "switch", "-q", "main")
        self.edit()
        main = self.commit("main")
        git(self.repo, "merge", "-q", "--no-ff", "--no-edit", "side")
        merge = git(self.repo, "rev-parse", "HEAD")
        first = self.diff("commit", commit=merge)
        self.assertEqual((first["parent"], first["base"], self.added(first)), (1, main, ["side"]))
        second = self.diff("commit", commit=merge, parent="2")
        self.assertEqual((second["parent"], second["base"], self.added(second)), (2, side, ["ten"]))
        added = self.diff("commit", commit=root, file="a.txt")  # a root commit: a regular addition against the empty tree
        self.assertEqual((added["parent"], added["old_mode"], added["changed"]), (None, None, True))
        self.assertEqual(self.diff("commit", commit=main, parent="")["parent"], 1)

    def test_binary_unchanged_and_mode_only(self) -> None:
        (self.repo / "img.bin").write_bytes(b"\0\1old")
        self.commit("bin")
        (self.repo / "img.bin").write_bytes(b"\0\1new")
        body = self.diff("net", "img.bin")
        self.assertEqual((body["diff"]["binary"], body["diff"]["hunks"], body["diff"]["additions"]), (True, [], None))
        self.assertNotIn("patch", str(body))
        clean = self.diff("net", "secret.txt")
        self.assertEqual((clean["changed"], clean["diff"]), (False, None))
        git(self.repo, "update-index", "--chmod=+x", "secret.txt")
        mode = self.diff("staged", "secret.txt")
        self.assertEqual((mode["changed"], mode["old_mode"], mode["new_mode"], mode["diff"]["hunks"]), (True, "100644", "100755", []))

    def test_special_character_paths_are_literal(self) -> None:
        for name in ("sp ace.txt", "[a]*.txt", "-dash.txt", "caf\u00e9.txt", "d i r/in.txt"):
            (self.repo / name).parent.mkdir(exist_ok=True)
            (self.repo / name).write_text("one\n")
        self.commit("names")
        for name in ("sp ace.txt", "[a]*.txt", "-dash.txt", "caf\u00e9.txt", "d i r/in.txt"):
            (self.repo / name).write_text("two\n")
            with self.subTest(name=name):
                self.assertEqual(self.added(self.diff("net", name)), ["two"])
        self.assertEqual(self.code("net", "*.txt"), (404, "file_diff_not_found"))

    def test_the_project_may_be_a_linked_worktree_and_audit_records_the_tool(self) -> None:
        git(self.repo, "worktree", "add", "-q", "-b", "topic", str(self.work / "wt"))
        (self.work / "wt" / "a.txt").write_text("changed\n")
        self.assertEqual(self.diff("unstaged", path="wt")["changed"], True)
        self.assertIn("file_panel_git_file_diff", self.audit.read_text(encoding="utf-8"))

    # ------------------------------------------------------------------ unsupported and fixed errors
    def test_unsupported_cases_are_refused_explicitly(self) -> None:
        self.edit()
        git(self.repo, "mv", "secret.txt", "moved.txt")
        (self.repo / "new.txt").write_text("x\n")
        git(self.repo, "add", "new.txt")
        for kind in ("staged", "net", "unstaged"):
            for name in ("secret.txt", "moved.txt", "new.txt"):
                if (kind, name) in (("staged", "new.txt"), ("net", "new.txt"), ("unstaged", "new.txt"), ("staged", "moved.txt"), ("unstaged", "moved.txt"), ("net", "moved.txt")):
                    continue  # a genuine staged addition or rename is shown (see their own tests)
                with self.subTest(kind=kind, name=name):
                    self.assertEqual(self.code(kind, name)[1], "file_diff_unsupported")
        self.commit("rename")
        os.symlink("a.txt", self.repo / "link")
        self.commit("link")
        self.assertEqual(self.code("net", "link"), (400, "file_diff_unsupported"))
        self.assertEqual(self.code("net", "missing.txt"), (404, "file_diff_not_found"))

    def test_git_level_errors_are_fixed(self) -> None:
        git(self.repo, "branch", "topic")
        self.assertEqual(self.code("branch", ref="nope"), (404, "reference_not_found"))
        self.assertEqual(self.code("commit", commit="0" * 40), (404, "commit_not_found"))
        other = git(self.repo, "rev-parse", "HEAD^{tree}")
        self.assertEqual(self.code("commit", commit=other), (404, "commit_not_found"))
        self.assertEqual(self.code("commit", commit=git(self.repo, "rev-parse", "HEAD"), parent="2"), (400, "invalid_parent"))
        (self.repo / "a.txt").write_text(LINES.replace("line 10\n", "x" * 3000 + "\n"))
        with patch("src.service.git_projects.FILE_DIFF_RAW_LIMIT", 100):
            self.assertEqual(self.code("net"), (413, "file_diff_too_large"))

    # ------------------------------------------------------------------ validation before any backend
    def test_invalid_requests_never_reach_the_backend(self) -> None:
        self.never_runs()
        head = "a" * 40
        cases = [
            dict(kind="other"), dict(kind=""), dict(kind=None), dict(kind="net", ref="main"), dict(kind="net", commit=head),
            dict(kind="net", parent="1"), dict(kind="branch", commit=head), dict(kind="branch", parent="1"),
            dict(kind="commit", ref="main", commit=head), dict(kind="commit", commit="HEAD"), dict(kind="commit", commit=""),
            dict(kind="commit", commit=head.upper()), dict(kind="commit", commit=head, parent="0"),
            dict(kind="commit", commit=head, parent="x"), dict(kind="commit", commit=head, parent="1000"),
            dict(kind="commit", commit=head, parent="1; touch x"), dict(kind="branch", ref="-x"), dict(kind="branch", ref="a\nb"),
            dict(kind="staged", ref="x"),
        ]
        for case in cases:
            with self.subTest(case=case):
                err = self.refused(**case)
                self.assertEqual(err.status, 400)
                self.assertNotIn("touch", str(err))
        for bad in ("", "/a.txt", "../a.txt", "a/../b", "./a.txt", "a//b", "a/", ".", "..", "a\nb", "a\x00b", ".git/config", "x/.GIT/y",
                    "a\\..\\b".replace("\\", "/") + "/../", 1, None):
            with self.subTest(file=bad):
                self.assertEqual(self.code("net", bad)[0], 400)
        self.assertEqual(self.code("net", "a.txt", path="../elsewhere")[0], 400)

    def test_error_text_never_echoes_input_or_git_output(self) -> None:
        secret = "SECRET-NAME"
        for kw in (dict(kind="branch", ref="x\n" + secret), dict(kind="commit", commit=secret), dict(file="../" + secret),
                   dict(kind="net", parent=secret)):
            with self.subTest(kw=kw):
                self.assertNotIn(secret, str(self.refused(**kw)))
        self.assertNotIn("secret", str(self.refused("net", "missing-secret.txt")).lower().replace("file_diff_not_found", ""))

    # ------------------------------------------------------------------ protected paths and grants
    def test_protected_file_never_invokes_the_diff_script(self) -> None:
        self.session.rules = Mock(reason=lambda path, cwd=".": "protected" if "secret" in path else None)
        calls = []
        real = self.session.backend.run

        def spy(command, *a, **kw):
            calls.append("FILE_DIFF" if "@NETDIFF" in command or "@COMMITFILEDIFF" in command or "@BRANCHDIFF" in command
                         or "@STAGEDDIFF" in command or "@UNSTAGEDDIFF" in command else "scope")
            return real(command, *a, **kw)

        self.session.backend.run = spy
        for kind, extra in (("net", {}), ("staged", {}), ("unstaged", {}), ("branch", {}),
                            ("commit", dict(commit=git(self.repo, "rev-parse", "HEAD")))):
            with self.subTest(kind=kind):
                self.assertEqual(self.code(kind, "secret.txt", **extra), (403, "protected_path"))
                self.assertEqual(self.code(kind, "sub/../secret.txt", **extra)[0], 400)
        self.assertNotIn("FILE_DIFF", calls)
        self.assertEqual(self.diff("net")["changed"], False)  # a visible file still works
        self.assertIn("FILE_DIFF", calls)

    def spy_runs(self):
        calls = []
        real = self.session.backend.run

        def spy(command, *a, **kw):
            calls.append("FILE_DIFF" if any(f"@{t}DIFF" in command for t in ("STAGED", "UNSTAGED", "NET", "BRANCH")) or "@COMMITFILEDIFF" in command
                         else "scope")
            return real(command, *a, **kw)

        self.session.backend.run = spy
        return calls

    def test_a_symlinked_alias_of_a_protected_file_is_not_diffed(self) -> None:
        """A tracked symlink to a protected file is `file_diff_unsupported`; a protected name is refused before any script."""
        os.symlink("secret.txt", self.repo / "alias.txt")
        self.commit("alias")
        (self.repo / "secret.txt").write_text("SECRET-CONTENT\n")
        self.session.rules = Mock(reason=lambda path, cwd=".": "protected" if "secret" in path else None)
        calls = self.spy_runs()
        for kind, extra in (("net", {}), ("unstaged", {}), ("staged", {}), ("branch", {}),
                            ("commit", dict(commit=git(self.repo, "rev-parse", "HEAD")))):
            with self.subTest(kind=kind):
                err = self.refused(kind, "alias.txt", **extra)
                self.assertEqual((err.status, err.body.get("code")), (400, "file_diff_unsupported"))
                self.assertNotIn("SECRET", str(err.body))
        # a path through a symlinked directory is just another literal name: it is not in Git, so it is never read from disk
        os.symlink("..", self.repo / "up")
        self.assertEqual(self.code("net", "up/proj/a.txt")[1], "file_diff_not_found")
        self.assertNotIn("SECRET", self.audit.read_text(encoding="utf-8"))
        self.assertTrue(calls)

    def test_a_protected_name_is_refused_whatever_its_spelling_and_runs_no_diff(self) -> None:
        self.session.rules = Mock(reason=lambda path, cwd=".": "protected" if "secret" in path.lower() else None)
        calls = self.spy_runs()
        for spelling in ("secret.txt", "SECRET.txt", "sub/secret.txt"):
            with self.subTest(spelling=spelling):
                self.assertEqual(self.code("net", spelling), (403, "protected_path"))
        self.assertNotIn("FILE_DIFF", calls)

    def test_a_protected_rename_origin_leaks_no_content_in_any_kind(self) -> None:
        (self.repo / "secret.txt").write_text("SECRET-CONTENT\n" + LINES)
        self.commit("content")
        base = git(self.repo, "rev-parse", "HEAD")
        git(self.repo, "branch", "before")
        git(self.repo, "mv", "secret.txt", "visible.txt")
        git(self.repo, "add", "-A")
        staged_head = git(self.repo, "rev-parse", "HEAD")
        self.session.rules = Mock(reason=lambda path, cwd=".": "protected" if "secret" in path else None)
        calls = self.spy_runs()
        for kind, extra in (("staged", {}), ("net", {}), ("unstaged", {})):
            with self.subTest(kind=kind):
                err = self.refused(kind, "visible.txt", **extra)
                self.assertEqual(err.body.get("code"), "file_diff_unsupported")
                self.assertNotIn("secret", str(err.body).lower().replace("file_diff", ""))
        head = self.commit("rename")
        for kind, extra in (("branch", dict(ref="before")), ("commit", dict(commit=head))):
            with self.subTest(kind=kind):
                err = self.refused(kind, "visible.txt", **extra)
                self.assertEqual(err.body.get("code"), "file_diff_unsupported")
                self.assertNotIn("secret", str(err.body).lower().replace("file_diff", ""))
        self.assertEqual(self.code("branch", "secret.txt", ref="before"), (403, "protected_path"))
        self.assertNotIn("SECRET", self.audit.read_text(encoding="utf-8"))
        self.assertEqual((base != head, staged_head == base), (True, True))
        self.assertTrue(calls)

    # ------------------------------------------------------------------ renames (branch and non-root commit)
    def rename_repo(self, edit=None, old="a.txt", new="b.txt"):
        git(self.repo, "branch", "before")
        git(self.repo, "mv", old, new)
        if edit is not None:
            (self.repo / new).write_text(edit)
        return self.commit("rename")

    def test_a_rename_is_shown_with_its_verified_old_path(self) -> None:
        self.rename_repo(LINES.replace("line 10\n", "ten\n"))
        for kind, extra in self.kinds_for():
            with self.subTest(kind=kind):
                body = self.diff(kind, "b.txt", **extra)
                self.assertEqual((body["change"], body["old_path"], body["file"], body["changed"]), ("R", "a.txt", "b.txt", True))
                self.assertEqual((body["old_mode"], body["new_mode"], self.added(body)), ("100644", "100644", ["ten"]))
                self.assertEqual(body["old_oid"], git(self.repo, "rev-parse", "before:a.txt"))
                self.assertEqual(body["new_oid"], git(self.repo, "rev-parse", "HEAD:b.txt"))
                self.assertEqual(body["head"], git(self.repo, "rev-parse", "HEAD"))
                self.assertEqual(self.code(kind, "a.txt", **extra), (400, "file_diff_unsupported"))  # the origin is not the destination

    def test_a_pure_rename_has_no_hunks_and_a_mode_change_and_binary_are_kept(self) -> None:
        (self.repo / "img.bin").write_bytes(bytes(range(256)) * 4)
        self.commit("binary")
        git(self.repo, "branch", "before")
        git(self.repo, "mv", "a.txt", "b.txt")
        os.chmod(self.repo / "secret.txt", 0o755)
        git(self.repo, "mv", "secret.txt", "c.txt")
        git(self.repo, "mv", "img.bin", "pic.bin")
        (self.repo / "pic.bin").write_bytes(bytes(range(256)) * 4 + b"\0")
        self.commit("renames")
        for kind, extra in self.kinds_for():
            with self.subTest(kind=kind):
                pure = self.diff(kind, "b.txt", **extra)
                self.assertEqual((pure["change"], pure["old_path"], pure["diff"]["hunks"], pure["old_oid"] == pure["new_oid"]), ("R", "a.txt", [], True))
                moded = self.diff(kind, "c.txt", **extra)
                self.assertEqual((moded["old_mode"], moded["new_mode"], moded["diff"]["hunks"]), ("100644", "100755", []))
                self.assertTrue(self.diff(kind, "pic.bin", **extra)["diff"]["binary"])

    def test_a_rename_with_a_mode_change_keeps_both_modes(self) -> None:
        git(self.repo, "branch", "before")
        git(self.repo, "mv", "a.txt", "b.txt")
        os.chmod(self.repo / "b.txt", 0o755)
        self.commit("rename and chmod")
        for kind, extra in self.kinds_for():
            with self.subTest(kind=kind):
                body = self.diff(kind, "b.txt", **extra)
                self.assertEqual((body["old_mode"], body["new_mode"], body["diff"]["hunks"]), ("100644", "100755", []))

    def test_special_character_rename_paths_are_literal(self) -> None:
        (self.repo / "q [1] *.txt").write_text(LINES)
        self.commit("names")
        git(self.repo, "branch", "before")
        (self.repo / "d i r").mkdir()
        git(self.repo, "mv", "q [1] *.txt", 'd i r/caf\u00e9 ?.txt')
        self.commit("rename")
        for kind, extra in self.kinds_for():
            with self.subTest(kind=kind):
                body = self.diff(kind, 'd i r/caf\u00e9 ?.txt', **extra)
                self.assertEqual((body["change"], body["old_path"]), ("R", "q [1] *.txt"))

    def test_a_copy_ambiguous_and_non_regular_renames_are_unsupported(self) -> None:
        git(self.repo, "branch", "before")
        (self.repo / "copy.txt").write_text(LINES)  # a.txt stays: a copy, not a rename
        os.symlink("a.txt", self.repo / "link")
        self.commit("copy and link")
        base = git(self.repo, "rev-parse", "HEAD")
        git(self.repo, "branch", "before2")
        git(self.repo, "mv", "link", "link2")
        git(self.repo, "rm", "-q", "-f", "secret.txt")
        (self.repo / "other.txt").write_text("".join(f"x {i}\n" for i in range(30)))  # dissimilar: add and delete
        self.commit("link move")
        head = git(self.repo, "rev-parse", "HEAD")
        self.assertEqual(self.code("branch", "link2", ref="before2"), (400, "file_diff_unsupported"))
        self.assertEqual(self.code("commit", "link2", commit=head), (400, "file_diff_unsupported"))
        self.assertEqual(self.added(self.diff("commit", "other.txt", commit=head)), [f"x {i}" for i in range(30)])
        self.assertEqual(base != head, True)

    def test_a_root_commit_is_never_a_rename(self) -> None:
        root = git(self.repo, "rev-parse", "HEAD")
        self.assertEqual(self.diff("commit", "a.txt", commit=root)["change"], None)

    def test_the_client_cannot_name_an_old_path(self) -> None:
        self.rename_repo()
        with self.assertRaises(TypeError):
            self.diff("branch", "b.txt", ref="before", old_path="a.txt")

    def test_a_rename_with_a_protected_origin_or_destination_leaks_nothing_and_runs_no_patch(self) -> None:
        git(self.repo, "branch", "before")
        git(self.repo, "mv", "a.txt", "visible.txt")
        git(self.repo, "mv", "secret.txt", "other.txt")
        self.commit("renames")
        self.session.rules = Mock(reason=lambda path, cwd=".": "protected" if "secret" in path else None)
        wanted = []
        real = self.session.backend.run
        self.session.backend.run = lambda command, *a, **kw: (wanted.append("want=" in command), real(command, *a, **kw))[1]
        for kind, extra in self.kinds_for():
            with self.subTest(kind=kind):
                err = self.refused(kind, "visible.txt", **extra)  # the comparison is partial: a hidden entry exists
                self.assertEqual(err.body.get("code"), "file_diff_unsupported")
                self.assertNotIn("secret", str(err.body).lower())
        self.assertNotIn(True, wanted)  # no classified patch was ever requested

    def test_a_protected_destination_runs_no_script(self) -> None:
        self.rename_repo(old="a.txt", new="secret-moved.txt")
        self.session.rules = Mock(reason=lambda path, cwd=".": "protected" if "secret" in path else None)
        calls = self.spy_runs()
        for kind, extra in self.kinds_for():
            self.assertEqual(self.code(kind, "secret-moved.txt", **extra), (403, "protected_path"))
        self.assertNotIn("FILE_DIFF", calls)

    def test_the_old_path_is_checked_again_just_before_the_patch(self) -> None:
        self.rename_repo()
        state = {"late": False}
        self.session.rules = Mock(reason=lambda path, cwd=".": "protected" if state["late"] and path.endswith("a.txt") else None)
        from src.service import git_projects
        classify = git_projects._classify

        def after_classify(*a, **kw):
            out = classify(*a, **kw)
            state["late"] = True  # the protection appears once the pair is classified, before the patch
            return out

        wanted = []
        real = self.session.backend.run
        self.session.backend.run = lambda command, *a, **kw: (wanted.append("want=" in command), real(command, *a, **kw))[1]
        with patch("src.service.git_projects._classify", after_classify):
            for kind, extra in self.kinds_for():
                with self.subTest(kind=kind):
                    state["late"] = False
                    wanted.clear()
                    err = self.refused(kind, "b.txt", **extra)
                    self.assertEqual((err.status, err.body.get("code")), (400, "file_diff_unsupported"))
                    self.assertNotIn("a.txt", str(err.body))
                    self.assertNotIn(True, wanted)
        state["late"] = False
        self.session.backend.run = real
        self.assertEqual(self.diff("branch", "b.txt", ref="before")["change"], "R")

    def test_rename_limit_and_a_rename_that_moves_are_refused(self) -> None:
        self.rename_repo()
        (self.repo / "n1.txt").write_text("1\n")
        (self.repo / "n2.txt").write_text("2\n")
        git(self.repo, "rm", "-q", "-f", "secret.txt")
        self.commit("one deleted, two added")
        with patch("src.service.git_projects._RENAME_LIMIT", 1):
            self.assertEqual(self.code("branch", "b.txt", ref="before"), (400, "file_diff_unsupported"))
        self.assertEqual(self.diff("branch", "b.txt", ref="before")["change"], "R")
        real = self.session.backend.run
        state = {"moved": False}

        def moving(command, *a, **kw):
            if "want=" in command and not state["moved"]:
                state["moved"] = True
                (self.repo / "later.txt").write_text("l\n")
                self.commit("moves HEAD")
            return real(command, *a, **kw)

        self.session.backend.run = moving
        self.assertEqual(self.code("branch", "b.txt", ref="before"), (409, "file_diff_stale"))

    def test_a_modified_unrenamed_file_is_not_classified_as_a_rename(self) -> None:
        self.rename_repo()
        (self.repo / "b.txt").write_text(LINES.replace("line 3\n", "three\n"))
        self.commit("edit after the rename")
        self.assertEqual(self.diff("branch", "b.txt", ref="before")["change"], "R")
        self.assertEqual(self.diff("commit", "b.txt", commit=git(self.repo, "rev-parse", "HEAD"))["change"], None)

    # ------------------------------------------------------------------ additions and deletions (branch and non-root commit)
    def kinds_for(self, base_branch="before"):
        head = git(self.repo, "rev-parse", "HEAD")
        return (("branch", dict(ref=base_branch)), ("commit", dict(commit=head)))

    def test_additions_and_deletions_in_branch_and_commit(self) -> None:
        git(self.repo, "branch", "before")
        (self.repo / "new.txt").write_text("x\ny\n")
        (self.repo / "empty.txt").write_text("")
        (self.repo / "img.bin").write_bytes(b"\0\1\2")
        (self.repo / "sp ace [1].txt").write_text("s\n")
        git(self.repo, "rm", "-q", "a.txt")
        self.commit("add and delete")
        for kind, extra in self.kinds_for():
            with self.subTest(kind=kind):
                body = self.diff(kind, "new.txt", **extra)
                self.assertEqual((body["changed"], body["old_mode"], body["old_oid"], body["new_mode"]), (True, None, None, "100644"))
                self.assertEqual((self.added(body), body["new_oid"]), (["x", "y"], git(self.repo, "rev-parse", "HEAD:new.txt")))
                self.assertEqual(self.added(self.diff(kind, "sp ace [1].txt", **extra)), ["s"])
                self.assertEqual(self.diff(kind, "empty.txt", **extra)["diff"]["hunks"], [])
                self.assertTrue(self.diff(kind, "img.bin", **extra)["diff"]["binary"])
                gone = self.diff(kind, "a.txt", **extra)
                self.assertEqual((gone["old_mode"], gone["new_mode"], gone["new_oid"], gone["diff"]["deletions"]), ("100644", None, None, 20))
                self.assertEqual(gone["head"], git(self.repo, "rev-parse", "HEAD"))

    def test_a_modified_or_missing_file_is_not_reclassified(self) -> None:
        git(self.repo, "branch", "before")
        (self.repo / "a.txt").write_text("changed\n")
        self.commit("edit")
        self.assertEqual(self.diff("branch", ref="before")["changed"], True)
        self.assertEqual(self.code("branch", "nope.txt", ref="before"), (404, "file_diff_not_found"))

    def test_a_rename_is_unsupported_for_both_paths_and_a_protected_side_is_not_named(self) -> None:
        git(self.repo, "branch", "before")
        git(self.repo, "mv", "secret.txt", "visible.txt")
        git(self.repo, "mv", "a.txt", "b.txt")
        self.commit("renames")
        self.session.rules = Mock(reason=lambda path, cwd=".": "protected" if "secret" in path else None)
        for kind, extra in self.kinds_for():
            with self.subTest(kind=kind):
                for name in ("visible.txt", "b.txt", "a.txt"):
                    err = self.refused(kind, name, **extra)
                    self.assertEqual(err.body.get("code"), "file_diff_unsupported")
                    self.assertNotIn("secret", str(err.body).lower())
                self.assertEqual(self.code(kind, "secret.txt", **extra), (403, "protected_path"))

    def test_a_rename_from_a_visible_origin_to_a_protected_destination(self) -> None:
        git(self.repo, "branch", "before")
        git(self.repo, "mv", "a.txt", "secret-moved.txt")
        self.commit("rename")
        self.session.rules = Mock(reason=lambda path, cwd=".": "protected" if "secret" in path else None)
        for kind, extra in self.kinds_for():
            with self.subTest(kind=kind):
                self.assertEqual(self.code(kind, "secret-moved.txt", **extra), (403, "protected_path"))
                self.assertEqual(self.code(kind, "a.txt", **extra), (400, "file_diff_unsupported"))

    def test_policy_is_path_based_an_independent_readable_copy_stays_readable(self) -> None:
        """Protection follows paths and detected renames only: no content scan, no copy detection (`-C`)."""
        git(self.repo, "branch", "before")
        (self.repo / "copy.txt").write_text(LINES)  # identical to the protected, unchanged secret.txt
        self.commit("copy")
        self.session.rules = Mock(reason=lambda path, cwd=".": "protected" if "secret" in path else None)
        for kind, extra in self.kinds_for():
            with self.subTest(kind=kind):
                body = self.diff(kind, "copy.txt", **extra)
                self.assertEqual((body["old_oid"], body["changed"]), (None, True))
                self.assertEqual(self.added(body), [f"line {n}" for n in range(1, 21)])
                self.assertEqual(self.code(kind, "secret.txt", **extra), (403, "protected_path"))

    def test_partial_comparison_refuses_the_reclassification(self) -> None:
        git(self.repo, "branch", "before")
        (self.repo / "new.txt").write_text("x\n")
        (self.repo / "secret-new.txt").write_text("S\n")  # hidden entry: the comparison is partial
        self.commit("add")
        self.session.rules = Mock(reason=lambda path, cwd=".": "protected" if "secret" in path else None)
        for kind, extra in self.kinds_for():
            with self.subTest(kind=kind):
                self.assertEqual(self.code(kind, "new.txt", **extra), (400, "file_diff_unsupported"))

    def test_rename_limit_boundary(self) -> None:
        git(self.repo, "branch", "before")
        (self.repo / "new.txt").write_text("x\n")
        git(self.repo, "rm", "-q", "a.txt")
        self.commit("one added, one deleted")
        with patch("src.service.git_projects._RENAME_LIMIT", 1):  # 1 x 1 is within the limit
            for kind, extra in self.kinds_for():
                self.assertEqual(self.added(self.diff(kind, "new.txt", **extra)), ["x"])
        (self.repo / "more.txt").write_text("y\n")
        self.commit("second addition")
        with patch("src.service.git_projects._RENAME_LIMIT", 1):  # 2 x 1 is beyond it
            self.assertEqual(self.code("branch", "new.txt", ref="before"), (400, "file_diff_unsupported"))
        self.assertEqual(self.added(self.diff("branch", "new.txt", ref="before")), ["x"])

    def test_a_pair_that_moves_between_classification_and_patch_is_stale(self) -> None:
        git(self.repo, "branch", "before")
        (self.repo / "new.txt").write_text("x\n")
        self.commit("add")
        head = git(self.repo, "rev-parse", "HEAD")
        real = self.session.backend.run
        state = {"moved": False}

        def moving(command, *a, **kw):
            if "want=" in command and not state["moved"]:
                state["moved"] = True
                (self.repo / "later.txt").write_text("l\n")
                self.commit("moves HEAD")
            return real(command, *a, **kw)

        self.session.backend.run = moving
        self.assertEqual(self.code("branch", "new.txt", ref="before"), (409, "file_diff_stale"))
        self.assertTrue(state["moved"])
        self.session.backend.run = real
        state["moved"] = False
        self.assertEqual(self.added(self.diff("commit", "new.txt", commit=head)), ["x"])

    def test_a_protected_added_or_deleted_file_runs_no_script(self) -> None:
        git(self.repo, "branch", "before")
        (self.repo / "secret-new.txt").write_text("S\n")
        git(self.repo, "rm", "-q", "secret.txt")
        self.commit("changes")
        self.session.rules = Mock(reason=lambda path, cwd=".": "protected" if "secret" in path else None)
        calls = self.spy_runs()
        for kind, extra in self.kinds_for():
            for name in ("secret-new.txt", "secret.txt"):
                self.assertEqual(self.code(kind, name, **extra), (403, "protected_path"))
        self.assertNotIn("FILE_DIFF", calls)

    # ------------------------------------------------------------------ staged additions and deletions (HEAD to index)
    def test_staged_additions_and_deletions(self) -> None:
        (self.repo / "new.txt").write_text("x\ny\n")
        (self.repo / "empty.txt").write_text("")
        (self.repo / "img.bin").write_bytes(b"\0\1\2")
        (self.repo / "sp ace [1].txt").write_text("s\n")
        git(self.repo, "add", "-A")
        git(self.repo, "rm", "-q", "-f", "a.txt")
        body = self.diff("staged", "new.txt")
        self.assertEqual((body["changed"], body["old_mode"], body["old_oid"], body["new_mode"]), (True, None, None, "100644"))
        self.assertEqual((self.added(body), body["head"]), (["x", "y"], git(self.repo, "rev-parse", "HEAD")))
        self.assertEqual(self.diff("staged", "empty.txt")["diff"]["hunks"], [])
        self.assertTrue(self.diff("staged", "img.bin")["diff"]["binary"])
        self.assertEqual(self.added(self.diff("staged", "sp ace [1].txt")), ["s"])
        gone = self.diff("staged", "a.txt")
        self.assertEqual((gone["new_mode"], gone["new_oid"], gone["diff"]["deletions"]), (None, None, 20))
        # unstaged and net keep refusing them
        self.assertEqual(self.diff("net", "new.txt")["change"], "A")  # net shows it against the working tree
        self.assertEqual(self.diff("unstaged", "new.txt")["change"], None)  # shown against the index (see the unstaged tests)

    def test_staged_working_tree_and_untracked_files_are_not_read(self) -> None:
        (self.repo / "new.txt").write_text("staged\n")
        git(self.repo, "add", "new.txt")
        (self.repo / "new.txt").write_text("worktree\n")
        (self.repo / "untracked.txt").write_text("u\n")
        self.assertEqual(self.added(self.diff("staged", "new.txt")), ["staged"])
        self.assertEqual(self.code("staged", "untracked.txt")[1], "file_diff_not_found")

    def test_staged_renames_are_shown_and_protection_is_path_based(self) -> None:
        git(self.repo, "mv", "secret.txt", "visible.txt")
        git(self.repo, "add", "-A")
        self.session.rules = Mock(reason=lambda path, cwd=".": "protected" if "secret" in path else None)
        err = self.refused("staged", "visible.txt")  # the origin is protected: unsupported, never named
        self.assertEqual(err.body.get("code"), "file_diff_unsupported")
        self.assertNotIn("secret", str(err.body).lower())
        self.assertEqual(self.code("staged", "secret.txt"), (403, "protected_path"))

    def staged_rename(self, edit=None, old="a.txt", new="b.txt"):
        git(self.repo, "mv", old, new)
        if edit is not None:
            (self.repo / new).write_text(edit)
        git(self.repo, "add", "-A")

    def test_a_staged_rename_is_shown_with_its_verified_old_path(self) -> None:
        self.staged_rename(LINES.replace("line 10\n", "ten\n"))
        body = self.diff("staged", "b.txt")
        self.assertEqual((body["change"], body["old_path"], body["file"], body["changed"], self.added(body)), ("R", "a.txt", "b.txt", True, ["ten"]))
        self.assertEqual((body["old_mode"], body["new_mode"], body["head"]), ("100644", "100644", git(self.repo, "rev-parse", "HEAD")))
        self.assertEqual((body["old_oid"], body["new_oid"]), (git(self.repo, "rev-parse", "HEAD:a.txt"), git(self.repo, "rev-parse", ":b.txt")))
        self.assertEqual(self.code("staged", "a.txt"), (400, "file_diff_unsupported"))  # the origin is a deletion with a rename partner
        self.assertEqual(self.diff("net", "b.txt")["old_path"], "a.txt")

    # ------------------------------------------------------------------ unstaged edits at a staged rename destination
    def test_unstaged_edits_at_a_staged_rename_destination_are_a_plain_change_against_the_index(self) -> None:
        self.staged_rename(LINES.replace("line 10\n", "staged\n"))
        body = self.diff("unstaged", "b.txt")  # nothing changed since it was staged
        self.assertEqual((body["changed"], body["change"], body["old_path"], body["diff"]), (False, None, "a.txt", None))
        (self.repo / "b.txt").write_text(LINES.replace("line 10\n", "staged\n").replace("line 3\n", "worktree\n"))
        body = self.diff("unstaged", "b.txt")
        self.assertEqual((body["changed"], body["change"], body["old_path"], self.added(body)), (True, None, "a.txt", ["worktree"]))
        self.assertEqual((body["old_oid"], body["old_mode"], body["new_oid"], body["new_mode"]), (git(self.repo, "rev-parse", ":b.txt"), "100644", None, None))
        self.assertEqual(body["head"], git(self.repo, "rev-parse", "HEAD"))
        self.assertNotIn("staged", str(body["diff"]))  # the staged edit is part of the index side only
        self.assertNotIn("rename", str(body["diff"]))

    def test_a_pure_staged_rename_is_unchanged_in_unstaged_and_a_removed_destination_is_a_deletion(self) -> None:
        self.staged_rename()
        self.assertEqual(self.diff("unstaged", "b.txt")["changed"], False)
        (self.repo / "b.txt").unlink()
        body = self.diff("unstaged", "b.txt")
        self.assertEqual((body["change"], body["old_path"], body["diff"]["deletions"], body["old_oid"]), ("D", "a.txt", 20, git(self.repo, "rev-parse", ":b.txt")))

    def test_unstaged_rename_destination_refusals_and_no_origin_from_the_client(self) -> None:
        self.staged_rename()
        (self.repo / "b.txt").unlink()
        os.symlink("a.txt", self.repo / "b.txt")
        self.assertEqual(self.code("unstaged", "b.txt"), (400, "file_diff_unsupported"))
        (self.repo / "b.txt").unlink()
        (self.repo / "b.txt").mkdir()
        self.assertEqual(self.code("unstaged", "b.txt")[1], "file_diff_unsupported")
        (self.repo / "b.txt").rmdir()
        (self.repo / "b.txt").write_text(LINES)
        (self.repo / "untracked.txt").write_text("u\n")
        self.assertEqual(self.code("unstaged", "untracked.txt")[1], "file_diff_not_found")
        self.assertEqual(self.code("unstaged", "a.txt"), (400, "file_diff_unsupported"))  # the origin is not a destination
        with self.assertRaises(TypeError):
            self.diff("unstaged", "b.txt", old_path="a.txt")

    def test_unstaged_rename_with_special_names_and_no_writes(self) -> None:
        (self.repo / "q [1] *.txt").write_text(LINES)
        self.commit("names")
        (self.repo / "d i r").mkdir()
        git(self.repo, "mv", "q [1] *.txt", "d i r/caf\u00e9 ?.txt")
        (self.repo / "d i r" / "caf\u00e9 ?.txt").write_text(LINES + "more\n")
        index = (self.repo / ".git" / "index").read_bytes()
        snapshot = {p: p.stat().st_mtime_ns for p in (self.repo / ".git").rglob("*") if p.is_file()}
        body = self.diff("unstaged", "d i r/caf\u00e9 ?.txt")
        self.assertEqual((body["old_path"], self.added(body)), ("q [1] *.txt", ["more"]))
        self.assertEqual((self.repo / ".git" / "index").read_bytes(), index)
        self.assertEqual(snapshot, {p: p.stat().st_mtime_ns for p in (self.repo / ".git").rglob("*") if p.is_file()})

    def test_unstaged_rename_protection_partial_ambiguous_and_stale(self) -> None:
        self.staged_rename(old="a.txt", new="b.txt")
        (self.repo / "b.txt").write_text(LINES + "more\n")
        git(self.repo, "mv", "secret.txt", "other.txt")
        self.session.rules = Mock(reason=lambda path, cwd=".": "protected" if "secret" in path else None)
        wanted = []
        real = self.session.backend.run
        self.session.backend.run = lambda command, *a, **kw: (wanted.append("xindex=" in command), real(command, *a, **kw))[1]
        err = self.refused("unstaged", "b.txt")  # a hidden record: the comparison is partial
        self.assertEqual(err.body.get("code"), "file_diff_unsupported")
        self.assertNotIn("secret", str(err.body).lower())
        self.assertNotIn(True, wanted)
        self.session.backend.run = real
        self.session.rules = Mock(reason=lambda path, cwd=".": None)
        git(self.repo, "mv", "other.txt", "secret.txt")  # the hidden rename is undone
        (self.repo / "copy.txt").write_text(LINES)  # a copy of a.txt: the origin is no longer unique
        self.assertEqual(self.diff("unstaged", "b.txt")["old_path"], "a.txt")  # untracked files never take part
        state = {"moved": False}

        def moving(command, *a, **kw):
            if "xindex=" in command and not state["moved"]:
                state["moved"] = True
                (self.repo / "o.txt").write_text("o\n")
                git(self.repo, "add", "o.txt")
            return real(command, *a, **kw)

        self.session.backend.run = moving
        self.assertEqual(self.code("unstaged", "b.txt"), (409, "file_diff_stale"))

    def test_both_unstaged_rename_paths_are_checked_again_before_the_patch(self) -> None:
        self.staged_rename()
        (self.repo / "b.txt").write_text(LINES + "more\n")
        state = {"late": False}
        self.session.rules = Mock(reason=lambda path, cwd=".": "protected" if state["late"] and path.endswith("a.txt") else None)
        from src.service import git_projects
        classify = git_projects._classify

        def after_classify(*a, **kw):
            out = classify(*a, **kw)
            state["late"] = True
            return out

        wanted = []
        real = self.session.backend.run
        self.session.backend.run = lambda command, *a, **kw: (wanted.append("xindex=" in command), real(command, *a, **kw))[1]
        with patch("src.service.git_projects._classify", after_classify):
            err = self.refused("unstaged", "b.txt")
        self.assertEqual((err.status, err.body.get("code")), (400, "file_diff_unsupported"))
        self.assertNotIn("a.txt", str(err.body))
        self.assertNotIn(True, wanted)

    def test_a_protected_unstaged_rename_destination_runs_no_script(self) -> None:
        self.staged_rename(old="a.txt", new="secret-moved.txt")
        self.session.rules = Mock(reason=lambda path, cwd=".": "protected" if "secret" in path else None)
        calls = self.spy_runs()
        self.assertEqual(self.code("unstaged", "secret-moved.txt"), (403, "protected_path"))
        self.assertNotIn("FILE_DIFF", calls)

    # ------------------------------------------------------------------ net: HEAD original to the current worktree destination
    def test_net_of_a_staged_rename_is_the_final_content_against_head_and_the_three_modes_agree(self) -> None:
        self.staged_rename(LINES.replace("line 10\n", "staged\n"))
        (self.repo / "b.txt").write_text(LINES.replace("line 10\n", "staged\n").replace("line 3\n", "worktree\n"))
        head = git(self.repo, "rev-parse", "HEAD:a.txt")
        staged, unstaged, net = (self.diff(k, "b.txt") for k in ("staged", "unstaged", "net"))
        self.assertEqual((staged["change"], unstaged["change"], net["change"]), ("R", None, "R"))
        self.assertEqual(self.added(staged), ["staged"])  # HEAD original to index
        self.assertEqual(self.added(unstaged), ["worktree"])  # index to worktree
        self.assertEqual(sorted(self.added(net)), ["staged", "worktree"])  # HEAD original to worktree, together
        self.assertEqual((net["old_path"], net["old_oid"], net["old_mode"], net["new_oid"], net["new_mode"]), ("a.txt", head, "100644", None, None))
        self.assertEqual((staged["old_path"], unstaged["old_path"]), ("a.txt", "a.txt"))
        self.assertEqual(net["head"], git(self.repo, "rev-parse", "HEAD"))
        (self.repo / "b.txt").write_text(LINES)  # every edit reverted: only the rename remains
        net = self.diff("net", "b.txt")
        self.assertEqual((net["change"], net["diff"]["hunks"]), ("R", []))
        self.assertEqual(self.diff("unstaged", "b.txt")["changed"], True)  # the staged edit is undone against the index

    def test_net_rename_pure_mode_binary_and_special_paths(self) -> None:
        (self.repo / "img.bin").write_bytes(bytes(range(256)) * 4)
        (self.repo / "q [1] *.txt").write_text("".join(f"q {i}\n" for i in range(20)))
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "more")
        git(self.repo, "mv", "a.txt", "b.txt")
        git(self.repo, "mv", "img.bin", "pic.bin")
        (self.repo / "pic.bin").write_bytes(bytes(range(256)) * 4 + b"\0")
        (self.repo / "d i r").mkdir()
        git(self.repo, "mv", "q [1] *.txt", "d i r/caf\u00e9 ?.txt")
        git(self.repo, "add", "-A")
        os.chmod(self.repo / "b.txt", 0o755)  # the mode change is only in the working tree
        pure = self.diff("net", "b.txt")
        self.assertEqual((pure["diff"]["hunks"], pure["change"]), ([], "R"))
        self.assertTrue(self.diff("net", "pic.bin")["diff"]["binary"])
        self.assertEqual(self.diff("net", "d i r/caf\u00e9 ?.txt")["old_path"], "q [1] *.txt")

    def test_net_rename_after_extensive_edits_or_a_missing_destination_is_refused_not_mislabeled(self) -> None:
        self.staged_rename()
        (self.repo / "b.txt").write_text("".join(f"all new {i}\n" for i in range(30)))  # Git no longer pairs HEAD with the worktree file
        self.assertEqual(self.code("net", "b.txt"), (400, "file_diff_unsupported"))
        self.assertEqual(self.diff("unstaged", "b.txt")["old_path"], "a.txt")  # the index pairing still holds there
        (self.repo / "b.txt").unlink()
        self.assertEqual(self.code("net", "b.txt"), (400, "file_diff_unsupported"))  # never a deletion of the origin
        os.symlink("a.txt", self.repo / "b.txt")
        self.assertEqual(self.code("net", "b.txt"), (400, "file_diff_unsupported"))

    def test_net_rename_never_reads_untracked_files_and_writes_nothing(self) -> None:
        self.staged_rename()
        (self.repo / "a.txt").write_text("untracked at the origin\n")
        (self.repo / "untracked.txt").write_text("u\n")
        index = (self.repo / ".git" / "index").read_bytes()
        body = self.diff("net", "b.txt")
        self.assertEqual((body["change"], body["diff"]["hunks"]), ("R", []))
        self.assertNotIn("untracked", str(body))
        self.assertEqual((self.repo / ".git" / "index").read_bytes(), index)
        self.assertFalse((self.repo / ".git" / "index.lock").exists())

    def test_net_rename_protection_both_sides_recheck_stale_and_ambiguity(self) -> None:
        self.staged_rename(old="a.txt", new="b.txt")
        (self.repo / "b.txt").write_text(LINES + "more\n")
        git(self.repo, "mv", "secret.txt", "other.txt")
        self.session.rules = Mock(reason=lambda path, cwd=".": "protected" if "secret" in path else None)
        wanted = []
        real = self.session.backend.run
        self.session.backend.run = lambda command, *a, **kw: (wanted.append("xindex=" in command), real(command, *a, **kw))[1]
        err = self.refused("net", "b.txt")  # a hidden record: partial comparison
        self.assertEqual(err.body.get("code"), "file_diff_unsupported")
        self.assertNotIn("secret", str(err.body).lower())
        self.assertNotIn(True, wanted)
        git(self.repo, "mv", "other.txt", "secret.txt")
        from src.service import git_projects
        classify = git_projects._classify

        def after_classify(*a, **kw):
            out = classify(*a, **kw)
            self.session.rules = Mock(reason=lambda path, cwd=".": "protected" if path.endswith("a.txt") else None)
            return out

        self.session.rules = Mock(reason=lambda path, cwd=".": None)
        wanted.clear()
        with patch("src.service.git_projects._classify", after_classify):
            err = self.refused("net", "b.txt")
        self.assertEqual((err.status, err.body.get("code")), (400, "file_diff_unsupported"))
        self.assertNotIn("a.txt", str(err.body))
        self.assertNotIn(True, wanted)
        self.session.rules = Mock(reason=lambda path, cwd=".": None)
        state = {"moved": False}

        def moving(command, *a, **kw):
            if "xindex=" in command and not state["moved"]:
                state["moved"] = True
                (self.repo / "o.txt").write_text("o\n")
                git(self.repo, "add", "o.txt")
            return real(command, *a, **kw)

        self.session.backend.run = moving
        self.assertEqual(self.code("net", "b.txt"), (409, "file_diff_stale"))

    def test_a_protected_net_rename_destination_runs_no_script(self) -> None:
        self.staged_rename(old="a.txt", new="secret-moved.txt")
        self.session.rules = Mock(reason=lambda path, cwd=".": "protected" if "secret" in path else None)
        calls = self.spy_runs()
        self.assertEqual(self.code("net", "secret-moved.txt"), (403, "protected_path"))
        self.assertNotIn("FILE_DIFF", calls)

    def test_a_pure_staged_rename_mode_binary_and_special_paths(self) -> None:
        (self.repo / "img.bin").write_bytes(bytes(range(256)) * 4)
        (self.repo / "q [1] *.txt").write_text("".join(f"q {i}\n" for i in range(20)))
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "more")
        git(self.repo, "mv", "a.txt", "b.txt")
        git(self.repo, "mv", "img.bin", "pic.bin")
        (self.repo / "pic.bin").write_bytes(bytes(range(256)) * 4 + b"\0")
        (self.repo / "d i r").mkdir()
        git(self.repo, "mv", "q [1] *.txt", "d i r/caf\u00e9 ?.txt")
        os.chmod(self.repo / "secret.txt", 0o755)
        git(self.repo, "mv", "secret.txt", "c.txt")
        git(self.repo, "add", "-A")
        pure = self.diff("staged", "b.txt")
        self.assertEqual((pure["change"], pure["diff"]["hunks"], pure["old_oid"] == pure["new_oid"]), ("R", [], True))
        self.assertEqual(self.diff("staged", "c.txt")["new_mode"], "100755")
        self.assertEqual(self.diff("staged", "c.txt")["old_mode"], "100644")
        self.assertTrue(self.diff("staged", "pic.bin")["diff"]["binary"])
        self.assertEqual(self.diff("staged", "d i r/caf\u00e9 ?.txt")["old_path"], "q [1] *.txt")

    def test_a_staged_rename_ignores_edits_after_staging_and_writes_nothing(self) -> None:
        self.staged_rename(LINES.replace("line 10\n", "staged\n"))
        (self.repo / "b.txt").write_text("worktree\n")
        (self.repo / "a.txt").write_text("recreated\n")
        index = (self.repo / ".git" / "index").read_bytes()
        body = self.diff("staged", "b.txt")
        self.assertEqual((body["old_path"], self.added(body)), ("a.txt", ["staged"]))
        self.assertEqual((self.repo / ".git" / "index").read_bytes(), index)

    def test_a_staged_copy_ambiguous_and_non_regular_renames_are_unsupported(self) -> None:
        (self.repo / "copy.txt").write_text(LINES)  # a.txt stays
        git(self.repo, "add", "-A")
        self.assertEqual(self.diff("staged", "copy.txt")["change"], "A")
        git(self.repo, "reset", "-q", "--hard")
        os.symlink("a.txt", self.repo / "ln")
        git(self.repo, "add", "ln")
        git(self.repo, "commit", "-q", "-m", "ln")
        git(self.repo, "mv", "ln", "ln2")
        self.assertEqual(self.code("staged", "ln2"), (400, "file_diff_unsupported"))
        git(self.repo, "reset", "-q", "--hard")
        git(self.repo, "mv", "a.txt", "b.txt")
        (self.repo / "b2.txt").write_text(LINES)  # two destinations for one origin: not one rename
        git(self.repo, "add", "-A")
        got = sorted(self.diff("staged", name)["change"] for name in ("b.txt", "b2.txt"))
        self.assertEqual(got, ["A", "R"])  # Git pairs the origin once; the other destination is a plain addition
        git(self.repo, "reset", "-q", "--hard")
        git(self.repo, "mv", "a.txt", "b.txt")
        (self.repo / "ita.txt").write_text("x\n")
        git(self.repo, "add", "-N", "ita.txt")
        self.assertEqual(self.code("staged", "ita.txt")[1], "file_diff_unsupported")
        self.assertEqual(self.diff("staged", "b.txt")["change"], "R")

    def test_a_staged_rename_with_a_protected_side_is_partial_and_runs_no_patch(self) -> None:
        self.staged_rename(old="a.txt", new="b.txt")
        git(self.repo, "mv", "secret.txt", "other.txt")
        git(self.repo, "add", "-A")
        self.session.rules = Mock(reason=lambda path, cwd=".": "protected" if "secret" in path else None)
        wanted = []
        real = self.session.backend.run
        self.session.backend.run = lambda command, *a, **kw: (wanted.append("want=" in command), real(command, *a, **kw))[1]
        err = self.refused("staged", "b.txt")  # a hidden record makes the comparison partial
        self.assertEqual(err.body.get("code"), "file_diff_unsupported")
        self.assertNotIn("secret", str(err.body).lower())
        self.assertNotIn(True, wanted)
        self.session.backend.run = real

    def test_a_protected_staged_destination_runs_no_script(self) -> None:
        self.staged_rename(old="a.txt", new="secret-moved.txt")
        self.session.rules = Mock(reason=lambda path, cwd=".": "protected" if "secret" in path else None)
        calls = self.spy_runs()
        self.assertEqual(self.code("staged", "secret-moved.txt"), (403, "protected_path"))
        self.assertNotIn("FILE_DIFF", calls)

    def test_both_staged_rename_paths_are_checked_again_before_the_patch(self) -> None:
        self.staged_rename()
        state = {"late": False}
        self.session.rules = Mock(reason=lambda path, cwd=".": "protected" if state["late"] and path.endswith("a.txt") else None)
        from src.service import git_projects
        classify = git_projects._classify

        def after_classify(*a, **kw):
            out = classify(*a, **kw)
            state["late"] = True
            return out

        wanted = []
        real = self.session.backend.run
        self.session.backend.run = lambda command, *a, **kw: (wanted.append("want=" in command), real(command, *a, **kw))[1]
        with patch("src.service.git_projects._classify", after_classify):
            err = self.refused("staged", "b.txt")
        self.assertEqual((err.status, err.body.get("code")), (400, "file_diff_unsupported"))
        self.assertNotIn("a.txt", str(err.body))
        self.assertNotIn(True, wanted)
        self.session.backend.run = real
        state["late"] = False
        self.assertEqual(self.diff("staged", "b.txt")["change"], "R")

    def test_a_staged_rename_is_stale_when_the_index_moves_and_respects_the_rename_limit(self) -> None:
        self.staged_rename()
        real = self.session.backend.run
        state = {"moved": False}

        def moving(command, *a, **kw):
            if "want=" in command and not state["moved"]:
                state["moved"] = True
                (self.repo / "other.txt").write_text("o\n")
                git(self.repo, "add", "other.txt")
            return real(command, *a, **kw)

        self.session.backend.run = moving
        self.assertEqual(self.code("staged", "b.txt"), (409, "file_diff_stale"))
        self.session.backend.run = real
        (self.repo / "n2.txt").write_text("2\n")
        git(self.repo, "add", "-A")
        git(self.repo, "rm", "-q", "-f", "secret.txt")
        with patch("src.service.git_projects._RENAME_LIMIT", 1):
            self.assertEqual(self.code("staged", "b.txt"), (400, "file_diff_unsupported"))
        self.assertEqual(self.diff("staged", "b.txt")["change"], "R")

    def test_staged_independent_copy_of_an_unchanged_protected_file_stays_readable(self) -> None:
        (self.repo / "copy.txt").write_text(LINES)
        git(self.repo, "add", "-A")
        self.session.rules = Mock(reason=lambda path, cwd=".": "protected" if "secret" in path else None)
        self.assertEqual(self.added(self.diff("staged", "copy.txt")), [f"line {n}" for n in range(1, 21)])
        self.assertEqual(self.code("staged", "secret.txt"), (403, "protected_path"))

    def test_staged_partial_comparison_refuses_the_reclassification(self) -> None:
        (self.repo / "new.txt").write_text("x\n")
        (self.repo / "secret-new.txt").write_text("S\n")
        git(self.repo, "add", "-A")
        self.session.rules = Mock(reason=lambda path, cwd=".": "protected" if "secret" in path else None)
        self.assertEqual(self.code("staged", "new.txt"), (400, "file_diff_unsupported"))
        self.assertEqual(self.code("staged", "secret-new.txt"), (403, "protected_path"))

    def test_staged_index_or_head_drift_is_stale(self) -> None:
        (self.repo / "new.txt").write_text("x\n")
        git(self.repo, "add", "new.txt")
        real = self.session.backend.run
        state = {"moved": False}

        def moving(command, *a, **kw):
            if "want=" in command and not state["moved"]:
                state["moved"] = True
                (self.repo / "other.txt").write_text("o\n")
                git(self.repo, "add", "other.txt")
            return real(command, *a, **kw)

        self.session.backend.run = moving
        self.assertEqual(self.code("staged", "new.txt"), (409, "file_diff_stale"))
        self.assertTrue(state["moved"])
        self.session.backend.run = real
        self.assertEqual(self.added(self.diff("staged", "new.txt")), ["x"])

    def test_staged_intent_to_add_symlink_and_gitlink_are_unsupported(self) -> None:
        (self.repo / "ita.txt").write_text("x\n")
        git(self.repo, "add", "-N", "ita.txt")
        os.symlink("a.txt", self.repo / "ln")
        git(self.repo, "add", "ln")
        git(self.repo, "update-index", "--add", "--cacheinfo", f"160000,{git(self.repo, 'rev-parse', 'HEAD')},mod")
        for name in ("ita.txt", "ln", "mod"):
            with self.subTest(name=name):
                self.assertEqual(self.code("staged", name)[1], "file_diff_unsupported")

    def test_staged_rename_limit_and_audit_tools(self) -> None:
        (self.repo / "new.txt").write_text("x\n")
        git(self.repo, "rm", "-q", "-f", "a.txt")
        git(self.repo, "add", "new.txt")
        with patch("src.service.git_projects._RENAME_LIMIT", 0):
            self.assertEqual(self.code("staged", "new.txt"), (400, "file_diff_unsupported"))
        self.assertEqual(self.added(self.diff("staged", "new.txt")), ["x"])
        self.assertIn("file_panel_git_staged_compare", self.audit.read_text(encoding="utf-8"))

    # ------------------------------------------------------------------ net additions (staged new file against the working tree)
    def stage_new(self, name="new.txt", data="n1\nn2\n"):
        (self.repo / name).parent.mkdir(parents=True, exist_ok=True)
        (self.repo / name).write_text(data) if isinstance(data, str) else (self.repo / name).write_bytes(data)
        git(self.repo, "add", "--", name)

    def test_net_addition_shows_the_current_working_tree(self) -> None:
        self.stage_new()
        (self.repo / "new.txt").write_text("edited\nafter add\n")  # edited since it was staged
        calls = self.spy_runs()
        body = self.diff("net", "new.txt")
        self.assertEqual((body["kind"], body["changed"], self.added(body), body["diff"]["deletions"]), ("net", True, ["edited", "after add"], 0))
        self.assertEqual((body["change"], body["old_mode"], body["old_oid"], body["new_mode"], body["new_oid"]), ("A", None, None, None, None))
        self.assertEqual(body["head"], git(self.repo, "rev-parse", "HEAD"))
        self.assertNotIn(git(self.repo, "rev-parse", ":new.txt"), str(body))
        self.assertGreaterEqual(calls.count("FILE_DIFF"), 2)

    def test_net_results_say_deletion_addition_or_neither(self) -> None:
        self.edit()
        self.assertIsNone(self.diff("net")["change"])
        (self.repo / "a.txt").unlink()
        self.assertEqual(self.diff("net")["change"], "D")
        self.stage_new()
        self.assertEqual(self.diff("net", "new.txt")["change"], "A")
        self.assertEqual(self.diff("staged", "new.txt")["change"], "A")
        self.assertIsNone(self.diff("unstaged", "secret.txt")["change"])

    def test_net_addition_empty_binary_and_special_names(self) -> None:
        self.stage_new("empty.txt", "")
        self.stage_new("img.bin", b"\0\1\2")
        self.stage_new("sp ace [1].txt", "s\n")
        self.stage_new("d i r/in.txt", "i\n")
        self.assertEqual(self.diff("net", "empty.txt")["diff"]["hunks"], [])
        self.assertTrue(self.diff("net", "img.bin")["diff"]["binary"])
        self.assertEqual(self.added(self.diff("net", "sp ace [1].txt")), ["s"])
        self.assertEqual(self.added(self.diff("net", "d i r/in.txt")), ["i"])

    def test_net_addition_removed_from_disk_is_empty_not_a_deletion(self) -> None:
        self.stage_new()
        (self.repo / "new.txt").unlink()
        body = self.diff("net", "new.txt")
        self.assertEqual((body["changed"], body["diff"], body["change"], body["old_oid"], body["new_oid"]), (False, None, "A", None, None))
        self.stage_new("d/f.txt", "x\n")
        shutil.rmtree(self.repo / "d")
        self.assertEqual(self.diff("net", "d/f.txt")["changed"], False)

    def test_net_addition_ignores_untracked_and_not_yet_staged_files(self) -> None:
        (self.repo / "untracked.txt").write_text("u\n")
        self.assertEqual(self.code("net", "untracked.txt")[1], "file_diff_not_found")
        git(self.repo, "add", "-N", "untracked.txt")  # intent to add
        self.assertEqual(self.code("net", "untracked.txt")[1], "file_diff_unsupported")

    def test_net_addition_edge_cases_stay_unsupported(self) -> None:
        os.symlink("a.txt", self.repo / "ln")
        git(self.repo, "add", "ln")
        self.assertEqual(self.code("net", "ln"), (400, "file_diff_unsupported"))
        self.stage_new()
        (self.repo / "new.txt").unlink()
        os.symlink("/nonexistent", self.repo / "new.txt")
        self.assertEqual(self.code("net", "new.txt"), (400, "file_diff_unsupported"))
        (self.repo / "new.txt").unlink()
        (self.repo / "new.txt").mkdir()
        self.assertEqual(self.code("net", "new.txt"), (400, "file_diff_unsupported"))
        (self.repo / "new.txt").rmdir()
        git(self.repo, "mv", "a.txt", "b.txt")  # a rename is never an addition
        self.assertEqual(self.diff("net", "b.txt")["change"], "R")

    def test_net_addition_protection_is_path_based_and_partial_comparisons_are_refused(self) -> None:
        git(self.repo, "mv", "secret.txt", "visible.txt")
        self.session.rules = Mock(reason=lambda path, cwd=".": "protected" if "secret" in path else None)
        err = self.refused("net", "visible.txt")
        self.assertEqual(err.body.get("code"), "file_diff_unsupported")
        self.assertNotIn("secret", str(err.body).lower())
        self.assertEqual(self.code("net", "secret.txt"), (403, "protected_path"))
        git(self.repo, "reset", "-q", "--hard")
        self.stage_new()
        self.stage_new("secret-new.txt", "S\n")  # a hidden entry makes the comparison partial
        self.assertEqual(self.code("net", "new.txt"), (400, "file_diff_unsupported"))
        self.assertEqual(self.code("net", "secret-new.txt"), (403, "protected_path"))

    def test_net_addition_independent_copy_of_a_protected_file_stays_readable(self) -> None:
        self.stage_new("copy.txt", LINES)
        self.session.rules = Mock(reason=lambda path, cwd=".": "protected" if "secret" in path else None)
        self.assertEqual(len(self.added(self.diff("net", "copy.txt"))), 20)

    def test_net_addition_of_a_protected_path_runs_no_script(self) -> None:
        self.stage_new("secret-new.txt", "S\n")
        self.session.rules = Mock(reason=lambda path, cwd=".": "protected" if "secret" in path else None)
        calls = self.spy_runs()
        self.assertEqual(self.code("net", "secret-new.txt"), (403, "protected_path"))
        self.assertNotIn("FILE_DIFF", calls)

    def test_net_addition_index_drift_and_worktree_changes_are_refused(self) -> None:
        self.stage_new()
        real = self.session.backend.run
        state = {"n": 0}

        def moving(command, *a, **kw):
            if "xindex=" in command and not state["n"]:
                state["n"] = 1
                self.stage_new("other.txt", "o\n")
            return real(command, *a, **kw)

        self.session.backend.run = moving
        self.assertEqual(self.code("net", "new.txt"), (409, "file_diff_stale"))
        self.session.backend.run = real
        self.assertEqual(self.added(self.diff("net", "new.txt")), ["n1", "n2"])
        (self.repo / "new.txt").unlink()
        state["n"] = 0

        def back(command, *a, **kw):
            if "xindex=" in command and not state["n"]:
                state["n"] = 1
                (self.repo / "new.txt").write_text("back\n")
            return real(command, *a, **kw)

        self.session.backend.run = back
        self.assertEqual(self.diff("net", "new.txt")["changed"], True)  # present when read: the file is what is shown

    def test_net_addition_writes_nothing(self) -> None:
        self.stage_new()
        (self.repo / "new.txt").write_text("changed later\n")
        before = {p: p.stat().st_mtime_ns for p in (self.repo / ".git").rglob("*") if p.is_file()}
        self.diff("net", "new.txt")
        self.assertEqual(before, {p: p.stat().st_mtime_ns for p in (self.repo / ".git").rglob("*") if p.is_file()})
        self.assertFalse((self.repo / ".git" / "index.lock").exists())

    # ------------------------------------------------------------------ staged additions against the index (unstaged)
    def test_unstaged_of_a_staged_addition_is_a_change_against_the_index(self) -> None:
        self.stage_new()
        body = self.diff("unstaged", "new.txt")
        self.assertEqual((body["changed"], body["diff"], body["change"]), (False, None, None))  # unchanged since it was staged
        index = git(self.repo, "rev-parse", ":new.txt")
        (self.repo / "new.txt").write_text("n1\nedited\n")
        calls = self.spy_runs()
        body = self.diff("unstaged", "new.txt")
        self.assertEqual((body["changed"], self.added(body), body["diff"]["deletions"], body["change"]), (True, ["edited"], 1, None))
        self.assertEqual((body["old_oid"], body["old_mode"], body["new_oid"], body["new_mode"]), (index, "100644", None, None))
        self.assertGreaterEqual(calls.count("FILE_DIFF"), 2)
        (self.repo / "new.txt").unlink()  # deleted after it was staged: a deletion against the index, not an addition
        body = self.diff("unstaged", "new.txt")
        self.assertEqual((body["changed"], body["change"], body["diff"]["deletions"], body["old_oid"]), (True, "D", 2, index))

    def test_three_views_of_a_staged_addition_edited_and_deleted(self) -> None:
        self.stage_new()
        index = git(self.repo, "rev-parse", ":new.txt")
        (self.repo / "new.txt").write_text("n1\nedited\n")
        staged, unstaged, net = (self.diff(k, "new.txt") for k in ("staged", "unstaged", "net"))
        self.assertEqual((self.added(staged), staged["change"], staged["new_oid"]), (["n1", "n2"], "A", index))  # HEAD to index
        self.assertEqual((self.added(unstaged), unstaged["change"], unstaged["old_oid"]), (["edited"], None, index))  # index to disk
        self.assertEqual((self.added(net), net["change"], net["old_oid"]), (["n1", "edited"], "A", None))  # HEAD to disk
        (self.repo / "new.txt").unlink()
        staged, unstaged, net = (self.diff(k, "new.txt") for k in ("staged", "unstaged", "net"))
        self.assertEqual((staged["change"], unstaged["change"], unstaged["diff"]["deletions"]), ("A", "D", 2))
        self.assertEqual((net["changed"], net["change"]), (False, "A"))

    def test_unstaged_addition_protection_renames_and_partial_comparisons(self) -> None:
        self.stage_new()
        self.stage_new("secret-new.txt", "S\n")
        (self.repo / "new.txt").write_text("changed\n")
        self.session.rules = Mock(reason=lambda path, cwd=".": "protected" if "secret" in path else None)
        self.assertEqual(self.code("unstaged", "new.txt"), (400, "file_diff_unsupported"))  # a hidden entry: partial comparison
        calls = self.spy_runs()
        self.assertEqual(self.code("unstaged", "secret-new.txt"), (403, "protected_path"))
        self.assertNotIn("FILE_DIFF", calls)
        git(self.repo, "reset", "-q", "--hard")
        git(self.repo, "clean", "-qfd")
        git(self.repo, "mv", "secret.txt", "visible.txt")
        (self.repo / "visible.txt").write_text("edited\n")
        err = self.refused("unstaged", "visible.txt")
        self.assertEqual(err.body.get("code"), "file_diff_unsupported")
        self.assertNotIn("secret", str(err.body).lower())
        git(self.repo, "reset", "-q", "--hard")
        self.session.rules = Mock(reason=lambda path, cwd=".": "protected" if "secret" in path else None)
        self.stage_new("copy.txt", LINES)  # an independent copy of a protected file is readable
        (self.repo / "copy.txt").write_text(LINES + "more\n")
        self.assertEqual(self.added(self.diff("unstaged", "copy.txt")), ["more"])

    def test_unstaged_addition_ignores_untracked_and_intent_to_add_and_special_types(self) -> None:
        (self.repo / "untracked.txt").write_text("u\n")
        self.assertEqual(self.code("unstaged", "untracked.txt")[1], "file_diff_not_found")
        git(self.repo, "add", "-N", "untracked.txt")
        self.assertEqual(self.code("unstaged", "untracked.txt")[1], "file_diff_unsupported")
        git(self.repo, "reset", "-q", "untracked.txt")
        os.symlink("a.txt", self.repo / "ln")
        git(self.repo, "add", "ln")
        self.assertEqual(self.code("unstaged", "ln")[1], "file_diff_unsupported")
        self.stage_new()
        (self.repo / "new.txt").unlink()
        os.symlink("/nonexistent", self.repo / "new.txt")
        self.assertEqual(self.code("unstaged", "new.txt")[1], "file_diff_unsupported")

    def test_unstaged_addition_index_drift_is_stale_and_writes_nothing(self) -> None:
        self.stage_new()
        (self.repo / "new.txt").write_text("changed\n")
        before = {p: p.stat().st_mtime_ns for p in (self.repo / ".git").rglob("*") if p.is_file()}
        self.diff("unstaged", "new.txt")
        self.assertEqual(before, {p: p.stat().st_mtime_ns for p in (self.repo / ".git").rglob("*") if p.is_file()})
        self.assertFalse((self.repo / ".git" / "index.lock").exists())
        real = self.session.backend.run
        state = {"n": 0}

        def moving(command, *a, **kw):
            if "xindex=" in command and not state["n"]:
                state["n"] = 1
                self.stage_new("other.txt", "o\n")
            return real(command, *a, **kw)

        self.session.backend.run = moving
        self.assertEqual(self.code("unstaged", "new.txt"), (409, "file_diff_stale"))
        self.assertEqual(state["n"], 1)

    # ------------------------------------------------------------------ sides of the working-tree kinds
    def test_worktree_kinds_never_describe_the_index_as_the_working_tree(self) -> None:
        head = git(self.repo, "rev-parse", "HEAD:a.txt")
        self.edit(LINES.replace("line 10\n", "staged\n"))
        git(self.repo, "add", "a.txt")
        index = git(self.repo, "rev-parse", ":a.txt")
        self.edit(LINES.replace("line 10\n", "worktree\n"))  # three different versions: HEAD, index, working tree
        unstaged, net = self.diff("unstaged"), self.diff("net")
        self.assertEqual(self.added(unstaged), ["worktree"])
        self.assertEqual((unstaged["old_oid"], unstaged["old_mode"], unstaged["new_oid"], unstaged["new_mode"]), (index, "100644", None, None))
        self.assertEqual(self.added(net), ["worktree"])
        self.assertEqual((net["old_oid"], net["old_mode"], net["new_oid"], net["new_mode"]), (head, "100644", None, None))
        self.assertNotEqual(index, head)
        self.assertNotIn(index, str(net))  # the index id is not part of the net answer
        staged = self.diff("staged")
        self.assertEqual((staged["old_oid"], staged["new_oid"]), (head, index))  # staged still names both blobs

    def test_a_staged_change_cancelled_in_the_working_tree(self) -> None:
        head = git(self.repo, "rev-parse", "HEAD:a.txt")
        self.edit()
        git(self.repo, "add", "a.txt")
        (self.repo / "a.txt").write_text(LINES)  # back to the HEAD text
        net, unstaged = self.diff("net"), self.diff("unstaged")
        self.assertEqual((net["changed"], net["diff"], net["old_oid"], net["old_mode"], net["new_oid"], net["new_mode"]),
                         (False, None, head, "100644", None, None))
        self.assertEqual((unstaged["changed"], self.added(unstaged), unstaged["old_oid"], unstaged["new_oid"]),
                         (True, ["line 10"], git(self.repo, "rev-parse", ":a.txt"), None))

    def test_a_mode_change_in_the_working_tree_is_not_reported_as_a_new_mode(self) -> None:
        (self.repo / "a.txt").chmod(0o755)
        for kind in ("unstaged", "net"):
            with self.subTest(kind=kind):
                body = self.diff(kind)
                self.assertEqual((body["changed"], body["old_mode"], body["new_mode"], body["new_oid"], body["diff"]["hunks"]),
                                 (True, "100644", None, None, []))
        git(self.repo, "add", "a.txt")  # the index mode is now the old side of the unstaged diff
        (self.repo / "a.txt").chmod(0o644)
        body = self.diff("unstaged")
        self.assertEqual((body["changed"], body["old_mode"], body["old_oid"], body["new_mode"], body["new_oid"]),
                         (True, "100755", git(self.repo, "rev-parse", ":a.txt"), None, None))
        self.assertEqual(self.diff("net")["old_mode"], "100644")  # HEAD's mode

    # ------------------------------------------------------------------ unstaged deletions (index to working tree)
    def test_unstaged_deletion_is_shown_against_the_index(self) -> None:
        (self.repo / "empty.txt").write_text("")
        (self.repo / "img.bin").write_bytes(b"\0\1")
        (self.repo / "sp ace [1].txt").write_text("s\n")
        self.commit("more")
        for name in ("a.txt", "empty.txt", "img.bin", "sp ace [1].txt"):
            (self.repo / name).unlink()
        body = self.diff("unstaged", "a.txt")
        self.assertEqual((body["changed"], body["old_mode"], body["new_mode"], body["diff"]["deletions"]), (True, "100644", None, 20))
        self.assertEqual((body["old_oid"], body["new_oid"]), (git(self.repo, "rev-parse", ":a.txt"), None))
        self.assertEqual(self.diff("unstaged", "empty.txt")["diff"]["hunks"], [])
        self.assertTrue(self.diff("unstaged", "img.bin")["diff"]["binary"])
        self.assertEqual(self.diff("unstaged", "sp ace [1].txt")["diff"]["deletions"], 1)
        self.assertEqual(self.diff("net", "a.txt")["diff"]["deletions"], 20)
        self.assertEqual(self.diff("net", "a.txt")["old_oid"], git(self.repo, "rev-parse", "HEAD:a.txt"))

    def test_unstaged_deletion_edge_cases_stay_unsupported(self) -> None:
        os.symlink("a.txt", self.repo / "ln")
        (self.repo / "d").mkdir()
        (self.repo / "d" / "f.txt").write_text("x\n")
        self.commit("setup")
        (self.repo / "a.txt").unlink()
        os.symlink("/nonexistent", self.repo / "a.txt")  # type change, not a deletion
        self.assertEqual(self.code("unstaged", "a.txt"), (400, "file_diff_unsupported"))
        (self.repo / "ln").unlink()  # a tracked symlink is not a regular file
        self.assertEqual(self.code("unstaged", "ln"), (400, "file_diff_unsupported"))
        (self.repo / "d" / "f.txt").unlink()
        (self.repo / "d").rename(self.repo / "e")
        os.symlink("e", self.repo / "d")
        self.assertEqual(self.code("unstaged", "d/f.txt"), (400, "file_diff_unsupported"))

    def test_unstaged_deleted_rename_and_untracked_are_not_deletions(self) -> None:
        git(self.repo, "mv", "secret.txt", "moved.txt")
        self.assertEqual(self.code("unstaged", "secret.txt"), (400, "file_diff_unsupported"))
        (self.repo / "untracked.txt").write_text("u\n")
        self.assertEqual(self.code("unstaged", "untracked.txt"), (404, "file_diff_not_found"))

    def test_unstaged_deletion_of_a_protected_path_runs_no_script(self) -> None:
        (self.repo / "secret.txt").unlink()
        self.session.rules = Mock(reason=lambda path, cwd=".": "protected" if "secret" in path else None)
        calls = self.spy_runs()
        self.assertEqual(self.code("unstaged", "secret.txt"), (403, "protected_path"))
        self.assertNotIn("FILE_DIFF", calls)

    def test_unstaged_deletion_reappearing_between_the_runs_is_refused(self) -> None:
        (self.repo / "a.txt").unlink()
        real = self.session.backend.run
        state = {"n": 0}

        def back(command, *a, **kw):
            if "want=" in command and not state["n"]:
                state["n"] = 1
                (self.repo / "a.txt").write_text(LINES)
            return real(command, *a, **kw)

        self.session.backend.run = back
        self.assertEqual(self.code("unstaged", "a.txt"), (400, "file_diff_unsupported"))
        self.assertEqual(state["n"], 1)

    # ------------------------------------------------------------------ net deletions (HEAD to a path absent on disk)
    def test_net_deletion_is_the_head_content_whatever_the_index_holds(self) -> None:
        (self.repo / "empty.txt").write_text("")
        (self.repo / "img.bin").write_bytes(b"\0\1")
        (self.repo / "sp ace [1].txt").write_text("s\n")
        self.commit("more")
        self.edit("staged text\n")
        git(self.repo, "add", "a.txt")  # staged content differs from HEAD, then the file goes away
        for name in ("a.txt", "empty.txt", "img.bin", "sp ace [1].txt"):
            (self.repo / name).unlink()
        body = self.diff("net", "a.txt")
        self.assertEqual((body["kind"], body["changed"], body["old_mode"], body["new_mode"], body["new_oid"]), ("net", True, "100644", None, None))
        self.assertEqual(body["diff"]["deletions"], 20)  # the HEAD lines, never the index text
        self.assertEqual((body["old_oid"], body["old_mode"]), (git(self.repo, "rev-parse", "HEAD:a.txt"), "100644"))
        self.assertNotEqual(body["old_oid"], git(self.repo, "rev-parse", ":a.txt"))
        self.assertNotIn("staged text", str(body))
        self.assertEqual(body["head"], git(self.repo, "rev-parse", "HEAD"))
        self.assertEqual(self.diff("net", "empty.txt")["diff"]["hunks"], [])
        self.assertTrue(self.diff("net", "img.bin")["diff"]["binary"])
        self.assertEqual(self.diff("net", "sp ace [1].txt")["diff"]["deletions"], 1)

    def test_net_staged_deletion_is_classified_and_pinned(self) -> None:
        git(self.repo, "rm", "-q", "a.txt")
        calls = self.spy_runs()
        body = self.diff("net", "a.txt")
        self.assertEqual((body["changed"], body["old_mode"], body["new_mode"], body["diff"]["deletions"]), (True, "100644", None, 20))
        self.assertEqual((body["old_oid"], body["new_oid"]), (git(self.repo, "rev-parse", "HEAD:a.txt"), None))
        self.assertEqual(body["head"], git(self.repo, "rev-parse", "HEAD"))
        self.assertGreaterEqual(calls.count("FILE_DIFF"), 2)

    def test_net_staged_deletion_with_the_file_back_on_disk_is_not_a_deletion(self) -> None:
        git(self.repo, "rm", "-q", "--cached", "a.txt")  # untracked now: nothing to show for the net diff
        self.assertEqual(self.code("net", "a.txt")[1], "file_diff_unsupported")
        git(self.repo, "reset", "-q", "--hard")
        git(self.repo, "rm", "-q", "a.txt")
        (self.repo / "a.txt").write_text("again\n")
        self.assertEqual(self.code("net", "a.txt")[1], "file_diff_unsupported")  # no untracked read

    def test_net_deletion_edge_cases_stay_unsupported(self) -> None:
        os.symlink("a.txt", self.repo / "ln")
        (self.repo / "d").mkdir()
        (self.repo / "d" / "f.txt").write_text("x\n")
        self.commit("setup")
        (self.repo / "a.txt").unlink()
        os.symlink("/nonexistent", self.repo / "a.txt")
        self.assertEqual(self.code("net", "a.txt"), (400, "file_diff_unsupported"))
        (self.repo / "ln").unlink()
        self.assertEqual(self.code("net", "ln"), (400, "file_diff_unsupported"))
        git(self.repo, "rm", "-q", "--cached", "ln")
        self.assertEqual(self.code("net", "ln"), (400, "file_diff_unsupported"))
        (self.repo / "d" / "f.txt").unlink()
        (self.repo / "d").rename(self.repo / "e")
        os.symlink("e", self.repo / "d")
        self.assertEqual(self.code("net", "d/f.txt"), (400, "file_diff_unsupported"))

    def test_net_deletion_rename_and_untracked_are_not_deletions(self) -> None:
        git(self.repo, "mv", "secret.txt", "moved.txt")
        self.assertEqual(self.code("net", "secret.txt"), (400, "file_diff_unsupported"))
        self.assertEqual(self.diff("net", "moved.txt")["change"], "R")
        (self.repo / "untracked.txt").write_text("u\n")
        self.assertEqual(self.code("net", "untracked.txt"), (404, "file_diff_not_found"))

    def test_net_staged_deletion_protection_is_path_based(self) -> None:
        git(self.repo, "mv", "secret.txt", "visible.txt")
        self.session.rules = Mock(reason=lambda path, cwd=".": "protected" if "secret" in path else None)
        err = self.refused("net", "visible.txt")
        self.assertNotIn("secret", str(err.body).lower())
        self.assertEqual(self.code("net", "secret.txt"), (403, "protected_path"))
        git(self.repo, "reset", "-q", "--hard")
        git(self.repo, "rm", "-q", "a.txt")
        (self.repo / "secret-new.txt").write_text("S\n")
        git(self.repo, "add", "secret-new.txt")  # a hidden entry makes the staged comparison partial
        self.assertEqual(self.code("net", "a.txt"), (400, "file_diff_unsupported"))

    def test_net_deletion_of_a_protected_path_runs_no_script(self) -> None:
        git(self.repo, "rm", "-q", "secret.txt")
        self.session.rules = Mock(reason=lambda path, cwd=".": "protected" if "secret" in path else None)
        calls = self.spy_runs()
        self.assertEqual(self.code("net", "secret.txt"), (403, "protected_path"))
        self.assertNotIn("FILE_DIFF", calls)

    def test_net_staged_deletion_index_drift_and_reappearance_are_refused(self) -> None:
        git(self.repo, "rm", "-q", "a.txt")
        real = self.session.backend.run
        state = {"n": 0}

        def moving(command, *a, **kw):
            if "xindex=" in command and not state["n"]:
                state["n"] = 1
                (self.repo / "other.txt").write_text("o\n")
                git(self.repo, "add", "other.txt")
            return real(command, *a, **kw)

        self.session.backend.run = moving
        self.assertEqual(self.code("net", "a.txt"), (409, "file_diff_stale"))
        self.session.backend.run = real
        self.assertEqual(self.diff("net", "a.txt")["diff"]["deletions"], 20)
        (self.repo / "a.txt").unlink(missing_ok=True)
        git(self.repo, "reset", "-q", "--hard")
        (self.repo / "a.txt").unlink()
        state["n"] = 0

        def back(command, *a, **kw):
            if "want=" in command and not state["n"]:
                state["n"] = 1
                (self.repo / "a.txt").write_text(LINES)
            return real(command, *a, **kw)

        self.session.backend.run = back
        self.assertEqual(self.code("net", "a.txt"), (400, "file_diff_unsupported"))

    def test_net_deletion_writes_nothing(self) -> None:
        git(self.repo, "rm", "-q", "a.txt")
        (self.repo / "secret.txt").unlink()
        before = {p: p.stat().st_mtime_ns for p in (self.repo / ".git").rglob("*") if p.is_file()}
        self.diff("net", "a.txt")
        self.diff("net", "secret.txt")
        self.assertEqual(before, {p: p.stat().st_mtime_ns for p in (self.repo / ".git").rglob("*") if p.is_file()})
        self.assertFalse((self.repo / ".git" / "index.lock").exists())

    def test_protected_project_folder_is_refused_before_the_scope(self) -> None:
        self.session.rules = Mock(reason=lambda path, cwd=".": "protected" if path.startswith("proj") else None)
        self.never_runs()
        self.assertEqual(self.code("net")[0], 403)

    def test_a_visible_file_never_discloses_a_protected_rename_origin(self) -> None:
        git(self.repo, "mv", "secret.txt", "visible.txt")
        self.commit("rename")
        self.session.rules = Mock(reason=lambda path, cwd=".": "protected" if "secret" in path else None)
        err = self.refused("commit", "visible.txt", commit=git(self.repo, "rev-parse", "HEAD"))
        self.assertEqual(err.body.get("code"), "file_diff_unsupported")
        self.assertNotIn("secret", str(err))
        self.assertEqual(self.code("commit", "secret.txt", commit=git(self.repo, "rev-parse", "HEAD"))[1], "protected_path")

    def test_grants_open_backends_and_isolation(self) -> None:
        self.never_runs()
        stranger = FilePanel("user-b", AGENT, Mock(names=lambda: []), {"atlas": self.session}, FileGrants(), "sid")
        self.assertEqual(self.code("net", panel=stranger), (403, None))  # not granted to this user and agent
        other_agent = FilePanel("user-a", "other_agent", Mock(names=lambda: []), {"atlas": self.session}, self.panel.grants, "sid")
        self.assertEqual(self.code("net", panel=other_agent)[0], 403)
        self.assertEqual(self.code("net", root="backend:nowhere")[0], 404)
        self.assertEqual(self.code("net", root="notes")[0], 404)  # no sources here; and never a source
        self.assertEqual(self.code("net", root="")[0], 404)
        self.assertFalse(self.audit.exists())
        with patch("src.service.files.FILE_PANEL", Mock(max_file_mib=25, max_entries=10, open_backends=["atlas"])):
            self.session.backend.run = Mock(return_value=Result(9, "", ""))
            self.assertEqual(self.code("net", panel=stranger)[1], "unsupported_layout")  # reached the backend: no grant needed

    def test_audit_must_be_writable_and_a_truncated_answer_is_refused(self) -> None:
        self.edit()
        real = self.session.backend.run

        def cut(command, *a, **kw):
            result = real(command, *a, **kw)
            return Result(result.exit_code, result.stdout, result.stderr, truncated="@NETDIFF" in command)

        self.session.backend.run = cut
        self.assertEqual(self.code("net"), (400, "unsupported_layout"))
        self.assertTrue(self.audit.exists())

    def test_a_two_mib_patch_travels_in_one_untruncated_stdout(self) -> None:
        """The largest allowed patch (2 MiB raw, about 2.8 MiB of base64) comes back whole through the backend's stdout."""
        from src.terminal.backends import run_process

        class Real:  # the real process runner of the local and ssh backends (no output cap of its own)
            def run(self, command, cwd, timeout, stdin=None):
                env = {**os.environ, "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1"}
                return run_process(["/bin/bash", "-c", command], cwd=cwd, env=env, timeout=timeout, stdin=None)

        self.session.backend = Real()
        limit = 2 * 1024 * 1024
        (self.repo / "big.txt").write_text("".join(f"{i:07d}\n" for i in range(5)))
        self.commit("big")
        # a patch of exactly the limit: the old side one line, the new side padded to hit the byte count
        head = b"diff --git a/big.txt b/big.txt\n"
        probe = self.measure(b"x")
        pad = limit - probe + 1
        (self.repo / "big.txt").write_text("x" * pad + "\n")
        raw = self.measure(None)
        self.assertEqual(raw, limit)
        self.assertEqual(self.diff("net", "big.txt")["changed"], True)
        (self.repo / "big.txt").write_text("x" * (pad + 1) + "\n")
        self.assertEqual(self.code("net", "big.txt"), (413, "file_diff_too_large"))
        self.assertIsNotNone(head)

    def measure(self, content):
        """Size of the `git diff HEAD` patch of big.txt (a stand-in for what the script bounds)."""
        if content is not None:
            (self.repo / "big.txt").write_text(content.decode() + "\n")
        import subprocess
        return len(subprocess.run([GIT, "diff", "--no-ext-diff", "--no-renames", "--no-color", "-U3", "--no-abbrev", "HEAD", "--", "big.txt"],
                                  cwd=self.repo, capture_output=True, check=True).stdout)

    def test_the_supported_kinds_are_the_five_scripts(self) -> None:
        self.assertEqual(sorted(FILE_DIFF_KINDS), ["branch", "commit", "net", "staged", "unstaged"])


if __name__ == "__main__":
    unittest.main()
