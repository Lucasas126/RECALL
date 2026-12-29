"""Model call recording through the real service paths, with fake providers and a list as the sink."""
from __future__ import annotations

import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from src.agent import associative
from src.agent.agent import Agent, embeddings_provider
from src.config.models import CompactionConfig, ObservabilityConfig, ProviderConfig, UserConfig
from src.core.index import _Embedder
from src.observability import model_calls
from src.observability.model_calls import CallRecorder, ObservedProvider, calls_as, install_recorder, observed, uninstall_recorder
from src.observability.records import CallFunction, CallOutcome
from src.observability.runtime import open_runtime
from src.observability.store import ObservabilityStore, RunIdentity
from src.providers.cancellation import CancellationToken, GenerationCancelled
from src.providers.provider import LLMProvider
from src.providers.routing import provider_for
from src.service.chat import ChatService
from tests.agent import test_associative_parallel as parallel
from tests.agent import test_compaction
from tests.support.auth_helpers import TEST_PASSWORD_HASH
from tests.tasks import test_service_steering as steering

RUN = "c" * 32
CANARY = "CANARY-7f3a9c-do-not-record"


class RecordingCase(unittest.TestCase):
    """Installs a recorder whose sink is a plain list for the length of one test."""

    def setUp(self) -> None:
        self.records: list = []
        self.recorder = CallRecorder(RUN, self.records.append)
        install_recorder(self.recorder)
        self.addCleanup(uninstall_recorder, self.recorder)

    def functions(self) -> list[tuple[CallFunction, CallOutcome]]:
        return [(r.function, r.outcome) for r in self.records]

    def assertNoCanary(self) -> None:
        self.assertNotIn(CANARY, repr(self.records))


class ObservedFixture(steering.SteeringFixture, RecordingCase):
    """The steering service fixture with every provider wrapped, as `provider_for` does in production."""

    def setUp(self) -> None:
        RecordingCase.setUp(self)
        super().setUp()
        for key, provider in list(self.providers.items()):
            self.providers[key] = observed(provider)


class ChatTurnTests(ObservedFixture):
    def test_streamed_turn_is_one_record_with_usage_and_no_text(self) -> None:
        events = list(self._send(f"hello {CANARY}"))
        self.assertEqual(events[0].text, f"Answer: hello {CANARY}")
        self.assertEqual(self.functions(), [(CallFunction.CHAT_TURN, CallOutcome.OK)])
        record = self.records[0]
        self.assertEqual((record.user_id, record.input_tokens, record.output_tokens), ("user-one", 10, 5))
        self.assertNoCanary()

    def test_a_turn_replaced_mid_stream_is_one_cancelled_record(self) -> None:
        started, release = self._gate("Original")
        first = self._send("Original")
        self.assertTrue(started.wait(2))
        second = self._send("Correction")
        release.set()
        list(first), list(second)
        self.assertEqual(
            sorted(self.functions(), key=lambda item: item[1].value),
            [(CallFunction.CHAT_TURN, CallOutcome.CANCELLED), (CallFunction.CHAT_TURN, CallOutcome.OK)],
        )

    def test_a_failing_provider_is_one_error_record(self) -> None:
        with self.assertRaises(RuntimeError):
            list(self._send("fail"))
        self.assertEqual(self.functions(), [(CallFunction.CHAT_TURN, CallOutcome.ERROR)])
        self.assertEqual(self.records[0].error_type, "RuntimeError")


class TaskWorkerTests(RecordingCase):
    def test_a_subagent_task_chat_is_labelled_task_worker(self) -> None:
        provider = Mock(spec=LLMProvider)
        provider.invoke.return_value = iter([("content", "x"), {"usage": {"prompt_tokens": 1, "completion_tokens": 1}}])
        agent = SimpleNamespace(
            config=SimpleNamespace(user_id="user-a"), _task=object(), _cache_chain=None, _tools_fingerprint=lambda tools: 0,
        )
        with Agent._model_call(agent):
            list(observed(provider).invoke([], "vendor/model", stream=True))
        self.assertEqual(self.functions(), [(CallFunction.TASK_WORKER, CallOutcome.OK)])


class CompactionTests(ObservedFixture):
    window = 40_000
    _factory = test_compaction.CompactionServiceTests._factory
    _responder = test_compaction.CompactionServiceTests._responder
    _stream = test_compaction.CompactionServiceTests._stream
    _say = test_compaction.CompactionServiceTests._say

    def setUp(self) -> None:
        self.summaries = []
        self.compaction = CompactionConfig(model=None)
        super().setUp()
        for provider in self.providers.values():
            provider._provider.context_window.return_value = self.window

    def test_failed_summary_and_its_retry_are_two_records(self) -> None:
        self.compaction = CompactionConfig(model=None, mode="tokens", trigger=10_000_000, keep_recent=0)
        for i in range(4):
            self._say(f"m{i} {CANARY}")
        self.records.clear()
        agent = self.agents[("user-one", "agent-one")]
        real = agent.provider._provider.invoke.side_effect
        failures = [True]

        def flaky(messages, model, *, stream=True, **kwargs):
            if not stream and failures:
                failures.pop()
                raise RuntimeError("summary model down")
            return real(messages, model, stream=stream, **kwargs)

        agent.provider._provider.invoke.side_effect = flaky
        self.assertIsNotNone(agent.compact(manual=True))
        self.assertEqual(
            self.functions(), [(CallFunction.COMPACTION, CallOutcome.ERROR), (CallFunction.COMPACTION, CallOutcome.OK)],
        )
        self.assertNoCanary()


class AssociativeTests(RecordingCase):
    def agent(self, provider) -> SimpleNamespace:
        return SimpleNamespace(
            config=SimpleNamespace(user_id="user-a"), messages=[{"role": "system", "content": "s"}],
            provider=provider,
        )

    def test_query_call_is_recorded_from_a_worker_thread(self) -> None:
        provider = Mock(spec=LLMProvider)
        provider.invoke.return_value = iter([("content", "cats"), {"response": "cats", "usage": {"prompt_tokens": 3, "completion_tokens": 1}}])
        agent = self.agent(observed(provider))
        out: list = []
        with patch.object(associative, "_query_model", return_value=(agent.provider, "vendor/small", False)):
            thread = threading.Thread(target=lambda: out.append(associative._propose_query(agent, f"my {CANARY}")))
            thread.start()
            thread.join(5)
        self.assertEqual(out, ["cats"])
        self.assertEqual(self.functions(), [(CallFunction.ASSOCIATIVE, CallOutcome.OK)])
        self.assertEqual(self.records[0].input_tokens, 3)
        self.assertNoCanary()

    def test_a_cancelled_query_is_one_cancelled_record(self) -> None:
        def stream():
            yield ("content", "ca")
            raise GenerationCancelled()

        provider = Mock(spec=LLMProvider)
        provider.invoke.return_value = stream()
        agent = self.agent(observed(provider))
        with patch.object(associative, "_query_model", return_value=(agent.provider, "vendor/small", False)):
            with self.assertRaises(GenerationCancelled):
                associative._propose_query(agent, "x", CancellationToken())
        self.assertEqual(self.functions(), [(CallFunction.ASSOCIATIVE, CallOutcome.CANCELLED)])

    def test_a_query_dropped_after_a_hit_is_abandoned_not_left_to_the_garbage_collector(self) -> None:
        provider = Mock(spec=LLMProvider)
        provider.invoke.return_value = iter([("content", "a"), ("content", "b"), {"usage": None}])
        stream = None
        with calls_as("user-a", CallFunction.ASSOCIATIVE):
            stream = observed(provider).invoke([], "m", stream=True)
        next(stream)
        stream.close()
        self.assertEqual(self.functions(), [(CallFunction.ASSOCIATIVE, CallOutcome.ABANDONED)])


class PausedReplyTests(RecordingCase, parallel.ParallelRecallTests):
    """A reply paused for a memory hit is closed by the agent: the cut call is abandoned, the continuation is ok."""

    def setUp(self) -> None:
        RecordingCase.setUp(self)
        parallel.ParallelRecallTests.setUp(self)
        self.agent.provider = observed(self.provider)

    def test_the_cut_call_is_abandoned_and_the_continuation_recorded(self) -> None:
        written = threading.Event()

        def first_call(cancellation):
            yield "content", "Partial."
            written.set()
            yield from self._wait_for_cancel(cancellation)

        def recall(agent, user_input, cancellation, history=None, chat_id=None):
            self.assertTrue(written.wait(3))
            return parallel.HINT, 1

        self._model(first_call)
        with patch("src.agent.agent.associative.recall", side_effect=recall):
            list(self.agent.invoke("What is my cat called?"))
        self.assertEqual(
            self.functions(), [(CallFunction.CHAT_TURN, CallOutcome.CANCELLED), (CallFunction.CHAT_TURN, CallOutcome.OK)],
        )


class EmbeddingTests(RecordingCase):
    def test_every_batch_is_one_record_for_the_index_owner(self) -> None:
        provider = Mock(spec=LLMProvider)
        provider.invoke_embeddings.side_effect = lambda texts, model, **kw: [[0.0]] * len(texts)
        embed = _Embedder(observed(provider), "vendor/embed", 2, owner="user-a")
        self.assertEqual(len(embed([CANARY, "b", "c"])), 3)
        self.assertEqual(self.functions(), [(CallFunction.EMBEDDINGS, CallOutcome.OK)] * 2)
        self.assertEqual({r.user_id for r in self.records}, {"user-a"})
        self.assertIsNone(self.records[0].input_tokens)
        self.assertNoCanary()

    def test_the_index_without_an_owner_is_only_counted(self) -> None:
        provider = Mock(spec=LLMProvider)
        provider.invoke_embeddings.return_value = [[0.0]]
        _Embedder(observed(provider), "vendor/embed", 2)(["a"])
        self.assertEqual(self.records, [])
        self.assertEqual(self.recorder.unattributed, 1)

    def test_a_separate_embeddings_provider_is_wrapped(self) -> None:
        config = SimpleNamespace(
            models=SimpleNamespace(embeddings="vendor/embed"), embeddings_provider_name="ollama",
            provider_name="openrouter", embeddings_api_key="", api_key="k",
        )
        with patch("src.agent.agent.get_provider", return_value=Mock(spec=LLMProvider)):
            self.assertIsInstance(embeddings_provider(config, Mock(spec=LLMProvider)), ObservedProvider)


class AuxiliaryTests(RecordingCase):
    def service(self, provider):
        service = object.__new__(ChatService)
        service._profile_provider = lambda user, model, role: provider
        return service

    def user(self) -> UserConfig:
        return UserConfig(id="user-a", name="A", max_level="admin", agents=[], provider=ProviderConfig(name="ollama"), password_hash=TEST_PASSWORD_HASH)

    def test_profile_roles_get_their_own_labels(self) -> None:
        provider = Mock(spec=LLMProvider)
        provider.invoke.return_value = {"response": "ok", "usage": {"prompt_tokens": 2, "completion_tokens": 1}}
        service = self.service(observed(provider))
        for role in ("title", "approval_explain", "approval_review", "telegram_router"):
            service._invoke_profile_aux(self.user(), role, "ollama:small", [{"role": "user", "content": CANARY}], zdr=None)
        self.assertEqual(
            [r.function for r in self.records],
            [CallFunction.TITLE, CallFunction.EXPLAIN, CallFunction.REVIEWER, CallFunction.OTHER],
        )
        self.assertNoCanary()

    def test_the_router_thread_keeps_the_callers_context(self) -> None:
        provider = Mock(spec=LLMProvider)
        provider.invoke.return_value = {"response": "ok", "usage": None}
        service = self.service(observed(provider))
        with calls_as("user-a", CallFunction.OTHER):
            thread_result: list = []
            call = model_calls.bind(lambda: thread_result.append(model_calls.current_context()))
            thread = threading.Thread(target=call)
            thread.start()
            thread.join(2)
        self.assertEqual(thread_result[0].user_id, "user-a")
        self.assertIsNotNone(service)


class TranscriptionTests(ObservedFixture):
    def test_a_voice_attachment_is_one_transcription_record(self) -> None:
        provider = Mock()
        provider.name = "openrouter"
        provider.transcribe.return_value = f"said {CANARY}"
        self.service._speech_settings = lambda *a, **k: ("vendor/stt", None, False, "key", None)
        attachment = {"modality": "audio", "data_url": "data:audio/wav;base64,AAAA", "format": "wav", "name": "a.wav"}
        with patch("src.service.chat.OpenRouterProvider", return_value=provider):
            self.service._transcribe_audio("user-one", "agent-one", self.chat, "", [attachment])
        self.assertEqual(self.functions(), [(CallFunction.TRANSCRIPTION, CallOutcome.OK)])
        self.assertEqual(self.records[0].user_id, "user-one")
        self.assertNoCanary()


class DisabledTests(unittest.TestCase):
    def test_without_a_recorder_nothing_is_wrapped_and_contexts_are_free(self) -> None:
        provider = Mock(spec=LLMProvider)
        self.assertIs(observed(provider), provider)
        self.assertIsNone(model_calls.current_context())
        with calls_as("user-a", CallFunction.TITLE):
            self.assertIsNone(model_calls.current_context())  # not even a context is set

    def test_provider_for_returns_the_plain_provider_when_off(self) -> None:
        with patch("src.providers.routing.get_provider") as get:
            get.return_value = Mock(spec=LLMProvider)
            got = provider_for(
                "ollama", main="ollama", main_api_key="", openrouter=Mock(), ollama=SimpleNamespace(host=None), claude=Mock(),
            )
        self.assertIs(got, get.return_value)

    def test_open_runtime_off_installs_nothing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(open_runtime("web", Path(tmp), config=ObservabilityConfig(enabled=False), env={}))
        self.assertIsNone(model_calls._ACTIVE)


class RuntimeTests(unittest.TestCase):
    def test_runtime_records_wrapped_calls_to_the_store_and_unwraps_at_stop(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            runtime = open_runtime("web", Path(tmp), config=ObservabilityConfig(), env={})
            self.assertTrue(runtime.start())
            try:
                provider = Mock(spec=LLMProvider)
                provider.invoke.return_value = {"response": CANARY, "usage": {"prompt_tokens": 4, "completion_tokens": 2}}
                wrapped = observed(provider)
                self.assertIsInstance(wrapped, ObservedProvider)
                with calls_as("user-a", CallFunction.TITLE):
                    wrapped.invoke([{"role": "user", "content": CANARY}], "vendor/model", stream=False)
            finally:
                runtime.stop()
            self.assertIs(observed(provider), provider)
            stored = ObservabilityStore(Path(tmp) / ".observability" / "obs.sqlite3").list_model_calls(runtime.run_id)
        self.assertEqual([(r.function, r.outcome, r.input_tokens) for r in stored], [(CallFunction.TITLE, CallOutcome.OK, 4)])
        self.assertNotIn(CANARY, repr(stored))


class RetentionTests(unittest.TestCase):
    def test_model_calls_are_deleted_with_the_http_samples(self) -> None:
        from src.observability.records import ModelCallRecord, ModelProvider
        from src.observability.runtime import SampleRetention

        now, day = 1_800_000_000.0, 86400.0
        with tempfile.TemporaryDirectory() as tmp:
            store = ObservabilityStore(Path(tmp) / "o.sqlite3", clock=lambda: now)
            identity = RunIdentity.create("web", "1.0.0", "abc123")
            store.start_run(identity)

            def call(at):
                return ModelCallRecord(identity.run_id, at, "user-a", CallFunction.TITLE, ModelProvider.OTHER, "m", CallOutcome.OK, 5)

            store.insert_model_calls([call(now - 100 * day + i) for i in range(25)] + [call(now - day)])
            retention = SampleRetention(store, 90, clock=lambda: now, batch_size=10, max_batches=2, pause_s=0.0)
            self.assertEqual(retention.run_once(), 20)
            self.assertEqual(retention.run_once(), 5)
            self.assertEqual(store.count_model_calls(), 1)
            self.assertEqual(len(store.list_runs()), 1)


if __name__ == "__main__":
    unittest.main()
