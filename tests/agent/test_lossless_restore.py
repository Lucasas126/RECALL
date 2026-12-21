"""A chat rebuilt from its file gives the model exactly the context the live agent had (prompt caches depend on it)."""
from __future__ import annotations

import copy
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from src.agent.agent import Agent
from src.config.models import ModelsConfig, ResolvedAgent
from src.core.sources.conversations import ConversationsSource
from src.providers.cancellation import GenerationCancelled
from src.providers.provider import LLMProvider

LONG = "line of a long tool output, \u00e9\u00e8 \u2713\n" * 400  # > 10000 chars, non-ASCII on purpose


class FakeModel:
    """A provider that plays a script of rounds and keeps a deep copy of every context it was sent."""

    def __init__(self, agent_ref: list) -> None:
        self.script: list[dict] = []
        self.requests: list[list[dict]] = []
        self.agent_ref = agent_ref

    def invoke(self, context, model, stream=True, **_):
        self.requests.append(copy.deepcopy(context))
        step = self.script.pop(0)
        if step.get("hint"):
            self.agent_ref[0]._assoc_suggestion = step["hint"]  # what a finished memory search leaves behind
        final = {"usage": {"prompt_tokens": 10, "completion_tokens": 5}, "tool_calls": step.get("tool_calls")}
        if not stream:
            return {"reasoning": step.get("reasoning", ""), "response": step.get("text", ""), **final}

        def chunks():
            if step.get("reasoning"):
                yield ("reasoning", step["reasoning"])
            if step.get("text"):
                yield ("content", step["text"])
            yield final

        return chunks()


def _stop(**_):
    raise GenerationCancelled("stopped")


class LosslessRestoreTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.conversations = ConversationsSource(Path(directory.name))
        registry = Mock()
        registry.conversations.return_value = self.conversations
        self.config = ResolvedAgent(
            user_id="test-user", id="test-agent", name="Test",
            models=ModelsConfig(), provider_name="openrouter", api_key="",
            embeddings_provider_name="ollama", embeddings_api_key="",
            tools=False, associative_memory="off", level="admin",
        )
        self.registry = registry
        self.ref: list = [None]
        self.model = FakeModel(self.ref)
        self.provider = Mock(spec=LLMProvider)
        self.provider.context_window.return_value = 100000
        self.provider.invoke.side_effect = self.model.invoke
        self.agent = self.build(None)
        self.agent._tool_handlers = self.handlers()

    def build(self, chat_id) -> Agent:
        with (
            patch("src.agent.agent.SourceRegistry.for_agent", return_value=self.registry),
            patch("src.agent.agent.VectorIndex.for_agent"),
        ):
            agent = Agent(self.config, self.provider, chat_id)
        agent._tool_handlers = self.handlers()
        self.ref[0] = agent
        return agent

    @staticmethod
    def handlers() -> dict:
        return {"terminal": lambda **kw: LONG if kw.get("command") == "big" else "ok " + str(kw), "read": lambda **kw: "x" * 3000}

    def ask(self, text: str, script: list[dict], stream: bool = True) -> None:
        self.model.script = script
        result = self.agent.invoke(text, stream=stream)
        if stream:
            for _ in result:
                pass

    def play(self) -> None:
        # turn 1: two rounds, three calls in the first, text between rounds, a long result, args as a string with accents
        self.ask("first question", [
            {"text": "Let me look.", "tool_calls": [
                {"id": "toolu_A1", "name": "terminal", "arguments": {"command": "big"}},
                {"id": "toolu_A2", "name": "read", "arguments": '{"path": "caf\u00e9.md"}'},
                {"id": "toolu_A3", "name": "terminal", "arguments": '{"command":"ls",  "cwd": "/tmp"}'},
            ]},
            {"text": "One more thing.", "reasoning": "hmm", "tool_calls": [
                {"id": "toolu_B1", "name": "terminal", "arguments": {"command": "pwd"}},
            ]},
            {"text": "All done.", "reasoning": "final thoughts"},
        ])
        # turn 2: a memory hint found while the reply runs, one round
        self.ask("second question", [
            {"text": "Checking.", "hint": "[memory hint] you said X before", "tool_calls": [
                {"id": "call_C1", "name": "terminal", "arguments": {"command": "date"}},
            ]},
            {"text": "Here it is."},
        ])
        # turn 3: stopped while the second of three calls ran: the third never started
        self.agent._tool_handlers = {**self.handlers(), "read": _stop}
        self.model.script = [
            {"text": "Trying.", "tool_calls": [
                {"id": "call_D1", "name": "terminal", "arguments": {"command": "one"}},
                {"id": "call_D2", "name": "read", "arguments": {"path": "a"}},
                {"id": "call_D3", "name": "terminal", "arguments": {"command": "three"}},
            ]},
        ]
        with self.assertRaises(GenerationCancelled):
            for _ in self.agent.invoke("third question", stream=True):
                pass
        self.agent._tool_handlers = self.handlers()
        # turn 4: plain answer with thinking, no tools
        self.ask("fourth question", [{"text": "Plain answer.", "reasoning": "a thought"}])

    def test_a_rebuilt_agent_sends_exactly_what_the_live_one_did(self) -> None:
        self.play()
        live = copy.deepcopy(self.agent._context())
        for label, fresh in (("rebuilt", self.build(self.agent.chat_id)), ("rebuilt again", self.build(self.agent.chat_id))):
            self.assertEqual(json.dumps(fresh._context()), json.dumps(live), label)
        # and the next request of the live agent starts with that same prefix
        self.ask("fifth question", [{"text": "Fine."}])
        sent = self.model.requests[-1]
        self.assertEqual(json.dumps(sent[: len(live)]), json.dumps(live))

    def test_the_stored_result_is_the_whole_one(self) -> None:
        self.play()
        first = self.conversations.load(self.agent.chat_id)[1]
        self.assertEqual(first["actions"][0]["result"], LONG)
        tool = next(m for m in self.build(self.agent.chat_id).messages if m.get("tool_call_id") == "toolu_A1")
        self.assertEqual(tool["content"], LONG)

    def test_the_rebuilt_calls_keep_the_ids_and_the_text_the_model_sent(self) -> None:
        self.play()
        messages = self.build(self.agent.chat_id).messages
        calls = [c for m in messages for c in m.get("tool_calls", [])]
        self.assertEqual([c["id"] for c in calls[:3]], ["toolu_A1", "toolu_A2", "toolu_A3"])
        self.assertEqual(calls[1]["function"]["arguments"], '{"path": "caf\u00e9.md"}')
        self.assertEqual(calls[2]["function"]["arguments"], '{"command":"ls",  "cwd": "/tmp"}')
        stopped = [m for m in messages if m.get("role") == "tool" and m["tool_call_id"] == "call_D3"]
        self.assertEqual(stopped[0]["content"], "not executed: generation interrupted by user")

    def test_old_turns_with_short_results_restore_as_before(self) -> None:
        chat = self.agent.chat_id
        self.conversations.append(chat, "user", "q")
        self.conversations.append(
            chat, "assistant", "answer",
            actions=[{"name": "terminal", "arguments": {"command": "x"}, "result": "y" * 500 + "\u2026"}],
        )
        messages = self.build(chat).messages
        tool = next(m for m in messages if m["role"] == "tool")
        self.assertTrue(tool["content"].endswith("\u2026 [stored result, cut for length]"))
        self.assertEqual(tool["tool_call_id"], "restored-1-0")
        self.assertEqual(messages[-1]["content"], "answer")

    def test_a_message_queued_during_a_reply_restores_in_place(self) -> None:
        queue = [{"text": "also this", "attachments": [], "meta": {}, "channel": "web"}]
        self.model.script = [
            {"text": "Working.", "tool_calls": [{"id": "call_S1", "name": "terminal", "arguments": {"command": "a"}}]},
            {"text": "Both done.", "reasoning": "thought"},
        ]
        for _ in self.agent.invoke("start", stream=True, steer=lambda: queue.pop(0) if queue else None):
            pass
        live = json.dumps(self.agent._context())
        self.assertEqual(json.dumps(self.build(self.agent.chat_id)._context()), live)
        self.ask("next", [{"text": "ok"}])
        self.assertEqual(self.model.requests[-1][: len(json.loads(live))], json.loads(live))

    def test_the_agent_has_no_second_cap_on_what_it_stores(self) -> None:
        self.ask("go", [
            {"text": "", "tool_calls": [{"id": "c1", "name": "read", "arguments": {}}]}, {"text": "ok"},
        ])
        self.assertEqual(len(self.conversations.load(self.agent.chat_id)[-1]["actions"][0]["result"]), 3000)


if __name__ == "__main__":
    unittest.main()
