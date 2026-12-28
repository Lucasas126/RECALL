"""The folder a tool call works in, noted for a task: structured cwd or file path only, never command text."""
from __future__ import annotations

import unittest

from src.terminal.context import RunContext, run_context
from src.terminal.observe import observed_folder
from tests.support.terminal_helpers import FakeSandbox, Responder, make_session
from src.terminal.approvals import ApprovalBroker
from src.terminal import files as terminal_files


class FolderTests(unittest.TestCase):
    def test_terminal_cwd_relative_to_the_workdir(self) -> None:
        self.assertEqual(observed_folder("~/workspace", "terminal", None, ""), "")
        self.assertEqual(observed_folder("~/workspace", "terminal", "~/workspace", ""), "")
        self.assertEqual(observed_folder("~/workspace", "terminal", "~/workspace/proj/sub", ""), "proj/sub")
        self.assertEqual(observed_folder("~/workspace", "terminal", "proj", ""), "proj")
        self.assertEqual(observed_folder("/srv/w", "process_start", "/srv/w/proj", ""), "proj")

    def test_file_tools_use_the_folder_of_the_path(self) -> None:
        self.assertEqual(observed_folder("~/workspace", "sandbox_read", None, "~/workspace/proj/a.txt"), "proj")
        self.assertEqual(observed_folder("~/workspace", "sandbox_write", None, "~/workspace/a.txt"), "")
        self.assertEqual(observed_folder("/srv/w", "sandbox_patch", None, "/srv/w/p/q/a.py"), "p/q")

    def test_outside_the_working_folder_is_ignored(self) -> None:
        self.assertIsNone(observed_folder("~/workspace", "terminal", "/etc", ""))
        self.assertIsNone(observed_folder("~/workspace", "terminal", "~/other", ""))
        self.assertIsNone(observed_folder("~/workspace", "terminal", "~/workspace/../x", ""))
        self.assertIsNone(observed_folder("/srv/w", "sandbox_read", None, "/srv/x/a.txt"))
        self.assertIsNone(observed_folder("/srv/w", "sandbox_read", None, "~/a.txt"))
        self.assertIsNone(observed_folder("/srv/w", "terminal", "/srv/wide", ""))

    def test_root_workdir(self) -> None:
        self.assertEqual(observed_folder("/", "sandbox_read", None, "/a/b.txt"), "a")


class SessionHookTests(unittest.TestCase):
    def setUp(self) -> None:
        self.sandbox = FakeSandbox({"~/workspace/proj/a.txt": "hello"})
        self.session = make_session(self.sandbox, "off")
        self.seen: list[tuple[str, str]] = []
        broker = ApprovalBroker()
        responder = Responder(broker)
        self.context = RunContext("u", "a", "kid", broker, responder.emit, responder.cancellation, interactive=True)
        self.context.observe = lambda backend, folder: self.seen.append((backend, folder))

    def run_as(self, task: bool, call) -> None:
        if task:
            self.context.task = {"id": "0123456789ab", "title": "t", "kind": "ephemeral", "worker": "ephemeral"}
        with run_context(self.context):
            call()

    def test_a_terminal_call_in_a_task_notes_its_cwd_not_its_command(self) -> None:
        self.run_as(True, lambda: self.session.run("terminal", "echo secret-token", "echo secret-token", cwd="~/workspace/proj"))
        self.assertEqual(self.seen, [("box", "proj")])
        self.assertNotIn("secret", repr(self.seen))

    def test_the_default_folder_is_the_workdir(self) -> None:
        self.run_as(True, lambda: self.session.run("terminal", "ls", "ls"))
        self.assertEqual(self.seen, [("box", "")])

    def test_a_file_tool_notes_the_folder_of_its_path(self) -> None:
        self.run_as(True, lambda: terminal_files.sandbox_read(self.session, "proj/a.txt"))
        self.assertEqual(self.seen, [("box", "proj")])

    def test_a_chat_run_that_is_not_a_task_notes_nothing(self) -> None:
        self.run_as(False, lambda: self.session.run("terminal", "ls", "ls", cwd="~/workspace/proj"))
        self.assertEqual(self.seen, [])

    def test_a_denied_call_notes_nothing(self) -> None:
        session = make_session(self.sandbox, "manual", unattended=True)
        self.run_as(True, lambda: session.run("terminal", "ls", "ls", cwd="~/workspace/proj"))
        self.assertEqual(self.seen, [])

    def test_outside_the_working_folder_notes_nothing(self) -> None:
        self.run_as(True, lambda: self.session.run("terminal", "ls", "ls", cwd="/tmp"))
        self.assertEqual(self.seen, [])


if __name__ == "__main__":
    unittest.main()
