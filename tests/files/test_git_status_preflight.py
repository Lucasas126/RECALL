"""Fixed shell preflight that validates the local Git config files before a status call (synthetic folders only)."""
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from src.service import git_project_scripts as scripts

SAFE = "[core]\n\trepositoryformatversion = 0\n\tbare = false\n[user]\n\tname = example\n[branch \"main\"]\n\tremote = origin\n"


@unittest.skipUnless(shutil.which("git"), "git not installed")
class StatusPreflightTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.base = Path(self._tmp.name).resolve()
        self.common = self.base / "repo" / ".git"
        self.common.mkdir(parents=True)
        (self.common / "config").write_text(SAFE)
        self.gitdir = self.common

    def linked(self):
        self.gitdir = self.common / "worktrees" / "wt"
        self.gitdir.mkdir(parents=True)

    def run_script(self, **extra):
        text = scripts.assign(common=str(self.common), gitdir=str(self.gitdir), **extra) + scripts.STATUS_PREFLIGHT
        env = {"PATH": os.environ["PATH"], "HOME": str(self.base)}
        return subprocess.run(["bash", "-c", text], cwd=self.base, env=env, capture_output=True, text=True, timeout=30)

    def assertBlocked(self, result):
        self.assertEqual(result.returncode, 9, result.stderr)
        self.assertEqual(result.stdout, "")

    def test_safe_common_config(self):
        r = self.run_script()
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_safe_linked_with_and_without_worktree_config(self):
        self.linked()
        self.assertEqual(self.run_script().returncode, 0)
        (self.gitdir / "config.worktree").write_text("[core]\n\tbare = false\n")
        self.assertEqual(self.run_script().returncode, 0)

    def test_safe_main_with_config_worktree(self):
        (self.common / "config.worktree").write_text("[user]\n\tname = example\n")
        self.assertEqual(self.run_script().returncode, 0)

    def test_missing_common_config(self):
        (self.common / "config").unlink()
        self.assertBlocked(self.run_script())

    def test_malformed(self):
        for text in ("[core\n\tbare = false\n", "garbage line\n", "[core]\n\tbare = \"unterminated\n"):
            with self.subTest(text=text):
                (self.common / "config").write_text(text)
                self.assertBlocked(self.run_script())

    def test_malformed_config_worktree(self):
        (self.common / "config.worktree").write_text("[core\n")
        self.assertBlocked(self.run_script())
        (self.common / "config.worktree").unlink()
        self.linked()
        (self.gitdir / "config.worktree").write_text("[core\n")
        self.assertBlocked(self.run_script())

    def test_symlinks(self):
        real = self.base / "real-config"
        real.write_text(SAFE)
        (self.common / "config").unlink()
        (self.common / "config").symlink_to(real)
        self.assertBlocked(self.run_script())
        (self.common / "config").unlink()
        (self.common / "config").write_text(SAFE)
        (self.common / "config.worktree").symlink_to(real)
        self.assertBlocked(self.run_script())

    def test_not_a_regular_file(self):
        (self.common / "config").unlink()
        (self.common / "config").mkdir()
        self.assertBlocked(self.run_script())

    def test_oversized(self):
        (self.common / "config").write_text(SAFE + "# " + "x" * 70000 + "\n")
        self.assertBlocked(self.run_script())

    def test_nul_byte(self):
        (self.common / "config").write_bytes(SAFE.encode() + b"[user]\n\tname = a\x00b\n")
        self.assertBlocked(self.run_script())

    def test_dangerous_keys(self):
        cases = [
            "[include]\n\tpath = other\n",
            "[includeIf \"gitdir:/x/\"]\n\tpath = other\n",
            "[INCLUDE]\n\tPath = other\n",
            "[filter \"lfs\"]\n\tclean = cat\n",
            "[filter \"x\"]\n\tsmudge = cat\n\trequired = true\n",
            "[core]\n\tfsmonitor = /bin/true\n",
            "[core]\n\thooksPath = /tmp/h\n",
            "[core]\n\tsshCommand = ssh\n",
            "[diff]\n\texternal = cat\n",
            "[diff \"x\"]\n\ttextconv = cat\n",
        ]
        for text in cases:
            for where in ("config", "config.worktree"):
                with self.subTest(text=text, where=where):
                    (self.common / "config").write_text(SAFE)
                    (self.common / "config.worktree").unlink(missing_ok=True)
                    (self.common / where).write_text(SAFE + text)
                    self.assertBlocked(self.run_script())

    def test_linked_worktree_config_keys(self):
        self.linked()
        (self.gitdir / "config.worktree").write_text("[filter \"x\"]\n\tclean = cat\n")
        self.assertBlocked(self.run_script())

    def test_includes_are_never_followed_or_loaded_implicitly(self):
        # A hostile config in the working folder, global and system level must not be read.
        (self.base / ".gitconfig").write_text("[include]\n\tpath = nowhere\n[core]\n\tfsmonitor = true\n")
        (self.base / "marker").write_text("")
        self.assertEqual(self.run_script().returncode, 0)
        env_text = scripts.STATUS_PREFLIGHT
        self.assertIn("--no-includes", env_text)
        self.assertIn("--file", env_text)
        self.assertIn("GIT_CONFIG_NOSYSTEM=1", env_text)
        self.assertIn("GIT_CONFIG_GLOBAL=/dev/null", env_text)

    def test_hostile_environment_is_ignored(self):
        text = scripts.assign(common=str(self.common), gitdir=str(self.gitdir)) + scripts.STATUS_PREFLIGHT
        env = {"PATH": os.environ["PATH"], "HOME": str(self.base), "GIT_CONFIG_COUNT": "1",
               "GIT_CONFIG_KEY_0": "core.fsmonitor", "GIT_CONFIG_VALUE_0": "x", "GIT_CONFIG_PARAMETERS": "'bad.x=1'"}
        r = subprocess.run(["bash", "-c", text], cwd=self.base, env=env, capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_no_git_exits_10(self):
        text = scripts.assign(common=str(self.common), gitdir=str(self.gitdir)) + scripts.STATUS_PREFLIGHT
        empty = self.base / "empty"
        empty.mkdir()
        r = subprocess.run(["/bin/bash", "-c", text], cwd=self.base, env={"PATH": str(empty)}, capture_output=True, text=True)
        self.assertEqual(r.returncode, 10)


if __name__ == "__main__":
    unittest.main()
