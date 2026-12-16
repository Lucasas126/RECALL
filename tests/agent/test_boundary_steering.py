from __future__ import annotations

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from src.agent.agent import Agent
from src.config.models import ModelsConfig, ResolvedAgent
from src.core.sources.conversations import ConversationsSource
from src.providers.provider import LLMProvider


def _call(*chunks):
    return (c for c in chunks)


class BoundarySteeringTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.conversations = ConversationsSource(Path(directory.name))
        registry = Mock()
        registry.conversations.return_value = self.conversations
        self.provider = Mock(spec=LLMProvider)
        self.provider.context_window.return_value = 10000
        config = ResolvedAgent(
            user_id="test-user", id="test-agent", name="Test",
            models=ModelsConfig(), provider_name="ollama", api_key="",
            embeddings_provider_name="ollama", embeddings_api_key="",
            tools=False, associative_memory="off", level="admin",
        )
        with (
            patch("src.agent.agent.SourceRegistry.for_agent", return_value=registry),
            patch("src.agent.agent.VectorIndex.for_agent"),
        ):
            self.agent = Agent(config, self.provider)
        self.events: list[str] = []
        self.agent._tool_handlers = {"terminal": lambda **_: self.events.append("tool") or "done"}
        self.agent._tool_specs = [{"type": "function", "function": {"name": "terminal"}}]

    def steer_with(self, *items):
        pending = list(items)

        def steer():
            self.events.append("ask")
            return pending.pop(0) if pending else None
        return steer

    def run_turn(self, steer) -> list[tuple]:
        return list(self.agent.invoke("Start", stream=True, steer=steer))

    def script(self, *calls) -> None:
        """Queue the model calls; the context of each one is copied (the agent keeps appending to its own list)."""
        queue, self.seen = list(calls), []

        def invoke(context, *_, **__):
            self.seen.append([dict(m) for m in context])
            return queue.pop(0)
        self.provider.invoke.side_effect = invoke

    def calls(self) -> list[list[dict]]:
        return self.seen

    def roles(self) -> list[str]:
        return [t["role"] for t in self.conversations.load(self.agent.chat_id)]

    def test_message_after_a_call_without_tools_continues_the_reply(self) -> None:
        self.script(_call(("content", "First")), _call(("content", "Second")))
        out = self.run_turn(self.steer_with({"text": "Also this", "meta": {"_queue_ids": []}, "channel": "web"}))
        self.assertEqual(self.provider.invoke.call_count, 2)
        self.assertEqual([k for k, _ in out], ["content", "steered", "content"])
        self.assertIn("Also this", self.calls()[1][-1]["content"])
        self.assertEqual(self.roles(), ["user", "assistant", "user", "assistant"])
        turns = self.conversations.load(self.agent.chat_id)
        self.assertEqual([t["content"] for t in turns if t["role"] == "assistant"], ["First", "Second"])
        self.assertEqual(turns[2]["content"], "Also this")

    def test_message_waits_for_every_tool_of_the_round(self) -> None:
        self.script(
            _call(("content", "x"), {"tool_calls": [
                {"id": "a", "name": "terminal", "arguments": {}}, {"id": "b", "name": "terminal", "arguments": {"n": 2}}]}),
            _call(("content", "Done")),
        )
        out = self.run_turn(self.steer_with({"text": "Change course", "meta": {"_queue_ids": []}}))
        # the callback is never asked between the two tools, only after both ran
        first_ask = self.events.index("ask")
        self.assertEqual(self.events[:first_ask], ["tool", "tool"])
        second = self.calls()[1]
        self.assertEqual([m["role"] for m in second[-4:]], ["assistant", "tool", "tool", "user"])
        self.assertEqual(self.provider.invoke.call_count, 2)
        self.assertEqual([t["role"] for t in self.conversations.load(self.agent.chat_id)],
                         ["user", "assistant", "user", "assistant"])
        self.assertIn("steered", [k for k, _ in out])

    def test_no_message_keeps_the_old_flow(self) -> None:
        self.script(_call(("content", "Only")))
        self.run_turn(self.steer_with())
        self.assertEqual(self.provider.invoke.call_count, 1)
        self.assertEqual(self.roles(), ["user", "assistant"])


if __name__ == "__main__":
    unittest.main()
