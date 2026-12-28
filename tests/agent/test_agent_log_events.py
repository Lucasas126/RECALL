"""Agent, associative memory and compaction log fixed events: no tool name, arguments, query, chat id or error text."""
from __future__ import annotations

import copy
import threading
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock, patch

from src.agent import associative
from src.agent.agent import Agent
from src.config.models import AssociativeMemoryConfig, CompactionConfig, ModelsConfig, ResolvedAgent
from src.core.sources.conversations import ConversationsSource
from src.providers.provider import LLMProvider
from tests.support.log_capture import JsonCapture
from tests.tasks import test_service_steering as steering

CANARIES = ("CANARY-ARGS", "CANARY-TOOL", "CANARY-QUERY", "CANARY-ERROR", "CANARY-TEXT", "CANARY-CHAT")


def make_agent(**changes) -> Agent:
    directory = TemporaryDirectory()
    conversations = ConversationsSource(Path(directory.name))
    registry = Mock()
    registry.conversations.return_value = conversations
    provider = Mock(spec=LLMProvider)
    provider.context_window.return_value = 10000
    config = ResolvedAgent(
        user_id="user-a", id="example_agent", name="Test", models=ModelsConfig(), provider_name="ollama", api_key="",
        embeddings_provider_name="ollama", embeddings_api_key="", tools=False, associative_memory="off", **changes,
    )
    with patch("src.agent.agent.SourceRegistry.for_agent", return_value=registry), patch("src.agent.agent.VectorIndex.for_agent"):
        agent = Agent(config, provider)
    agent._directory = directory  # kept alive with the agent
    return agent


class ToolLogTests(unittest.TestCase):
    def run_tools(self, name: str, handlers: dict, **kwargs):
        agent = make_agent(level="admin")
        self.addCleanup(agent._directory.cleanup)
        agent._tool_handlers = handlers
        agent._tool_specs = [{"name": name}]
        with JsonCapture() as cap:
            agent._run_tools([{"id": "c1", "name": name, "arguments": {"text": "CANARY-ARGS"}, **kwargs}])
        return cap

    def test_a_tool_that_succeeds_logs_one_fixed_event_without_name_or_arguments(self) -> None:
        cap = self.run_tools("memory", {"memory": lambda text: "CANARY-TEXT"})
        records = [r for r in cap.assert_fixed(self, "agent", CANARIES) if r["event"].startswith("agent.tool.")]
        self.assertEqual([r["event"] for r in records], ["agent.tool.completed"])
        self.assertEqual(records[0]["user_id"], "user-a")
        self.assertIsInstance(records[0]["duration_ms"], int)
        self.assertNotIn("tool", records[0])

    def test_a_tool_that_raises_logs_a_failed_event_and_the_model_still_sees_the_error(self) -> None:
        def broken(text):
            raise RuntimeError("CANARY-ERROR")
        agent = make_agent(level="admin")
        self.addCleanup(agent._directory.cleanup)
        agent._tool_handlers = {"memory": broken}
        agent._tool_specs = [{"name": "memory"}]
        with JsonCapture() as cap:
            actions = agent._run_tools([{"id": "c1", "name": "memory", "arguments": {"text": "CANARY-ARGS"}}])
        self.assertIn("error: CANARY-ERROR", actions[0]["result"])  # user-facing result unchanged
        events = [r["event"] for r in cap.assert_fixed(self, "agent", CANARIES)]
        self.assertIn("agent.tool.failed", events)

    def test_an_unknown_tool_is_a_failed_event_without_its_name(self) -> None:
        cap = self.run_tools("CANARY-TOOL", {})
        events = [r["event"] for r in cap.assert_fixed(self, "agent", CANARIES)]
        self.assertIn("agent.tool.failed", events)


class AssociativeLogTests(unittest.TestCase):
    def setUp(self) -> None:
        config = AssociativeMemoryConfig(top_n=3, score_threshold=0.5, query_model=None)
        self.enterContext(patch.object(associative, "ASSOC", config))

    def agent(self, hits):
        return SimpleNamespace(
            config=SimpleNamespace(associative_memory="question_only"), associative_max_matches=None,
            query_memory=MagicMock(return_value=hits),
        )

    def test_search_with_hits_logs_counts_not_the_query(self) -> None:
        hits = [{"score": 0.9, "address": "a0", "document": "CANARY-TEXT"}]
        with JsonCapture() as cap:
            associative.recall(self.agent(hits), "CANARY-QUERY please")
        records = cap.assert_fixed(self, "associative", CANARIES)
        self.assertEqual([r["event"] for r in records], ["associative.search.finished", "associative.search.hits"])
        self.assertEqual(records[1]["count"], 1)

    def test_search_without_hits_logs_a_fixed_event(self) -> None:
        with JsonCapture() as cap:
            associative.recall(self.agent([{"score": 0.1, "address": "x", "document": "d"}]), "CANARY-QUERY")
        events = [r["event"] for r in cap.assert_fixed(self, "associative", CANARIES)]
        self.assertEqual(events, ["associative.search.finished", "associative.search.no_hits"])

    def test_no_lookup_needed_is_a_fixed_event(self) -> None:
        agent = self.agent([])
        agent.config.associative_memory = "llm"
        with JsonCapture() as cap, patch.object(associative, "_propose_query", return_value=None):
            associative.recall(agent, "CANARY-QUERY")
        self.assertEqual([r["event"] for r in cap.assert_fixed(self, "associative", CANARIES)], ["associative.lookup.skipped"])

    def test_a_discarded_proposal_does_not_log_the_model_text(self) -> None:
        with JsonCapture() as cap:
            self.assertIsNone(associative._clean_query("## CANARY-TEXT heading"))
        self.assertEqual([r["event"] for r in cap.assert_fixed(self, "associative", CANARIES)], ["associative.query.discarded"])

    def test_a_failed_job_logs_type_and_frames_only(self) -> None:
        job = associative.RecallJob.__new__(associative.RecallJob)
        job._agent, job._user_input, job._token, job._history, job._chat_id = None, "CANARY-QUERY", None, None, "CANARY-CHAT"
        job._lock, job._done = threading.Lock(), threading.Event()
        job.failed, job.finished_at, job._result = False, None, (None, 0)
        job._waker = job._cut_ok = None
        job._step = job._use = None
        job._use_recorded, job._mode = False, "sequential"
        with JsonCapture() as cap, patch.object(associative, "recall", side_effect=RuntimeError("CANARY-ERROR")):
            job._run()
        self.assertTrue(job.failed)
        records = cap.assert_fixed(self, "associative", CANARIES)
        self.assertEqual(records[0]["event"], "associative.recall.failed")
        self.assertEqual(records[0]["exc"]["type"], "RuntimeError")


class CompactionLogTests(steering.SteeringFixture):
    window = 40_000

    def setUp(self) -> None:
        self.compaction = CompactionConfig(model=None)
        super().setUp()
        for provider in self.providers.values():
            provider.context_window.return_value = self.window

    def _factory(self, user, agent, chat_id):
        config = ResolvedAgent(
            user_id=user, id=agent, name="Test", models=ModelsConfig(), provider_name="ollama", api_key="",
            embeddings_provider_name="ollama", embeddings_api_key="", tools=False, associative_memory="off",
            has_memory=True, level="admin", compaction=self.compaction,
        )
        instance = Agent(config, self.providers[(user, agent)], chat_id)
        self.agents[(user, agent)] = instance
        return instance

    def _responder(self, key):
        def respond(messages, model, *, stream=True, cancellation=None, **kwargs):
            if not stream:
                return {"response": "CANARY-TEXT summary", "usage": None}
            return self._stream(key, messages)
        return respond

    def _stream(self, key, messages):
        snapshot = copy.deepcopy(messages)
        self.calls[key].append({"context": snapshot, "cancellation": None})
        yield "content", "Answer " + "a" * 6_000
        chars = sum(len(m["content"]) for m in snapshot if isinstance(m.get("content"), str))
        yield {"usage": {"prompt_tokens": chars // 4, "completion_tokens": 1_500}}

    def test_compaction_logs_a_fixed_event_with_counts_and_no_ids_or_summary(self) -> None:
        with JsonCapture() as cap:
            for i in range(8):
                list(self._send(f"CANARY-TEXT {i} " + "q" * 6_000))
                self._finish_workers()
        records = cap.assert_fixed(self, "agent", CANARIES)
        done = [r for r in records if r["event"] == "agent.compaction.completed"]
        self.assertTrue(done, [r["event"] for r in records])
        self.assertEqual(done[0]["user_id"], "user-one")
        self.assertGreater(done[0]["count"], 0)
        self.assertNotIn("CANARY", cap.text)

    def test_a_failing_summary_logs_type_and_frames_only(self) -> None:
        for i in range(3):
            list(self._send(f"m{i} " + "q" * 6_000))
            self._finish_workers()
        agent = self.agents[("user-one", "agent-one")]
        self.providers[("user-one", "agent-one")].invoke.side_effect = RuntimeError("CANARY-ERROR")
        with JsonCapture() as cap, self.assertRaises(RuntimeError):
            agent.compact(manual=True, keep_percent=10)
        events = [r["event"] for r in cap.assert_fixed(self, "agent", CANARIES)]
        self.assertIn("agent.compaction.retry", events)


if __name__ == "__main__":
    unittest.main()
