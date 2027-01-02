from __future__ import annotations

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from src.agent.agent import Agent
from src.config.models import ModelsConfig, ResolvedAgent
from src.core.sources.conversations import ConversationsSource
from src.providers.provider import LLMProvider


def _tool_round(name: str = "terminal") -> dict:
    return {"response": "Working on it", "tool_calls": [{"id": "c1", "name": name, "arguments": {}}]}


class CheckpointTests(unittest.TestCase):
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
        self.agent._tool_handlers = {"terminal": lambda **_: "done"}

    def turns(self) -> list[dict]:
        return self.conversations.load(self.agent.chat_id)

    def test_retry_resumes_the_model_after_completed_tools(self) -> None:
        from src.providers.cancellation import CancellationToken
        from src.providers.chatgpt_subscription.errors import UsageLimitReached

        tool = Mock(return_value="done")
        self.agent._tool_handlers = {"terminal": tool}

        def fail():
            yield "content", "discard this fragment"
            raise UsageLimitReached("plan limit")

        contexts = []
        responses = iter([
            (item for item in [("content", "Working on it"), _tool_round()]), fail(), fail(),
            (item for item in [("content", "All done"), {}]),
        ])

        def invoke(context, *_args, **_kwargs):
            contexts.append(list(context))
            return next(responses)

        self.provider.invoke.side_effect = invoke
        with self.assertRaises(UsageLimitReached):
            list(self.agent.invoke("Do it", stream=True, allow_retry=True))
        self.assertTrue(self.agent.can_retry_reply)
        with self.assertRaises(UsageLimitReached):
            list(self.agent.retry_reply(CancellationToken()))
        self.assertTrue(self.agent.can_retry_reply)
        list(self.agent.retry_reply(CancellationToken()))
        self.assertFalse(self.agent.can_retry_reply)
        tool.assert_called_once()
        self.assertEqual([turn["role"] for turn in self.turns()], ["user", "assistant", "assistant"])
        self.assertEqual(self.turns()[1]["rounds"][0]["calls"][0]["id"], "c1")
        self.assertNotIn("discard this fragment", str(self.turns()))
        retry_context = contexts[-1]
        self.assertEqual([m["role"] for m in retry_context], ["system", "user", "assistant", "tool"])
        self.assertEqual(retry_context[-1]["content"], "done")

    def test_failure_after_an_injected_message_has_no_retry_for_the_original_sender(self) -> None:
        from src.providers.chatgpt_subscription.errors import UsageLimitReached

        self.provider.invoke.side_effect = [(item for item in [("content", "first answer")]), UsageLimitReached("temporary limit")]
        steer = Mock(side_effect=[{"text": "new input", "channel": "web", "author": "user-b"}, None])
        with self.assertRaises(UsageLimitReached):
            list(self.agent.invoke("original input", stream=True, allow_retry=True, steer=steer))
        self.assertFalse(self.agent.can_retry_reply)
        self.assertEqual([turn["role"] for turn in self.turns()], ["user", "assistant", "user"])

    def test_generic_model_failure_is_not_retriable(self) -> None:
        self.provider.invoke.side_effect = RuntimeError("unknown")
        with self.assertRaises(RuntimeError):
            list(self.agent.invoke("Do it", stream=True, allow_retry=True))
        self.assertFalse(self.agent.can_retry_reply)

    def test_server_stop_after_a_tool_round_keeps_the_work_done(self) -> None:
        self.provider.invoke.side_effect = [_tool_round(), RuntimeError("server stopped")]
        with self.assertRaises(RuntimeError):
            self.agent.invoke("Do it", stream=False)
        turns = self.turns()
        self.assertEqual([t["role"] for t in turns], ["user", "assistant"])
        saved = turns[-1]
        self.assertEqual(saved["provider"], "ollama")
        self.assertEqual(saved["model"], self.agent.config.models.chat)
        self.assertTrue(saved["checkpoint"])
        self.assertTrue(saved["interrupted"])
        self.assertEqual(saved["content"], "Working on it")
        self.assertEqual(saved["actions"][0]["name"], "terminal")
        self.assertEqual(saved["actions"][0]["result"], "done")

    def test_stop_during_a_tool_tells_the_model_the_action_was_cut(self) -> None:
        from src.providers.cancellation import GenerationCancelled

        def stopped(**_):
            raise GenerationCancelled("generation interrupted by user")

        self.agent._tool_handlers = {"terminal": stopped}
        self.provider.invoke.side_effect = [_tool_round()]
        with self.assertRaises(GenerationCancelled):
            self.agent.invoke("Do it", stream=False)
        results = [m["content"] for m in self.agent.messages if m.get("role") == "tool"]
        self.assertEqual(len(results), 1)
        self.assertIn("stopped by the user while running", results[0])
        self.assertNotIn("not executed", results[0])
        self.assertEqual(self.agent.last_actions[-1]["name"], "terminal")

    def test_a_hard_cut_keeps_every_tool_call_paired_with_a_result(self) -> None:
        from src.providers.cancellation import CancellationToken, GenerationCancelled

        calls = [{"id": "c1", "name": "terminal", "arguments": {}}, {"id": "c2", "name": "terminal", "arguments": {"n": 2}}]

        def stopped(**_):
            raise GenerationCancelled("generation interrupted by user")

        self.agent._tool_handlers = {"terminal": stopped}
        self.provider.invoke.side_effect = [(c for c in [("content", "Working"), {"tool_calls": calls}])]
        with self.assertRaises(GenerationCancelled):
            list(self.agent.invoke("Do it", stream=True, cancellation=CancellationToken()))
        asked = [c["id"] for m in self.agent.messages for c in m.get("tool_calls", [])]
        answered = [m["tool_call_id"] for m in self.agent.messages if m.get("role") == "tool"]
        self.assertEqual(asked, ["c1", "c2"])
        self.assertEqual(answered, ["c1", "c2"])  # the cut call and the one never started both have a result
        contents = [m["content"] for m in self.agent.messages if m.get("role") == "tool"]
        self.assertIn("stopped by the user while running", contents[0])
        self.assertIn("not executed", contents[1])

    def test_final_reply_replaces_the_checkpoint(self) -> None:
        self.provider.invoke.side_effect = [_tool_round(), _tool_round(), {"response": "All done"}]
        self.agent.invoke("Do it", stream=False)
        turns = self.turns()
        self.assertEqual([t["role"] for t in turns], ["user", "assistant"])
        self.assertEqual(turns[-1]["content"], "All done")
        self.assertEqual(turns[-1]["provider"], "ollama")
        self.assertNotIn("checkpoint", turns[-1])
        self.assertNotIn("interrupted", turns[-1])
        self.assertEqual(len(turns[-1]["actions"]), 2)

    def test_checkpoint_is_replaced_not_stacked(self) -> None:
        self.provider.invoke.side_effect = [_tool_round(), _tool_round(), RuntimeError("stop")]
        with self.assertRaises(RuntimeError):
            self.agent.invoke("Do it", stream=False)
        turns = self.turns()
        self.assertEqual([t["role"] for t in turns], ["user", "assistant"])
        self.assertEqual(len(turns[-1]["actions"]), 2)

    def test_next_message_after_a_cut_reply_keeps_both_turns(self) -> None:
        self.provider.invoke.side_effect = [_tool_round(), RuntimeError("stop")]
        with self.assertRaises(RuntimeError):
            self.agent.invoke("Do it", stream=False)
        self.provider.invoke.side_effect = None
        self.provider.invoke.return_value = {"response": "Fine"}
        self.agent.invoke("Did it work?", stream=False)
        turns = self.turns()
        self.assertEqual([t["role"] for t in turns], ["user", "assistant", "user", "assistant"])
        self.assertTrue(turns[1]["checkpoint"])
        self.assertNotIn("checkpoint", turns[3])

    def test_reload_shows_the_model_the_cut_marker(self) -> None:
        self.provider.invoke.side_effect = [_tool_round(), RuntimeError("stop")]
        with self.assertRaises(RuntimeError):
            self.agent.invoke("Do it", stream=False)
        self.agent.messages = self.agent.messages[:1]
        self.agent._load_recent_context()
        last = self.agent.messages[-1]
        self.assertEqual(last["role"], "assistant")
        self.assertIn("server stopped", last["content"])
        self.assertTrue(any(m.get("content") == "Working on it" for m in self.agent.messages))  # said before its tool call

    def test_only_a_checkpoint_is_dropped(self) -> None:
        chat = self.agent.chat_id
        self.conversations.append(chat, "assistant", "normal", interrupted=True)
        self.conversations.append(chat, "assistant", "next", drop_checkpoint=True)
        self.assertEqual([t["content"] for t in self.turns()], ["normal", "next"])


if __name__ == "__main__":
    unittest.main()


class RestoreToolContextTests(CheckpointTests):
    """A reloaded chat gives the model its tool calls and results back, not only the text."""

    def reload(self) -> Agent:
        registry = Mock()
        registry.conversations.return_value = self.conversations
        config = self.agent.config
        with (
            patch("src.agent.agent.SourceRegistry.for_agent", return_value=registry),
            patch("src.agent.agent.VectorIndex.for_agent"),
        ):
            return Agent(config, self.provider, self.agent.chat_id)

    def test_calls_and_results_survive_a_reload_in_order(self) -> None:
        self.provider.invoke.side_effect = [_tool_round(), _tool_round(), {"response": "All done"}]
        self.agent.invoke("Do it", stream=False)
        roles = [m["role"] for m in self.reload().messages[1:]]
        self.assertEqual(roles.count("tool"), 2)
        self.assertEqual(roles[-1], "assistant")
        messages = self.reload().messages
        ids = [c["id"] for m in messages if m.get("tool_calls") for c in m["tool_calls"]]
        self.assertEqual(ids, [m["tool_call_id"] for m in messages if m["role"] == "tool"])  # every call has its result
        self.assertEqual({m["content"] for m in messages if m["role"] == "tool"}, {"done"})
        self.assertEqual(messages[-1]["content"], "All done")

    def test_a_cut_reply_keeps_its_work_and_the_marker(self) -> None:
        self.provider.invoke.side_effect = [_tool_round(), RuntimeError("stop")]
        with self.assertRaises(RuntimeError):
            self.agent.invoke("Do it", stream=False)
        messages = self.reload().messages
        self.assertEqual([m["role"] for m in messages[1:]], ["user", "assistant", "tool", "assistant"])
        self.assertTrue(messages[-1]["content"].startswith("[Response cut off"))

    def test_long_stored_results_are_restored_whole(self) -> None:
        self.agent._tool_handlers = {"terminal": lambda **_: "x" * 900}
        self.provider.invoke.side_effect = [_tool_round(), {"response": "ok"}]
        self.agent.invoke("Do it", stream=False)
        result = next(m["content"] for m in self.reload().messages if m["role"] == "tool")
        self.assertEqual(result, "x" * 900)

    def test_inconsistent_stored_data_falls_back_to_the_text(self) -> None:
        self.conversations.append(self.agent.chat_id, "user", "q")
        self.conversations.append(
            self.agent.chat_id, "assistant", "a",
            actions=[{"name": "terminal", "arguments": {}, "result": "r"}],
            timeline=[{"type": "tool", "index": 7}],
        )
        self.assertEqual([m["role"] for m in self.reload().messages[1:]], ["user", "assistant"])
        self.assertEqual(self.reload().messages[-1]["content"], "a")
