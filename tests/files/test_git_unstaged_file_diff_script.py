"""Unstaged single-file diff script (index to working tree): synthetic repositories only, no service wiring."""
import base64
import hashlib
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from src.service import git_project_scripts as scripts
from src.service.git_diff import GitDiffError, parse_file_diff

GIT = shutil.which("git")
ENV = {
    "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1", "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
    "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid",
}
LIMIT = 2 * 1024 * 1024
LINES = "".join(f"line {i}\n" for i in range(1, 21))


def git(cwd, *args):
    return subprocess.run([GIT, *args], cwd=cwd, env={**os.environ, **ENV, "GIT_LITERAL_PATHSPECS": "1"}, check=True, capture_output=True, text=True).stdout.strip()


def unframe(stdout: str) -> dict:
    lines = stdout.split("\n")
    assert lines[0] in ("@UNSTAGEDDIFF 1", "@NETDIFF 1") and lines[-1] == "" and lines[-2] == "@END" and lines[-4] == "@DATA", lines
    head = {}
    for line in lines[1:-4]:
        key, _, value = line[1:].partition(" ")
        head[key] = value
    head["RAW"] = base64.b64decode(lines[-3], validate=True)
    assert len(head["RAW"]) == int(head.pop("BYTES"))
    return head



@unittest.skipUnless(GIT, "git not installed")
class UnstagedFileDiffScriptTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.base = Path(self._tmp.name).resolve()
        self.root = self.base / "proj"
        self.root.mkdir()
        git(self.root, "init", "-q", "-b", "main")
        (self.root / "a.txt").write_text(LINES)
        git(self.root, "add", ".")
        git(self.root, "commit", "-q", "-m", "init")
        self.gitdir = self.common = self.root / ".git"

    def write(self, name, data):
        p = self.root / name
        p.parent.mkdir(parents=True, exist_ok=True)
        (p.write_bytes if isinstance(data, bytes) else p.write_text)(data)

    def track(self, name, data):
        self.write(name, data)
        git(self.root, "add", "--", name)
        git(self.root, "commit", "-q", "-m", f"add {name}")

    def shim(self, after, action):
        d = self.base / "shims"
        d.mkdir(exist_ok=True)
        f = d / "git"
        f.write_text(f"""#!/bin/sh
realgit={GIT}
"$realgit" "$@"
rc=$?
for a in "$@"; do
  if [ "$a" = {after} ] && [ ! -e "{self.base}/shim-done" ]; then
    : > "{self.base}/shim-done"
    {action}
  fi
done
exit $rc
""")
        f.chmod(0o755)
        return f"{d}:{os.environ['PATH']}"

    def pins(self):
        text = scripts.assign(base=str(self.base), root=str(self.root), gitdir=str(self.gitdir), common=str(self.common),
                              limit=LIMIT) + scripts.STAGED_COMPARE
        r = subprocess.run(["bash", "-c", text], cwd=self.base, env={"PATH": os.environ["PATH"], "HOME": str(self.base)},
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        lines = r.stdout.split("\n")
        return dict(xhead=lines[1].split(" ", 1)[1], xindex=lines[2].split(" ", 1)[1])

    def run_script(self, path="a.txt", limit=LIMIT, hostile_env=None, path_env=None, want=None, pins=None, oldpath=None):
        extra = {} if want is None else dict(want=want)
        if oldpath is not None:
            extra["oldpath"] = oldpath
        text = scripts.assign(base=str(self.base), root=str(self.root), gitdir=str(self.gitdir), common=str(self.common),
                              path=path, limit=limit, **extra, **(pins or {})) + scripts.UNSTAGED_FILE_DIFF
        env = {"PATH": path_env or os.environ["PATH"], "HOME": str(self.base), **(hostile_env or {})}
        return subprocess.run(["bash", "-c", text], cwd=self.base, env=env, capture_output=True, text=True, timeout=60)

    def ok(self, path="a.txt", **kw):
        r = self.run_script(path, **kw)
        self.assertEqual(r.returncode, 0, r.stderr)
        return unframe(r.stdout)

    def fails(self, code, path="a.txt", **kw):
        r = self.run_script(path, **kw)
        self.assertEqual((r.returncode, r.stdout), (code, ""), r.stderr)

    def edit10(self):
        self.write("a.txt", LINES.replace("line 10\n", "line ten\n"))

    def test_modified_file_gives_a_parsable_patch_with_three_context_lines(self):
        self.edit10()
        got = self.ok()
        self.assertEqual((got["CHANGED"], got["INDEXMODE"], got["INDEXOID"]), ("1", "100644", git(self.root, "rev-parse", ":a.txt")))
        diff = parse_file_diff(got["RAW"])
        self.assertEqual((diff.additions, diff.deletions), (1, 1))
        self.assertEqual([line.kind for line in diff.hunks[0].lines], ["context"] * 3 + ["deleted", "added"] + ["context"] * 3)

    def test_only_unstaged_changes_are_shown_and_staged_ones_are_the_base(self):
        self.write("a.txt", LINES.replace("line 10\n", "staged\n"))
        git(self.root, "add", "a.txt")
        self.assertEqual(self.ok()["CHANGED"], "0")
        self.write("a.txt", LINES.replace("line 10\n", "staged\n").replace("line 2\n", "later\n"))
        diff = parse_file_diff(self.ok()["RAW"])
        self.assertEqual([line.text for h in diff.hunks for line in h.lines if line.kind == "added"], ["later"])

    def test_unchanged_is_a_distinct_success_even_with_stale_stat_data(self):
        os.utime(self.root / "a.txt", (1, 1))
        got = self.ok()
        self.assertEqual((got["CHANGED"], got["RAW"]), ("0", b""))
        with self.assertRaises(GitDiffError):
            parse_file_diff(got["RAW"])

    def test_config_context_prefix_and_color_do_not_change_the_patch(self):
        self.edit10()
        baseline = self.ok()["RAW"]
        with (self.gitdir / "config").open("a") as f:
            f.write("[diff]\n\tcontext = 9\n\tnoprefix = true\n\tmnemonicPrefix = true\n[color]\n\tui = always\n")
        self.assertEqual(self.ok()["RAW"], baseline)

    def test_binary_is_a_summary_without_payload(self):
        self.track("img.bin", b"\0\1\2old")
        self.write("img.bin", b"\0\1\2new")
        diff = parse_file_diff(self.ok("img.bin")["RAW"])
        self.assertEqual((diff.binary, diff.patch, diff.additions, diff.hunks), (True, None, None, ()))

    def test_crlf_and_no_newline(self):
        self.track("t.txt", "a\r\nb\r\nc")
        self.write("t.txt", "a\r\nB\r\nc")
        diff = parse_file_diff(self.ok("t.txt")["RAW"])
        self.assertEqual([line.ending for line in diff.hunks[0].lines], ["crlf", "crlf", "crlf", "none"])

    def test_literal_special_character_paths(self):
        names = ["sp ace.txt", "caf\u00e9.txt", "-dash.txt", "[br]*?.txt", ":(top)x.txt", "a*.txt", "$(x).txt", "q'uote\".txt",
                 "d i r/in ner.txt", "back\\slash.txt", ".hidden"]
        for name in names:
            self.track(name, "one\n")
        self.track("ab.txt", "one\n")
        for name in names:
            self.write(name, "two\n")
        self.write("ab.txt", "other\n")
        for name in names:
            with self.subTest(name=name):
                diff = parse_file_diff(self.ok(name)["RAW"])
                self.assertEqual([line.text for h in diff.hunks for line in h.lines if line.kind == "added"], ["two"])

    def test_invalid_paths(self):
        marker = self.base / "marker"
        for path in ("", "/a.txt", "../a.txt", "a/../a.txt", "./a.txt", "a//b", "a/", "a\nb", "a\tb", ".", "..", ".git/config",
                     "x/.git/y", f"$(touch {marker})\n"):
            with self.subTest(path=path):
                self.fails(22, path)
        self.assertFalse(marker.exists())

    def test_untracked_missing_directory_and_prefix_are_not_diffs(self):
        self.track("dir/one.txt", "x\n")
        self.write("untracked.txt", "x\n")
        self.fails(24, "untracked.txt")
        self.fails(24, "missing.txt")
        self.fails(24, "a")
        self.fails(24, "*.txt")
        self.fails(23, "dir")

    def test_deleted_in_the_working_tree_is_refused(self):
        (self.root / "a.txt").unlink()
        self.fails(23)

    def test_an_explicit_unstaged_deletion_is_a_patch_against_the_index(self):
        self.track("empty.txt", "")
        self.track("img.bin", b"\0\1\2")
        self.track("sp ace [1].txt", "s\n")
        self.track("d i r/in.txt", "i\n")
        for name in ("a.txt", "empty.txt", "img.bin", "sp ace [1].txt", "d i r/in.txt"):
            (self.root / name).unlink()
        for name in ("a.txt", "empty.txt"):
            self.fails(23, name)  # refused unless the deletion is asked for
        got = self.ok("a.txt", want="D")
        self.assertEqual((got["CHANGED"], got["INDEXMODE"], got["INDEXOID"]), ("1", "100644", git(self.root, "rev-parse", ":a.txt")))
        diff = parse_file_diff(got["RAW"])
        self.assertEqual((diff.deletions, diff.additions), (20, 0))
        self.assertIn(b"deleted file mode 100644\n", got["RAW"])
        self.assertEqual(parse_file_diff(self.ok("empty.txt", want="D")["RAW"]).hunks, ())
        self.assertTrue(parse_file_diff(self.ok("img.bin", want="D")["RAW"]).binary)
        self.assertEqual(parse_file_diff(self.ok("sp ace [1].txt", want="D")["RAW"]).deletions, 1)
        self.assertEqual(parse_file_diff(self.ok("d i r/in.txt", want="D")["RAW"]).deletions, 1)

    def test_a_deletion_is_relative_to_the_index_not_to_head(self):
        self.write("a.txt", LINES.replace("line 10\n", "staged\n"))
        git(self.root, "add", "a.txt")
        (self.root / "a.txt").unlink()
        got = self.ok(want="D")
        self.assertIn("staged", [l.text for h in parse_file_diff(got["RAW"]).hunks for l in h.lines if l.kind == "deleted"])
        self.assertEqual(got["INDEXOID"], git(self.root, "rev-parse", ":a.txt"))

    def test_a_whole_deleted_directory_is_a_deletion_of_its_files(self):
        self.track("d/f.txt", "x\n")
        shutil.rmtree(self.root / "d")
        self.assertEqual(parse_file_diff(self.ok("d/f.txt", want="D")["RAW"]).deletions, 1)

    def test_want_d_is_not_a_classification_the_script_trusts(self):
        self.fails(23, want="D")  # the file is present
        self.edit10()
        self.fails(23, want="D")  # modified, still there
        for want in ("A", "", "X", "DD", "d"):
            with self.subTest(want=want):
                (self.root / "a.txt").unlink(missing_ok=True)
                self.fails(23, want=want)

    def test_reappearing_or_replaced_paths_are_not_deletions(self):
        (self.root / "a.txt").unlink()
        self.write("a.txt", LINES)  # reappears
        self.fails(23, want="D")
        (self.root / "a.txt").unlink()
        (self.root / "a.txt").mkdir()
        self.fails(23, want="D")
        (self.root / "a.txt").rmdir()
        outside = self.base / "outside.txt"
        outside.write_text("marker\n")
        os.symlink(outside, self.root / "a.txt")
        r = self.run_script(want="D")
        self.assertEqual((r.returncode, r.stdout), (23, ""))
        (self.root / "a.txt").unlink()
        os.symlink("/nonexistent", self.root / "a.txt")  # dangling symlink: a type change, never a deletion
        self.fails(23, want="D")
        (self.root / "a.txt").unlink()
        os.mkfifo(self.root / "a.txt")
        self.fails(23, want="D")

    def test_a_symlinked_or_replaced_parent_is_not_a_deletion(self):
        self.track("d/f.txt", "x\n")
        (self.root / "d" / "f.txt").unlink()
        (self.root / "d").rename(self.root / "e")
        os.symlink("e", self.root / "d")
        self.fails(23, "d/f.txt", want="D")
        (self.root / "d").unlink()
        shutil.rmtree(self.root / "e")
        self.write("d", "now a file\n")
        self.fails(23, "d/f.txt", want="D")

    def test_an_unreadable_parent_is_not_a_deletion(self):
        if os.geteuid() == 0:
            self.skipTest("permissions do not apply to root")
        self.track("d/f.txt", "x\n")
        (self.root / "d").chmod(0)
        self.addCleanup((self.root / "d").chmod, 0o755)
        self.fails(23, "d/f.txt", want="D")

    def test_staged_renames_and_untracked_paths_are_not_deletions(self):
        git(self.root, "mv", "a.txt", "b.txt")
        self.fails(23, "a.txt", want="D")  # no index entry: the staged side of a rename
        self.fails(23, "b.txt", want="D")  # present
        git(self.root, "reset", "-q", "--hard")
        self.write("new.txt", "x\n")  # untracked
        self.fails(24, "new.txt", want="D")
        git(self.root, "add", "new.txt")  # staged addition, not in HEAD
        (self.root / "new.txt").unlink()
        self.fails(23, "new.txt", want="D")
        self.fails(24, "missing.txt", want="D")

    def test_tracked_symlink_gitlink_and_conflict_are_not_deletions(self):
        os.symlink("t1", self.root / "ln")
        git(self.root, "add", "ln")
        git(self.root, "commit", "-q", "-m", "ln")
        (self.root / "ln").unlink()
        self.fails(23, "ln", want="D")
        git(self.root, "update-index", "--add", "--cacheinfo", f"160000,{git(self.root, 'rev-parse', 'HEAD')},mod")
        self.fails(23, "mod", want="D")
        git(self.root, "reset", "-q", "--hard")
        git(self.root, "switch", "-q", "-c", "side")
        self.write("a.txt", "side\n")
        git(self.root, "commit", "-qam", "side")
        git(self.root, "switch", "-q", "main")
        self.write("a.txt", "main\n")
        git(self.root, "commit", "-qam", "main")
        subprocess.run([GIT, "merge", "side"], cwd=self.root, env={**os.environ, **ENV}, capture_output=True)
        (self.root / "a.txt").unlink()
        self.fails(23, want="D")

    def test_a_file_that_reappears_between_the_reads_is_a_failure(self):
        (self.root / "a.txt").unlink()
        back = f'printf "back\\n" > "{self.root}/a.txt"'
        self.fails(11, path_env=self.shim("diff-files", back) , want="D")

    def test_the_index_changing_between_the_reads_is_a_failure_for_a_deletion(self):
        (self.root / "a.txt").unlink()
        self.fails(11, path_env=self.shim("ls-files", '"$realgit" update-index --force-remove a.txt'), want="D")

    def test_a_deletion_writes_nothing_and_does_not_refresh_the_index(self):
        (self.root / "a.txt").unlink()
        digest = hashlib.sha256((self.gitdir / "index").read_bytes()).hexdigest()
        snapshot = {p: p.stat().st_mtime_ns for p in self.gitdir.rglob("*") if p.is_file()}
        self.ok(want="D")
        self.assertEqual(hashlib.sha256((self.gitdir / "index").read_bytes()).hexdigest(), digest)
        self.assertEqual(snapshot, {p: p.stat().st_mtime_ns for p in self.gitdir.rglob("*") if p.is_file()})
        self.assertFalse((self.gitdir / "index.lock").exists())

    def test_a_deletion_patch_over_the_limit_is_12(self):
        (self.root / "a.txt").unlink()
        self.fails(12, want="D", limit=40)

    def test_type_changes_in_the_working_tree_are_refused_and_never_followed(self):
        outside = self.base / "outside.txt"
        outside.write_text("secret-marker\n")
        (self.root / "a.txt").unlink()
        os.symlink(outside, self.root / "a.txt")
        r = self.run_script()
        self.assertEqual((r.returncode, r.stdout), (23, ""))
        self.assertNotIn("secret-marker", r.stdout + r.stderr)
        (self.root / "a.txt").unlink()
        (self.root / "a.txt").mkdir()
        self.fails(23)

    def test_a_symlinked_parent_directory_is_refused(self):
        self.track("d/f.txt", "x\n")
        (self.root / "d").rename(self.root / "e")
        os.symlink("e", self.root / "d")
        self.fails(23, "d/f.txt")
        self.write("e/f.txt", "changed\n")
        self.fails(23, "d/f.txt")

    def test_special_files_in_the_working_tree_are_refused(self):
        (self.root / "a.txt").unlink()
        os.mkfifo(self.root / "a.txt")
        self.fails(23)

    def test_tracked_symlink_gitlink_and_conflict_entries_are_refused(self):
        os.symlink("t1", self.root / "ln")
        git(self.root, "add", "ln")
        git(self.root, "commit", "-q", "-m", "ln")
        (self.root / "ln").unlink()
        os.symlink("t2", self.root / "ln")
        self.fails(23, "ln")
        git(self.root, "update-index", "--add", "--cacheinfo", f"160000,{git(self.root, 'rev-parse', 'HEAD')},mod")
        self.fails(23, "mod")
        git(self.root, "reset", "-q", "--hard")
        git(self.root, "switch", "-q", "-c", "side")
        self.write("a.txt", "side\n")
        git(self.root, "commit", "-qam", "side")
        git(self.root, "switch", "-q", "main")
        self.write("a.txt", "main\n")
        git(self.root, "commit", "-qam", "main")
        subprocess.run([GIT, "merge", "side"], cwd=self.root, env={**os.environ, **ENV}, capture_output=True)
        self.fails(23)

    def test_intent_to_add_and_staged_new_files_are_not_already_tracked(self):
        self.write("new.txt", "x\n")
        git(self.root, "add", "-N", "new.txt")
        self.fails(23, "new.txt")
        git(self.root, "add", "new.txt")
        self.write("new.txt", "y\n")
        self.fails(23, "new.txt")

    # ------------------------------------------------------------------ staged additions (index to working tree)
    def stage_new(self, name="new.txt", data="n1\nn2\n"):
        self.write(name, data)
        git(self.root, "add", "--", name)
        return self.pins()

    def staged_rename(self, old="a.txt", new="b.txt", text=None):
        git(self.root, "mv", old, new)
        if text is not None:
            self.write(new, text)
            git(self.root, "add", "--", new)
        return self.pins()

    def test_a_staged_rename_destination_is_unchanged_or_a_plain_modification_against_the_index(self):
        pins = self.staged_rename(text=LINES.replace("line 10\n", "staged\n"))
        got = self.ok("b.txt", want="R", pins=pins, oldpath="a.txt")
        self.assertEqual((got["CHANGED"], got["OLDPATH"], got["INDEXMODE"], got["INDEXOID"], got["RAW"]),
                         ("0", "a.txt", "100644", git(self.root, "rev-parse", ":b.txt"), b""))
        self.write("b.txt", LINES.replace("line 10\n", "staged\n").replace("line 3\n", "worktree\n"))
        got = self.ok("b.txt", want="R", pins=pins, oldpath="a.txt")
        diff = parse_file_diff(got["RAW"])
        self.assertEqual((got["CHANGED"], diff.additions, diff.deletions, got["HEADOID"]), ("1", 1, 1, pins["xhead"]))
        self.assertEqual([line.text for h in diff.hunks for line in h.lines if line.kind == "added"], ["worktree"])  # the staged edit is not in it
        self.assertNotIn(b"rename", got["RAW"])
        self.assertNotIn(b"staged", got["RAW"])

    def test_a_removed_staged_rename_destination_is_a_deletion_against_the_index(self):
        pins = self.staged_rename()
        os.remove(self.root / "b.txt")
        got = self.ok("b.txt", want="R", pins=pins, oldpath="a.txt")
        self.assertEqual(got["CHANGED"], "1")
        self.assertIn(b"deleted file mode 100644", got["RAW"])
        self.assertEqual(len([line for h in parse_file_diff(got["RAW"]).hunks for line in h.lines if line.kind == "deleted"]), 20)

    def test_a_rename_request_needs_the_pins_and_a_literal_valid_old_path(self):
        pins = self.staged_rename()
        self.fails(23, "b.txt", want="R", pins=pins)
        self.fails(23, "b.txt", want="R", pins=pins, oldpath="")
        self.fails(23, "b.txt", want="R", pins=pins, oldpath="b.txt")
        self.fails(23, "b.txt", want="R", pins={"xhead": pins["xhead"], "xindex": ""}, oldpath="a.txt")
        self.fails(23, "b.txt", want="R", oldpath="a.txt")
        self.fails(23, "b.txt", want="D", pins=pins, oldpath="a.txt")
        self.fails(23, "b.txt", want="A", pins=pins, oldpath="a.txt")
        self.fails(23, "b.txt", pins=None, oldpath="a.txt")
        for old in ("../a.txt", "/a.txt", "a.txt/", ".git/x", "x/.GIT", "a\ntxt", "./a.txt", "a//b"):
            with self.subTest(old=old):
                self.fails(22, "b.txt", want="R", pins=pins, oldpath=old)

    def test_stale_pins_and_a_moved_index_or_head_are_refused(self):
        pins = self.staged_rename()
        self.fails(25, "b.txt", want="R", pins={**pins, "xhead": "0" * 40}, oldpath="a.txt")
        self.fails(25, "b.txt", want="R", pins={**pins, "xindex": "0" * 40}, oldpath="a.txt")
        self.write("other.txt", "o\n")
        git(self.root, "add", "other.txt")
        self.fails(25, "b.txt", want="R", pins=pins, oldpath="a.txt")

    def test_only_a_real_one_to_one_regular_stage_zero_rename_is_accepted(self):
        self.track("c.txt", "".join(f"c {i}\n" for i in range(20)))
        git(self.root, "mv", "a.txt", "b.txt")
        git(self.root, "mv", "c.txt", "d.txt")
        pins = self.pins()
        self.ok("d.txt", want="R", pins=pins, oldpath="c.txt")
        self.fails(23, "d.txt", want="R", pins=pins, oldpath="a.txt")  # crossed pair
        self.fails(23, "b.txt", want="R", pins=pins, oldpath="nope.txt")
        self.fails(23, "a.txt", want="R", pins=pins, oldpath="b.txt")
        git(self.root, "reset", "-q", "--hard")
        self.write("copy.txt", LINES)  # a copy: a.txt stays in the index
        git(self.root, "add", "copy.txt")
        self.fails(23, "copy.txt", want="R", pins=self.pins(), oldpath="a.txt")
        git(self.root, "reset", "-q", "--hard")
        git(self.root, "clean", "-qfd")
        git(self.root, "rm", "-q", "-f", "a.txt")
        self.write("e.txt", "".join(f"other {i}\n" for i in range(30)))
        git(self.root, "add", "e.txt")
        self.fails(23, "e.txt", want="R", pins=self.pins(), oldpath="a.txt")  # dissimilar: not paired by Git

    def test_symlink_intent_to_add_gitlink_untracked_and_worktree_replacements_are_refused(self):
        pins = self.staged_rename()
        os.remove(self.root / "b.txt")
        os.symlink("a.txt", self.root / "b.txt")
        self.fails(23, "b.txt", want="R", pins=pins, oldpath="a.txt")
        os.remove(self.root / "b.txt")
        os.mkdir(self.root / "b.txt")
        self.fails(23, "b.txt", want="R", pins=pins, oldpath="a.txt")
        os.rmdir(self.root / "b.txt")
        self.write("b.txt", LINES)
        git(self.root, "reset", "-q", "--hard")
        git(self.root, "clean", "-qfd")
        os.symlink("a.txt", self.root / "ln")
        git(self.root, "add", "ln")
        git(self.root, "commit", "-q", "-m", "ln")
        git(self.root, "mv", "ln", "ln2")
        self.fails(23, "ln2", want="R", pins=self.pins(), oldpath="ln")
        git(self.root, "reset", "-q", "--hard")
        git(self.root, "rm", "-q", "--cached", "a.txt")
        self.write("ita.txt", LINES)
        git(self.root, "add", "-N", "ita.txt")
        self.fails(23, "ita.txt", want="R", pins=self.pins(), oldpath="a.txt")
        git(self.root, "reset", "-q", "--hard")
        self.write("untracked.txt", "u\n")
        self.fails(24, "untracked.txt", want="R", pins=self.pins(), oldpath="a.txt")

    def test_a_staged_rename_drift_between_the_reads_is_a_failure(self):
        pins = self.staged_rename()
        self.write("b.txt", "edited\n")
        self.fails(11, "b.txt", want="R", pins=pins, oldpath="a.txt", path_env=self.shim("diff-files", f'printf "other\n" > "{self.root}/b.txt"'))
        (self.base / "shim-done").unlink(missing_ok=True)
        self.fails(11, "b.txt", want="R", pins=pins, oldpath="a.txt", path_env=self.shim("diff-files", f'rm -f "{self.root}/b.txt"'))
        (self.base / "shim-done").unlink(missing_ok=True)
        self.write("b.txt", "again\n")
        self.fails(11, "b.txt", want="R", pins=pins, oldpath="a.txt", path_env=self.shim("diff-files", '"$realgit" mv b.txt c.txt'))

    def test_a_staged_rename_writes_nothing_and_does_not_refresh_the_index(self):
        pins = self.staged_rename()
        self.write("b.txt", "changed later\n")
        digest = hashlib.sha256((self.gitdir / "index").read_bytes()).hexdigest()
        snapshot = {p: p.stat().st_mtime_ns for p in self.gitdir.rglob("*") if p.is_file()}
        self.ok("b.txt", want="R", pins=pins, oldpath="a.txt")
        self.assertEqual(hashlib.sha256((self.gitdir / "index").read_bytes()).hexdigest(), digest)
        self.assertEqual(snapshot, {p: p.stat().st_mtime_ns for p in self.gitdir.rglob("*") if p.is_file()})
        self.assertFalse((self.gitdir / "index.lock").exists())

    def test_special_character_names_and_the_net_script_never_takes_a_rename(self):
        self.track("q [1] *.txt", LINES)
        (self.root / "d i r").mkdir()
        git(self.root, "mv", "q [1] *.txt", "d i r/caf\u00e9 ?.txt")
        pins = self.pins()
        self.write("d i r/caf\u00e9 ?.txt", LINES + "more\n")
        self.assertEqual(self.ok("d i r/caf\u00e9 ?.txt", want="R", pins=pins, oldpath="q [1] *.txt")["OLDPATH"], "q [1] *.txt")
        text = scripts.assign(base=str(self.base), root=str(self.root), gitdir=str(self.gitdir), common=str(self.common), path="d i r/caf\u00e9 ?.txt",
                              limit=LIMIT, want="R", oldpath="q [1] *.txt", **pins) + scripts.NET_FILE_DIFF
        r = subprocess.run(["bash", "-c", text], cwd=self.base, env={"PATH": os.environ["PATH"], "HOME": str(self.base)}, capture_output=True, text=True)
        self.assertEqual((r.returncode, r.stdout), (23, ""))

    def test_post_add_edits_are_a_modification_against_the_index(self):
        pins = self.stage_new()
        got = self.ok("new.txt", want="A", pins=pins)
        self.assertEqual((got["CHANGED"], got["INDEXMODE"], got["INDEXOID"]), ("0", "100644", git(self.root, "rev-parse", ":new.txt")))
        self.write("new.txt", "n1\nedited\n")
        got = self.ok("new.txt", want="A", pins=pins)
        diff = parse_file_diff(got["RAW"])
        self.assertEqual((got["CHANGED"], diff.additions, diff.deletions), ("1", 1, 1))
        self.assertNotIn(b"new file mode", got["RAW"])  # a change against the index, not an addition
        self.assertEqual(got["HEADOID"], pins["xhead"])
        self.fails(23, "new.txt")  # without the classification it is still refused

    def test_a_staged_addition_deleted_from_disk_is_a_deletion_against_the_index(self):
        pins = self.stage_new()
        (self.root / "new.txt").unlink()
        got = self.ok("new.txt", want="A", pins=pins)
        self.assertEqual(got["CHANGED"], "1")
        self.assertIn(b"deleted file mode 100644\n", got["RAW"])
        self.assertEqual(parse_file_diff(got["RAW"]).deletions, 2)

    def test_empty_binary_and_special_staged_additions(self):
        pins = self.stage_new("empty.txt", "")
        self.write("empty.txt", "now text\n")
        self.assertEqual(parse_file_diff(self.ok("empty.txt", want="A", pins=pins)["RAW"]).additions, 1)
        pins = self.stage_new("img.bin", b"\0\1\2")
        self.write("img.bin", b"\0\1\3")
        self.assertTrue(parse_file_diff(self.ok("img.bin", want="A", pins=pins)["RAW"]).binary)
        pins = self.stage_new("sp ace [1].txt", "s\n")
        self.write("sp ace [1].txt", "t\n")
        self.assertEqual(parse_file_diff(self.ok("sp ace [1].txt", want="A", pins=pins)["RAW"]).additions, 1)

    def test_an_addition_needs_pins_that_still_match_and_a_real_staged_addition(self):
        pins = self.stage_new()
        self.write("new.txt", "changed\n")
        self.fails(23, "new.txt", want="A", pins={"xhead": pins["xhead"], "xindex": ""})
        self.fails(25, "new.txt", want="A", pins={**pins, "xhead": "0" * 40})
        self.fails(25, "new.txt", want="A", pins={**pins, "xindex": "0" * 40})
        self.write("other.txt", "o\n")
        git(self.root, "add", "other.txt")
        self.fails(25, "new.txt", want="A", pins=pins)  # another entry changed since the classification
        self.fails(23, "a.txt", want="A", pins=self.pins())  # tracked in HEAD: not an addition
        self.write("untracked.txt", "u\n")
        self.fails(24, "untracked.txt", want="A", pins=self.pins())
        git(self.root, "reset", "-q", "new.txt")
        git(self.root, "add", "-N", "new.txt")
        self.fails(23, "new.txt", want="A", pins=self.pins())  # intent to add
        git(self.root, "rm", "-q", "--cached", "new.txt")
        self.fails(24, "new.txt", want="A", pins=self.pins())  # untracked again: nothing is read
        for want in ("a", "AA", "X"):
            self.fails(23, "other.txt", want=want, pins=self.pins())

    def test_symlink_gitlink_conflict_and_replaced_paths_are_not_additions(self):
        os.symlink("t1", self.root / "ln")
        git(self.root, "add", "ln")
        self.fails(23, "ln", want="A", pins=self.pins())
        git(self.root, "update-index", "--add", "--cacheinfo", f"160000,{git(self.root, 'rev-parse', 'HEAD')},mod")
        self.fails(23, "mod", want="A", pins=self.pins())
        git(self.root, "reset", "-q", "--hard")
        pins = self.stage_new()
        (self.root / "new.txt").unlink()
        os.symlink("/nonexistent", self.root / "new.txt")
        self.fails(23, "new.txt", want="A", pins=pins)
        (self.root / "new.txt").unlink()
        (self.root / "new.txt").mkdir()
        self.fails(23, "new.txt", want="A", pins=pins)
        (self.root / "new.txt").rmdir()
        os.mkfifo(self.root / "new.txt")
        self.fails(23, "new.txt", want="A", pins=pins)
        (self.root / "new.txt").unlink()
        pins = self.stage_new("d/f.txt", "x\n")
        (self.root / "d" / "f.txt").unlink()
        (self.root / "d").rename(self.root / "e")
        os.symlink("e", self.root / "d")
        self.fails(23, "d/f.txt", want="A", pins=pins)

    def test_an_addition_drift_between_the_reads_is_a_failure(self):
        pins = self.stage_new()
        self.write("new.txt", "edited\n")
        self.fails(11, "new.txt", want="A", pins=pins, path_env=self.shim("diff-files", f'printf "other\\n" > "{self.root}/new.txt"'))
        (self.base / "shim-done").unlink(missing_ok=True)
        self.fails(11, "new.txt", want="A", pins=pins, path_env=self.shim("diff-files", f'rm -f "{self.root}/new.txt"'))
        (self.base / "shim-done").unlink(missing_ok=True)
        (self.base / "shim-done").unlink(missing_ok=True)
        self.write("new.txt", "edited\n")
        self.fails(11, "new.txt", want="A", pins=pins, path_env=self.shim("diff-files", '"$realgit" update-index --chmod=+x new.txt'))  # its own entry
        git(self.root, "update-index", "--chmod=-x", "new.txt")
        pins = self.pins()
        (self.base / "shim-done").unlink(missing_ok=True)
        self.write("other.txt", "o\n")
        self.fails(25, "new.txt", want="A", pins=pins, path_env=self.shim("diff-files", '"$realgit" add other.txt'))  # another entry

    def test_an_addition_writes_nothing_and_does_not_refresh_the_index(self):
        pins = self.stage_new()
        self.write("new.txt", "changed later\n")
        digest = hashlib.sha256((self.gitdir / "index").read_bytes()).hexdigest()
        snapshot = {p: p.stat().st_mtime_ns for p in self.gitdir.rglob("*") if p.is_file()}
        self.ok("new.txt", want="A", pins=pins)
        self.assertEqual(hashlib.sha256((self.gitdir / "index").read_bytes()).hexdigest(), digest)
        self.assertEqual(snapshot, {p: p.stat().st_mtime_ns for p in self.gitdir.rglob("*") if p.is_file()})
        self.assertFalse((self.gitdir / "index.lock").exists())

    def test_an_addition_over_the_limit_is_12_and_sha256_pins_are_wide(self):
        pins = self.stage_new()
        self.write("new.txt", "x" * 200 + "\n")
        self.fails(12, "new.txt", want="A", pins=pins, limit=40)
        other = self.base / "p256"
        other.mkdir()
        git(other, "init", "-q", "--object-format=sha256", "-b", "main")
        (other / "f.txt").write_text("f\n")
        git(other, "add", ".")
        git(other, "commit", "-q", "-m", "init")
        self.root, self.gitdir = other, other / ".git"
        self.common = self.gitdir
        pins = self.stage_new("n.txt", "n\n")
        self.write("n.txt", "m\n")
        self.assertEqual((len(pins["xhead"]), len(pins["xindex"])), (64, 64))
        self.assertEqual(parse_file_diff(self.ok("n.txt", want="A", pins=pins)["RAW"]).additions, 1)
        self.fails(25, "n.txt", want="A", pins={**pins, "xindex": "0" * 64})

    def test_a_staged_rename_is_refused_on_both_paths(self):
        git(self.root, "mv", "a.txt", "b.txt")
        self.write("b.txt", "changed\n")
        self.fails(23, "b.txt")
        self.fails(23, "a.txt")

    def test_filters_and_conversions_are_never_run(self):
        marker = self.base / "marker"
        self.edit10()
        (self.root / ".gitattributes").write_text("*.txt filter=probe diff=probe\n")
        cfg = self.gitdir / "config"
        original = cfg.read_text()
        for extra in (f"[filter \"probe\"]\n\tclean = touch {marker}\n", f"[diff \"probe\"]\n\ttextconv = touch {marker}\n",
                      f"[diff]\n\texternal = touch {marker}\n", f"[core]\n\tfsmonitor = touch {marker}\n"):
            with self.subTest(extra=extra):
                cfg.write_text(original + extra)
                self.fails(9)
                self.assertFalse(marker.exists())
        cfg.write_text(original)
        self.assertEqual(self.ok()["CHANGED"], "1")

    def test_hostile_environment_and_hooks_run_nothing(self):
        marker = self.base / "marker"
        hook = self.gitdir / "hooks" / "post-index-change"
        hook.parent.mkdir(exist_ok=True)
        hook.write_text(f"#!/bin/sh\ntouch {marker}\n")
        hook.chmod(0o755)
        self.edit10()
        got = self.ok(hostile_env={
            "GIT_EXTERNAL_DIFF": f"touch {marker}", "GIT_PAGER": f"touch {marker}", "GIT_DIR": str(self.base / "no"),
            "GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "diff.external", "GIT_CONFIG_VALUE_0": f"touch {marker}",
            "GIT_DIFF_OPTS": "--unified=9"})
        self.assertEqual(len(parse_file_diff(got["RAW"]).hunks[0].lines), 8)
        self.assertFalse(marker.exists())

    def test_no_writes_and_the_index_is_not_refreshed(self):
        self.edit10()
        os.utime(self.root / "a.txt", (1, 1))
        digest = hashlib.sha256((self.gitdir / "index").read_bytes()).hexdigest()
        snapshot = {p: p.stat().st_mtime_ns for p in self.gitdir.rglob("*") if p.is_file()}
        objects = sorted(str(p) for p in (self.gitdir / "objects").rglob("*"))
        self.ok()
        self.write("a.txt", LINES)
        os.utime(self.root / "a.txt", (1, 1))
        self.assertEqual(self.ok()["CHANGED"], "0")
        self.assertEqual(hashlib.sha256((self.gitdir / "index").read_bytes()).hexdigest(), digest)
        self.assertEqual(snapshot, {p: p.stat().st_mtime_ns for p in self.gitdir.rglob("*") if p.is_file()})
        self.assertEqual(objects, sorted(str(p) for p in (self.gitdir / "objects").rglob("*")))
        self.assertFalse((self.gitdir / "index.lock").exists())

    def test_overflow_and_bad_limit(self):
        self.edit10()
        self.fails(12, limit=40)
        self.assertEqual(self.ok(limit=len(self.ok()["RAW"]))["CHANGED"], "1")
        for limit in ("", "1;x", "-1", "x"):
            with self.subTest(limit=limit):
                self.fails(9, limit=limit)

    def test_shallow_unborn_and_partial_clone(self):
        cfg = self.gitdir / "config"
        original = cfg.read_text()
        cfg.write_text(original + "[extensions]\n\tpartialclone = origin\n")
        self.fails(13)
        cfg.write_text(original)
        (self.gitdir / "shallow").write_text(git(self.root, "rev-parse", "HEAD") + "\n")
        self.fails(17)

    def test_worktree_change_between_reads_is_a_failure_for_changed_and_unchanged_results(self):
        change = f'printf "other\\n" > "{self.root}/a.txt"'
        for edited in (True, False):
            for after in ("diff-files",):  # the only Git call between the first and the second read of the file
                with self.subTest(edited=edited, after=after):
                    self.write("a.txt", LINES.replace("line 10\n", "line ten\n") if edited else LINES)
                    (self.base / "shim-done").unlink(missing_ok=True)
                    self.fails(11, path_env=self.shim(after, change))
                    self.assertTrue((self.base / "shim-done").exists())

    def test_index_change_between_reads_is_a_failure(self):
        for edited in (True, False):
            with self.subTest(edited=edited):
                git(self.root, "reset", "-q", "--hard")
                self.write("a.txt", LINES.replace("line 10\n", "line ten\n") if edited else LINES)
                (self.base / "shim-done").unlink(missing_ok=True)
                self.fails(11, path_env=self.shim("ls-files", '"$realgit" update-index --chmod=+x a.txt'))

    def test_type_swap_between_reads_is_a_failure(self):
        swap = f'rm -f "{self.root}/a.txt"; ln -s /nonexistent "{self.root}/a.txt"'
        self.edit10()
        self.fails(11, path_env=self.shim("diff-files", swap))

    def test_stable_run_with_a_noop_shim_succeeds(self):
        self.edit10()
        self.assertEqual(self.ok(path_env=self.shim("ls-files", ":"))["CHANGED"], "1")

    def test_script_text_pins_the_safe_options(self):
        text = scripts.UNSTAGED_FILE_DIFF
        for needle in ("diff-files -p", "--no-ext-diff", "--no-textconv", "--no-renames", "-U3", "GIT_LITERAL_PATHSPECS=1"):
            self.assertIn(needle, text)
        self.assertLessEqual(text.count("--cached"), 2)  # the addition probe and the rename pairing, never the diff itself
        self.assertIn("diff-index --cached -r -z --raw -M", text)
        self.assertLess(text.index("( " + scripts.STATUS_PREFLIGHT_BODY), text.index("git -c"))


if __name__ == "__main__":
    unittest.main()
