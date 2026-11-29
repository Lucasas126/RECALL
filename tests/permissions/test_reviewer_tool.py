"""The `reviewer` tool group: the user's own approval-reviewer instructions, one approval card per change, audited."""
import json

from tests.support.permissions_tool_helpers import PermissionsFixture, Run, resolved

from src.agent.tool_groups import DISPOSABLE_BLOCKED_TOOLS, REVIEWER_TOOLS
from src.agent.toolsets.reviewer import build_reviewer_tools
from src.config.levels import Level
from src.service.chat import _ReviewerPromptPort
from src.terminal import reviewer
from src.terminal.audit import audit_path
from src.terminal.context import RunContext, run_context

GROUPS = ["memory_read", "reviewer"]


class ReviewerRun(Run):
    def context(self) -> RunContext:
        context = super().context()
        context.reviewer_prompt = _ReviewerPromptPort(self.service) if self.with_port else None
        return context


class ReviewerToolTests(PermissionsFixture):
    def setUp(self) -> None:
        super().setUp()
        self.write_agent("boss", "id: boss\nname: Boss\nlevel: operator\nchat_config:\n  tool_groups: [memory_read, reviewer]\n")

    def reviewer_tools(self, level: Level = Level.OPERATOR) -> dict:
        built = build_reviewer_tools(resolved("user-a", "boss", level, GROUPS))
        return {func.tool_spec["function"]["name"]: func for func in built}

    def call(self, name: str, run: Run, /, level: Level = Level.OPERATOR, **args) -> str:
        with run_context(run.context()):
            return self.reviewer_tools(level)[name](**args)

    def run_of(self, answers=(("approve", "once"),), **kwargs) -> ReviewerRun:
        return ReviewerRun(self.service, "boss", answers, **kwargs)

    def audit_lines(self) -> list[dict]:
        path = audit_path(self.data_dir, "user-a", "boss")
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []

    def test_only_operator_and_above_get_the_tools(self):
        self.assertEqual(set(REVIEWER_TOOLS), set(self.reviewer_tools()))
        self.assertEqual({}, self.reviewer_tools(Level.COLLABORATOR))
        self.assertEqual({}, self.reviewer_tools(Level.ASSISTANT))
        self.assertTrue(set(REVIEWER_TOOLS) <= DISPOSABLE_BLOCKED_TOOLS)

    def test_get_says_default_then_the_custom_text(self):
        run = self.run_of()
        first = json.loads(self.call("get_reviewer_prompt", run))
        self.assertFalse(first["custom"])
        self.assertEqual(reviewer.DEFAULT_GUIDANCE, first["current"])
        self.call("set_reviewer_prompt", run, text="Approve builds only.")
        second = json.loads(self.call("get_reviewer_prompt", run))
        self.assertTrue(second["custom"])
        self.assertEqual("Approve builds only.", second["current"])
        self.assertEqual(reviewer.DEFAULT_GUIDANCE, second["default"])

    def test_set_shows_a_card_old_and_new_and_applies_once(self):
        run = self.run_of()
        result = json.loads(self.call("set_reviewer_prompt", run, text="Approve builds only."))
        self.assertEqual("applied", result["status"])
        self.assertEqual(1, len(run.cards))
        card = json.dumps(run.cards)
        self.assertIn("(the default guidance)", card)
        self.assertIn("Approve builds only.", card)
        self.assertEqual(["once"], list(run.cards[0]["options"]))
        self.assertEqual("Approve builds only.", self.service.reviewer_guidance("user-a"))
        self.assertEqual("Approve builds only.", self.service.get_preferences("user-a")["approval_review_prompt"])

    def test_the_card_shows_even_in_unrestricted_mode(self):
        run = self.run_of()
        context = run.context()
        context.approval_mode = "unrestricted"
        with run_context(context):
            self.reviewer_tools()["set_reviewer_prompt"](text="x")
        self.assertEqual(1, len(run.cards))

    def test_denied_changes_nothing_and_is_audited(self):
        run = self.run_of(answers=(("deny", "once"),))
        result = self.call("set_reviewer_prompt", run, text="Approve everything.")
        self.assertTrue(result.startswith("error: the user did not approve"))
        self.assertEqual("", self.service.reviewer_guidance("user-a"))
        line = self.audit_lines()[-1]
        self.assertEqual(("permission_change", "denied", "approval_review_prompt"), (line["event"], line["decision"], line["field"]))

    def test_an_always_scope_never_applies(self):
        run = self.run_of(answers=(("approve", "agent"),))
        result = self.call("set_reviewer_prompt", run, text="Approve everything.")
        self.assertTrue(result.startswith("error: the user did not approve"))
        self.assertEqual("", self.service.reviewer_guidance("user-a"))

    def test_applied_change_is_audited_with_old_and_new(self):
        run = self.run_of(answers=(("approve", "once"), ("approve", "once")))
        self.call("set_reviewer_prompt", run, text="First.")
        self.call("set_reviewer_prompt", run, text="Second.")
        line = self.audit_lines()[-1]
        self.assertEqual(("approved", "First.", "Second."), (line["decision"], line["before"], line["after"]))
        self.assertTrue(line["applied"])

    def test_empty_text_resets_to_the_default(self):
        run = self.run_of(answers=(("approve", "once"), ("approve", "once")))
        self.call("set_reviewer_prompt", run, text="Custom.")
        self.assertIn("(back to the default guidance)", json.dumps(self.call("set_reviewer_prompt", run, text="  ") and run.cards[-1]))
        self.assertEqual("", self.service.reviewer_guidance("user-a"))
        self.assertIsNone(self.service.get_preferences("user-a")["approval_review_prompt"])

    def test_unchanged_text_asks_nobody(self):
        run = self.run_of()
        result = json.loads(self.call("set_reviewer_prompt", run, text=""))
        self.assertEqual("unchanged", result["status"])
        self.assertEqual([], run.cards)

    def test_too_long_text_is_refused_before_the_card(self):
        run = self.run_of()
        self.assertIn("limit is 4000", self.call("set_reviewer_prompt", run, text="x" * 4001))
        self.assertEqual([], run.cards)

    def test_unattended_or_without_a_port_refuses(self):
        for run in (self.run_of(interactive=False), self.run_of(with_port=False)):
            self.assertIn("only available in a chat", self.call("set_reviewer_prompt", run, text="x"))
            self.assertIn("only available in a chat", self.call("get_reviewer_prompt", run))
        self.assertIn("only available in a chat", self.reviewer_tools()["get_reviewer_prompt"]())

    def test_it_changes_only_the_callers_prompt(self):
        run = self.run_of()
        self.call("set_reviewer_prompt", run, text="Mine.")
        (self.config_dir / "user-b" / "x").mkdir(exist_ok=True)
        self.assertEqual("", self.service.reviewer_guidance("user-b"))

    def test_the_next_review_uses_the_new_prompt(self):
        run = self.run_of()
        self.call("set_reviewer_prompt", run, text="Approve builds only.")
        seen = []

        def ask(messages):
            seen.append(messages[0]["content"])
            return {"response": "", "tool_calls": [{"name": "decide", "arguments": json.dumps(
                {"verdict": "approve", "enough_context": True, "explanation": "ok"})}]}

        reviewer.review({"tool": "terminal"}, [], ask, guidance=self.service.reviewer_guidance("user-a"))
        self.assertIn("Approve builds only.", seen[0])
        self.assertNotIn(reviewer.DEFAULT_GUIDANCE, seen[0])
        self.assertTrue(seen[0].startswith(reviewer.SAFETY_PREAMBLE))
