"""Fixed bounded Git status collection script (synthetic repositories only, no Python service yet)."""
import base64
import hashlib
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from src.service import git_project_scripts as scripts

GIT = shutil.which("git")
ENV = {
    "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1", "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
    "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid",
}


def git(cwd, *args):
    return subprocess.run([GIT, *args], cwd=cwd, env={**os.environ, **ENV}, check=True, capture_output=True, text=True).stdout


def decode(stdout: str) -> bytes:
    """The wire contract: `@STATUS 1`, `@BYTES <n>`, `@DATA`, one base64 line, `@END`; anything else is a failure."""
    lines = stdout.split("\n")
    assert lines[0] == "@STATUS 1" and lines[2] == "@DATA" and lines[4] == "@END" and lines[5] == "", lines[:6]
    assert lines[1].startswith("@BYTES ")
    raw = base64.b64decode(lines[3], validate=True)
    assert len(raw) == int(lines[1][7:]), "length mismatch"
    return raw


@unittest.skipUnless(GIT, "git not installed")
class StatusScriptTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.base = Path(self._tmp.name).resolve()
        self.root = self.base / "proj"
        self.root.mkdir()
        git(self.root, "init", "-q", "-b", "main")
        (self.root / "a.txt").write_text("one\ntwo\nthree\nfour\nfive\n")
        (self.root / "b.txt").write_text("keep\n")
        git(self.root, "add", ".")
        git(self.root, "commit", "-q", "-m", "init")
        self.gitdir = self.root / ".git"
        self.common = self.gitdir

    def shim(self, name, body):
        d = self.base / "shims"
        d.mkdir(exist_ok=True)
        f = d / name
        f.write_text("#!/bin/sh\n" + body + "\n")
        f.chmod(0o755)
        return str(d)

    def run_script(self, limit=65536, hostile_env=None, path=None):
        text = scripts.assign(base=str(self.base), root=str(self.root), gitdir=str(self.gitdir), common=str(self.common),
                              limit=limit) + scripts.STATUS
        env = {"PATH": path or os.environ["PATH"], "HOME": str(self.base), **(hostile_env or {})}
        return subprocess.run(["bash", "-c", text], cwd=self.base, env=env, capture_output=True, text=True, timeout=60)

    def index_digest(self):
        return hashlib.sha256((self.gitdir / "index").read_bytes()).hexdigest()

    def test_clean_repository(self):
        r = self.run_script()
        self.assertEqual(r.returncode, 0, r.stderr)
        data = decode(r.stdout)
        self.assertIn(b"# branch.head main\0", data)
        self.assertNotIn(b"\x001 ", data)

    def test_ordinary_changes_rename_untracked(self):
        (self.root / "a.txt").write_text("one\ntwo\nthree\nfour\nfive\nsix\n")  # unstaged modification
        git(self.root, "mv", "b.txt", "c.txt")  # staged rename
        (self.root / "new file.txt").write_text("x\n")  # untracked, space in the name
        r = self.run_script()
        self.assertEqual(r.returncode, 0, r.stderr)
        data = decode(r.stdout)
        records = data.split(b"\0")
        self.assertTrue(any(x.startswith(b"1 .M ") and x.endswith(b" a.txt") for x in records), records)
        self.assertTrue(any(x.startswith(b"2 R. ") and x.endswith(b" c.txt") for x in records), records)
        self.assertIn(b"b.txt", records)  # the rename origin is the following record
        self.assertIn(b"? new file.txt", records)

    def test_index_bytes_unchanged_even_when_stat_data_is_stale(self):
        (self.root / "a.txt").write_text("one\ntwo\nthree\nfour\nfive\n")  # same content, new mtime: git would refresh
        os.utime(self.root / "a.txt", (1, 1))
        before = self.index_digest()
        r = self.run_script()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.index_digest(), before)
        self.assertFalse((self.gitdir / "index.lock").exists())

    def test_clean_filter_marker_is_never_executed(self):
        marker = self.base / "marker"
        (self.root / ".gitattributes").write_text("*.txt filter=probe\n")
        (self.gitdir / "config").write_text((self.gitdir / "config").read_text()
                                            + f"[filter \"probe\"]\n\tclean = touch {marker}\n")
        os.utime(self.root / "a.txt", (1, 1))
        r = self.run_script()
        self.assertEqual(r.returncode, 9, r.stderr)
        self.assertEqual(r.stdout, "")
        self.assertFalse(marker.exists())

    def test_attribute_without_a_configured_filter_runs_nothing(self):
        (self.root / ".gitattributes").write_text("*.txt filter=probe\n")
        r = self.run_script()
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_hostile_environment_and_unsafe_config_are_blocked(self):
        marker = self.base / "marker"
        r = self.run_script(hostile_env={"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "core.fsmonitor",
                                         "GIT_CONFIG_VALUE_0": f"touch {marker}"})
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse(marker.exists())
        (self.gitdir / "config").write_text((self.gitdir / "config").read_text() + f"[core]\n\tfsmonitor = touch {marker}\n")
        r = self.run_script()
        self.assertEqual(r.returncode, 9)
        self.assertFalse(marker.exists())

    def test_hooks_are_not_run(self):
        marker = self.base / "hook-ran"
        hook = self.gitdir / "hooks" / "post-index-change"
        hook.parent.mkdir(exist_ok=True)
        hook.write_text(f"#!/bin/sh\ntouch {marker}\n")
        hook.chmod(0o755)
        os.utime(self.root / "a.txt", (1, 1))
        self.assertEqual(self.run_script().returncode, 0)
        self.assertFalse(marker.exists())

    def test_submodule_entries_are_not_traversed(self):
        sub = self.base / "sub"
        sub.mkdir()
        git(sub, "init", "-q", "-b", "main")
        (sub / "f").write_text("x")
        git(sub, "add", ".")
        git(sub, "commit", "-q", "-m", "s")
        git(self.root, "-c", "protocol.file.allow=always", "submodule", "add", "-q", str(sub), "mod")
        git(self.root, "commit", "-q", "-m", "sub")
        (self.root / "mod" / "f").write_text("changed")
        r = self.run_script()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn(b" S.M", decode(r.stdout).replace(b"\0", b"\n").split(b"\n")[0])
        self.assertNotIn(b"mod", b"".join(x for x in decode(r.stdout).split(b"\0") if x.startswith((b"1 ", b"2 "))))

    def test_partial_clone_is_refused(self):
        cfg = self.gitdir / "config"
        cfg.write_text(cfg.read_text() + "[extensions]\n\tpartialclone = origin\n[remote \"origin\"]\n\tpromisor = true\n")
        r = self.run_script()
        self.assertEqual(r.returncode, 13, r.stderr)
        self.assertEqual(r.stdout, "")

    def test_partial_clone_keys_in_every_config_worktree_file(self):
        bad = "[extensions]\n\tpartialclone = origin\n"
        (self.common / "config.worktree").write_text(bad)
        self.assertEqual(self.run_script().returncode, 13)
        (self.common / "config.worktree").unlink()
        wt = self.base / "wt"
        git(self.root, "worktree", "add", "-q", "-b", "side", str(wt))
        self.root, self.gitdir = wt, self.common / "worktrees" / "wt"
        self.assertEqual(self.run_script().returncode, 0)
        (self.gitdir / "config.worktree").write_text("[remote \"origin\"]\n\tpromisor = true\n")
        r = self.run_script()
        self.assertEqual((r.returncode, r.stdout), (13, ""))

    def test_pipeline_failures_are_errors_with_empty_stdout(self):
        real = os.environ["PATH"]
        for name, body in (
            ("head", "cat >/dev/null; exit 1"),  # reader dies: output never stored
            ("head", "cat; exit 1"),              # data passes but the status says failure
            ("base64", "echo QUJD; exit 1"),      # encoder prints something then fails
            ("base64", "exit 0"),                 # encoder silently prints nothing
            ("wc", "echo 0"),                     # size lies
        ):
            with self.subTest(name=name, body=body):
                (self.root / "u.txt").write_text("x")
                r = self.run_script(path=self.shim(name, body) + ":" + real)
                self.assertNotEqual(r.returncode, 0)
                self.assertEqual(r.stdout, "")
                (self.base / "shims" / name).unlink()

    def test_overflow_is_an_error_never_a_truncated_success(self):
        for i in range(60):
            (self.root / f"untracked-{i:03d}.txt").write_text("x")
        r = self.run_script(limit=200)
        self.assertEqual(r.returncode, 12, r.stderr)
        self.assertEqual(r.stdout, "")
        self.assertEqual(self.run_script(limit=65536).returncode, 0)

    def test_git_failure_is_an_error(self):
        (self.gitdir / "index").write_bytes(b"not an index")
        r = self.run_script()
        self.assertEqual(r.returncode, 11, r.stderr)
        self.assertEqual(r.stdout, "")

    def test_binary_safe_names(self):
        (self.root / "nl\nname.txt").write_text("x")
        (self.root / "caf\u00e9.txt").write_text("x")
        data = decode(self.run_script().stdout)
        self.assertIn(b"? nl\nname.txt", data.split(b"\0"))
        self.assertIn("? caf\u00e9.txt".encode(), data.split(b"\0"))

    def test_linked_worktree(self):
        wt = self.base / "wt"
        git(self.root, "worktree", "add", "-q", "-b", "side", str(wt))
        (wt / "only-here.txt").write_text("x")
        self.root, self.gitdir = wt, self.common / "worktrees" / "wt"
        r = self.run_script()
        self.assertEqual(r.returncode, 0, r.stderr)
        data = decode(r.stdout)
        self.assertIn(b"# branch.head side\0", data)
        self.assertIn(b"? only-here.txt", data.split(b"\0"))

    def test_preflight_is_a_required_subshell_before_git(self):
        self.assertIn("STATUS_PREFLIGHT_BODY", dir(scripts))
        self.assertLess(scripts.STATUS.index(scripts.STATUS_PREFLIGHT_BODY), scripts.STATUS.index("status --porcelain=v2"))


if __name__ == "__main__":
    unittest.main()
