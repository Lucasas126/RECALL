"""The literal folder hint of a Bash command and the SSH rule for a relative working folder (no evaluation, nothing kept)."""
from __future__ import annotations

import unittest

from src.terminal.observe import command_hint, hint_folder, observed_folder, is_explicit_cwd


class CommandHintTests(unittest.TestCase):
    def test_literal_leading_cd_and_git_c_count(self) -> None:
        self.assertEqual(command_hint("cd proj && git status"), "proj")
        self.assertEqual(command_hint("cd proj"), "proj")
        self.assertEqual(command_hint("git -C proj log -1"), "proj")
        self.assertEqual(command_hint("cd 'my dir' && ls"), "my dir")
        self.assertEqual(command_hint("cd a && git -C a status"), "a")

    def test_ambiguous_or_dynamic_commands_give_nothing(self) -> None:
        for command in (
            "git status", "ls", "cd a && cd b && ls", "cd a; ls", "cd a || ls", "cd $X && ls", "cd `pwd` && ls", "cd a* && ls",
            "git -C a status && git -C b log", "cd a && git -C b log", "git --git-dir=x -C a st", "GIT_DIR=x git -C a st",
            "eval cd a", "cd a && eval ls", "cd a && bash -c 'cd b'", "cd a && ls > /etc/x", "cd a && ls >> ~/x",
            "cd a && ls > ../x", "cd a\nls", "pushd a && ls", "cd -", "cd", "(cd a && ls)", "cd a && ssh host ls",
        ):
            self.assertIsNone(command_hint(command), command)

    def test_redirect_inside_the_folder_is_fine(self) -> None:
        self.assertEqual(command_hint("cd a && echo hi > out.txt"), "a")

    def test_a_huge_command_gives_nothing(self) -> None:
        self.assertIsNone(command_hint("cd a && " + "x" * 3000))


class HintFolderTests(unittest.TestCase):
    def test_relative_hint_hangs_from_the_start_folder(self) -> None:
        self.assertEqual(hint_folder("~/workspace", None, "cd proj && ls"), "proj")
        self.assertEqual(hint_folder("~/workspace", "~/workspace/sub", "cd proj && ls"), "sub/proj")
        self.assertEqual(hint_folder("~/workspace", "sub", "cd proj && ls"), "sub/proj")

    def test_absolute_hint_inside_the_workdir_only(self) -> None:
        self.assertEqual(hint_folder("/srv/w", None, "cd /srv/w/p && ls"), "p")
        self.assertIsNone(hint_folder("/srv/w", None, "cd /tmp && ls"))
        self.assertIsNone(hint_folder("/srv/w", None, "cd ../x && ls"))

    def test_ssh_relative_start_folder_is_not_comparable(self) -> None:
        self.assertIsNone(hint_folder("~/workspace", "sub", "cd proj && ls", ssh=True))
        self.assertEqual(hint_folder("~/workspace", None, "cd proj && ls", ssh=True), "proj")
        self.assertIsNone(observed_folder("~/workspace", "terminal", "sub", "", ssh=True))
        self.assertIsNone(observed_folder("~/workspace", "process_start", "sub", "", ssh=True))
        self.assertEqual(observed_folder("~/workspace", "terminal", "sub", "", ssh=False), "sub")
        self.assertEqual(observed_folder("~/workspace", "sandbox_read", None, "~/workspace/sub/a", ssh=True), "sub")
        self.assertEqual(observed_folder("~/workspace", "terminal", "~/workspace/sub", "", ssh=True), "sub")

    def test_explicit_cwd(self) -> None:
        self.assertFalse(is_explicit_cwd(None))
        self.assertFalse(is_explicit_cwd("~/workspace"))
        self.assertTrue(is_explicit_cwd("proj"))


if __name__ == "__main__":
    unittest.main()
