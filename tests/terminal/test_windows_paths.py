"""File tools with Windows-style and WSL-style paths: the real shell snippets run in bash against a temporary tree.

Not verified on a real Windows machine: the `wslpath` / `cygpath` programs are replaced by small fakes."""

from __future__ import annotations

import os
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

from src.terminal.files import NOT_WINDOWS, _write_script, is_windows_path, shell_path

BASH = "/bin/bash" if os.path.exists("/bin/bash") else "bash"


def run(script: str, stdin: bytes = b"", cwd: str | None = None, path_prefix: str = "") -> subprocess.CompletedProcess:
    env = {"PATH": (path_prefix + ":" if path_prefix else "") + os.environ["PATH"], "HOME": cwd or "/tmp"}
    return subprocess.run([BASH, "-c", script], input=stdin, capture_output=True, cwd=cwd, env=env)


class WindowsPathDetection(unittest.TestCase):
    def test_drive_paths(self):
        for path in ("C:\\Users\\x\\f.txt", "G:/data/f.txt", "c:\\", "D:"):
            self.assertTrue(is_windows_path(path), path)
        for path in ("/mnt/c/Users/x", "~/f", "rel/C:/x", "CC:\\x", "/f.txt", "a:b"):
            self.assertFalse(is_windows_path(path), path)


class WriteScript(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        for path in self.root.rglob("*"):
            if path.is_dir():
                path.chmod(0o755)
        self.tmp.cleanup()

    def test_new_file_in_new_directory_leaves_no_temp_file(self):
        target = self.root / "a b" / "(x)" / "f.txt"
        done = run(_write_script(str(target)), b"hello")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(target.read_bytes(), b"hello")
        self.assertEqual([p.name for p in target.parent.iterdir()], ["f.txt"])

    def test_file_in_a_directory_that_refuses_new_files_is_written_in_place(self):
        if os.geteuid() == 0:
            self.skipTest("root ignores directory permissions")
        target = self.root / "f.txt"
        target.write_text("old")
        self.root.chmod(0o555)  # the directory cannot take the temporary file (as `/` or a foreign mount)
        done = run(_write_script(str(target)), b"new")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(target.read_text(), "new")

    def test_new_file_in_a_directory_without_permission_says_why(self):
        if os.geteuid() == 0:
            self.skipTest("root ignores directory permissions")
        self.root.chmod(0o555)
        done = run(_write_script(str(self.root / "f.txt")), b"x")
        self.assertEqual(done.returncode, 2)
        self.assertIn("cannot create a temporary file", done.stderr.decode())

    def test_existing_mode_is_kept(self):
        target = self.root / "run.sh"
        target.write_text("old")
        target.chmod(0o750)
        self.assertEqual(run(_write_script(str(target)), b"new").returncode, 0)
        self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o750)

    def test_windows_path_without_a_translator_is_refused_not_written_as_a_relative_name(self):
        done = run(_write_script("C:\\Users\\x\\f.txt"), b"x", cwd=str(self.root))
        self.assertEqual(done.returncode, NOT_WINDOWS)
        self.assertIn("Windows path", done.stderr.decode())
        self.assertEqual(list(self.root.iterdir()), [])

    def test_windows_path_is_translated_with_wslpath(self):
        bin_dir = self.root / "bin"
        bin_dir.mkdir()
        mount = self.root / "mnt" / "c"
        fake = bin_dir / "wslpath"
        fake.write_text(f'#!/bin/sh\n[ "$1" = -u ] && shift; [ "$1" = -- ] && shift\nprintf %s "{mount}/Users/x/f.txt"\n')
        fake.chmod(0o755)
        done = run(_write_script("C:\\Users\\x\\f.txt"), b"data", cwd=str(self.root), path_prefix=str(bin_dir))
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual((mount / "Users" / "x" / "f.txt").read_bytes(), b"data")

    def test_shell_path_of_other_paths_is_unchanged(self):
        self.assertEqual(shell_path("~/a b"), '"$HOME"/\'a b\'')
        self.assertEqual(shell_path("/mnt/c/Users/x y"), "'/mnt/c/Users/x y'")


if __name__ == "__main__":
    unittest.main()
