"""The action carries how it was approved when it ran without a card (shown as a small badge in the web UI)."""

from __future__ import annotations

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from src.agent.agent import Agent
from src.config.models import ModelsConfig, ResolvedAgent
from src.core.sources.conversations import ConversationsSource
from src.providers.provider import LLMProvider
from src.terminal.context import RunContext, run_context
from src.terminal.session import Ruling, TerminalSession
from tests.approvals.test_approval_modes import RULES, ModeCase, reviewer


class ApprovalInfoTests(unittest.TestCase):
    def test_each_decision_type(self) -> None:
        info = TerminalSession.approval_info
        self.assertEqual(info("auto:unrestricted"), {"kind": "unrestricted"})
        self.assertEqual(info("auto:dangerous"), {"kind": "dangerous"})
        self.assertEqual(info("auto:off"), {"kind": "off"})
        self.assertEqual(info("auto:default", Ruling(True, "", "auto:default")), {"kind": "default"})
        self.assertEqual(info("auto:rule", Ruling(True, "", "auto:rule", rule="agent:x")), {"kind": "rule", "rule": "agent:x"})
        self.assertEqual(
            info("approved:reviewer", Ruling(True, "", "approved:reviewer", explanation="fits")),
            {"kind": "reviewer", "explanation": "fits"},
        )

    def test_a_card_has_no_auto_info(self) -> None:
        for label in ("approved:same-operation", "denied:rule"):
            self.assertIsNone(TerminalSession.approval_info(label))

    def test_a_user_answer_records_scope_and_the_cards_explanation(self) -> None:
        info = TerminalSession.approval_info
        self.assertEqual(info("approved"), {"kind": "user", "scope": "once"})
        self.assertEqual(info("approved:session"), {"kind": "user", "scope": "session"})
        self.assertEqual(
            info("approved", Ruling(True, "", "approved", scope="agent", explanation="lists files")),
            {"kind": "user", "scope": "agent", "explanation": "lists files"},
        )


class RecordedOnTheRunTests(ModeCase):
    def recorded(self, command: str, mode: str, **kw) -> dict | None:
        from src.terminal.approvals import ApprovalBroker
        from tests.support.terminal_helpers import Responder

        context = Responder(ApprovalBroker(2), answer="approve").context(interactive=True)
        context.approval_mode, context.review = mode, kw.get("review")
        with run_context(context):
            self.session(kw.get("shorthand")).run("terminal", command, command)
        return context.auto_approval

    def test_reviewer(self) -> None:
        self.assertEqual(self.recorded("echo asked", "smart", review=reviewer("approve")), {"kind": "reviewer", "explanation": "fits the request"})

    def test_unrestricted(self) -> None:
        self.assertEqual(self.recorded("echo asked", "unrestricted"), {"kind": "unrestricted"})

    def test_rule(self) -> None:
        self.assertEqual(self.recorded("echo allowed", "normal")["kind"], "rule")

    def test_dangerous_shorthand(self) -> None:
        self.assertEqual(self.recorded("ls", "normal", shorthand="dangerous"), {"kind": "dangerous"})

    def test_a_user_card_is_recorded_as_the_users_answer(self) -> None:
        self.assertEqual(self.recorded("echo asked", "normal"), {"kind": "user", "scope": "once"})


class AgentActionTests(unittest.TestCase):
    def test_the_action_carries_the_approval_and_it_does_not_leak_to_the_next_call(self) -> None:
        provider = Mock(spec=LLMProvider)
        provider.context_window.return_value = 10000
        config = ResolvedAgent(
            user_id="u", id="a", name="A", models=ModelsConfig(), provider_name="ollama", api_key="",
            embeddings_provider_name="ollama", embeddings_api_key="", tools=False, associative_memory="off", level="admin",
        )
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        registry = Mock()
        registry.conversations.return_value = ConversationsSource(Path(directory.name))
        with patch("src.agent.agent.SourceRegistry.for_agent", return_value=registry), patch("src.agent.agent.VectorIndex.for_agent"):
            agent = Agent(config, provider)
        context = RunContext(user_id="u", agent_id="a", chat_id="c", broker=Mock(), emit=lambda *_: None, interactive=True)

        def first(**_):
            context.auto_approval = {"kind": "unrestricted"}
            return "ok"

        agent._tool_handlers = {"terminal": first, "sandbox_read": lambda **_: "ok"}
        calls = [{"id": "1", "name": "terminal", "arguments": {}}, {"id": "2", "name": "sandbox_read", "arguments": {}}]
        with run_context(context):
            actions = agent._run_tools(calls) if hasattr(agent, "_run_tools") else [p for k, p in agent._iter_tools(calls) if k == "tool"]
        self.assertEqual(actions[0]["approval"], {"kind": "unrestricted"})
        self.assertNotIn("approval", actions[1])


if __name__ == "__main__":
    unittest.main()
