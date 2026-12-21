"""Base64 transport of bash commands over ssh: a layer that rewrites quotes (WSL2, Windows OpenSSH) cannot damage it.

The layer is simulated by refusing every character outside the set measured to survive it. The decoded part runs in a
real bash. Not verified on a real Windows machine."""

from __future__ import annotations

import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

from pydantic import ValidationError

from src.terminal.backends import Result, SshBackend, encoded_remote_command, encoded_shell, is_plain
from src.terminal.files import _write_script
from tests.support.terminal_helpers import FakeBackend, Responder, make_session, ssh_config

SAFE = re.compile(r"^[A-Za-z0-9 |;&>/=+.-]*$")
HARD = 'echo "a (b) \'c\' $HOME" && (echo sub) && echo $(echo x) `echo bt` | cat'


def run_remote(line: str, stdin: bytes = b"", cwd: str | None = None) -> subprocess.CompletedProcess:
    """What the remote end does with the line, after checking that no mangled character is in it."""
    assert SAFE.match(line), line
    return subprocess.run(["/bin/bash", "-c", line], input=stdin, capture_output=True, cwd=cwd,
                          env={"PATH": os.environ["PATH"], "HOME": "/tmp"})


class Detection(unittest.TestCase):
    def test_plain_and_not_plain(self):
        for command in ("ls -la /tmp", "cat a.txt | wc -l && echo ok", "make -j4 > out.log; echo done"):
            self.assertTrue(is_plain(command), command)
        for command in ("echo 'x'", 'echo "x"', "echo $HOME", "ls (x)", "echo `x`", "a\nb", "echo a\\ b"):
            self.assertFalse(is_plain(command), command)

    def test_mode_selection(self):
        auto, always, never = (SshBackend("b", ssh_config(encode_commands=m), ssh_binary="ssh") for m in ("auto", "always", "never"))
        self.assertEqual(auto.wire_command("ls /tmp", "~"), 'bash -lc \'cd "$HOME" && ls /tmp\'')
        self.assertTrue(SAFE.match(auto.wire_command("echo (x)", "~")))
        self.assertTrue(SAFE.match(always.wire_command("ls", "~")))
        self.assertIn("bash -lc", never.wire_command("echo (x)", "~"))
        self.assertEqual(ssh_config().encode_commands, "auto")
        with self.assertRaises(ValidationError):
            ssh_config(encode_commands="sometimes")

    def test_odd_working_directory_is_encoded(self):
        backend = SshBackend("b", ssh_config(), ssh_binary="ssh")
        self.assertTrue(SAFE.match(backend.wire_command("ls", "/home/it's")))


class Transport(unittest.TestCase):
    def test_wrapper_survives_the_layer_and_the_command_is_intact(self):
        with tempfile.TemporaryDirectory() as tmp:
            line = encoded_remote_command(HARD, tmp)
            done = run_remote(line)
            self.assertEqual(done.stdout.decode().split("\n")[:4], ["a (b) 'c' /tmp", "sub", "x bt", ""])
            self.assertEqual(done.returncode, 0, done.stderr)

    def test_exit_code_and_stderr_are_kept_and_the_file_is_removed(self):
        before = set(Path("/tmp").glob("recall-cmd-*"))
        done = run_remote(encoded_shell("echo oops >&2; exit 7", wrapper="bash"))
        self.assertEqual(done.returncode, 7)
        self.assertEqual(done.stderr.decode().strip(), "oops")
        self.assertEqual(set(Path("/tmp").glob("recall-cmd-*")), before)

    def test_stdin_reaches_the_command(self):
        done = run_remote(encoded_shell("IFS= read -r line; echo \"got ($line)\"", wrapper="bash"), b"hello\n")
        self.assertEqual(done.stdout.decode(), "got (hello)\n")

    def test_file_tool_script_keeps_its_stdin_contract(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "a b" / "(x).txt"
            done = run_remote(encoded_shell(_write_script(str(target)), wrapper="bash"), b"line 1\nline 2\n")
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertEqual(target.read_bytes(), b"line 1\nline 2\n")


class Processes(unittest.TestCase):
    def test_process_argv_encoded_keeps_the_pid_file_and_exit_code(self):
        backend = SshBackend("b", ssh_config(), ssh_binary="ssh")
        argv = backend.process_argv("echo 'a (b)'; exit 3", "~", "ptest1")
        line = argv[-1]
        self.assertTrue(SAFE.match(line), line)
        self.assertIn("setsid -w bash /tmp/recall-cmd-", line)
        self.assertEqual(argv[:-1], backend.argv("true", "~")[:-1])
        if not subprocess.run(["which", "setsid"], capture_output=True).returncode:
            done = run_remote(line, cwd="/tmp")
            self.assertEqual(done.returncode, 3, done.stderr)
            self.assertEqual(done.stdout.decode(), "a (b)\n")
            self.assertFalse(Path(SshBackend.pid_file("ptest1")).exists())

    def test_plain_process_argv_unchanged(self):
        argv = SshBackend("b", ssh_config(), ssh_binary="ssh").process_argv("make", "~/x", "pabc")
        self.assertTrue(argv[-1].startswith("setsid -w bash -c "))


class ApprovalsSeeTheCommand(unittest.TestCase):
    def test_ssh_argv_has_base64_but_session_audit_and_backend_call_have_the_command(self):
        backend = FakeBackend()
        session = make_session(backend, "off")
        command = "echo \"a (b)\" 'c' $HOME"
        session.run("terminal", command, command)
        self.assertEqual(backend.calls[0].command, command)  # SshBackend encodes only inside argv()
        wire = SshBackend("b", ssh_config(), ssh_binary="ssh").argv(command, "~")[-1]
        self.assertNotIn("(b)", wire)


if __name__ == "__main__":
    unittest.main()
