from __future__ import annotations

import copy
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from src.agent import associative
from src.agent.agent import Agent
from src.config.models import ModelsConfig, ResolvedAgent
from src.core.sources.conversations import ConversationsSource
from src.providers.provider import LLMProvider
from src.service.chat import ChatService

HINT = "[associative memory] possibly-relevant fragments:\n- [notes:cat.md] the cat is called Misu"


class HintHistoryTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.conversations = ConversationsSource(Path(directory.name))
        self.registry = Mock()
        self.registry.conversations.return_value = self.conversations
        self.provider = Mock(spec=LLMProvider)
        self.provider.context_window.return_value = 10000
        self.config = ResolvedAgent(
            user_id="test-user", id="test-agent", name="Test",
            models=ModelsConfig(), provider_name="ollama", api_key="",
            embeddings_provider_name="ollama", embeddings_api_key="",
            tools=False, associative_memory="llm", associative_execution="sequential",
        )
        self.agent = self.build()
        self.contexts: list[list[dict]] = []

        def invoke(messages, model, **kwargs):
            self.contexts.append(copy.deepcopy(messages))
            yield "content", "Reply"
            yield {"usage": {"prompt_tokens": 10, "completion_tokens": 5}}

        self.provider.invoke.side_effect = invoke

    def build(self, chat_id: str | None = None) -> Agent:
        with (
            patch("src.agent.agent.SourceRegistry.for_agent", return_value=self.registry),
            patch("src.agent.agent.VectorIndex.for_agent"),
        ):
            return Agent(self.config, self.provider, chat_id) if chat_id else Agent(self.config, self.provider)

    def ask(self, agent: Agent, text: str, result) -> None:
        with patch("src.agent.agent.associative.recall", return_value=result):
            list(agent.invoke(text))

    @staticmethod
    def shape(context: list[dict]) -> list[tuple[str, str]]:
        return [(m["role"], m["content"].split("\n")[0][:30]) for m in context[1:]]

    def test_hint_is_stored_and_replayed_at_its_position_on_later_turns(self) -> None:
        fragment = {"address": "notes:cat.md", "label": None, "score": 0.8, "excerpt": "the cat"}
        self.ask(self.agent, "first", associative.RecallResult(HINT, 1, [fragment], "cat"))
        stored = self.conversations.load(self.agent.chat_id)
        self.assertEqual(stored[-1]["associative_hint"], HINT)
        self.ask(self.agent, "second", associative.RecallResult(None, 0, query="x"))
        second = self.contexts[-1]
        self.assertEqual(
            [m["role"] for m in second[1:]], ["user", "system", "assistant", "user"],
        )
        self.assertEqual(second[2]["content"], HINT)
        # the first turn's own context had the hint once, at the same spot
        first = self.contexts[0]
        self.assertEqual([m["content"] for m in first].count(HINT), 1)

    def test_prefix_is_stable_and_hint_not_duplicated(self) -> None:
        self.ask(self.agent, "first", associative.RecallResult(HINT, 1, [], "q"))
        self.ask(self.agent, "second", associative.RecallResult(HINT, 1, [], "q"))
        self.ask(self.agent, "third", associative.RecallResult(None, 0, query="q"))
        first, second, third = self.contexts
        self.assertEqual(second[: len(first)], first)
        self.assertEqual(third[: len(second)], second)
        self.assertEqual([m["content"] for m in third].count(HINT), 2)

    def test_reloaded_chat_gives_the_same_context(self) -> None:
        self.ask(self.agent, "first", associative.RecallResult(HINT, 1, [], "q"))
        live = [m for m in self.agent.messages[1:]]
        reloaded = self.build(self.agent.chat_id).messages[1:]
        self.assertEqual([(m["role"], m["content"]) for m in reloaded][1:], [(m["role"], m["content"]) for m in live][1:])
        self.assertEqual(reloaded[1], {"role": "system", "content": HINT})

    def test_chat_without_stored_hint_loads_unchanged(self) -> None:
        self.ask(self.agent, "first", associative.RecallResult(None, 0, query="q"))
        turns = self.conversations.load(self.agent.chat_id)
        self.assertNotIn("associative_hint", turns[-1])
        messages = self.build(self.agent.chat_id).messages
        self.assertEqual([m["role"] for m in messages], ["system", "user", "assistant"])

    def test_hint_never_reaches_the_ui_payload(self) -> None:
        self.ask(self.agent, "first", associative.RecallResult(HINT, 1, [], "q"))
        service = ChatService.__new__(ChatService)
        service._conversations = lambda *_: self.conversations
        service.chat_active = lambda *_: False
        service._retention_days = lambda *_: None
        service.get_chat_models = lambda *_: {}
        service._with_link = lambda *_a, **_k: {}
        out = ChatService.get_chat(service, "test-user", "test-agent", self.agent.chat_id)
        self.assertEqual([m["role"] for m in out["messages"]], ["user", "assistant"])
        self.assertNotIn("associative_hint", out["messages"][-1])

    def test_summarised_part_takes_its_hint_with_it(self) -> None:
        from src.agent import compaction
        messages = [
            {"role": "system", "content": "p"}, {"role": "user", "content": "q"},
            {"role": "system", "content": HINT}, {"role": "assistant", "content": "a"},
        ]
        text = compaction.transcript(messages[1:], None)
        self.assertIn("SYSTEM NOTE", text)


if __name__ == "__main__":
    unittest.main()
