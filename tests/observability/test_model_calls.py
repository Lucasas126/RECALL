import asyncio
import dataclasses
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from src.observability import store as obs
from src.observability.model_calls import (
    CallRecorder, Usage, bind, call_context, current_context, total_usage,
)
from src.observability.records import CallFunction, CallOutcome, ModelCallRecord, ModelProvider
from src.observability.store import ObservabilityStore
from src.observability.writer import MetricsWriter
from src.providers.cancellation import GenerationCancelled

RUN = "b" * 32


def record(**kw) -> ModelCallRecord:
    base = dict(
        run_id=RUN, at=1_800_000_000.0, user_id="user-a", function=CallFunction.CHAT_TURN,
        provider=ModelProvider.OPENROUTER, model="vendor/model:tag", outcome=CallOutcome.OK, duration_ms=12,
    )
    base.update(kw)
    return ModelCallRecord(**base)


class RecordTests(unittest.TestCase):
    def test_unknown_values_default_to_none_never_zero(self) -> None:
        r = record()
        for name in ("input_tokens", "output_tokens", "cached_tokens", "reasoning_tokens", "cost_usd", "ttft_ms", "error_type"):
            self.assertIsNone(getattr(r, name))

    def test_immutable(self) -> None:
        with self.assertRaises(dataclasses.FrozenInstanceError):
            record().user_id = "x"

    def test_zero_is_kept_as_observed(self) -> None:
        self.assertEqual(record(cached_tokens=0).cached_tokens, 0)

    def test_rejects_bad_values(self) -> None:
        bad = [
            dict(run_id="nope"), dict(at=float("nan")), dict(user_id=""), dict(user_id="a/b"), dict(user_id="x" * 65),
            dict(user_id="a@example.com"), dict(function="chat_turn"), dict(provider="openrouter"),
            dict(outcome="ok"), dict(model="../etc/passwd"), dict(model="has space"), dict(model="m" * 81),
            dict(duration_ms=-1), dict(duration_ms=1.5), dict(input_tokens=-1), dict(output_tokens=True),
            dict(cost_usd=-0.1), dict(cost_usd=float("inf")), dict(ttft_ms=-1),
            dict(outcome=CallOutcome.ERROR), dict(outcome=CallOutcome.ERROR, error_type="bad text!"),
            dict(error_type="ValueError"),
        ]
        for kw in bad:
            with self.subTest(kw=kw), self.assertRaises(ValueError):
                record(**kw)

    def test_error_needs_type(self) -> None:
        self.assertEqual(record(outcome=CallOutcome.ERROR, error_type="TimeoutError").error_type, "TimeoutError")

    def test_model_may_be_none(self) -> None:
        self.assertIsNone(record(model=None).model)

    def test_closed_vocabularies(self) -> None:
        self.assertEqual(
            {f.value for f in CallFunction},
            {"chat_turn", "associative", "compaction", "title", "reviewer", "explain", "dream", "task_worker",
             "embeddings", "transcription", "other"},
        )
        self.assertEqual({o.value for o in CallOutcome}, {"ok", "error", "cancelled", "abandoned"})
        self.assertIs(ModelProvider.normalize("something_else"), ModelProvider.OTHER)
        self.assertIs(ModelProvider.normalize("ollama"), ModelProvider.OLLAMA)

    def test_no_identity_or_content_fields(self) -> None:
        names = {f.name for f in dataclasses.fields(ModelCallRecord)}
        self.assertFalse(names & {"agent_id", "chat_id", "task_id", "content", "prompt", "response", "error"})


class StoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.store = ObservabilityStore(Path(self._tmp.name) / "obs" / "obs.db")

    def test_round_trip_keeps_nulls(self) -> None:
        a = record()
        b = record(
            function=CallFunction.EMBEDDINGS, provider=ModelProvider.OLLAMA, model=None, outcome=CallOutcome.ERROR,
            error_type="RuntimeError", input_tokens=5, output_tokens=0, cached_tokens=2, reasoning_tokens=1,
            cost_usd=0.002, ttft_ms=30,
        )
        self.assertEqual(self.store.insert_model_calls([a, b]), 2)
        self.assertEqual(self.store.list_model_calls(), [a, b])
        self.assertEqual(self.store.count_model_calls(RUN), 2)
        self.assertEqual(self.store.count_model_calls("c" * 32), 0)

    def test_indexes_exist_and_batch_is_atomic(self) -> None:
        import sqlite3
        from contextlib import closing
        with closing(sqlite3.connect(self.store.path)) as conn:
            names = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='index'")}
        self.assertTrue({"model_calls_at", "model_calls_user_at", "model_calls_run_at"} <= names)

        good = record()
        broken = object.__new__(ModelCallRecord)  # bypasses validation: the insert must fail as a whole
        with self.assertRaises(Exception):
            self.store.insert_model_calls([good, broken])
        self.assertEqual(self.store.count_model_calls(), 0)

    def test_migration_from_v2_is_additive(self) -> None:
        import sqlite3
        from contextlib import closing
        path = Path(self._tmp.name) / "old" / "obs.db"
        old = ObservabilityStore(path, migrations=obs.MIGRATIONS[:2])
        self.assertEqual(old.schema_version, 2)
        old.insert_http_samples([])
        new = ObservabilityStore(path)
        self.assertEqual(new.schema_version, obs.SCHEMA_VERSION)
        new.insert_model_calls([record()])
        self.assertEqual(new.count_model_calls(), 1)
        with closing(sqlite3.connect(path)) as conn:
            self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0], obs.SCHEMA_VERSION)


class WriterTests(unittest.TestCase):
    def test_both_kinds_share_one_queue_and_counters(self) -> None:
        from tests.observability.test_writer import sample
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        store = ObservabilityStore(Path(tmp.name) / "o" / "obs.db")
        w = MetricsWriter(store, flush_interval_s=0.02)
        w.start()
        self.assertTrue(w.record(sample(0)))
        self.assertTrue(w.record(record()))
        self.assertTrue(w.record(sample(1)))
        self.assertTrue(w.flush(5))
        health = w.health()
        self.assertEqual((health.written, health.dropped, health.queued), (3, 0, 0))
        self.assertEqual(store.count_http_samples(), 2)
        self.assertEqual(store.count_model_calls(), 1)
        w.stop()

    def test_a_failing_kind_does_not_lose_the_other(self) -> None:
        from tests.observability.test_writer import sample

        class Sink:
            def __init__(self) -> None:
                self.http = []

            def insert_http_samples(self, s):
                self.http += s
                return len(s)

            def insert_model_calls(self, c):
                raise RuntimeError("boom")

        sink = Sink()
        w = MetricsWriter(sink, flush_interval_s=0.02, retry_delay_s=0.0, max_attempts=2)
        w.start()
        w.record(sample(0))
        w.record(record())
        w.flush(5)
        health = w.health()
        self.assertEqual((health.written, health.dropped_failed, health.failed_batches), (1, 1, 1))
        self.assertEqual(len(sink.http), 1)
        w.stop()

    def test_unknown_type_and_incapable_sink_raise(self) -> None:
        class HttpOnly:
            def insert_http_samples(self, s):
                return len(s)

        w = MetricsWriter(HttpOnly())
        with self.assertRaises(TypeError):
            w.record(record())
        with self.assertRaises(TypeError):
            w.record("nope")


class FakeProvider:
    name = "openrouter"

    def __init__(self) -> None:
        self.closed = False
        self.raise_at: int | None = None
        self.usage: dict | None = {
            "prompt_tokens": 100, "completion_tokens": 20, "cost": 0.01,
            "prompt_tokens_details": {"cached_tokens": 40}, "completion_tokens_details": {"reasoning_tokens": 7},
        }

    def invoke(self, messages, model, stream=True, **kw):
        if not stream:
            return self._final(model)
        return self._gen(model)

    def _gen(self, model):
        try:
            for i, piece in enumerate(("a", "b", "c")):
                if self.raise_at == i:
                    raise ConnectionError("secret text in message")
                yield ("content", piece)
            yield self._final(model)
        finally:
            self.closed = True

    def _final(self, model):
        return {"reasoning": "", "response": "abc", "usage": self.usage, "model": model, "tool_calls": []}

    def invoke_sync(self, messages, model, **kw):
        return self._final(model)

    def invoke_embeddings(self, input, model, cancellation=None):
        return [[0.0]] * len(input)

    def transcribe(self, audio, fmt, *, model, **kw):
        return "text"

    def other(self):
        return "delegated"


class Ticker:
    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        self.now += 0.01
        return self.now


class ObserveTests(unittest.TestCase):
    def setUp(self) -> None:
        self.records: list[ModelCallRecord] = []
        self.rec = CallRecorder(RUN, self.records.append, clock=lambda: 1_800_000_000.0, monotonic=Ticker())
        self.fake = FakeProvider()
        self.p = self.rec.observe(self.fake)

    def test_non_stream_ok_reads_usage(self) -> None:
        with call_context("user-a", CallFunction.TITLE):
            out = self.p.invoke([], "vendor/m", stream=False)
        self.assertEqual(out["response"], "abc")
        (r,) = self.records
        self.assertEqual((r.function, r.provider, r.model, r.outcome), (CallFunction.TITLE, ModelProvider.OPENROUTER, "vendor/m", CallOutcome.OK))
        self.assertEqual((r.input_tokens, r.output_tokens, r.cached_tokens, r.reasoning_tokens, r.cost_usd), (100, 20, 40, 7, 0.01))
        self.assertEqual(r.duration_ms, 10)
        self.assertIsNone(r.ttft_ms)

    def test_missing_usage_is_none(self) -> None:
        for usage in (None, {}, {"prompt_tokens": "x", "completion_tokens": -1}):
            self.records.clear()
            self.fake.usage = usage
            with call_context("user-a", CallFunction.COMPACTION):
                self.p.invoke_sync([], "m")
            (r,) = self.records
            self.assertEqual((r.input_tokens, r.output_tokens, r.cached_tokens, r.reasoning_tokens, r.cost_usd), (None,) * 5)

    def test_non_stream_none_result(self) -> None:
        self.fake.invoke = lambda *a, **k: None
        with call_context("user-a", CallFunction.CHAT_TURN):
            self.assertIsNone(self.p.invoke([], "m", stream=False))
        self.assertEqual(self.records[0].outcome, CallOutcome.OK)
        self.assertIsNone(self.records[0].input_tokens)

    def test_stream_records_once_at_final_with_ttft(self) -> None:
        with call_context("user-a", CallFunction.CHAT_TURN):
            items = list(self.p.invoke([], "m"))
        self.assertEqual(len(items), 4)
        (r,) = self.records
        self.assertEqual((r.outcome, r.input_tokens, r.reasoning_tokens), (CallOutcome.OK, 100, 7))
        self.assertEqual(r.ttft_ms, 10)
        self.assertGreater(r.duration_ms, r.ttft_ms)

    def test_stream_closed_early_is_abandoned_and_closes_source(self) -> None:
        with call_context("user-a", CallFunction.CHAT_TURN):
            gen = self.p.invoke([], "m")
            self.assertEqual(next(gen), ("content", "a"))
            gen.close()
        (r,) = self.records
        self.assertEqual(r.outcome, CallOutcome.ABANDONED)
        self.assertIsNone(r.input_tokens)
        self.assertIsNotNone(r.ttft_ms)
        self.assertTrue(self.fake.closed)

    def test_stream_closed_after_final_is_still_ok_once(self) -> None:
        with call_context("user-a", CallFunction.CHAT_TURN):
            gen = self.p.invoke([], "m")
            for item in gen:
                if isinstance(item, dict):
                    break
            gen.close()
        self.assertEqual([r.outcome for r in self.records], [CallOutcome.OK])

    def test_stream_exception_midway_is_error_with_class_name_only(self) -> None:
        self.fake.raise_at = 1
        with call_context("user-a", CallFunction.CHAT_TURN), self.assertRaises(ConnectionError):
            list(self.p.invoke([], "m"))
        (r,) = self.records
        self.assertEqual((r.outcome, r.error_type), (CallOutcome.ERROR, "ConnectionError"))
        self.assertIsNone(r.input_tokens)
        self.assertNotIn("secret", repr(r))

    def test_cancellation_is_not_an_error(self) -> None:
        def cancelled(*a, **k):
            raise GenerationCancelled("stopped")
        self.fake.invoke_sync = cancelled
        with call_context("user-a", CallFunction.ASSOCIATIVE), self.assertRaises(GenerationCancelled):
            self.p.invoke_sync([], "m")
        (r,) = self.records
        self.assertEqual((r.outcome, r.error_type), (CallOutcome.CANCELLED, None))

    def test_asyncio_cancellation_is_cancelled(self) -> None:
        def cancelled(*a, **k):
            raise asyncio.CancelledError()
        self.fake.invoke_sync = cancelled
        with call_context("user-a", CallFunction.ASSOCIATIVE), self.assertRaises(asyncio.CancelledError):
            self.p.invoke_sync([], "m")
        self.assertEqual(self.records[0].outcome, CallOutcome.CANCELLED)

    def test_stream_cancelled_midway(self) -> None:
        def gen(*a, **k):
            yield ("content", "x")
            raise GenerationCancelled("stopped")
        self.fake.invoke = gen
        with call_context("user-a", CallFunction.CHAT_TURN), self.assertRaises(GenerationCancelled):
            list(self.p.invoke([], "m"))
        self.assertEqual(self.records[0].outcome, CallOutcome.CANCELLED)

    def test_multi_call_sums_do_not_double_count(self) -> None:
        with call_context("user-a", CallFunction.CHAT_TURN):
            list(self.p.invoke([], "m"))
            list(self.p.invoke([], "m"))
            self.fake.usage = {"prompt_tokens": 1}
            self.p.invoke_sync([], "m")
        self.assertEqual(len(self.records), 3)
        total = total_usage(self.records)
        self.assertEqual((total.input_tokens, total.output_tokens, total.cached_tokens), (201, 40, 80))
        self.assertAlmostEqual(total.cost_usd, 0.02)

    def test_usage_sum_keeps_unknown(self) -> None:
        self.assertEqual(Usage() + Usage(), Usage())
        self.assertEqual((Usage(input_tokens=1) + Usage()).input_tokens, 1)
        self.assertIsNone((Usage(input_tokens=1) + Usage()).output_tokens)

    def test_subscription_estimate_is_not_a_cost(self) -> None:
        self.fake.usage = {"prompt_tokens": 3, "completion_tokens": 4, "list_price_estimate_usd": 0.5}
        with call_context("user-a", CallFunction.CHAT_TURN):
            self.p.invoke_sync([], "m")
        self.assertIsNone(self.records[0].cost_usd)

    def test_embeddings_and_transcription_get_their_own_label_and_unknown_usage(self) -> None:
        with call_context("user-a", CallFunction.CHAT_TURN):
            self.assertEqual(len(self.p.invoke_embeddings(["a", "b"], "emb-model")), 2)
            self.assertEqual(self.p.transcribe("b64", "wav", model="stt/model"), "text")
            self.assertEqual(current_context().function, CallFunction.CHAT_TURN)  # label restored
        emb, stt = self.records
        self.assertEqual((emb.function, emb.model, emb.input_tokens), (CallFunction.EMBEDDINGS, "emb-model", None))
        self.assertEqual((stt.function, stt.model, stt.output_tokens), (CallFunction.TRANSCRIPTION, "stt/model", None))

    def test_no_context_passes_through_and_counts(self) -> None:
        self.assertEqual(self.p.invoke_sync([], "m")["response"], "abc")
        self.assertEqual(len(list(self.p.invoke([], "m"))), 4)
        self.assertEqual(self.records, [])
        self.assertEqual(self.rec.unattributed, 2)

    def test_bad_model_and_unknown_provider_are_normalised(self) -> None:
        self.fake.name = "custom"
        with call_context("user-a", CallFunction.OTHER):
            self.p.invoke_sync([], "bad model/../x")
        r = self.records[0]
        self.assertEqual((r.provider, r.model), (ModelProvider.OTHER, None))

    def test_invalid_user_is_rejected_not_recorded_and_call_still_works(self) -> None:
        with call_context("a@example.com", CallFunction.OTHER):
            self.assertEqual(self.p.invoke_sync([], "m")["response"], "abc")
        self.assertEqual((self.records, self.rec.rejected), ([], 1))

    def test_other_attributes_and_positional_args(self) -> None:
        self.assertEqual(self.p.other(), "delegated")
        with call_context("user-a", CallFunction.CHAT_TURN):
            self.p.invoke([], "pos/model", False)
        self.assertEqual(self.records[0].model, "pos/model")

    def test_sink_failure_never_reaches_the_caller(self) -> None:
        def boom(_):
            raise RuntimeError("sink down: secret")
        rec = CallRecorder(RUN, boom)
        p = rec.observe(self.fake)
        with call_context("user-a", CallFunction.CHAT_TURN):
            self.assertEqual(p.invoke_sync([], "m")["response"], "abc")
            self.assertEqual(len(list(p.invoke([], "m"))), 4)
            self.fake.raise_at = 0
            with self.assertRaises(ConnectionError):
                list(p.invoke([], "m"))
        self.assertEqual(rec.sink_errors, {"RuntimeError": 3})

    def test_stream_timing_starts_at_invoke_not_at_first_read(self) -> None:
        with call_context("user-a", CallFunction.CHAT_TURN):
            gen = self.p.invoke([], "m")
            for _ in range(5):
                self.rec._monotonic()  # time passes before anyone reads
            next(gen)
            list(gen)
        (r,) = self.records
        self.assertGreaterEqual(r.ttft_ms, 60)

    def test_invoke_raising_before_the_generator_is_an_error_record(self) -> None:
        def broken(*a, **k):
            raise ValueError("bad request")
        self.fake.invoke = broken
        with call_context("user-a", CallFunction.CHAT_TURN), self.assertRaises(ValueError):
            self.p.invoke([], "m")
        (r,) = self.records
        self.assertEqual((r.outcome, r.error_type), (CallOutcome.ERROR, "ValueError"))

    def test_invoke_cancelled_before_the_generator(self) -> None:
        def cancelled(*a, **k):
            raise GenerationCancelled("stopped")
        self.fake.invoke = cancelled
        with call_context("user-a", CallFunction.CHAT_TURN), self.assertRaises(GenerationCancelled):
            self.p.invoke([], "m")
        self.assertEqual(self.records[0].outcome, CallOutcome.CANCELLED)

    def test_stream_never_read_then_closed_is_one_abandoned_record(self) -> None:
        with call_context("user-a", CallFunction.CHAT_TURN):
            gen = self.p.invoke([], "m")
        gen.close()
        gen.close()
        self.assertEqual([r.outcome for r in self.records], [CallOutcome.ABANDONED])
        self.assertIsNone(self.records[0].ttft_ms)

    def test_final_dict_then_early_close_is_exactly_one_ok_record(self) -> None:
        from contextlib import closing
        with call_context("user-a", CallFunction.CHAT_TURN):
            with closing(self.p.invoke([], "m")) as gen:
                for item in gen:
                    if isinstance(item, dict):
                        break  # consumer stops right after the final result
            gen.close()
        self.assertEqual([(r.outcome, r.input_tokens) for r in self.records], [(CallOutcome.OK, 100)])
        self.assertTrue(self.fake.closed)

    def test_stream_dropped_without_close_is_still_one_record(self) -> None:
        import gc
        with call_context("user-a", CallFunction.CHAT_TURN):
            gen = self.p.invoke([], "m")
            next(gen)
        del gen
        gc.collect()
        self.assertEqual([r.outcome for r in self.records], [CallOutcome.ABANDONED])


class ContextTests(unittest.TestCase):
    def test_context_resets_and_nests(self) -> None:
        self.assertIsNone(current_context())
        with call_context("user-a", CallFunction.CHAT_TURN):
            with call_context("user-a", CallFunction.TITLE):
                self.assertEqual(current_context().function, CallFunction.TITLE)
            self.assertEqual(current_context().function, CallFunction.CHAT_TURN)
        self.assertIsNone(current_context())

    def test_plain_thread_and_executor_do_not_inherit_but_bind_does(self) -> None:
        seen: dict[str, object] = {}
        with call_context("user-a", CallFunction.REVIEWER):
            t = threading.Thread(target=lambda: seen.__setitem__("plain", current_context()))
            t.start()
            t.join()
            t = threading.Thread(target=bind(lambda: seen.__setitem__("bound", current_context())))
            t.start()
            t.join()
            with ThreadPoolExecutor(1) as pool:
                seen["pool"] = pool.submit(lambda: current_context()).result()
                seen["pool_bound"] = pool.submit(bind(current_context)).result()
        self.assertIsNone(seen["plain"])
        self.assertIsNone(seen["pool"])
        self.assertEqual(seen["bound"].function, CallFunction.REVIEWER)
        self.assertEqual(seen["pool_bound"].user_id, "user-a")

    def test_bound_context_is_a_snapshot(self) -> None:
        with call_context("user-a", CallFunction.DREAM):
            fn = bind(current_context)
        self.assertEqual(fn().function, CallFunction.DREAM)
        self.assertIsNone(current_context())

    def test_invalid_function_label_raises(self) -> None:
        with self.assertRaises(ValueError):
            with call_context("user-a", "free text"):
                pass


if __name__ == "__main__":
    unittest.main()
