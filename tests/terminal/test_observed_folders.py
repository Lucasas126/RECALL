"""The folder a tool call works in, noted for a task: structured cwd or file path only, never command text."""
from __future__ import annotations

import unittest

from src.terminal.context import RunContext, run_context
from src.terminal.observe import observed_folder
from tests.support.terminal_helpers import FakeSandbox, Responder, make_session
from src.terminal.backends import Result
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
        self.context.observe = lambda backend, folder, kind=None: self.seen.append((backend, folder) if kind is None else (backend, folder, kind))

    def run_as(self, task: bool, call) -> None:
        if task:
            self.context.task = {"id": "0123456789ab", "title": "t", "kind": "ephemeral", "worker": "ephemeral"}
        with run_context(self.context):
            call()

    def test_a_terminal_call_in_a_task_notes_its_cwd_not_its_command(self) -> None:
        self.run_as(True, lambda: self.session.run("terminal", "echo secret-token", "echo secret-token", cwd="~/workspace/proj"))
        self.assertEqual(self.seen, [("box", "proj"), ("box", "proj", "cwd")])  # the call, then its explicit folder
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


class SignalTests(unittest.TestCase):
    def setUp(self) -> None:
        self.sandbox = FakeSandbox({"~/workspace/proj/a.txt": "hello"})
        self.session = make_session(self.sandbox, "off")
        self.seen: list[tuple] = []
        broker = ApprovalBroker()
        responder = Responder(broker)
        self.context = RunContext("u", "a", "kid", broker, responder.emit, responder.cancellation, interactive=True)
        self.context.observe = lambda backend, folder, kind=None: self.seen.append((folder, kind))
        self.context.task = {"id": "0123456789ab", "title": "t", "kind": "ephemeral", "worker": "ephemeral"}

    def signals(self) -> list[tuple]:
        return [item for item in self.seen if item[1]]

    def run_as(self, call) -> None:
        with run_context(self.context):
            call()

    def test_a_successful_write_and_patch_are_edits(self) -> None:
        self.run_as(lambda: terminal_files.sandbox_write(self.session, "proj/b.txt", "x"))
        self.run_as(lambda: terminal_files.sandbox_patch(self.session, "~/workspace/proj/a.txt", "hello", "bye"))
        self.assertEqual(self.signals(), [("proj", "edit"), ("proj", "edit")])

    def test_a_read_is_no_signal(self) -> None:
        self.run_as(lambda: terminal_files.sandbox_read(self.session, "proj/a.txt"))
        self.assertEqual(self.signals(), [])

    def test_a_failed_patch_or_write_is_no_edit(self) -> None:
        self.run_as(lambda: terminal_files.sandbox_patch(self.session, "~/workspace/proj/a.txt", "missing text", "x"))
        self.run_as(lambda: terminal_files.sandbox_patch(self.session, "~/workspace/proj/none.txt", "a", "b"))
        self.sandbox.handler = lambda command, cwd, timeout, stdin: Result(2, "", "no space")
        self.run_as(lambda: terminal_files.sandbox_write(self.session, "proj/c.txt", "x"))
        self.assertEqual(self.signals(), [])

    def test_a_denied_write_is_no_edit(self) -> None:
        session = make_session(self.sandbox, "manual", unattended=True)
        self.run_as(lambda: terminal_files.sandbox_write(session, "proj/c.txt", "x"))
        self.assertEqual(self.seen, [])

    def test_explicit_cwd_and_hint_of_an_executed_command(self) -> None:
        self.sandbox.handler = lambda command, cwd, timeout, stdin: Result(0, "ok\n")
        self.run_as(lambda: self.session.run("terminal", "ls", "ls", cwd="~/workspace/proj"))
        self.run_as(lambda: self.session.run("terminal", "cd other && ls", "cd other && ls"))
        self.assertEqual(self.signals(), [("proj", "cwd"), ("other", "hint")])

    def test_a_call_without_a_folder_is_no_cwd_signal(self) -> None:
        self.sandbox.handler = lambda command, cwd, timeout, stdin: Result(0, "ok\n")
        self.run_as(lambda: self.session.run("terminal", "git status", "git status"))
        self.run_as(lambda: self.session.run("terminal", "git status", "git status", cwd="~/workspace"))
        self.assertEqual(self.signals(), [])

    def test_a_failed_command_keeps_its_cwd_but_not_its_hint(self) -> None:
        self.sandbox.handler = lambda command, cwd, timeout, stdin: Result(1, "", "boom")
        self.run_as(lambda: self.session.run("terminal", "cd other && false", "cd other && false", cwd="~/workspace/proj"))
        self.assertEqual(self.signals(), [("proj", "cwd")])

    def test_a_command_that_could_not_start_signals_nothing(self) -> None:
        self.sandbox.handler = lambda command, cwd, timeout, stdin: Result(None, "", "working directory does not exist")
        self.run_as(lambda: self.session.run("terminal", "cd a && ls", "cd a && ls", cwd="~/workspace/nope"))
        self.assertEqual(self.signals(), [])

    def test_powershell_and_the_command_text_are_not_kept(self) -> None:
        self.run_as(lambda: self.session.run("terminal", "cd a && echo secret-token", "cd a && echo secret-token", shell="powershell"))
        self.assertEqual(self.signals(), [])
        self.assertNotIn("secret", repr(self.seen))

    def test_no_signal_outside_a_task(self) -> None:
        self.context.task = None
        self.run_as(lambda: terminal_files.sandbox_write(self.session, "proj/b.txt", "x"))
        self.assertEqual(self.seen, [])
