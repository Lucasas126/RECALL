"""Base64 transport of bash commands over ssh: a layer that rewrites quotes (WSL2, Windows OpenSSH) cannot damage it.

The layer is simulated by refusing every character outside the set measured to survive it. The decoded part runs in a
real bash. Not verified on a real Windows machine."""

from __future__ import annotations

import os
import re
import shlex
import subprocess
import tempfile
import unittest
from pathlib import Path

from pydantic import ValidationError

from src.terminal.backends import EXIT_SUFFIX, Result, SshBackend, encoded_remote_command, encoded_shell, is_plain, with_exit_code
from src.terminal.files import _write_script
from tests.support.terminal_helpers import FakeBackend, Responder, make_session, ssh_config

SAFE = re.compile(r"^[A-Za-z0-9 |&>/=+.-]*$")
HARD = 'echo "a (b) \'c\' $HOME" && (echo sub) && echo $(echo x) `echo bt` | cat'


def inner(line: str) -> str:
    """The part of a wire line inside `bash -lc '...'` (the RECALL suffix removed), which must hold only safe characters."""
    assert line.endswith(EXIT_SUFFIX), line
    body = line[: -len(EXIT_SUFFIX)]
    assert body.startswith("bash -lc '") and body.endswith("'"), body
    text = body[len("bash -lc '"):-1]
    assert SAFE.match(text), text
    return text


def split_statements(line: str) -> list[str]:
    """Split on `;` outside single quotes (what PowerShell does before it runs anything)."""
    out, cur, quoted = [], "", False
    for char in line:
        if char == "'":
            quoted = not quoted
        if char == ";" and not quoted:
            out.append(cur.strip())
            cur = ""
        else:
            cur += char
    return [*out, cur.strip()] if cur.strip() else out


def run_remote(line: str, stdin: bytes = b"", cwd: str | None = None, shell: str = "ps51") -> subprocess.CompletedProcess:
    """A remote default shell, then bash. `ps51` imitates Windows PowerShell 5.1 as measured on a real machine: `&&` outside
    quotes is a parse error (exit 1), `;` separates statements, a single-quoted text is ONE argument, a native program's
    exit code is only known through `$LASTEXITCODE` (the shell itself returns 1 for a failed program), and `exit
    $LASTEXITCODE` returns it. `bash` runs the line as a bash default shell would."""
    env = {"PATH": os.environ["PATH"], "HOME": "/tmp"}
    if shell == "bash":
        return subprocess.run(["/bin/bash", "-c", line], input=stdin, capture_output=True, cwd=cwd, env=env)
    last, out, err, stdin_left = 0, b"", b"", stdin
    for statement in split_statements(line):
        outside = re.sub(r"'[^']*'", "", statement)
        if "&&" in outside:
            return subprocess.CompletedProcess([], 1, out, err + b"The token '&&' is not a valid statement separator\n")
        if statement == "exit $LASTEXITCODE":
            return subprocess.CompletedProcess([], last, out, err)
        argv = shlex.split(statement)  # single quotes: one argument; bash is the native program
        done = subprocess.run(argv, input=stdin_left, capture_output=True, cwd=cwd, env=env)
        stdin_left = b""
        out, err, last = out + done.stdout, err + done.stderr, done.returncode
    return subprocess.CompletedProcess([], 1 if last else 0, out, err)  # no `exit $LASTEXITCODE`: a failure is just 1


class Detection(unittest.TestCase):
    def test_plain_and_not_plain(self):
        for command in ("ls -la /tmp", "cat a.txt | wc -l && echo ok", "make -j4 > out.log; echo done"):
            self.assertTrue(is_plain(command), command)
        for command in ("echo 'x'", 'echo "x"', "echo $HOME", "ls (x)", "echo `x`", "a\nb", "echo a\\ b"):
            self.assertFalse(is_plain(command), command)

    def test_mode_selection(self):
        auto, always, never = (SshBackend("b", ssh_config(encode_commands=m), ssh_binary="ssh") for m in ("auto", "always", "never"))
        self.assertEqual(auto.wire_command("ls /tmp", "~"), 'bash -lc \'cd "$HOME" && ls /tmp\'' + EXIT_SUFFIX)
        inner(auto.wire_command("echo (x)", "~"))
        inner(always.wire_command("ls", "~"))
        self.assertIn("bash -lc", never.wire_command("echo (x)", "~"))
        self.assertEqual(ssh_config().encode_commands, "auto")
        with self.assertRaises(ValidationError):
            ssh_config(encode_commands="sometimes")

    def test_odd_working_directory_is_encoded(self):
        backend = SshBackend("b", ssh_config(), ssh_binary="ssh")
        inner(backend.wire_command("ls", "/home/it's"))


SHELLS = ("ps51", "bash")


class Transport(unittest.TestCase):
    def test_wrapper_survives_the_layer_and_the_command_is_intact(self):
        for shell in SHELLS:
            with self.subTest(shell=shell), tempfile.TemporaryDirectory() as tmp:
                line = with_exit_code(encoded_remote_command(HARD, tmp))
                inner(line)
                done = run_remote(line, shell=shell)
                self.assertEqual(done.stdout.decode().split("\n")[:4], ["a (b) 'c' /tmp", "sub", "x bt", ""])
                self.assertEqual(done.returncode, 0, done.stderr)

    def test_the_simulated_powershell_rejects_a_bare_and_and_loses_codes_without_the_suffix(self):
        self.assertEqual(run_remote("echo a && echo b").returncode, 1)
        self.assertEqual(run_remote("bash -lc 'exit 4'").returncode, 1)
        self.assertEqual(run_remote("bash -lc 'exit 4'; exit $LASTEXITCODE").returncode, 4)

    def test_exit_code_and_stderr_are_kept_and_the_file_is_removed(self):
        for shell in SHELLS:
            with self.subTest(shell=shell):
                before = set(Path("/tmp").glob("recall-cmd-*"))
                done = run_remote(with_exit_code(encoded_shell("echo oops >&2; exit 7", wrapper="bash")), shell=shell)
                self.assertEqual(done.returncode, 7)
                self.assertEqual(done.stderr.decode().strip(), "oops")
                self.assertEqual(set(Path("/tmp").glob("recall-cmd-*")), before)

    def test_stdin_reaches_the_command(self):
        for shell in SHELLS:
            with self.subTest(shell=shell):
                line = with_exit_code(encoded_shell("IFS= read -r line; echo \"got ($line)\"", wrapper="bash"))
                done = run_remote(line, b"hello\n", shell=shell)
                self.assertEqual(done.stdout.decode(), "got (hello)\n")

    def test_file_tool_script_keeps_its_stdin_contract(self):
        for shell in SHELLS:
            with self.subTest(shell=shell), tempfile.TemporaryDirectory() as tmp:
                target = Path(tmp) / "a b" / "(x).txt"
                done = run_remote(with_exit_code(encoded_shell(_write_script(str(target)), wrapper="bash")),
                                  b"line 1\nline 2\n", shell=shell)
                self.assertEqual(done.returncode, 0, done.stderr)
                self.assertEqual(target.read_bytes(), b"line 1\nline 2\n")


class ExitCodes(unittest.TestCase):
    """Real bash end to end through `SshBackend.wire_command`: success, failure and a failing last command."""

    def test_codes_pass_through_for_plain_and_encoded_commands(self):
        backend = SshBackend("b", ssh_config(), ssh_binary="ssh")
        cases = (("true", 0), ("false", 1), ("exit 4", 4), ("echo 'x (y)'; exit 3", 3), ("ls /nonexistent-dir-x", 2),
                 ("(exit 5)", 5), ("echo \"$HOME\" > /dev/null", 0))
        for command, code in cases:
            for shell in SHELLS:
                with self.subTest(command=command, shell=shell):
                    done = run_remote(backend.wire_command(command, "/tmp"), shell=shell)
                    self.assertEqual(done.returncode, code, done.stderr)

    def test_the_suffix_is_never_judged_as_part_of_the_user_command(self):
        self.assertTrue(is_plain("ls /tmp"))
        self.assertTrue(SshBackend("b", ssh_config(), ssh_binary="ssh").wire_command("ls /tmp", "~").endswith(EXIT_SUFFIX))
        self.assertFalse(is_plain("ls /tmp" + EXIT_SUFFIX))


class Processes(unittest.TestCase):
    def test_process_argv_encoded_keeps_the_pid_file_and_exit_code(self):
        backend = SshBackend("b", ssh_config(), ssh_binary="ssh")
        argv = backend.process_argv("echo 'a (b)'; exit 3", "~", "ptest1")
        line = argv[-1]
        inner(line)
        self.assertIn("setsid -w bash /tmp/recall-cmd-", line)
        self.assertEqual(argv[:-1], backend.argv("true", "~")[:-1])
        if not subprocess.run(["which", "setsid"], capture_output=True).returncode:
            for shell in SHELLS:
                with self.subTest(shell=shell):
                    done = run_remote(line, cwd="/tmp", shell=shell)
                    self.assertEqual(done.returncode, 3, done.stderr)
                    self.assertEqual(done.stdout.decode(), "a (b)\n")
                    self.assertFalse(Path(SshBackend.pid_file("ptest1")).exists())

    def test_plain_process_argv_keeps_setsid_and_pid_file_and_gets_the_suffix(self):
        argv = SshBackend("b", ssh_config(), ssh_binary="ssh").process_argv("make", "~/x", "pabc")
        self.assertTrue(argv[-1].startswith("setsid -w bash -c "))
        self.assertTrue(argv[-1].endswith(EXIT_SUFFIX))
        self.assertIn("/tmp/recall-proc-pabc.pid", argv[-1])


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
