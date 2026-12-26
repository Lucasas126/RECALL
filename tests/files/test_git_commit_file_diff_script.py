"""Commit single-file diff script (selected parent to the commit): synthetic repositories only, no service wiring."""
import base64
import os
import subprocess
import unittest

from src.service import git_project_scripts as scripts
from src.service.git_diff import GitDiffError, parse_file_diff
from tests.files import test_git_unstaged_file_diff_script as base
from tests.files.test_git_unstaged_file_diff_script import GIT, LIMIT, LINES, git


def unframe(stdout: str) -> dict:
    lines = stdout.split("\n")
    assert lines[0] == "@COMMITFILEDIFF 1" and lines[-1] == "" and lines[-2] == "@END" and lines[-4] == "@DATA", lines
    head = {line[1:].partition(" ")[0]: line[1:].partition(" ")[2] for line in lines[1:-4]}
    head["RAW"] = base64.b64decode(lines[-3], validate=True)
    assert len(head["RAW"]) == int(head.pop("BYTES"))
    return head


def added(raw):
    return [line.text for h in parse_file_diff(raw).hunks for line in h.lines if line.kind == "added"]


def deleted(raw):
    return [line.text for h in parse_file_diff(raw).hunks for line in h.lines if line.kind == "deleted"]


@unittest.skipUnless(GIT, "git not installed")
class CommitFileDiffScriptTests(unittest.TestCase):
    setUp = base.UnstagedFileDiffScriptTests.setUp
    write = base.UnstagedFileDiffScriptTests.write
    track = base.UnstagedFileDiffScriptTests.track
    shim = base.UnstagedFileDiffScriptTests.shim

    def run_script(self, commit=None, path="a.txt", parent="", limit=LIMIT, hostile_env=None, path_env=None, want=None, pins=None, oldpath=None):
        extra = {} if want is None else dict(want=want, **(pins or self.pins(commit, parent)))
        if oldpath is not None:
            extra["oldpath"] = oldpath
        text = scripts.assign(base=str(self.base), root=str(self.root), gitdir=str(self.gitdir), common=str(self.common),
                              commit=commit or self.head(), parent=parent, path=path, limit=limit, **extra) + scripts.COMMIT_FILE_DIFF
        env = {"PATH": path_env or os.environ["PATH"], "HOME": str(self.base), **(hostile_env or {})}
        return subprocess.run(["bash", "-c", text], cwd=self.base, env=env, capture_output=True, text=True, timeout=60)

    def pins(self, commit=None, parent=""):
        commit = commit or self.head()
        return dict(xhead=self.head(), xbase=git(self.root, "rev-parse", f"{commit}^{parent or 1}"))

    def ok(self, commit=None, path="a.txt", parent="", **kw):
        r = self.run_script(commit, path, parent, **kw)
        self.assertEqual(r.returncode, 0, r.stderr)
        return unframe(r.stdout)

    def fails(self, code, commit=None, path="a.txt", parent="", **kw):
        r = self.run_script(commit, path, parent, **kw)
        self.assertEqual((r.returncode, r.stdout), (code, ""), r.stderr)

    def head(self):
        return git(self.root, "rev-parse", "HEAD")

    def version(self, n):
        return LINES.replace("line 10\n", f"version {n}\n")

    def commit(self, message="c"):
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", message)
        return self.head()

    def merge_repo(self):
        """init; `side` edits line 2 of a.txt, main edits line 10, then they are merged. Returns (init, main, side, merge)."""
        init = self.head()
        git(self.root, "switch", "-q", "-c", "side")
        self.write("a.txt", LINES.replace("line 2\n", "side two\n"))
        side = self.commit("side")
        git(self.root, "switch", "-q", "main")
        self.write("a.txt", self.version(1))
        main = self.commit("main")
        git(self.root, "merge", "-q", "--no-ff", "--no-edit", "side")
        return init, main, side, self.head()

    def test_modified_file_is_the_patch_against_the_only_parent(self):
        parent = self.head()
        self.write("a.txt", self.version(1))
        commit = self.commit()
        got = self.ok()
        self.assertEqual((added(got["RAW"]), deleted(got["RAW"])), (["version 1"], ["line 10"]))
        self.assertEqual((got["COMMITOID"], got["HEADOID"], got["PARENTS"], got["PARENT"], got["BASEOID"], got["CHANGED"]),
                         (commit, commit, parent, "1", parent, "1"))
        self.assertEqual((got["OLDMODE"], got["NEWMODE"]), ("100644", "100644"))
        self.assertEqual((got["OLDOID"], got["NEWOID"]), (git(self.root, "rev-parse", f"{parent}:a.txt"), git(self.root, "rev-parse", "HEAD:a.txt")))

    def test_three_lines_of_context(self):
        self.write("a.txt", self.version(1))
        self.commit()
        lines = parse_file_diff(self.ok()["RAW"]).hunks[0].lines
        self.assertEqual([line.kind for line in lines], ["context"] * 3 + ["deleted", "added"] + ["context"] * 3)

    def test_an_ancestor_of_head_is_diffed_against_its_own_parent(self):
        self.write("a.txt", self.version(1))
        middle = self.commit()
        self.write("a.txt", self.version(2))
        self.commit()
        self.assertEqual(added(self.ok(middle)["RAW"]), ["version 1"])

    def test_merge_first_parent_is_the_default_and_the_second_can_be_chosen(self):
        init, main, side, merge = self.merge_repo()
        first = self.ok(merge)
        self.assertEqual((first["PARENTS"], first["PARENT"], first["BASEOID"]), (f"{main} {side}", "1", main))
        self.assertEqual(added(first["RAW"]), ["side two"])
        self.assertEqual(self.ok(merge, parent="1")["RAW"], first["RAW"])
        second = self.ok(merge, parent="2")
        self.assertEqual((second["PARENT"], second["BASEOID"], added(second["RAW"])), ("2", side, ["version 1"]))

    def test_invalid_parent_selectors(self):
        _, _, side, merge = self.merge_repo()
        marker = self.base / "marker"
        for parent in ("0", "3", "01", "1x", "-1", "+1", "1 2", "9999", "x", f"$(touch {marker})", "1;x", "\u0661", "1\n", side):
            with self.subTest(parent=parent):
                self.fails(22, merge, parent=parent)
        self.assertFalse(marker.exists())

    def test_unreachable_unknown_and_malformed_commits(self):
        git(self.root, "switch", "-q", "-c", "other")
        self.write("a.txt", self.version(5))
        other = self.commit()
        git(self.root, "switch", "-q", "main")
        self.fails(21, other)  # a real commit that HEAD does not reach
        self.fails(21, "0" * 40)
        for commit in ("", "HEAD", "main", self.head()[:12], self.head().upper(), self.head() + "0", "$(touch x)", "-x"):
            with self.subTest(commit=commit):
                r = self.run_script(commit or " ")
                self.assertEqual((r.returncode, r.stdout), (20, ""))
        self.fails(21, git(self.root, "rev-parse", "HEAD^{tree}"))  # a tree id is not a commit

    def test_unchanged_in_this_commit_is_a_distinct_success(self):
        self.write("other.txt", "x\n")
        self.commit()
        got = self.ok()
        self.assertEqual((got["CHANGED"], got["RAW"], got["OLDOID"] == got["NEWOID"]), ("0", b"", True))
        with self.assertRaises(GitDiffError):
            parse_file_diff(got["RAW"])

    def test_mode_only_change(self):
        os.chmod(self.root / "a.txt", 0o755)
        self.commit()
        got = self.ok()
        self.assertEqual((got["CHANGED"], got["OLDMODE"], got["NEWMODE"]), ("1", "100644", "100755"))
        self.assertEqual(parse_file_diff(got["RAW"]).hunks, ())

    def test_binary_is_a_summary_without_payload(self):
        self.track("img.bin", b"\0\1\2old")
        self.write("img.bin", b"\0\1\2new")
        self.commit()
        diff = parse_file_diff(self.ok(path="img.bin")["RAW"])
        self.assertEqual((diff.binary, diff.patch, diff.additions, diff.hunks), (True, None, None, ()))

    def test_root_commit_regular_file_is_an_addition_against_the_empty_tree(self):
        git(self.root, "switch", "-q", "--orphan", "fresh")
        self.write("n.txt", "one\ntwo\n")
        self.write("sub/m.txt", "three\n")
        root = self.commit("root")
        got = self.ok(root, "n.txt")
        self.assertEqual((got["PARENTS"], got["PARENT"], got["BASEOID"], got["CHANGED"], got["OLDMODE"], got["OLDOID"]),
                         ("", "", git(self.root, "hash-object", "-t", "tree", "/dev/null"), "1", "", ""))
        self.assertEqual((got["NEWMODE"], got["NEWOID"]), ("100644", git(self.root, "rev-parse", "HEAD:n.txt")))
        self.assertEqual(added(got["RAW"]), ["one", "two"])
        self.assertEqual(added(self.ok(root, "sub/m.txt")["RAW"]), ["three"])
        self.fails(22, root, "n.txt", parent="1")
        self.fails(24, root, "missing.txt")

    def test_a_file_added_by_a_non_root_commit_is_refused(self):
        self.write("new.txt", "x\n")
        self.commit()
        self.fails(23, path="new.txt")

    def test_explicit_addition_and_deletion_in_a_non_root_commit(self):
        self.write("new.txt", "x\ny\n")
        self.write("empty.txt", "")
        self.write("img.bin", b"\0\1")
        git(self.root, "rm", "-q", "a.txt")
        self.commit("add and delete")
        for name in ("new.txt", "a.txt", "empty.txt"):
            self.fails(23, path=name)
        got = self.ok(path="new.txt", want="A")
        self.assertEqual((got["CHANGED"], got["OLDMODE"], got["OLDOID"], got["NEWMODE"]), ("1", "", "", "100644"))
        self.assertEqual(added(got["RAW"]), ["x", "y"])
        got = self.ok(path="a.txt", want="D")
        self.assertEqual((got["OLDMODE"], got["NEWMODE"], got["NEWOID"], len(deleted(got["RAW"]))), ("100644", "", "", 20))
        self.assertEqual(parse_file_diff(self.ok(path="empty.txt", want="A")["RAW"]).hunks, ())
        self.assertTrue(parse_file_diff(self.ok(path="img.bin", want="A")["RAW"]).binary)
        self.fails(23, path="new.txt", want="D")
        self.fails(23, path="a.txt", want="A")
        self.fails(25, path="new.txt", want="A", pins={"xhead": "0" * 40, "xbase": self.pins()["xbase"]})
        self.fails(25, path="new.txt", want="A", pins={"xhead": self.head(), "xbase": "0" * 40})

    def test_deleted_symlink_type_change_gitlink_and_directory_are_refused(self):
        os.symlink("a.txt", self.root / "link")
        self.write("d/x.txt", "x\n")
        self.commit("link and dir")
        git(self.root, "rm", "-q", "a.txt")
        os.remove(self.root / "link")
        os.symlink("b", self.root / "link")
        git(self.root, "add", "-A")
        git(self.root, "update-index", "--add", "--cacheinfo", "160000", self.head(), "sub")
        git(self.root, "commit", "-q", "-m", "changes")
        self.fails(23, path="a.txt")
        self.fails(23, path="link")
        self.fails(23, path="sub")
        self.fails(23, path="d")

    def test_an_explicit_rename_shows_the_actual_hunks_and_the_old_path(self):
        git(self.root, "mv", "a.txt", "b.txt")
        self.write("b.txt", self.version(1))
        self.commit()
        got = self.ok(path="b.txt", want="R", oldpath="a.txt")
        self.assertEqual((got["OLDPATH"], got["OLDMODE"], got["NEWMODE"], got["CHANGED"]), ("a.txt", "100644", "100644", "1"))
        self.assertEqual((added(got["RAW"]), deleted(got["RAW"])), (["version 1"], ["line 10"]))
        self.assertEqual(got["OLDOID"], git(self.root, "rev-parse", "HEAD~1:a.txt"))

    def test_a_pure_rename_with_a_mode_change_and_a_non_rename_frame(self):
        git(self.root, "mv", "a.txt", "b.txt")
        os.chmod(self.root / "b.txt", 0o755)
        self.commit()
        got = self.ok(path="b.txt", want="R", oldpath="a.txt")
        self.assertEqual((got["OLDMODE"], got["NEWMODE"], got["OLDOID"] == got["NEWOID"]), ("100644", "100755", True))
        self.assertEqual(parse_file_diff(got["RAW"]).hunks, ())
        self.write("b.txt", self.version(2))
        self.commit()
        self.assertEqual(self.ok(path="b.txt")["OLDPATH"], "")

    def test_a_rename_request_must_match_one_pair_and_never_a_root_commit(self):
        git(self.root, "mv", "a.txt", "b.txt")
        self.commit()
        self.fails(23, path="b.txt", want="R")
        self.fails(23, path="b.txt", want="R", oldpath="b.txt")
        self.fails(23, path="b.txt", want="R", oldpath="nope.txt")
        self.fails(23, path="a.txt", want="R", oldpath="b.txt")
        self.fails(23, path="b.txt", want="A", oldpath="a.txt")
        self.fails(22, path="b.txt", want="R", oldpath="../a.txt")
        self.fails(25, path="b.txt", want="R", oldpath="a.txt", pins=dict(self.pins(), xbase="0" * 40))
        root = git(self.root, "rev-list", "--max-parents=0", "HEAD")
        self.fails(23, root, path="a.txt", want="R", oldpath="b.txt", pins=dict(xhead=self.head(), xbase=git(self.root, "hash-object", "-t", "tree", "/dev/null")))

    def test_a_copy_and_a_crossed_pair_are_not_renames(self):
        self.write("c.txt", "".join(f"c {i}\n" for i in range(20)))
        self.commit()
        self.write("d.txt", LINES)  # a copy of a.txt
        self.commit()
        self.fails(23, path="d.txt", want="R", oldpath="a.txt")
        git(self.root, "mv", "a.txt", "b.txt")
        git(self.root, "mv", "c.txt", "e.txt")
        self.commit()
        self.assertEqual(self.ok(path="e.txt", want="R", oldpath="c.txt")["OLDPATH"], "c.txt")
        self.fails(23, path="e.txt", want="R", oldpath="a.txt")

    def test_a_rename_is_refused_on_both_paths(self):
        git(self.root, "mv", "a.txt", "b.txt")
        self.write("b.txt", self.version(1))
        self.commit()
        self.fails(23, path="a.txt")
        self.fails(23, path="b.txt")

    def test_literal_special_character_paths(self):
        names = ["sp ace.txt", "caf\u00e9.txt", "-dash.txt", "[br]*?.txt", ":(top)x.txt", "a*.txt", "d i r/in ner.txt", ".hidden"]
        for name in names:
            self.write(name, "one\n")
        self.write("ab.txt", "one\n")
        self.commit("names")
        for name in names:
            self.write(name, "two\n")
        self.commit("edit")
        for name in names:
            with self.subTest(name=name):
                self.assertEqual(added(self.ok(path=name)["RAW"]), ["two"])

    def test_invalid_paths_and_not_found(self):
        self.write("a.txt", self.version(1))
        self.commit()
        for path in ("", "/a.txt", "../a.txt", "./a.txt", "a/", "a\nb", ".git/config", "x/.git/y"):
            with self.subTest(path=path):
                self.fails(22, path=path)
        self.fails(24, path="missing.txt")
        self.fails(24, path="*.txt")

    def test_uncommitted_changes_are_ignored(self):
        self.write("a.txt", self.version(1))
        self.commit()
        want = self.ok()["RAW"]
        self.write("a.txt", self.version(9))
        git(self.root, "add", "a.txt")
        self.write("a.txt", self.version(10))
        self.assertEqual(self.ok()["RAW"], want)

    def test_overflow_is_an_error_never_a_truncated_success(self):
        self.write("a.txt", self.version(1))
        self.commit()
        self.fails(12, limit=40)
        self.assertEqual(self.ok(limit=len(self.ok()["RAW"]))["CHANGED"], "1")
        for limit in ("", "1;x", "-1", "x"):
            with self.subTest(limit=limit):
                self.fails(9, limit=limit)

    def test_unborn_head_shallow_and_partial_clone(self):
        self.write("a.txt", self.version(1))
        self.commit()
        cfg = self.gitdir / "config"
        original = cfg.read_text()
        cfg.write_text(original + "[extensions]\n\tpartialclone = origin\n")
        self.fails(13)
        cfg.write_text(original)
        (self.gitdir / "shallow").write_text(self.head() + "\n")
        self.fails(17)

    def test_unsafe_config_is_refused_before_git_runs(self):
        marker = self.base / "marker"
        self.write("a.txt", self.version(1))
        self.commit()
        (self.root / ".gitattributes").write_text("*.txt diff=probe\n")
        cfg = self.gitdir / "config"
        original = cfg.read_text()
        for extra in (f"[diff \"probe\"]\n\ttextconv = touch {marker}\n", f"[diff]\n\texternal = touch {marker}\n"):
            with self.subTest(extra=extra):
                cfg.write_text(original + extra)
                self.fails(9)
                self.assertFalse(marker.exists())

    def test_hostile_environment_and_hooks_run_nothing(self):
        marker = self.base / "marker"
        self.write("a.txt", self.version(1))
        self.commit()
        got = self.ok(hostile_env={
            "GIT_EXTERNAL_DIFF": f"touch {marker}", "GIT_PAGER": f"touch {marker}", "GIT_DIR": str(self.base / "no"),
            "GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "diff.external", "GIT_CONFIG_VALUE_0": f"touch {marker}",
            "GIT_DIFF_OPTS": "--unified=9"})
        self.assertEqual(len(parse_file_diff(got["RAW"]).hunks[0].lines), 8)
        self.assertFalse(marker.exists())

    def test_no_writes_to_the_repository(self):
        self.write("a.txt", self.version(1))
        self.commit()
        snapshot = {p: p.stat().st_mtime_ns for p in self.gitdir.rglob("*") if p.is_file()}
        objects = sorted(str(p) for p in (self.gitdir / "objects").rglob("*"))
        self.ok()
        self.assertEqual(snapshot, {p: p.stat().st_mtime_ns for p in self.gitdir.rglob("*") if p.is_file()})
        self.assertEqual(objects, sorted(str(p) for p in (self.gitdir / "objects").rglob("*")))

    def test_the_result_is_stable_when_head_moves_during_the_run(self):
        self.write("a.txt", self.version(1))
        commit = self.commit()
        want = self.ok()
        move = (f'cd "{self.root}" && "$realgit" -c user.name=t -c user.email=t@example.invalid -c core.hooksPath=/dev/null '
                f'commit -q --allow-empty -m moved')
        got = self.ok(path_env=self.shim("ls-tree", move))
        self.assertTrue((self.base / "shim-done").exists())
        self.assertEqual((got["HEADOID"], got["RAW"]), (want["HEADOID"], want["RAW"]))
        self.assertNotEqual(self.head(), commit)

    def test_script_text_pins_the_safe_options(self):
        text = scripts.COMMIT_FILE_DIFF
        for needle in ("diff-tree -p", "--no-ext-diff", "--no-textconv", "--no-renames", "-U3", "GIT_LITERAL_PATHSPECS=1"):
            self.assertIn(needle, text)
        for forbidden in ("--cached", "diff-files", "diff-index", "git diff "):
            self.assertNotIn(forbidden, text)
        self.assertLess(text.index("( " + scripts.STATUS_PREFLIGHT_BODY), text.index("git -c"))


if __name__ == "__main__":
    unittest.main()
