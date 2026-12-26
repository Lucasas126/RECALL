"""Staged single-file diff script (HEAD to index): synthetic repositories only, no service wiring."""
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
    assert lines[0] == "@STAGEDDIFF 1" and lines[-1] == "" and lines[-2] == "@END" and lines[-4] == "@DATA", lines
    head = {}
    for line in lines[1:-4]:
        key, _, value = line[1:].partition(" ")
        head[key] = value
    head["RAW"] = base64.b64decode(lines[-3], validate=True)
    assert len(head["RAW"]) == int(head.pop("BYTES"))
    return head


@unittest.skipUnless(GIT, "git not installed")
class StagedFileDiffScriptTests(unittest.TestCase):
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

    def commit_file(self, name, data=LINES):
        p = self.root / name
        p.parent.mkdir(parents=True, exist_ok=True)
        (p.write_bytes if isinstance(data, bytes) else p.write_text)(data)
        git(self.root, "add", "--", name)
        git(self.root, "commit", "-q", "-m", f"add {name}")

    def stage(self, name, data):
        p = self.root / name
        (p.write_bytes if isinstance(data, bytes) else p.write_text)(data)
        git(self.root, "add", "--", name)

    def shim(self, after, action):
        """A `git` earlier on PATH that, once, runs `action` (shell, real git on PATH name `realgit`) after the subcommand `after`."""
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

    def other_commit_same_tree(self):
        """An empty commit on top of HEAD: the index matches it too; HEAD is put back, so a later move to it changes only HEAD."""
        git(self.root, "commit", "-q", "--allow-empty", "-m", "same tree")
        new = git(self.root, "rev-parse", "HEAD")
        git(self.root, "reset", "-q", "--soft", "HEAD~1")
        return new

    def pins(self):
        text = scripts.assign(base=str(self.base), root=str(self.root), gitdir=str(self.gitdir), common=str(self.common),
                              limit=LIMIT) + scripts.STAGED_COMPARE
        r = subprocess.run(["bash", "-c", text], cwd=self.base, env={"PATH": os.environ["PATH"], "HOME": str(self.base)},
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        lines = r.stdout.split("\n")
        return dict(xhead=lines[1].split(" ", 1)[1], xindex=lines[2].split(" ", 1)[1])

    def run_script(self, path="a.txt", limit=LIMIT, hostile_env=None, path_env=None, want=None, pins=None, oldpath=None):
        extra = {} if want is None else dict(want=want, **(pins or self.pins()))
        if oldpath is not None:
            extra["oldpath"] = oldpath
        text = scripts.assign(base=str(self.base), root=str(self.root), gitdir=str(self.gitdir), common=str(self.common),
                              path=path, limit=limit, **extra) + scripts.STAGED_FILE_DIFF
        env = {"PATH": path_env or os.environ["PATH"], "HOME": str(self.base), **(hostile_env or {})}
        return subprocess.run(["bash", "-c", text], cwd=self.base, env=env, capture_output=True, text=True, timeout=60)

    def ok(self, path="a.txt", **kw):
        r = self.run_script(path, **kw)
        self.assertEqual(r.returncode, 0, r.stderr)
        return unframe(r.stdout)

    def fails(self, code, path="a.txt", **kw):
        r = self.run_script(path, **kw)
        self.assertEqual((r.returncode, r.stdout), (code, ""), r.stderr)

    def mv(self, old="a.txt", new="b.txt", text=None):
        git(self.root, "mv", old, new)
        if text is not None:
            self.stage(new, text)

    def test_a_staged_rename_shows_the_actual_hunks_and_the_old_path(self):
        self.mv(text=LINES.replace("line 10\n", "ten\n"))
        got = self.ok("b.txt", want="R", oldpath="a.txt")
        self.assertEqual((got["OLDPATH"], got["CHANGED"], got["OLDMODE"], got["NEWMODE"]), ("a.txt", "1", "100644", "100644"))
        self.assertEqual((got["OLDOID"], got["NEWOID"]), (git(self.root, "rev-parse", "HEAD:a.txt"), git(self.root, "rev-parse", ":b.txt")))
        diff = parse_file_diff(got["RAW"])
        self.assertEqual((diff.additions, diff.deletions), (1, 1))
        self.assertIn(b"rename from a.txt\nrename to b.txt\n", got["RAW"])

    def test_a_pure_staged_rename_mode_change_and_binary(self):
        self.commit_file("img.bin", bytes(range(256)) * 8)
        self.mv()
        got = self.ok("b.txt", want="R", oldpath="a.txt")
        self.assertEqual((got["OLDOID"], parse_file_diff(got["RAW"]).hunks), (got["NEWOID"], ()))
        self.assertIn(b"similarity index 100%", got["RAW"])
        os.chmod(self.root / "b.txt", 0o755)
        git(self.root, "add", "b.txt")
        got = self.ok("b.txt", want="R", oldpath="a.txt")
        self.assertEqual((got["OLDMODE"], got["NEWMODE"]), ("100644", "100755"))
        git(self.root, "mv", "img.bin", "pic.bin")
        self.stage("pic.bin", bytes(range(256)) * 8 + b"\0\1")
        self.assertTrue(parse_file_diff(self.ok("pic.bin", want="R", oldpath="img.bin")["RAW"]).binary)

    def test_staged_rename_between_literal_special_names(self):
        self.commit_file("q [1] *.txt")
        (self.root / "d i r").mkdir()
        git(self.root, "mv", "q [1] *.txt", "d i r/caf\u00e9 ?.txt")
        self.assertEqual(self.ok("d i r/caf\u00e9 ?.txt", want="R", oldpath="q [1] *.txt")["OLDPATH"], "q [1] *.txt")

    def test_a_staged_rename_ignores_edits_made_after_staging(self):
        self.mv(text=LINES.replace("line 10\n", "staged\n"))
        want = self.ok("b.txt", want="R", oldpath="a.txt")["RAW"]
        (self.root / "b.txt").write_text("worktree only\n")
        (self.root / "a.txt").write_text("recreated\n")
        self.assertEqual(self.ok("b.txt", want="R", oldpath="a.txt")["RAW"], want)

    def test_a_staged_rename_must_match_one_pair_of_head_and_index(self):
        self.commit_file("c.txt", "".join(f"c {i}\n" for i in range(20)))
        self.mv()
        self.fails(23, "b.txt", want="R")
        self.fails(23, "b.txt", want="R", oldpath="")
        self.fails(23, "b.txt", want="R", oldpath="b.txt")
        self.fails(23, "b.txt", want="R", oldpath="nope.txt")
        self.fails(23, "b.txt", want="R", oldpath="c.txt")  # c.txt is still in the index
        self.fails(23, "a.txt", want="R", oldpath="b.txt")
        self.fails(23, "b.txt", want="A", oldpath="a.txt")
        self.fails(23, "b.txt", oldpath="a.txt")
        self.fails(23, "b.txt", want="D", oldpath="a.txt")
        for old in ("../a.txt", "/a.txt", "a.txt/", ".git/x", "x/.GIT", "a\ntxt", "./a.txt", "a//b"):
            with self.subTest(old=old):
                self.fails(22, "b.txt", want="R", oldpath=old)

    def test_a_copy_a_dissimilar_pair_and_crossed_pairs_are_not_renames(self):
        self.commit_file("c.txt", "".join(f"c {i}\n" for i in range(20)))
        self.stage("copy.txt", LINES)  # a.txt stays: a copy
        self.fails(23, "copy.txt", want="R", oldpath="a.txt")
        git(self.root, "rm", "-q", "-f", "copy.txt")
        git(self.root, "mv", "a.txt", "b.txt")
        git(self.root, "mv", "c.txt", "d.txt")
        self.assertEqual(self.ok("d.txt", want="R", oldpath="c.txt")["OLDPATH"], "c.txt")
        self.fails(23, "d.txt", want="R", oldpath="a.txt")
        self.fails(23, "b.txt", want="R", oldpath="c.txt")
        git(self.root, "rm", "-q", "-f", "b.txt")
        self.stage("e.txt", "".join(f"other {i}\n" for i in range(30)))
        self.fails(23, "e.txt", want="R", oldpath="a.txt")

    def test_intent_to_add_symlink_gitlink_and_conflict_renames_are_refused(self):
        os.symlink("a.txt", self.root / "ln")
        git(self.root, "add", "ln")
        git(self.root, "commit", "-q", "-m", "ln")
        git(self.root, "mv", "ln", "ln2")
        self.fails(23, "ln2", want="R", oldpath="ln")
        git(self.root, "reset", "-q", "--hard")
        (self.root / "ita.txt").write_text(LINES)
        git(self.root, "rm", "-q", "--cached", "a.txt")
        git(self.root, "add", "-N", "ita.txt")
        self.fails(23, "ita.txt", want="R", oldpath="a.txt")
        git(self.root, "reset", "-q", "--hard")
        git(self.root, "mv", "a.txt", "b.txt")
        git(self.root, "update-index", "--add", "--cacheinfo", f"160000,{git(self.root, 'rev-parse', 'HEAD')},sub")
        self.fails(23, "sub", want="R", oldpath="a.txt")
        self.fails(23, "b.txt", want="R", oldpath="sub")

    def test_a_staged_rename_is_stale_when_head_or_the_index_moves(self):
        self.mv()
        good = self.pins()
        self.fails(25, "b.txt", want="R", oldpath="a.txt", pins={**good, "xhead": "0" * 40})
        self.fails(25, "b.txt", want="R", oldpath="a.txt", pins={**good, "xindex": "0" * 40})
        self.stage("other.txt", "o\n")
        self.fails(25, "b.txt", want="R", oldpath="a.txt", pins=good)

    def test_a_rename_with_an_index_drift_during_the_run_is_refused(self):
        self.mv()
        env = self.shim("--raw", f'cd "{self.root}" && "$realgit" mv b.txt c.txt')
        r = self.run_script("b.txt", want="R", oldpath="a.txt", path_env=env)
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual(r.stdout, "")

    def test_a_staged_rename_writes_nothing(self):
        self.mv(text=LINES + "more\n")
        before = git(self.root, "status", "--porcelain=v2")
        index = (self.gitdir / "index").read_bytes()
        self.ok("b.txt", want="R", oldpath="a.txt")
        self.assertEqual((self.gitdir / "index").read_bytes(), index)
        self.assertEqual(git(self.root, "status", "--porcelain=v2"), before)

    def test_modified_file_gives_a_parsable_patch_with_three_context_lines(self):
        self.stage("a.txt", LINES.replace("line 10\n", "line ten\n"))
        got = self.ok()
        self.assertEqual(got["CHANGED"], "1")
        self.assertEqual((got["OLDMODE"], got["NEWMODE"]), ("100644", "100644"))
        self.assertEqual(got["OLDOID"], git(self.root, "rev-parse", "HEAD:a.txt"))
        self.assertEqual(got["NEWOID"], git(self.root, "rev-parse", ":a.txt"))
        diff = parse_file_diff(got["RAW"])
        self.assertEqual((diff.additions, diff.deletions, len(diff.hunks)), (1, 1, 1))
        self.assertEqual([line.kind for line in diff.hunks[0].lines], ["context"] * 3 + ["deleted", "added"] + ["context"] * 3)

    def test_configured_context_prefix_and_color_do_not_change_the_patch(self):
        self.stage("a.txt", LINES.replace("line 10\n", "line ten\n"))
        baseline = self.ok()["RAW"]
        with (self.gitdir / "config").open("a") as f:
            f.write("[diff]\n\tcontext = 9\n\tnoprefix = true\n\tmnemonicPrefix = true\n\tcolorMoved = zebra\n[color]\n\tui = always\n")
        self.assertEqual(self.ok()["RAW"], baseline)

    def test_unchanged_is_a_distinct_success_not_an_empty_patch(self):
        got = self.ok()
        self.assertEqual((got["CHANGED"], got["RAW"], got["OLDOID"], got["NEWOID"]), ("0", b"", got["NEWOID"], got["OLDOID"]))
        with self.assertRaises(GitDiffError):  # an empty patch is never valid input for the parser
            parse_file_diff(got["RAW"])

    def test_only_staged_changes_are_shown(self):
        (self.root / "a.txt").write_text("unstaged\n")
        self.assertEqual(self.ok()["CHANGED"], "0")
        self.stage("a.txt", LINES.replace("line 10\n", "line ten\n"))
        (self.root / "a.txt").write_text("unstaged again\n")
        diff = parse_file_diff(self.ok()["RAW"])
        self.assertEqual([line.text for h in diff.hunks for line in h.lines if line.kind == "added"], ["line ten"])

    def test_mode_only_change(self):
        git(self.root, "update-index", "--chmod=+x", "a.txt")
        got = self.ok()
        self.assertEqual((got["CHANGED"], got["OLDMODE"], got["NEWMODE"]), ("1", "100644", "100755"))
        self.assertEqual(parse_file_diff(got["RAW"]).hunks, ())

    def test_binary_is_a_summary_without_payload(self):
        self.commit_file("img.bin", b"\0\1\2old")
        self.stage("img.bin", b"\0\1\2new")
        got = self.ok("img.bin")
        self.assertNotIn(b"new", got["RAW"].replace(b"Binary files", b""))
        diff = parse_file_diff(got["RAW"])
        self.assertEqual((diff.binary, diff.patch, diff.additions, diff.hunks), (True, None, None, ()))

    def test_binary_attribute_and_no_newline_and_crlf(self):
        self.commit_file("t.txt", "a\r\nb\r\nc")
        self.stage("t.txt", "a\r\nB\r\nc")
        diff = parse_file_diff(self.ok("t.txt")["RAW"])
        self.assertEqual([line.ending for line in diff.hunks[0].lines], ["crlf", "crlf", "crlf", "none"])
        (self.root / ".gitattributes").write_text("a.txt -diff\n")
        self.stage("a.txt", LINES + "more\n")
        self.assertTrue(parse_file_diff(self.ok()["RAW"]).binary)

    def test_literal_special_character_paths(self):
        names = ["sp ace.txt", "caf\u00e9.txt", "-dash.txt", "[br]*?.txt", ":(top)x.txt", "a*.txt", "$(x).txt", "q'uote\".txt",
                 "d i r/in ner.txt", "back\\slash.txt", ".hidden", "\u0661.txt"]
        for name in names:
            self.commit_file(name, "one\n")
        self.commit_file("ab.txt", "one\n")
        for name in names:
            self.stage(name, "two\n")
        self.stage("ab.txt", "other\n")
        for name in names:
            with self.subTest(name=name):
                got = self.ok(name)
                diff = parse_file_diff(got["RAW"])
                self.assertEqual([line.text for h in diff.hunks for line in h.lines if line.kind == "added"], ["two"])
        self.assertEqual(self.ok("ab.txt")["NEWOID"], git(self.root, "rev-parse", ":ab.txt"))

    def test_patch_headers_are_not_trusted(self):
        self.commit_file("x y.txt", "one\n")
        self.stage("x y.txt", "two\n")
        raw = self.ok("x y.txt")["RAW"]
        self.assertIn(b"x y.txt", raw.split(b"@@")[0])
        self.assertEqual(parse_file_diff(raw).hunks[0].lines[-1].text, "two")  # content comes from hunks, never header paths

    def test_invalid_paths(self):
        marker = self.base / "marker"
        for path in ("", "/a.txt", "../a.txt", "a/../a.txt", "./a.txt", "a//b", "a/", "a\nb", "a\tb", "a\x7fb", ".", "..",
                     "a/./b", ".git/config", "x/.git/y", f"$(touch {marker})\n"):
            with self.subTest(path=path):
                self.fails(22, path)
        self.assertFalse(marker.exists())

    def test_not_found_and_directory_and_prefix_are_not_diffs(self):
        self.commit_file("dir/one.txt")
        self.commit_file("dir/two.txt")
        self.fails(24, "missing.txt")
        self.fails(24, "a")  # a prefix of a tracked name, not a path
        self.fails(23, "dir")
        self.fails(24, "dir/on")
        self.fails(24, "*.txt")

    def test_unsupported_entries_are_refused_not_misreported(self):
        git(self.root, "mv", "a.txt", "renamed.txt")  # a rename: both paths are refused, never shown as a plain change
        self.fails(23, "renamed.txt")
        self.fails(23, "a.txt")
        git(self.root, "reset", "-q", "--hard")
        self.stage("new.txt", "x\n")  # added
        self.fails(23, "new.txt")
        git(self.root, "rm", "-q", "-f", "a.txt")  # deleted
        self.fails(23, "a.txt")
        git(self.root, "reset", "-q", "--hard")
        (self.root / "a.txt").unlink()
        os.symlink("target", self.root / "a.txt")  # type change file to symlink
        git(self.root, "add", "a.txt")
        self.fails(23, "a.txt")
        git(self.root, "reset", "-q", "--hard")
        git(self.root, "update-index", "--add", "--cacheinfo", f"160000,{git(self.root, 'rev-parse', 'HEAD')},mod")
        self.fails(23, "mod")

    def test_explicit_staged_addition_and_deletion(self):
        self.stage("new.txt", "x\ny\n")
        self.stage("empty.txt", "")
        self.stage("img.bin", b"\0\1")
        self.stage("sp ace [1].txt", "s\n")
        git(self.root, "rm", "-q", "-f", "a.txt")
        for name in ("new.txt", "empty.txt", "a.txt"):
            self.fails(23, name)
        got = self.ok("new.txt", want="A")
        self.assertEqual((got["CHANGED"], got["OLDMODE"], got["OLDOID"], got["NEWMODE"]), ("1", "", "", "100644"))
        self.assertEqual(got["NEWOID"], git(self.root, "rev-parse", ":new.txt"))
        self.assertEqual([l.text for h in parse_file_diff(got["RAW"]).hunks for l in h.lines if l.kind == "added"], ["x", "y"])
        got = self.ok("a.txt", want="D")
        self.assertEqual((got["OLDMODE"], got["NEWMODE"], got["NEWOID"], parse_file_diff(got["RAW"]).deletions), ("100644", "", "", 20))
        self.assertEqual(parse_file_diff(self.ok("empty.txt", want="A")["RAW"]).hunks, ())
        self.assertTrue(parse_file_diff(self.ok("img.bin", want="A")["RAW"]).binary)
        self.assertEqual(parse_file_diff(self.ok("sp ace [1].txt", want="A")["RAW"]).additions, 1)
        self.fails(23, "new.txt", want="D")
        self.fails(23, "a.txt", want="A")
        self.fails(23, "new.txt", want="X")
        self.fails(24, "missing.txt", want="A")

    def test_explicit_kind_refuses_a_modified_symlink_or_gitlink_entry(self):
        self.stage("a.txt", LINES.replace("line 10\n", "ten\n"))
        self.fails(23, want="A")
        self.fails(23, want="D")
        os.symlink("t", self.root / "ln")
        git(self.root, "add", "ln")
        self.fails(23, "ln", want="A")
        git(self.root, "update-index", "--add", "--cacheinfo", f"160000,{git(self.root, 'rev-parse', 'HEAD')},mod")
        self.fails(23, "mod", want="A")

    def test_stale_head_or_index_pins_are_refused_before_any_patch(self):
        self.stage("new.txt", "x\n")
        good = self.pins()
        self.fails(25, "new.txt", want="A", pins={**good, "xhead": "0" * 40})
        self.fails(25, "new.txt", want="A", pins={**good, "xindex": "0" * 40})
        self.fails(25, "new.txt", want="A", pins={"xhead": good["xhead"], "xindex": ""})
        self.stage("other.txt", "o\n")  # any index change moves the fingerprint, even of another path
        self.fails(25, "new.txt", want="A", pins=good)
        self.assertEqual(self.ok("new.txt", want="A")["CHANGED"], "1")

    def many_entries(self, count=3000):
        info = "".join(f"100644 {git(self.root, 'rev-parse', 'HEAD:a.txt')} 0\tbulk/dir{i % 50}/file_{i}.txt\n" for i in range(count))
        subprocess.run([GIT, "update-index", "--add", "--index-info"], cwd=self.root, input=info, text=True, check=True,
                       env={**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull})

    def compare(self, path_env=None, tmpdir=None):
        text = scripts.assign(base=str(self.base), root=str(self.root), gitdir=str(self.gitdir), common=str(self.common),
                              limit=LIMIT) + scripts.STAGED_COMPARE
        env = {"PATH": path_env or os.environ["PATH"], "HOME": str(self.base), **({"TMPDIR": str(tmpdir)} if tmpdir else {})}
        return subprocess.run(["bash", "-c", text], cwd=self.base, env=env, capture_output=True, text=True, timeout=60)

    def tool(self, name, body):
        d = self.base / "tools"
        d.mkdir(exist_ok=True)
        f = d / name
        f.write_text(f"#!/bin/sh\n{body}\n")
        f.chmod(0o755)
        return f"{d}:{os.environ['PATH']}"

    def test_the_fingerprint_is_the_digest_of_exactly_the_index_listing(self):
        self.many_entries(50)
        want = subprocess.run([GIT, "ls-files", "-s", "-z"], cwd=self.root, capture_output=True, check=True).stdout
        r = self.compare()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.split("\n")[2], "@INDEXFP " + hashlib.sha1(want).hexdigest())
        self.assertEqual(self.pins()["xindex"], hashlib.sha1(want).hexdigest())

    def test_the_fingerprint_is_stable_and_follows_any_index_change(self):
        first, again = self.pins()["xindex"], self.pins()["xindex"]
        self.assertEqual(first, again)
        os.utime(self.root / "a.txt", (1, 1))  # stat data is not part of it
        self.assertEqual(self.pins()["xindex"], first)
        for change in (("update-index", "--chmod=+x", "a.txt"), ("rm", "-q", "-f", "--cached", "a.txt")):
            git(self.root, *change)
            now = self.pins()["xindex"]
            self.assertNotEqual(now, first)
            first = now

    def test_a_failing_index_listing_fails_closed_in_every_use(self):
        broken = self.tool("git", f'case "$*" in *ls-files*-s*) echo partial; exit 3;; esac\nexec {GIT} "$@"')
        r = self.compare(path_env=broken)
        self.assertEqual((r.returncode, r.stdout), (11, ""))
        self.stage("new.txt", "x\n")
        good = self.pins()
        self.fails(11, "new.txt", want="A", pins=good, path_env=broken)

    def test_a_failing_or_garbled_digest_tool_fails_closed(self):
        for body in ("cat >/dev/null; exit 4", "cat >/dev/null; echo nothex -", "cat >/dev/null"):
            with self.subTest(body=body):
                r = self.compare(path_env=self.tool("sha1sum", body))
                self.assertEqual((r.returncode, r.stdout), (11, ""))

    def test_no_temporary_file_holds_the_index_listing(self):
        self.many_entries()
        listing = len(subprocess.run([GIT, "ls-files", "-s", "-z"], cwd=self.root, capture_output=True, check=True).stdout)
        self.assertGreater(listing, 200_000)
        scratch = self.base / "scratch"
        scratch.mkdir()
        log = self.base / "du.log"
        probe = self.tool("sha1sum", f'{shutil.which("sha1sum")} "$@" > "{self.base}/out.txt"; rc=$?; '
                                      f'[ -e "{self.base}/seen" ] || {{ : > "{self.base}/seen"; '
                                      f'find "{scratch}" -type f -size +{listing // 4}c >> "{log}"; echo ran >> "{log}"; }}; '
                                      f'cat "{self.base}/out.txt"; exit $rc')
        r = self.compare(path_env=probe, tmpdir=scratch)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(log.read_text(), "ran\n")  # at the first digest no scratch file is near the size of the listing
        self.assertEqual(list(scratch.iterdir()), [])

    def test_intent_to_add_is_never_shown_as_an_addition(self):
        (self.root / "ita.txt").write_text("x\n")
        git(self.root, "add", "-N", "ita.txt")
        r = self.run_script("ita.txt", want="A")
        self.assertEqual((r.returncode, r.stdout), (23, ""))

    def test_symlink_unchanged_and_changed_are_refused(self):
        os.symlink("t1", self.root / "ln")
        git(self.root, "add", "ln")
        git(self.root, "commit", "-q", "-m", "ln")
        self.fails(23, "ln")
        (self.root / "ln").unlink()
        os.symlink("t2", self.root / "ln")
        git(self.root, "add", "ln")
        self.fails(23, "ln")

    def test_merge_conflict_is_refused(self):
        git(self.root, "switch", "-q", "-c", "side")
        self.stage("a.txt", "side\n")
        git(self.root, "commit", "-q", "-m", "side")
        git(self.root, "switch", "-q", "main")
        self.stage("a.txt", "main\n")
        git(self.root, "commit", "-q", "-m", "main")
        subprocess.run([GIT, "merge", "side"], cwd=self.root, env={**os.environ, **ENV}, capture_output=True)
        self.fails(23, "a.txt")

    def test_overflow_is_an_error_never_a_truncated_success(self):
        self.stage("a.txt", LINES.replace("line 10\n", "line ten\n"))
        self.fails(12, limit=40)
        self.fails(12, limit=0)
        self.assertEqual(self.ok(limit=len(self.ok()["RAW"]))["CHANGED"], "1")

    def test_bad_limit(self):
        for limit in ("", "1;x", "-1", "x", " 1"):
            with self.subTest(limit=limit):
                self.fails(9, limit=limit)

    def test_unborn_head_and_shallow(self):
        (self.gitdir / "shallow").write_text(git(self.root, "rev-parse", "HEAD") + "\n")
        self.fails(17)
        (self.gitdir / "shallow").unlink()
        empty = self.base / "empty"
        empty.mkdir()
        git(empty, "init", "-q", "-b", "main")
        self.root, self.gitdir, self.common = empty, empty / ".git", empty / ".git"
        self.stage("a.txt", "x\n")
        self.fails(16)

    def test_unsafe_config_is_refused_before_git_runs(self):
        marker = self.base / "marker"
        cfg = self.gitdir / "config"
        original = cfg.read_text()
        self.stage("a.txt", LINES.replace("line 10\n", "line ten\n"))
        (self.root / ".gitattributes").write_text("*.txt diff=probe\n")
        for extra in (f"[diff]\n\texternal = touch {marker}\n", f"[diff \"probe\"]\n\ttextconv = touch {marker}\n",
                      f"[diff \"probe\"]\n\tcommand = touch {marker}\n", f"[core]\n\tfsmonitor = touch {marker}\n",
                      f"[filter \"probe\"]\n\tsmudge = touch {marker}\n", "[include]\n\tpath = /dev/null\n"):
            with self.subTest(extra=extra):
                cfg.write_text(original + extra)
                self.fails(9)
                self.assertFalse(marker.exists())
        cfg.write_text(original)
        self.assertEqual(self.ok()["CHANGED"], "1")  # attribute without configured driver runs nothing

    def test_partial_clone_is_refused(self):
        cfg = self.gitdir / "config"
        cfg.write_text(cfg.read_text() + "[extensions]\n\tpartialclone = origin\n")
        self.fails(13)

    def test_hostile_environment_and_hooks_run_nothing(self):
        marker = self.base / "marker"
        hook = self.gitdir / "hooks" / "post-index-change"
        hook.parent.mkdir(exist_ok=True)
        hook.write_text(f"#!/bin/sh\ntouch {marker}\n")
        hook.chmod(0o755)
        self.stage("a.txt", LINES.replace("line 10\n", "line ten\n"))
        marker.unlink(missing_ok=True)
        got = self.ok(hostile_env={
            "GIT_EXTERNAL_DIFF": f"touch {marker}", "GIT_PAGER": f"touch {marker}", "GIT_DIR": str(self.base / "no"),
            "GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "diff.external", "GIT_CONFIG_VALUE_0": f"touch {marker}",
            "GIT_LITERAL_PATHSPECS": "0", "GIT_DIFF_OPTS": "--unified=9"})
        self.assertEqual(got["CHANGED"], "1")
        self.assertEqual(len(parse_file_diff(got["RAW"]).hunks[0].lines), 8)
        self.assertFalse(marker.exists())

    def test_no_writes_to_the_repository(self):
        self.stage("a.txt", LINES.replace("line 10\n", "line ten\n"))
        os.utime(self.root / "a.txt", (1, 1))  # stale stat data: git status would refresh the index
        digest = hashlib.sha256((self.gitdir / "index").read_bytes()).hexdigest()
        snapshot = {p: p.stat().st_mtime_ns for p in self.gitdir.rglob("*") if p.is_file()}
        objects = sorted(str(p) for p in (self.gitdir / "objects").rglob("*"))
        self.ok()
        self.assertEqual(hashlib.sha256((self.gitdir / "index").read_bytes()).hexdigest(), digest)
        self.assertEqual(snapshot, {p: p.stat().st_mtime_ns for p in self.gitdir.rglob("*") if p.is_file()})
        self.assertEqual(objects, sorted(str(p) for p in (self.gitdir / "objects").rglob("*")))
        self.assertFalse((self.gitdir / "index.lock").exists())

    def test_head_moving_with_an_unchanged_index_is_a_failure_for_changed_and_unchanged_results(self):
        orig = git(self.root, "rev-parse", "HEAD")
        new = self.other_commit_same_tree()
        move = f'"$realgit" update-ref refs/heads/main {new}'
        for staged, after in ((True, "ls-tree"), (True, "diff"), (False, "ls-tree")):  # nothing runs `diff` when unchanged
            with self.subTest(changed=staged, after=after):
                git(self.root, "reset", "-q", "--hard", orig)
                (self.base / "shim-done").unlink(missing_ok=True)
                if staged:
                    self.stage("a.txt", LINES.replace("line 10\n", "line ten\n"))
                self.fails(11, path_env=self.shim(after, move))
                self.assertTrue((self.base / "shim-done").exists())

    def test_index_change_during_an_unchanged_result_is_a_failure(self):
        r = self.run_script(path_env=self.shim("ls-tree", '"$realgit" update-index --chmod=+x a.txt'))
        self.assertEqual((r.returncode, r.stdout), (11, ""), r.stderr)

    def test_diff_is_taken_against_the_pinned_head_and_a_stable_head_succeeds(self):
        self.stage("a.txt", LINES.replace("line 10\n", "line ten\n"))
        text = scripts.STAGED_FILE_DIFF
        self.assertRegex(text, r'diff --cached [^\n]*"\$headoid"[^\n]* -- "\$path"|"\$headoid" -- "\$path"')
        self.assertEqual(self.ok(path_env=self.shim("ls-tree", ":"))["CHANGED"], "1")

    def test_script_text_pins_the_safe_options(self):
        text = scripts.STAGED_FILE_DIFF
        for needle in ("--no-ext-diff", "--no-textconv", "--no-renames", "-U3", "GIT_LITERAL_PATHSPECS=1", "--cached"):
            self.assertIn(needle, text)
        self.assertLess(text.index("( " + scripts.STATUS_PREFLIGHT_BODY), text.index("git -c"))


if __name__ == "__main__":
    unittest.main()
