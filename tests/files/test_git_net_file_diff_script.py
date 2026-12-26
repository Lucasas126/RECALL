"""Net single-file diff script (HEAD to working tree, staged and unstaged together): synthetic repositories only."""
import hashlib
import os
import shutil
import subprocess
import unittest

from src.service import git_project_scripts as scripts
from src.service.git_diff import GitDiffError, parse_file_diff
from tests.files import test_git_unstaged_file_diff_script as base
from tests.files.test_git_unstaged_file_diff_script import ENV, GIT, LIMIT, LINES, git, unframe


def added(raw):
    return [line.text for h in parse_file_diff(raw).hunks for line in h.lines if line.kind == "added"]


def deleted(raw):
    return [line.text for h in parse_file_diff(raw).hunks for line in h.lines if line.kind == "deleted"]


@unittest.skipUnless(GIT, "git not installed")
class NetFileDiffScriptTests(unittest.TestCase):
    setUp = base.UnstagedFileDiffScriptTests.setUp
    write = base.UnstagedFileDiffScriptTests.write
    track = base.UnstagedFileDiffScriptTests.track
    shim = base.UnstagedFileDiffScriptTests.shim
    ok = base.UnstagedFileDiffScriptTests.ok
    fails = base.UnstagedFileDiffScriptTests.fails

    def run_script(self, path="a.txt", limit=LIMIT, hostile_env=None, path_env=None, want=None, pins=None, oldpath=None):
        extra = {} if want is None else dict(want=want)
        if oldpath is not None:
            extra["oldpath"] = oldpath
        text = scripts.assign(base=str(self.base), root=str(self.root), gitdir=str(self.gitdir), common=str(self.common),
                              path=path, limit=limit, **extra, **(pins or {})) + scripts.NET_FILE_DIFF
        env = {"PATH": path_env or os.environ["PATH"], "HOME": str(self.base), **(hostile_env or {})}
        return subprocess.run(["bash", "-c", text], cwd=self.base, env=env, capture_output=True, text=True, timeout=60)

    def pins(self):
        text = scripts.assign(base=str(self.base), root=str(self.root), gitdir=str(self.gitdir), common=str(self.common),
                              limit=LIMIT) + scripts.STAGED_COMPARE
        r = subprocess.run(["bash", "-c", text], cwd=self.base, env={"PATH": os.environ["PATH"], "HOME": str(self.base)},
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        lines = r.stdout.split("\n")
        return dict(xhead=lines[1].split(" ", 1)[1], xindex=lines[2].split(" ", 1)[1])

    def staged_rename(self, old="a.txt", new="b.txt", text=None):
        git(self.root, "mv", old, new)
        if text is not None:
            self.write(new, text)
            git(self.root, "add", "--", new)
        return self.pins()

    def test_net_of_a_staged_rename_is_the_final_content_against_the_head_original(self):
        pins = self.staged_rename(text=self.version(1))  # staged edit: line 10
        got = self.ok("b.txt", want="R", pins=pins, oldpath="a.txt")
        self.assertEqual((got["OLDPATH"], got["OLDMODE"], got["OLDOID"], got["CHANGED"]), ("a.txt", "100644", git(self.root, "rev-parse", "HEAD:a.txt"), "1"))
        self.assertEqual((added(got["RAW"]), deleted(got["RAW"])), (["version 1"], ["line 10"]))
        self.assertIn(b"rename from a.txt\nrename to b.txt\n", got["RAW"])
        self.write("b.txt", self.version(1).replace("line 3\n", "later\n"))  # an unstaged edit as well
        got = self.ok("b.txt", want="R", pins=pins, oldpath="a.txt")
        self.assertEqual((added(got["RAW"]), deleted(got["RAW"])), (["later", "version 1"], ["line 3", "line 10"]))  # staged and unstaged together
        self.write("b.txt", LINES)  # edits reverted: only the rename is left
        got = self.ok("b.txt", want="R", pins=pins, oldpath="a.txt")
        self.assertEqual(parse_file_diff(got["RAW"]).hunks, ())
        self.assertIn(b"similarity index 100%", got["RAW"])

    def test_net_rename_mode_binary_and_special_names(self):
        self.track("img.bin", bytes(range(256)) * 8)
        self.track("q [1] *.txt", "".join(f"q {i}\n" for i in range(20)))
        git(self.root, "mv", "a.txt", "b.txt")
        os.chmod(self.root / "b.txt", 0o755)
        git(self.root, "mv", "img.bin", "pic.bin")
        self.write("pic.bin", bytes(range(256)) * 8 + b"\0\1")
        (self.root / "d i r").mkdir()
        git(self.root, "mv", "q [1] *.txt", "d i r/caf\u00e9 ?.txt")
        git(self.root, "add", "-A")
        pins = self.pins()
        got = self.ok("b.txt", want="R", pins=pins, oldpath="a.txt")
        self.assertIn(b"old mode 100644\nnew mode 100755", got["RAW"])
        self.assertTrue(parse_file_diff(self.ok("pic.bin", want="R", pins=pins, oldpath="img.bin")["RAW"]).binary)
        self.assertEqual(self.ok("d i r/caf\u00e9 ?.txt", want="R", pins=pins, oldpath="q [1] *.txt")["OLDPATH"], "q [1] *.txt")

    def test_net_rename_refuses_what_git_no_longer_pairs_or_what_is_ambiguous(self):
        pins = self.staged_rename()
        self.write("b.txt", "".join(f"all new {i}\n" for i in range(30)))  # extensive edits: no longer similar
        self.fails(23, "b.txt", want="R", pins=pins, oldpath="a.txt")
        self.write("b.txt", LINES)
        os.remove(self.root / "b.txt")  # a missing destination is refused, never a deletion of the origin
        self.fails(23, "b.txt", want="R", pins=pins, oldpath="a.txt")
        os.symlink("a.txt", self.root / "b.txt")
        self.fails(23, "b.txt", want="R", pins=pins, oldpath="a.txt")
        os.remove(self.root / "b.txt")
        os.mkdir(self.root / "b.txt")
        self.fails(23, "b.txt", want="R", pins=pins, oldpath="a.txt")

    def test_net_rename_request_rules(self):
        pins = self.staged_rename()
        self.fails(23, "b.txt", want="R", pins=pins)
        self.fails(23, "b.txt", want="R", pins=pins, oldpath="b.txt")
        self.fails(23, "b.txt", want="R", pins={"xhead": pins["xhead"], "xindex": ""}, oldpath="a.txt")
        self.fails(23, "b.txt", want="D", pins=pins, oldpath="a.txt")
        self.fails(23, "b.txt", pins=pins, oldpath="a.txt")
        self.fails(25, "b.txt", want="R", pins={**pins, "xhead": "0" * 40}, oldpath="a.txt")
        self.fails(25, "b.txt", want="R", pins={**pins, "xindex": "0" * 40}, oldpath="a.txt")
        for old in ("../a.txt", "/a.txt", ".git/x", "a\ntxt", "a//b"):
            with self.subTest(old=old):
                self.fails(22, "b.txt", want="R", pins=pins, oldpath=old)
        self.write("o.txt", "o\n")
        git(self.root, "add", "o.txt")
        self.fails(25, "b.txt", want="R", pins=pins, oldpath="a.txt")

    def test_net_rename_copies_crossed_pairs_and_untracked_origins(self):
        self.track("c.txt", "".join(f"c {i}\n" for i in range(20)))
        git(self.root, "mv", "a.txt", "b.txt")
        git(self.root, "mv", "c.txt", "d.txt")
        pins = self.pins()
        self.ok("d.txt", want="R", pins=pins, oldpath="c.txt")
        self.fails(23, "d.txt", want="R", pins=pins, oldpath="a.txt")
        self.write("a.txt", LINES)  # an untracked file at the origin is never read or paired
        got = self.ok("b.txt", want="R", pins=pins, oldpath="a.txt")
        self.assertEqual(parse_file_diff(got["RAW"]).hunks, ())
        git(self.root, "reset", "-q", "--hard")
        git(self.root, "clean", "-qfd")
        self.write("copy.txt", LINES)
        git(self.root, "add", "copy.txt")
        self.fails(23, "copy.txt", want="R", pins=self.pins(), oldpath="a.txt")

    def test_net_rename_drift_and_no_writes(self):
        pins = self.staged_rename()
        self.write("b.txt", LINES + "more\n")
        self.fails(11, "b.txt", want="R", pins=pins, oldpath="a.txt", path_env=self.shim("-p", f'printf "other\n" > "{self.root}/b.txt"'))
        (self.base / "shim-done").unlink(missing_ok=True)
        self.write("b.txt", LINES + "more\n")
        digest = hashlib.sha256((self.gitdir / "index").read_bytes()).hexdigest()
        snapshot = {p: p.stat().st_mtime_ns for p in self.gitdir.rglob("*") if p.is_file()}
        self.ok("b.txt", want="R", pins=pins, oldpath="a.txt")
        self.assertEqual(hashlib.sha256((self.gitdir / "index").read_bytes()).hexdigest(), digest)
        self.assertEqual(snapshot, {p: p.stat().st_mtime_ns for p in self.gitdir.rglob("*") if p.is_file()})
        self.assertFalse((self.gitdir / "index.lock").exists())

    def version(self, n):
        return LINES.replace("line 10\n", f"version {n}\n")

    def test_the_wire_header_names_the_pinned_head_and_the_index_entry(self):
        self.write("a.txt", self.version(1))
        got = self.ok()
        self.assertEqual((got["OLDMODE"], got["OLDOID"]), ("100644", git(self.root, "rev-parse", "HEAD:a.txt")))
        self.assertEqual((got["HEADOID"], got["INDEXMODE"], got["CHANGED"]), (git(self.root, "rev-parse", "HEAD"), "100644", "1"))
        self.assertEqual(got["INDEXOID"], git(self.root, "rev-parse", ":a.txt"))

    def test_staged_only_unstaged_only_and_mixed_are_each_the_head_to_worktree_change(self):
        self.write("a.txt", self.version(1))
        self.assertEqual((added(self.ok()["RAW"]), deleted(self.ok()["RAW"])), (["version 1"], ["line 10"]))  # unstaged only
        git(self.root, "add", "a.txt")
        self.assertEqual(added(self.ok()["RAW"]), ["version 1"])  # staged only
        self.write("a.txt", self.version(1).replace("line 2\n", "later\n"))
        got = self.ok()["RAW"]  # mixed: both changes in one patch
        self.assertEqual((sorted(added(got)), sorted(deleted(got))), (["later", "version 1"], ["line 10", "line 2"]))
        self.assertEqual(len(parse_file_diff(got).hunks), 2)

    def test_three_lines_of_context(self):
        self.write("a.txt", self.version(1))
        git(self.root, "add", "a.txt")
        lines = parse_file_diff(self.ok()["RAW"]).hunks[0].lines
        self.assertEqual([line.kind for line in lines], ["context"] * 3 + ["deleted", "added"] + ["context"] * 3)

    def test_a_staged_change_undone_in_the_worktree_nets_out_to_unchanged(self):
        self.write("a.txt", self.version(1))
        git(self.root, "add", "a.txt")
        self.write("a.txt", LINES)
        got = self.ok()
        self.assertEqual((got["CHANGED"], got["RAW"]), ("0", b""))
        self.assertNotEqual(got["INDEXOID"], git(self.root, "rev-parse", "HEAD:a.txt"))  # the index really differs
        with self.assertRaises(GitDiffError):
            parse_file_diff(got["RAW"])

    def test_an_unstaged_edit_matching_a_different_index_nets_out_only_against_head(self):
        self.write("a.txt", self.version(1))
        git(self.root, "add", "a.txt")
        self.write("a.txt", self.version(2))
        self.assertEqual(added(self.ok()["RAW"]), ["version 2"])  # never the staged text

    def test_unchanged_with_stale_stat_data_is_a_distinct_success(self):
        os.utime(self.root / "a.txt", (1, 1))
        got = self.ok()
        self.assertEqual((got["CHANGED"], got["RAW"]), ("0", b""))

    def test_mode_only_change_in_the_worktree_is_reported_through_git_not_hidden(self):
        git(self.root, "update-index", "--chmod=+x", "a.txt")
        self.assertEqual(self.ok()["INDEXMODE"], "100755")

    def test_binary_is_a_summary_without_payload(self):
        self.track("img.bin", b"\0\1\2old")
        self.write("img.bin", b"\0\1\2new")
        diff = parse_file_diff(self.ok("img.bin")["RAW"])
        self.assertEqual((diff.binary, diff.patch, diff.additions, diff.hunks), (True, None, None, ()))

    def test_literal_special_character_paths(self):
        names = ["sp ace.txt", "caf\u00e9.txt", "-dash.txt", "[br]*?.txt", ":(top)x.txt", "a*.txt", "d i r/in ner.txt", ".hidden"]
        for name in names:
            self.track(name, "one\n")
        self.track("ab.txt", "one\n")
        for name in names:
            self.write(name, "two\n")
        for name in names:
            with self.subTest(name=name):
                self.assertEqual(added(self.ok(name)["RAW"]), ["two"])

    def test_invalid_paths_and_untracked(self):
        for path in ("", "/a.txt", "../a.txt", "./a.txt", "a/", "a\nb", ".git/config", "x/.git/y"):
            with self.subTest(path=path):
                self.fails(22, path)
        self.write("untracked.txt", "x\n")
        self.fails(24, "untracked.txt")
        self.fails(24, "*.txt")

    def test_unsupported_entries_are_refused(self):
        self.write("new.txt", "x\n")
        git(self.root, "add", "new.txt")  # added
        self.fails(23, "new.txt")
        git(self.root, "mv", "a.txt", "b.txt")  # rename: both paths
        self.fails(23, "a.txt")
        self.fails(23, "b.txt")
        git(self.root, "reset", "-q", "--hard")
        git(self.root, "rm", "-q", "a.txt")  # staged deletion
        self.fails(23)
        git(self.root, "reset", "-q", "--hard")
        (self.root / "a.txt").unlink()  # unstaged deletion
        self.fails(23)
        outside = self.base / "outside.txt"
        outside.write_text("secret-marker\n")
        os.symlink(outside, self.root / "a.txt")  # type change, never followed
        r = self.run_script()
        self.assertEqual((r.returncode, r.stdout), (23, ""))
        (self.root / "a.txt").unlink()
        (self.root / "a.txt").mkdir()
        self.fails(23)
        (self.root / "a.txt").rmdir()
        os.mkfifo(self.root / "a.txt")
        self.fails(23)

    def test_symlinked_parent_gitlink_and_conflict_are_refused(self):
        self.track("d/f.txt", "x\n")
        (self.root / "d").rename(self.root / "e")
        os.symlink("e", self.root / "d")
        self.fails(23, "d/f.txt")
        (self.root / "d").unlink()
        (self.root / "e").rename(self.root / "d")
        git(self.root, "reset", "-q", "--hard")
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

    def test_no_writes_and_no_index_refresh(self):
        self.write("a.txt", self.version(1))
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

    def test_unsafe_config_hostile_environment_and_hooks_run_nothing(self):
        marker = self.base / "marker"
        self.write("a.txt", self.version(1))
        (self.root / ".gitattributes").write_text("*.txt filter=probe diff=probe\n")
        cfg = self.gitdir / "config"
        original = cfg.read_text()
        for extra in (f"[filter \"probe\"]\n\tclean = touch {marker}\n", f"[diff \"probe\"]\n\ttextconv = touch {marker}\n",
                      f"[diff]\n\texternal = touch {marker}\n", "[extensions]\n\tpartialclone = origin\n"):
            cfg.write_text(original + extra)
            self.fails(13 if "partial" in extra else 9)
            self.assertFalse(marker.exists())
        cfg.write_text(original)
        hook = self.gitdir / "hooks" / "post-index-change"
        hook.parent.mkdir(exist_ok=True)
        hook.write_text(f"#!/bin/sh\ntouch {marker}\n")
        hook.chmod(0o755)
        got = self.ok(hostile_env={"GIT_EXTERNAL_DIFF": f"touch {marker}", "GIT_DIR": str(self.base / "no"), "GIT_DIFF_OPTS": "--unified=9"})
        self.assertEqual(len(parse_file_diff(got["RAW"]).hunks[0].lines), 8)
        self.assertFalse(marker.exists())

    def test_overflow_bad_limit_and_shallow(self):
        self.write("a.txt", self.version(1))
        self.fails(12, limit=40)
        self.assertEqual(self.ok(limit=len(self.ok()["RAW"]))["CHANGED"], "1")
        for limit in ("", "1;x", "-1"):
            self.fails(9, limit=limit)
        (self.gitdir / "shallow").write_text(git(self.root, "rev-parse", "HEAD") + "\n")
        self.fails(17)

    def test_the_diff_runs_against_the_pinned_head_and_a_moved_head_is_a_failure(self):
        self.assertIn("diff-index -p", scripts.NET_FILE_DIFF)
        self.assertIn('-U3 "$headoid" -- "$path"', scripts.NET_FILE_DIFF)
        self.assertEqual(scripts.NET_FILE_DIFF.count("--cached"), 2)  # the intent-to-add probe and the staged rename pairing, never the diff itself
        git(self.root, "commit", "-q", "--allow-empty", "-m", "same tree")
        new = git(self.root, "rev-parse", "HEAD")
        orig = git(self.root, "rev-parse", "HEAD~1")
        for edited, after in ((True, "ls-tree"), (True, "diff-index"), (False, "ls-tree")):
            with self.subTest(edited=edited, after=after):
                git(self.root, "reset", "-q", "--hard", orig)
                (self.base / "shim-done").unlink(missing_ok=True)
                self.write("a.txt", self.version(1) if edited else LINES)
                self.fails(11, path_env=self.shim(after, f'"$realgit" update-ref refs/heads/main {new}'))
                self.assertTrue((self.base / "shim-done").exists())

    def test_worktree_index_and_type_drift_between_reads_is_a_failure(self):
        for edited in (True, False):
            with self.subTest(kind="worktree", edited=edited):
                self.write("a.txt", self.version(1) if edited else LINES)
                (self.base / "shim-done").unlink(missing_ok=True)
                self.fails(11, path_env=self.shim("-p", f'printf "other\\n" > "{self.root}/a.txt"'))
            with self.subTest(kind="index", edited=edited):
                git(self.root, "reset", "-q", "--hard")
                self.write("a.txt", self.version(1) if edited else LINES)
                (self.base / "shim-done").unlink(missing_ok=True)
                self.fails(11, path_env=self.shim("ls-files", '"$realgit" update-index --chmod=+x a.txt'))
        git(self.root, "reset", "-q", "--hard")
        self.write("a.txt", self.version(1))
        (self.base / "shim-done").unlink(missing_ok=True)
        self.fails(11, path_env=self.shim("diff-index", f'rm -f "{self.root}/a.txt"; ln -s /nonexistent "{self.root}/a.txt"'))

    def test_a_stable_run_with_a_noop_shim_succeeds(self):
        self.write("a.txt", self.version(1))
        self.assertEqual(self.ok(path_env=self.shim("ls-files", ":"))["CHANGED"], "1")

    # ------------------------------------------------------------------ net deletions (HEAD to a path absent on disk)
    def test_a_staged_change_then_removed_is_the_deletion_of_the_head_content(self):
        self.write("a.txt", self.version(1).replace("line 2\n", "staged only\n"))
        git(self.root, "add", "a.txt")
        (self.root / "a.txt").unlink()
        self.fails(23)  # refused unless the deletion is asked for
        got = self.ok(want="D")
        self.assertEqual((got["CHANGED"], got["HEADOID"], got["INDEXOID"]), ("1", git(self.root, "rev-parse", "HEAD"), git(self.root, "rev-parse", ":a.txt")))
        self.assertEqual(deleted(got["RAW"]), [f"line {n}" for n in range(1, 21)])  # HEAD text, never the index text
        head_blob = git(self.root, "rev-parse", "HEAD:a.txt")
        self.assertEqual((got["OLDMODE"], got["OLDOID"]), ("100644", head_blob))  # the HEAD blob, not the index entry
        self.assertNotEqual(got["OLDOID"], got["INDEXOID"])
        self.assertNotEqual(got["OLDOID"], got["HEADOID"])
        self.assertEqual(added(got["RAW"]), [])
        self.assertIn(b"deleted file mode 100644\n", got["RAW"])
        self.assertNotIn(b"staged only", got["RAW"])

    def test_an_unstaged_deletion_is_the_deletion_of_the_head_content(self):
        (self.root / "a.txt").unlink()
        self.assertEqual(parse_file_diff(self.ok(want="D")["RAW"]).deletions, 20)

    def test_binary_empty_special_and_nested_deletions(self):
        self.track("empty.txt", "")
        self.track("img.bin", b"\0\1\2")
        self.track("sp ace [1].txt", "s\n")
        self.track("d i r/in.txt", "i\n")
        for name in ("empty.txt", "img.bin", "sp ace [1].txt", "d i r/in.txt"):
            (self.root / name).unlink()
        self.assertEqual(parse_file_diff(self.ok("empty.txt", want="D")["RAW"]).hunks, ())
        self.assertTrue(parse_file_diff(self.ok("img.bin", want="D")["RAW"]).binary)
        self.assertEqual(parse_file_diff(self.ok("sp ace [1].txt", want="D")["RAW"]).deletions, 1)
        self.assertEqual(parse_file_diff(self.ok("d i r/in.txt", want="D")["RAW"]).deletions, 1)

    def test_a_staged_deletion_needs_the_pins_of_the_staged_comparison(self):
        git(self.root, "rm", "-q", "a.txt")
        self.fails(23)
        self.fails(23, want="D")  # no index entry and nothing pinned
        pins = self.pins()
        got = self.ok(want="D", pins=pins)
        self.assertEqual((got["CHANGED"], got["INDEXMODE"], got["INDEXOID"], got["HEADOID"]), ("1", "", "", pins["xhead"]))
        self.assertEqual((got["OLDMODE"], got["OLDOID"]), ("100644", git(self.root, "rev-parse", "HEAD:a.txt")))
        self.assertEqual(deleted(got["RAW"]), [f"line {n}" for n in range(1, 21)])
        self.fails(25, want="D", pins={**pins, "xhead": "0" * 40})
        self.fails(25, want="D", pins={**pins, "xindex": "0" * 40})
        self.fails(23, want="D", pins={"xhead": pins["xhead"], "xindex": ""})
        self.write("other.txt", "o\n")
        git(self.root, "add", "other.txt")
        self.fails(25, want="D", pins=pins)  # another entry left the index since

    def test_a_staged_deletion_is_not_a_deletion_while_the_file_is_on_disk(self):
        git(self.root, "rm", "-q", "--cached", "a.txt")
        self.fails(23, want="D", pins=self.pins())
        self.fails(23)

    def test_want_d_is_not_trusted_for_present_replaced_or_unsupported_paths(self):
        self.fails(23, want="D")  # present and clean
        self.write("a.txt", self.version(1))
        self.fails(23, want="D")  # modified, still there
        for want in ("A", "", "X", "DD", "d"):
            with self.subTest(want=want):
                (self.root / "a.txt").unlink(missing_ok=True)
                self.fails(23, want=want)
        (self.root / "a.txt").mkdir()
        self.fails(23, want="D")
        (self.root / "a.txt").rmdir()
        os.symlink("/nonexistent", self.root / "a.txt")  # dangling link: a type change, never a deletion
        self.fails(23, want="D")
        (self.root / "a.txt").unlink()
        os.mkfifo(self.root / "a.txt")
        self.fails(23, want="D")
        (self.root / "a.txt").unlink()
        self.fails(24, "new.txt", want="D")  # untracked
        self.write("new.txt", "x\n")
        git(self.root, "add", "new.txt")  # staged addition, not in HEAD
        (self.root / "new.txt").unlink()
        self.fails(23, "new.txt", want="D")

    def test_symlinked_replaced_or_unreadable_parents_are_not_deletions(self):
        self.track("d/f.txt", "x\n")
        (self.root / "d" / "f.txt").unlink()
        (self.root / "d").rename(self.root / "e")
        os.symlink("e", self.root / "d")
        self.fails(23, "d/f.txt", want="D")
        (self.root / "d").unlink()
        shutil.rmtree(self.root / "e")
        self.write("d", "now a file\n")
        self.fails(23, "d/f.txt", want="D")
        (self.root / "d").unlink()
        if os.geteuid() != 0:
            (self.root / "d").mkdir()
            (self.root / "d").chmod(0)
            self.addCleanup((self.root / "d").chmod, 0o755)
            self.fails(23, "d/f.txt", want="D")

    def test_tracked_symlink_gitlink_and_conflict_are_not_net_deletions(self):
        os.symlink("t1", self.root / "ln")
        git(self.root, "add", "ln")
        git(self.root, "commit", "-q", "-m", "ln")
        (self.root / "ln").unlink()
        self.fails(23, "ln", want="D")
        git(self.root, "rm", "-q", "--cached", "ln")
        self.fails(23, "ln", want="D", pins=self.pins())  # a symlink in HEAD
        git(self.root, "reset", "-q", "--hard")
        git(self.root, "update-index", "--add", "--cacheinfo", f"160000,{git(self.root, 'rev-parse', 'HEAD')},mod")
        self.fails(23, "mod", want="D")

    def test_a_file_that_reappears_between_the_reads_is_a_failure(self):
        (self.root / "a.txt").unlink()
        self.fails(11, path_env=self.shim("diff-index", f'printf "back\\n" > "{self.root}/a.txt"'), want="D")

    def test_the_index_changing_between_the_reads_is_a_failure_for_a_deletion(self):
        (self.root / "a.txt").unlink()
        self.fails(11, path_env=self.shim("ls-files", '"$realgit" update-index --force-remove a.txt'), want="D")

    def test_a_staged_deletion_whose_index_changes_while_reading_is_stale(self):
        git(self.root, "rm", "-q", "a.txt")
        self.write("other.txt", "o\n")
        pins = self.pins()
        self.fails(25, path_env=self.shim("diff-index", f'"$realgit" add other.txt'), want="D", pins=pins)

    def test_the_head_blob_keeps_its_own_mode_not_the_index_mode(self):
        git(self.root, "update-index", "--chmod=+x", "a.txt")
        (self.root / "a.txt").unlink()
        got = self.ok(want="D")
        self.assertEqual((got["OLDMODE"], got["INDEXMODE"]), ("100644", "100755"))
        self.assertIn(b"deleted file mode 100644\n", got["RAW"])

    def test_sha256_repository_staged_fingerprint_and_net_deletion(self):
        other = self.base / "p256"
        other.mkdir()
        git(other, "init", "-q", "--object-format=sha256", "-b", "main")
        (other / "f.txt").write_text(LINES)
        (other / "g.txt").write_text("g\n")
        git(other, "add", ".")
        git(other, "commit", "-q", "-m", "init")
        self.root, self.gitdir = other, other / ".git"
        self.common = self.gitdir
        head, blob = git(other, "rev-parse", "HEAD"), git(other, "rev-parse", "HEAD:f.txt")
        self.assertEqual((len(head), len(blob)), (64, 64))
        (other / "f.txt").write_text("staged\n")
        git(other, "add", "f.txt")
        (other / "f.txt").unlink()  # staged content differs from HEAD, then removed
        got = self.ok("f.txt", want="D")
        self.assertEqual((got["OLDOID"], got["HEADOID"], len(got["INDEXOID"])), (blob, head, 64))
        self.assertNotEqual(got["INDEXOID"], blob)
        git(other, "rm", "-q", "-f", "g.txt")  # staged deletion: pins carry a 64 digit fingerprint
        pins = self.pins()
        self.assertEqual((len(pins["xhead"]), len(pins["xindex"])), (64, 64))
        self.assertEqual(pins["xindex"], hashlib.sha256(subprocess.run([GIT, "ls-files", "-s", "-z"], cwd=other, capture_output=True, check=True).stdout).hexdigest())
        got = self.ok("g.txt", want="D", pins=pins)
        self.assertEqual((got["OLDOID"], got["INDEXOID"], got["HEADOID"]), (git(other, "rev-parse", "HEAD:g.txt"), "", head))
        self.fails(25, "g.txt", want="D", pins={**pins, "xindex": "0" * 64})

    # ------------------------------------------------------------------ net additions (staged new file against the working tree)
    def stage_new(self, name="new.txt", data="n1\nn2\n"):
        self.write(name, data)
        git(self.root, "add", "--", name)
        return self.pins()

    def test_a_staged_new_file_shows_the_current_worktree_content_not_the_index(self):
        pins = self.stage_new()
        self.fails(23, "new.txt")  # refused unless the addition is asked for
        self.fails(23, "new.txt", want="A")  # ... with the pins
        self.write("new.txt", "edited\nafter add\n")  # edited since it was staged
        got = self.ok("new.txt", want="A", pins=pins)
        self.assertEqual((got["CHANGED"], got["OLDMODE"], got["OLDOID"], got["HEADOID"]), ("1", "", "", pins["xhead"]))
        self.assertEqual((got["INDEXMODE"], got["INDEXOID"]), ("100644", git(self.root, "rev-parse", ":new.txt")))
        self.assertEqual((added(got["RAW"]), deleted(got["RAW"])), (["edited", "after add"], []))
        self.assertIn(b"new file mode 100644\n", got["RAW"])

    def test_an_unchanged_staged_new_file_is_still_an_addition(self):
        pins = self.stage_new()
        got = self.ok("new.txt", want="A", pins=pins)
        self.assertEqual((got["CHANGED"], added(got["RAW"])), ("1", ["n1", "n2"]))

    def test_empty_binary_special_and_executable_additions(self):
        pins = self.stage_new("empty.txt", "")
        got = self.ok("empty.txt", want="A", pins=pins)
        self.assertEqual((got["CHANGED"], parse_file_diff(got["RAW"]).hunks), ("1", ()))
        self.assertIn(b"new file mode 100644\n", got["RAW"])
        pins = self.stage_new("img.bin", b"\0\1\2")
        self.assertTrue(parse_file_diff(self.ok("img.bin", want="A", pins=pins)["RAW"]).binary)
        pins = self.stage_new("sp ace [1].txt", "s\n")
        self.assertEqual(added(self.ok("sp ace [1].txt", want="A", pins=pins)["RAW"]), ["s"])
        pins = self.stage_new("d i r/in.txt", "i\n")
        self.assertEqual(added(self.ok("d i r/in.txt", want="A", pins=pins)["RAW"]), ["i"])

    def test_a_staged_new_file_removed_from_disk_nets_out_to_nothing(self):
        pins = self.stage_new()
        (self.root / "new.txt").unlink()
        got = self.ok("new.txt", want="A", pins=pins)
        self.assertEqual((got["CHANGED"], got["RAW"], got["OLDOID"], got["INDEXOID"]), ("0", b"", "", git(self.root, "rev-parse", ":new.txt")))
        pins = self.stage_new("d/f.txt", "x\n")
        shutil.rmtree(self.root / "d")
        self.assertEqual(self.ok("d/f.txt", want="A", pins=pins)["CHANGED"], "0")

    def test_an_addition_needs_matching_pins_and_a_stable_index(self):
        pins = self.stage_new()
        self.fails(23, "new.txt", want="A", pins={"xhead": pins["xhead"], "xindex": ""})
        self.fails(25, "new.txt", want="A", pins={**pins, "xhead": "0" * 40})
        self.fails(25, "new.txt", want="A", pins={**pins, "xindex": "0" * 40})
        self.write("other.txt", "o\n")
        git(self.root, "add", "other.txt")  # another entry changed since the classification
        self.fails(25, "new.txt", want="A", pins=pins)
        pins = self.pins()
        self.fails(11, "new.txt", want="A", pins=pins, path_env=self.shim("diff-index", '"$realgit" update-index --chmod=+x new.txt'))  # drift while reading

    def failing_git(self, marker, code):
        """A git that fails with `code` for any command line containing `marker`, otherwise the real one."""
        d = self.base / "failshims"
        d.mkdir(exist_ok=True)
        f = d / "git"
        f.write_text(f"""#!/bin/sh
for a in "$@"; do
  if [ "$a" = {marker} ]; then exit {code}; fi
done
exec {GIT} "$@"
""")
        f.chmod(0o755)
        return f"{d}:{os.environ['PATH']}"

    def test_the_intent_to_add_probe_is_a_quiet_pinned_check_that_fails_closed(self):
        self.assertIn('diff --cached --quiet --no-ext-diff --no-textconv --no-renames "$headoid"', scripts.NET_FILE_DIFF)
        self.assertNotIn("head -c 1", scripts.NET_FILE_DIFF)
        pins = self.stage_new("empty.txt", "")  # a real addition, even empty, differs from HEAD
        self.assertEqual(self.ok("empty.txt", want="A", pins=pins)["CHANGED"], "1")
        pins = self.stage_new()
        self.assertEqual(added(self.ok("new.txt", want="A", pins=pins)["RAW"]), ["n1", "n2"])
        git(self.root, "reset", "-q", "new.txt")
        git(self.root, "add", "-N", "new.txt")
        self.fails(23, "new.txt", want="A", pins=self.pins())  # intent to add: no addition
        pins = self.stage_new("other.txt", "o\n")
        for code in (128, 2, 129):  # a Git failure is never read as "intent to add" or as "genuine"
            with self.subTest(code=code):
                self.fails(11, "other.txt", want="A", pins=pins, path_env=self.failing_git("--quiet", code))

    def test_an_addition_is_not_trusted_for_other_states(self):
        pins = self.stage_new()
        self.fails(23, "a.txt", want="A", pins=pins)  # tracked in HEAD
        self.write("untracked.txt", "u\n")
        self.fails(24, "untracked.txt", want="A", pins=pins)
        git(self.root, "rm", "-q", "--cached", "new.txt")  # not in the index any more: untracked
        self.fails(24, "new.txt", want="A", pins=self.pins())
        git(self.root, "add", "-N", "new.txt")  # intent to add
        self.fails(23, "new.txt", want="A", pins=self.pins())
        self.fails(25, "new.txt", want="A", pins=pins)  # the classification is older than the index
        for want in ("a", "AA", "X"):
            self.fails(23, "new.txt", want=want, pins=pins)

    def test_an_added_symlink_gitlink_and_conflict_are_refused(self):
        os.symlink("t1", self.root / "ln")
        git(self.root, "add", "ln")
        self.fails(23, "ln", want="A", pins=self.pins())
        git(self.root, "update-index", "--add", "--cacheinfo", f"160000,{git(self.root, 'rev-parse', 'HEAD')},mod")
        self.fails(23, "mod", want="A", pins=self.pins())
        git(self.root, "reset", "-q", "--hard")
        git(self.root, "switch", "-q", "-c", "side")
        self.write("c.txt", "side\n")
        git(self.root, "add", "c.txt")
        git(self.root, "commit", "-qm", "side")
        git(self.root, "switch", "-q", "main")
        self.write("c.txt", "main\n")
        git(self.root, "add", "c.txt")
        git(self.root, "commit", "-qm", "main")
        subprocess.run([GIT, "merge", "side"], cwd=self.root, env={**os.environ, **ENV}, capture_output=True)
        self.fails(23, "c.txt", want="A", pins=self.pins())

    def test_a_replaced_or_symlinked_worktree_path_is_not_an_addition(self):
        pins = self.stage_new()
        (self.root / "new.txt").unlink()
        os.symlink("/nonexistent", self.root / "new.txt")  # dangling: neither a file nor absent
        self.fails(23, "new.txt", want="A", pins=pins)
        (self.root / "new.txt").unlink()
        outside = self.base / "outside.txt"
        outside.write_text("secret-marker\n")
        os.symlink(outside, self.root / "new.txt")
        r = self.run_script("new.txt", want="A", pins=pins)
        self.assertEqual((r.returncode, r.stdout), (23, ""))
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

    def test_an_addition_with_a_staged_rename_is_not_an_addition_target_of_a_rename_of_a_protected_origin(self):
        git(self.root, "mv", "a.txt", "b.txt")
        pins = self.pins()
        got = self.ok("b.txt", want="A", pins=pins)  # the script is path-only; the service refuses renames from the classification
        self.assertEqual(added(got["RAW"]), [f"line {n}" for n in range(1, 21)])

    def test_the_worktree_changing_between_the_reads_is_a_failure_for_an_addition(self):
        pins = self.stage_new()
        self.fails(11, "new.txt", want="A", pins=pins, path_env=self.shim("-U3", f'printf "other\\n" > "{self.root}/new.txt"'))
        (self.base / "shim-done").unlink(missing_ok=True)
        self.fails(11, "new.txt", want="A", pins=pins, path_env=self.shim("-U3", f'rm -f "{self.root}/new.txt"'))
        (self.base / "shim-done").unlink(missing_ok=True)
        (self.root / "new.txt").unlink(missing_ok=True)
        self.write("new.txt", "n1\nn2\n")
        (self.root / "new.txt").unlink()  # absent, then reappearing
        self.fails(11, "new.txt", want="A", pins=pins, path_env=self.shim("-U3", f'printf "back\\n" > "{self.root}/new.txt"'))

    def test_an_addition_writes_nothing_and_does_not_refresh_the_index(self):
        pins = self.stage_new()
        self.write("new.txt", "changed later\n")
        digest = hashlib.sha256((self.gitdir / "index").read_bytes()).hexdigest()
        snapshot = {p: p.stat().st_mtime_ns for p in self.gitdir.rglob("*") if p.is_file()}
        self.ok("new.txt", want="A", pins=pins)
        self.assertEqual(hashlib.sha256((self.gitdir / "index").read_bytes()).hexdigest(), digest)
        self.assertEqual(snapshot, {p: p.stat().st_mtime_ns for p in self.gitdir.rglob("*") if p.is_file()})
        self.assertFalse((self.gitdir / "index.lock").exists())

    def test_an_addition_over_the_limit_is_12(self):
        pins = self.stage_new()
        self.fails(12, "new.txt", want="A", pins=pins, limit=40)

    def test_sha256_repository_net_addition(self):
        other = self.base / "p256"
        other.mkdir()
        git(other, "init", "-q", "--object-format=sha256", "-b", "main")
        (other / "f.txt").write_text("f\n")
        git(other, "add", ".")
        git(other, "commit", "-q", "-m", "init")
        self.root, self.gitdir = other, other / ".git"
        self.common = self.gitdir
        (other / "n.txt").write_text("n\n")
        git(other, "add", "n.txt")
        (other / "n.txt").write_text("changed\n")
        pins = self.pins()
        self.assertEqual((len(pins["xhead"]), len(pins["xindex"])), (64, 64))
        got = self.ok("n.txt", want="A", pins=pins)
        self.assertEqual((added(got["RAW"]), len(got["INDEXOID"]), got["OLDOID"]), (["changed"], 64, ""))
        self.fails(25, "n.txt", want="A", pins={**pins, "xindex": "0" * 64})

    def test_a_deletion_runs_against_the_pinned_head(self):
        (self.root / "a.txt").unlink()
        git(self.root, "commit", "-q", "--allow-empty", "-m", "same tree")
        new = git(self.root, "rev-parse", "HEAD")
        git(self.root, "reset", "-q", "--hard", "HEAD~1")
        (self.root / "a.txt").unlink()
        self.fails(11, path_env=self.shim("diff-index", f'"$realgit" update-ref refs/heads/main {new}'), want="D")

    def test_a_deletion_writes_nothing_and_does_not_refresh_the_index(self):
        (self.root / "a.txt").unlink()
        for pins in (None, "staged"):
            if pins:
                git(self.root, "rm", "-q", "--cached", "a.txt")
                pins = self.pins()
            digest = hashlib.sha256((self.gitdir / "index").read_bytes()).hexdigest()
            snapshot = {p: p.stat().st_mtime_ns for p in self.gitdir.rglob("*") if p.is_file()}
            self.ok(want="D", pins=pins)
            self.assertEqual(hashlib.sha256((self.gitdir / "index").read_bytes()).hexdigest(), digest)
            self.assertEqual(snapshot, {p: p.stat().st_mtime_ns for p in self.gitdir.rglob("*") if p.is_file()})
            self.assertFalse((self.gitdir / "index.lock").exists())

    def test_a_deletion_patch_over_the_limit_is_12(self):
        (self.root / "a.txt").unlink()
        self.fails(12, want="D", limit=40)


if __name__ == "__main__":
    unittest.main()
