"""Branch comparison single-file diff script (unique merge base to the pinned HEAD): synthetic repositories only."""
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
    assert lines[0] == "@BRANCHDIFF 1" and lines[-1] == "" and lines[-2] == "@END" and lines[-4] == "@DATA", lines
    head = dict((line[1:].partition(" ")[0], line[1:].partition(" ")[2]) for line in lines[1:-4])
    head["RAW"] = base64.b64decode(lines[-3], validate=True)
    assert len(head["RAW"]) == int(head.pop("BYTES"))
    return head


def added(raw):
    return [line.text for h in parse_file_diff(raw).hunks for line in h.lines if line.kind == "added"]


def deleted(raw):
    return [line.text for h in parse_file_diff(raw).hunks for line in h.lines if line.kind == "deleted"]


@unittest.skipUnless(GIT, "git not installed")
class BranchFileDiffScriptTests(unittest.TestCase):
    """HEAD is `main`; `topic` diverges from the first commit, so the merge base is that commit."""
    setUp = base.UnstagedFileDiffScriptTests.setUp
    write = base.UnstagedFileDiffScriptTests.write
    track = base.UnstagedFileDiffScriptTests.track
    shim = base.UnstagedFileDiffScriptTests.shim

    def run_script(self, path="a.txt", ref="topic", limit=LIMIT, hostile_env=None, path_env=None, want=None, pins=None, oldpath=None):
        extra = {} if want is None else dict(want=want, **(pins or self.pins(ref)))
        if oldpath is not None:
            extra["oldpath"] = oldpath
        text = scripts.assign(base=str(self.base), root=str(self.root), gitdir=str(self.gitdir), common=str(self.common),
                              ref=ref, path=path, limit=limit, **extra) + scripts.BRANCH_FILE_DIFF
        env = {"PATH": path_env or os.environ["PATH"], "HOME": str(self.base), **(hostile_env or {})}
        return subprocess.run(["bash", "-c", text], cwd=self.base, env=env, capture_output=True, text=True, timeout=60)

    def ok(self, path="a.txt", **kw):
        r = self.run_script(path, **kw)
        self.assertEqual(r.returncode, 0, r.stderr)
        return unframe(r.stdout)

    def fails(self, code, path="a.txt", **kw):
        r = self.run_script(path, **kw)
        self.assertEqual((r.returncode, r.stdout), (code, ""), r.stderr)

    def pins(self, ref="topic"):
        return dict(xhead=git(self.root, "rev-parse", "HEAD"), xref=git(self.root, "rev-parse", ref),
                    xbase=git(self.root, "merge-base", ref, "HEAD"))

    def version(self, n):
        return LINES.replace("line 10\n", f"version {n}\n")

    def commit(self, message="c"):
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", message)
        return git(self.root, "rev-parse", "HEAD")

    def diverge(self):
        """`topic` gets its own commit on a.txt; main then changes line 10. Returns the merge base."""
        mergebase = git(self.root, "rev-parse", "HEAD")
        git(self.root, "branch", "topic")
        self.write("a.txt", self.version(1))
        self.commit("main change")
        git(self.root, "checkout", "-q", "topic")
        self.write("a.txt", LINES.replace("line 2\n", "topic two\n"))
        self.write("only-topic.txt", "t\n")
        self.commit("topic change")
        git(self.root, "checkout", "-q", "main")
        return mergebase

    def test_the_diff_is_merge_base_to_head_not_ref_to_head(self):
        mergebase = self.diverge()
        got = self.ok()
        self.assertEqual((added(got["RAW"]), deleted(got["RAW"])), (["version 1"], ["line 10"]))  # topic's own edit is absent
        self.assertEqual((got["REF"], got["BASEOID"], got["HEADOID"], got["CHANGED"]),
                         ("refs/heads/topic", mergebase, git(self.root, "rev-parse", "HEAD"), "1"))
        self.assertEqual(got["REFOID"], git(self.root, "rev-parse", "topic"))
        self.assertEqual((got["OLDMODE"], got["NEWMODE"]), ("100644", "100644"))
        self.assertEqual((got["OLDOID"], got["NEWOID"]),
                         (git(self.root, "rev-parse", f"{mergebase}:a.txt"), git(self.root, "rev-parse", "HEAD:a.txt")))

    def test_three_lines_of_context(self):
        self.diverge()
        lines = parse_file_diff(self.ok()["RAW"]).hunks[0].lines
        self.assertEqual([line.kind for line in lines], ["context"] * 3 + ["deleted", "added"] + ["context"] * 3)

    def test_uncommitted_staged_and_untracked_changes_are_ignored(self):
        self.diverge()
        want = self.ok()["RAW"]
        self.write("a.txt", self.version(9))
        git(self.root, "add", "a.txt")
        self.write("a.txt", self.version(10))
        self.write("new.txt", "x\n")
        self.assertEqual(self.ok()["RAW"], want)

    def test_a_file_only_on_the_branch_is_not_part_of_the_comparison(self):
        self.diverge()
        self.fails(24, "only-topic.txt")  # absent in the merge base and in HEAD

    def test_unchanged_between_base_and_head_is_a_distinct_success(self):
        git(self.root, "branch", "topic")
        self.write("other.txt", "x\n")
        self.commit("later")
        got = self.ok()
        self.assertEqual((got["CHANGED"], got["RAW"], got["OLDOID"]), ("0", b"", got["NEWOID"]))
        with self.assertRaises(GitDiffError):
            parse_file_diff(got["RAW"])

    def test_mode_only_change(self):
        git(self.root, "branch", "topic")
        os.chmod(self.root / "a.txt", 0o755)
        self.commit("exec")
        got = self.ok()
        self.assertEqual((got["CHANGED"], got["OLDMODE"], got["NEWMODE"], got["OLDOID"] == got["NEWOID"]), ("1", "100644", "100755", True))
        self.assertIn(b"old mode 100644", got["RAW"])
        self.assertEqual(parse_file_diff(got["RAW"]).hunks, ())

    def test_binary_is_a_summary_without_payload(self):
        self.track("img.bin", b"\0\1\2old")
        git(self.root, "branch", "topic")
        self.write("img.bin", b"\0\1\2new")
        self.commit("bin")
        diff = parse_file_diff(self.ok("img.bin")["RAW"])
        self.assertEqual((diff.binary, diff.patch, diff.additions, diff.hunks), (True, None, None, ()))

    def test_literal_special_character_paths(self):
        names = ["sp ace.txt", "caf\u00e9.txt", "-dash.txt", "[br]*?.txt", ":(top)x.txt", "a*.txt", "d i r/in ner.txt", ".hidden"]
        for name in names:
            self.write(name, "one\n")
        self.write("ab.txt", "one\n")
        self.commit("names")
        git(self.root, "branch", "topic")
        for name in names:
            self.write(name, "two\n")
        self.commit("edit")
        for name in names:
            with self.subTest(name=name):
                self.assertEqual(added(self.ok(name)["RAW"]), ["two"])

    def test_uncommon_but_valid_branch_names(self):
        git(self.root, "branch", "feat/caf\u00e9-x")
        self.write("a.txt", self.version(1))
        self.commit("m")
        self.assertEqual(self.ok(ref="feat/caf\u00e9-x")["REF"], "refs/heads/feat/caf\u00e9-x")

    def test_invalid_paths_and_not_found(self):
        self.diverge()
        for path in ("", "/a.txt", "../a.txt", "./a.txt", "a/", "a\nb", ".git/config", "x/.git/y"):
            with self.subTest(path=path):
                self.fails(22, path)
        self.fails(24, "missing.txt")
        self.fails(24, "*.txt")
        self.fails(24, "a")

    def test_a_directory_prefix_and_a_symlink_are_unsupported(self):
        self.write("d/x.txt", "x\n")
        os.symlink("a.txt", self.root / "link")
        self.commit("dir and link")
        git(self.root, "branch", "topic")
        self.write("d/x.txt", "y\n")
        os.remove(self.root / "link")
        os.symlink("b.txt", self.root / "link")
        self.commit("edit")
        self.fails(23, "d")
        self.fails(23, "link")

    def test_added_and_deleted_files_are_refused_without_the_explicit_request(self):
        git(self.root, "branch", "topic")
        self.write("new.txt", "x\n")
        git(self.root, "rm", "-q", "a.txt")
        self.commit("add and delete")
        self.fails(23, "new.txt")
        self.fails(23, "a.txt")
        for want in ("", "X", "AD", "a"):
            with self.subTest(want=want):
                self.fails(23, "new.txt", want=want)

    def test_an_explicit_addition_and_deletion_are_shown_against_the_empty_side(self):
        git(self.root, "branch", "topic")
        self.write("new.txt", "x\ny\n")
        self.write("empty.txt", "")
        self.write("img.bin", b"\0\1\2")
        git(self.root, "rm", "-q", "a.txt")
        self.commit("add and delete")
        got = self.ok("new.txt", want="A")
        self.assertEqual((got["CHANGED"], got["OLDMODE"], got["OLDOID"], got["NEWMODE"]), ("1", "", "", "100644"))
        self.assertEqual(got["NEWOID"], git(self.root, "rev-parse", "HEAD:new.txt"))
        self.assertEqual((added(got["RAW"]), deleted(got["RAW"])), (["x", "y"], []))
        got = self.ok("a.txt", want="D")
        self.assertEqual((got["CHANGED"], got["OLDMODE"], got["NEWMODE"], got["NEWOID"]), ("1", "100644", "", ""))
        self.assertEqual(got["OLDOID"], git(self.root, "rev-parse", "topic:a.txt"))
        self.assertEqual((added(got["RAW"]), len(deleted(got["RAW"]))), ([], 20))
        got = self.ok("empty.txt", want="A")
        self.assertEqual((got["OLDOID"], got["NEWMODE"], parse_file_diff(got["RAW"]).hunks), ("", "100644", ()))
        self.assertTrue(parse_file_diff(self.ok("img.bin", want="A")["RAW"]).binary)

    def test_the_requested_kind_must_match_the_trees(self):
        git(self.root, "branch", "topic")
        self.write("new.txt", "x\n")
        git(self.root, "rm", "-q", "a.txt")
        self.write("b.txt", "kept\n")
        self.commit("changes")
        self.fails(23, "new.txt", want="D")
        self.fails(23, "a.txt", want="A")
        self.fails(24, "missing.txt", want="A")

    def test_a_modified_file_is_refused_when_an_addition_or_deletion_is_requested(self):
        git(self.root, "branch", "topic")
        self.write("a.txt", self.version(1))
        self.commit("edit")
        self.fails(23, want="A")
        self.fails(23, want="D")

    def test_stale_pins_are_refused_before_any_patch(self):
        git(self.root, "branch", "topic")
        self.write("new.txt", "x\n")
        self.commit("add")
        good = self.pins()
        for key in good:
            with self.subTest(key=key):
                self.fails(25, "new.txt", want="A", pins={**good, key: "0" * 40})
                self.fails(25, "new.txt", want="A", pins={**good, key: ""})

    def test_addition_does_not_depend_on_the_working_tree(self):
        git(self.root, "branch", "topic")
        self.write("new.txt", "x\n")
        self.commit("add")
        os.remove(self.root / "new.txt")
        self.assertEqual(added(self.ok("new.txt", want="A")["RAW"]), ["x"])

    def test_a_file_replaced_by_a_directory_is_refused(self):
        git(self.root, "branch", "topic")
        git(self.root, "rm", "-q", "a.txt")
        self.write("a.txt/inner.txt", "x\n")
        self.commit("file to directory")
        self.fails(23, "a.txt", want="D")
        self.assertEqual(added(self.ok("a.txt/inner.txt", want="A")["RAW"]), ["x"])

    def test_symlink_and_submodule_additions_and_deletions_are_refused(self):
        os.symlink("a.txt", self.root / "link")
        self.commit("link")
        git(self.root, "branch", "topic")
        os.remove(self.root / "link")
        os.symlink("a.txt", self.root / "link2")
        git(self.root, "update-index", "--add", "--cacheinfo", "160000", git(self.root, "rev-parse", "HEAD"), "sub")
        git(self.root, "add", "link2")
        git(self.root, "rm", "-q", "--cached", "link")
        git(self.root, "commit", "-q", "-m", "changes")
        for name, want in (("link", "D"), ("link2", "A"), ("sub", "A")):
            with self.subTest(name=name):
                self.fails(23, name, want=want)

    def rename(self, old="a.txt", new="b.txt", text=None):
        git(self.root, "branch", "topic")
        git(self.root, "mv", old, new)
        if text is not None:
            self.write(new, text)
        return self.commit("rename")

    def test_an_explicit_rename_shows_the_actual_hunks_of_the_pinned_pair(self):
        self.rename(text=self.version(1))
        got = self.ok("b.txt", want="R", oldpath="a.txt")
        self.assertEqual((got["CHANGED"], got["OLDMODE"], got["NEWMODE"]), ("1", "100644", "100644"))
        self.assertEqual((got["OLDOID"], got["NEWOID"]), (git(self.root, "rev-parse", "topic:a.txt"), git(self.root, "rev-parse", "HEAD:b.txt")))
        self.assertEqual((added(got["RAW"]), deleted(got["RAW"])), (["version 1"], ["line 10"]))
        self.assertIn(b"rename from a.txt\nrename to b.txt\n", got["RAW"])

    def test_a_pure_rename_has_no_hunks_and_a_mode_change_is_kept(self):
        self.rename()
        got = self.ok("b.txt", want="R", oldpath="a.txt")
        self.assertEqual((got["OLDOID"], got["CHANGED"]), (got["NEWOID"], "1"))
        self.assertEqual(parse_file_diff(got["RAW"]).hunks, ())
        self.assertIn(b"similarity index 100%", got["RAW"])
        os.chmod(self.root / "b.txt", 0o755)
        self.commit("exec")
        got = self.ok("b.txt", want="R", oldpath="a.txt")
        self.assertEqual((got["OLDMODE"], got["NEWMODE"]), ("100644", "100755"))
        self.assertIn(b"old mode 100644\nnew mode 100755", got["RAW"])

    def test_a_binary_rename_keeps_the_summary(self):
        self.track("img.bin", bytes(range(256)) * 8)
        git(self.root, "branch", "topic")
        git(self.root, "mv", "img.bin", "pic.bin")
        self.write("pic.bin", bytes(range(256)) * 8 + b"\0\1")
        self.commit("rename binary")
        got = self.ok("pic.bin", want="R", oldpath="img.bin")
        self.assertTrue(parse_file_diff(got["RAW"]).binary)

    def test_rename_between_literal_special_names(self):
        self.track("sp ace [1].txt", LINES)
        git(self.root, "branch", "topic")
        self.write("d i r/*?.txt", LINES)
        git(self.root, "rm", "-q", "sp ace [1].txt")
        self.commit("rename")
        got = self.ok("d i r/*?.txt", want="R", oldpath="sp ace [1].txt")
        self.assertIn(b"similarity index 100%", got["RAW"])

    def test_a_rename_request_must_match_exactly_one_pair_of_the_trees(self):
        self.rename(text=self.version(1))
        self.fails(23, "b.txt", want="R")  # no old path
        self.fails(23, "b.txt", want="R", oldpath="")
        self.fails(23, "b.txt", want="R", oldpath="b.txt")  # the same path
        self.fails(24, "missing.txt", want="R", oldpath="a.txt")
        self.fails(23, "a.txt", want="R", oldpath="b.txt")  # the old name is not a destination
        self.fails(23, "b.txt", want="R", oldpath="missing.txt")
        self.fails(23, "b.txt", want="A", oldpath="a.txt")  # an old path only goes with R
        self.fails(23, "b.txt", oldpath="a.txt")
        self.fails(23, "b.txt", want="D", oldpath="a.txt")
        self.fails(23, "a.txt", want="R", oldpath="a.txt")

    def test_a_rename_request_needs_the_pins(self):
        self.rename()
        text = scripts.assign(base=str(self.base), root=str(self.root), gitdir=str(self.gitdir), common=str(self.common), ref="topic",
                              path="b.txt", limit=LIMIT, want="R", oldpath="a.txt") + scripts.BRANCH_FILE_DIFF
        r = subprocess.run(["bash", "-c", text], cwd=self.base, env={"PATH": os.environ["PATH"], "HOME": str(self.base)}, capture_output=True, text=True)
        self.assertEqual((r.returncode, r.stdout), (25, ""))
        self.fails(25, "b.txt", want="R", oldpath="a.txt", pins=dict(self.pins(), xhead="0" * 40))

    def test_invalid_old_paths_are_refused(self):
        self.rename()
        for old in ("../a.txt", "/a.txt", "a.txt/", ".git/x", "x/.GIT", "a\ntxt", "./a.txt", "a//b"):
            with self.subTest(old=old):
                self.fails(22, "b.txt", want="R", oldpath=old)

    def test_a_copy_a_dissimilar_pair_and_a_still_present_origin_are_not_renames(self):
        git(self.root, "branch", "topic")
        self.write("b.txt", LINES)  # a copy: a.txt stays
        self.commit("copy")
        self.fails(23, "b.txt", want="R", oldpath="a.txt")
        self.fails(23, "b.txt", want="A", oldpath="a.txt")

    def test_a_dissimilar_pair_is_not_a_rename(self):
        git(self.root, "branch", "topic")
        git(self.root, "rm", "-q", "a.txt")
        self.write("b.txt", "".join(f"other {i}\n" for i in range(30)))
        self.commit("replace")
        self.fails(23, "b.txt", want="R", oldpath="a.txt")

    def test_a_rename_of_a_symlink_or_into_a_directory_origin_is_refused(self):
        os.symlink("a.txt", self.root / "link")
        self.write("d/x.txt", LINES)
        self.commit("link and dir")
        git(self.root, "branch", "topic")
        git(self.root, "mv", "link", "link2")
        self.commit("move link")
        self.fails(23, "link2", want="R", oldpath="link")
        self.fails(23, "link2", want="R", oldpath="d")

    def test_a_rename_in_a_larger_change_set_only_pairs_the_requested_files(self):
        self.track("c.txt", "".join(f"c {i}\n" for i in range(20)))
        git(self.root, "branch", "topic")
        git(self.root, "mv", "a.txt", "b.txt")
        git(self.root, "mv", "c.txt", "d.txt")
        self.commit("two renames")
        self.assertIn(b"rename from c.txt\nrename to d.txt\n", self.ok("d.txt", want="R", oldpath="c.txt")["RAW"])
        self.fails(23, "d.txt", want="R", oldpath="a.txt")  # crossed pair
        self.fails(23, "b.txt", want="R", oldpath="c.txt")

    def test_a_rename_is_refused_on_both_paths_even_with_edits(self):
        git(self.root, "branch", "topic")
        git(self.root, "mv", "a.txt", "b.txt")
        self.write("b.txt", self.version(1))
        self.commit("rename and edit")
        self.fails(23, "a.txt")
        self.fails(23, "b.txt")

    def test_a_type_change_is_refused(self):
        git(self.root, "branch", "topic")
        os.remove(self.root / "a.txt")
        os.symlink("elsewhere", self.root / "a.txt")
        self.commit("now a link")
        self.fails(23)

    def test_a_submodule_entry_is_refused(self):
        git(self.root, "branch", "topic")
        git(self.root, "update-index", "--add", "--cacheinfo", "160000", git(self.root, "rev-parse", "HEAD"), "sub")
        git(self.root, "commit", "-q", "-m", "gitlink")
        self.fails(23, "sub")

    def test_ref_errors(self):
        self.diverge()
        self.fails(15, ref="nope")
        for ref in ("", "-x", "a b\n", "a..b", "HEAD~1", "topic^"):
            with self.subTest(ref=ref):
                self.fails(14, ref=ref)

    def test_unrelated_histories_are_refused(self):
        git(self.root, "checkout", "-q", "--orphan", "other")
        self.write("o.txt", "o\n")
        self.commit("orphan")
        git(self.root, "checkout", "-q", "main")
        self.fails(18, ref="other")

    def test_two_merge_bases_from_a_commit_tree_dag_are_refused(self):
        tree = git(self.root, "rev-parse", "HEAD^{tree}")
        root = git(self.root, "rev-parse", "HEAD")
        def mk(message, *parents):
            args = ["commit-tree", tree, "-m", message]
            for parent in parents:
                args += ["-p", parent]
            return git(self.root, *args)
        a, b = mk("A", root), mk("B", root)
        ab, ba = mk("A+B", a, b), mk("B+A", b, a)
        git(self.root, "update-ref", "refs/heads/topic", ab)
        git(self.root, "reset", "-q", "--hard", ba)
        self.assertEqual(sorted(git(self.root, "merge-base", "--all", "topic", "HEAD").split()), sorted([a, b]))
        self.fails(19)

    def test_overflow_is_an_error_never_a_truncated_success(self):
        self.diverge()
        self.fails(12, limit=40)
        self.assertEqual(self.ok(limit=len(self.ok()["RAW"]))["CHANGED"], "1")
        for limit in ("", "1;x", "-1", "x"):
            with self.subTest(limit=limit):
                self.fails(9, limit=limit)

    def test_shallow_and_partial_clone_are_refused(self):
        self.diverge()
        cfg = self.gitdir / "config"
        original = cfg.read_text()
        cfg.write_text(original + "[extensions]\n\tpartialclone = origin\n")
        self.fails(13)
        cfg.write_text(original)
        (self.gitdir / "shallow").write_text(git(self.root, "rev-parse", "HEAD") + "\n")
        self.fails(17)

    def test_unsafe_config_is_refused_before_git_runs(self):
        marker = self.base / "marker"
        self.diverge()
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
        self.diverge()
        hook = self.gitdir / "hooks" / "post-index-change"
        hook.parent.mkdir(exist_ok=True)
        hook.write_text(f"#!/bin/sh\ntouch {marker}\n")
        hook.chmod(0o755)
        got = self.ok(hostile_env={
            "GIT_EXTERNAL_DIFF": f"touch {marker}", "GIT_PAGER": f"touch {marker}", "GIT_DIR": str(self.base / "no"),
            "GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "diff.external", "GIT_CONFIG_VALUE_0": f"touch {marker}",
            "GIT_DIFF_OPTS": "--unified=9"})
        self.assertEqual(len(parse_file_diff(got["RAW"]).hunks[0].lines), 8)
        self.assertFalse(marker.exists())

    def test_no_writes_to_the_repository(self):
        self.diverge()
        self.write("a.txt", self.version(7))  # dirty tree: nothing may refresh the index
        os.utime(self.root / "a.txt", (1, 1))
        snapshot = {p: p.stat().st_mtime_ns for p in self.gitdir.rglob("*") if p.is_file()}
        objects = sorted(str(p) for p in (self.gitdir / "objects").rglob("*"))
        self.ok()
        self.assertEqual(snapshot, {p: p.stat().st_mtime_ns for p in self.gitdir.rglob("*") if p.is_file()})
        self.assertEqual(objects, sorted(str(p) for p in (self.gitdir / "objects").rglob("*")))

    def test_the_comparison_stays_pinned_when_head_and_the_branch_move_during_the_run(self):
        mergebase = self.diverge()
        want = self.ok()
        head = want["HEADOID"]
        move = (f'cd "{self.root}" && "$realgit" -c user.name=t -c user.email=t@example.invalid -c core.hooksPath=/dev/null commit -q --allow-empty -m moved'
                f' && "$realgit" branch -f topic HEAD')
        got = self.ok(path_env=self.shim("ls-tree", move))
        self.assertTrue((self.base / "shim-done").exists())
        self.assertEqual((got["HEADOID"], got["BASEOID"], got["REFOID"], got["RAW"]),
                         (head, mergebase, want["REFOID"], want["RAW"]))
        self.assertNotEqual(git(self.root, "rev-parse", "HEAD"), head)

    def test_script_text_pins_the_safe_options(self):
        text = scripts.BRANCH_FILE_DIFF
        for needle in ("diff-tree -p", "--no-ext-diff", "--no-textconv", "--no-renames", "diff-tree -r -z --raw -M", "diff.renameLimit=1000", "-U3", "GIT_LITERAL_PATHSPECS=1", "$baseoid", "$headoid"):
            self.assertIn(needle, text)
        for forbidden in ("--cached", "diff-files", "diff-index", "git diff "):
            self.assertNotIn(forbidden, text)
        self.assertLess(text.index("( " + scripts.STATUS_PREFLIGHT_BODY), text.index("git -c"))


if __name__ == "__main__":
    unittest.main()
