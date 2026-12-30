"""Prompt-cache retention per chat call: measured in memory, stored as a class and numbers only."""
from __future__ import annotations

import sqlite3
import tempfile
import threading
import unittest
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace

from src.agent.agent import Agent
import src.agent.agent as agent_module
from src.observability import store as obs
from src.observability.cache_chain import CacheChain
from src.observability.model_calls import CallRecorder, Usage, call_context
from src.observability.records import (
    CacheBasis, CacheClass, CacheStep, CallFunction, CallOutcome, ModelCallRecord, ModelProvider,
)
from src.observability.store import ObservabilityStore
from src.providers.claude_subscription.provider import _usage as claude_usage

RUN = "d" * 32
CLAUDE, GPT, ROUTER = "claude_subscription", "chatgpt_subscription", "openrouter"


class Provider:
    def __init__(self, name: str) -> None:
        self.name = name


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def usage_dict(inp, read=None, write=None) -> dict:
    details = {k: v for k, v in (("cached_tokens", read), ("cache_write_tokens", write)) if v is not None}
    return {"prompt_tokens": inp, "completion_tokens": 1, "prompt_tokens_details": details}


class Case(unittest.TestCase):
    def setUp(self) -> None:
        self.records: list[ModelCallRecord] = []
        self.clock = Clock()
        self.recorder = CallRecorder(RUN, self.records.append, monotonic=self.clock)
        self.chain = CacheChain()

    def call(self, provider=CLAUDE, usage=None, *, model="m1", tools_key=1, fail=None, chain=None, gap=0.0, new_turn=False):
        chain = chain or self.chain
        if new_turn:
            chain.begin_turn()
        self.clock.now += gap
        with call_context("user-a", CallFunction.CHAT_TURN, chain=chain, tools_key=tools_key):
            def fn():
                if fail:
                    raise fail
                return {"usage": usage}
            try:
                self.recorder.call(Provider(provider), model, fn)
            except Exception:  # noqa: BLE001
                pass
        return self.records[-1]


class ChainTests(Case):
    def test_claude_retention_uses_read_plus_write_of_the_previous_call(self) -> None:
        first = self.call(usage=usage_dict(1000, 0, 800), new_turn=True)
        self.assertEqual((first.cache_class, first.cache_step), (CacheClass.INITIAL, CacheStep.NEW_TURN))
        self.assertIsNone(first.cache_prior_tokens)
        second = self.call(usage=usage_dict(1200, 700, 50), gap=30)
        self.assertEqual(second.cache_class, CacheClass.COMPARABLE)
        self.assertEqual(second.cache_step, CacheStep.TOOL_FOLLOWUP)
        self.assertEqual((second.cache_prior_tokens, second.cache_basis), (800, CacheBasis.READ_WRITE))
        self.assertEqual((second.cached_tokens, second.cache_write_tokens, second.input_tokens), (700, 50, 1200))
        self.assertEqual(second.cache_gap_s, 30)

    def test_new_turn_after_a_reply_is_marked_new_turn(self) -> None:
        self.call(usage=usage_dict(10, 0, 10), new_turn=True)
        again = self.call(usage=usage_dict(20, 10, 0), new_turn=True, gap=500)
        self.assertEqual((again.cache_class, again.cache_step), (CacheClass.COMPARABLE, CacheStep.NEW_TURN))
        self.assertEqual(again.cache_gap_s, 500)

    def test_raw_ratio_above_one_is_kept(self) -> None:
        self.call(usage=usage_dict(10, 0, 10))
        r = self.call(usage=usage_dict(500, 400, 0))
        self.assertEqual((r.cached_tokens, r.cache_prior_tokens), (400, 10))

    def test_real_zero_is_kept_and_missing_is_not_zero(self) -> None:
        self.call(usage=usage_dict(100, 0, 100))
        zero = self.call(usage=usage_dict(100, 0, 100))
        self.assertEqual((zero.cache_class, zero.cached_tokens), (CacheClass.COMPARABLE, 0))
        missing = self.call(usage=usage_dict(100))
        self.assertIsNone(missing.cached_tokens)
        self.assertEqual(missing.cache_class, CacheClass.CURRENT_UNREPORTED)
        self.assertIsNone(missing.cache_prior_tokens)

    def test_claude_prior_needs_both_read_and_write(self) -> None:
        self.call(usage=usage_dict(100, 50))  # write missing
        r = self.call(usage=usage_dict(100, 50, 0))
        self.assertEqual(r.cache_class, CacheClass.PRIOR_UNREPORTED)
        self.call(usage=usage_dict(100, None, 20))  # read missing
        r = self.call(usage=usage_dict(100, 50, 0))
        self.assertEqual(r.cache_class, CacheClass.PRIOR_UNREPORTED)

    def test_prior_with_nothing_cached_is_empty_not_a_divide(self) -> None:
        self.call(usage=usage_dict(100, 0, 0))
        self.assertEqual(self.call(usage=usage_dict(100, 0, 0)).cache_class, CacheClass.PRIOR_EMPTY)

    def test_chatgpt_uses_prior_input_as_a_proxy_only_when_prior_reported_a_read(self) -> None:
        self.call(GPT, usage_dict(2000, 1500))
        r = self.call(GPT, usage_dict(2500, 1900))
        self.assertEqual((r.cache_class, r.cache_prior_tokens, r.cache_basis), (CacheClass.COMPARABLE, 2000, CacheBasis.INPUT_PROXY))
        self.call(GPT, usage_dict(2500))  # no read reported
        self.assertEqual(self.call(GPT, usage_dict(2600, 2000)).cache_class, CacheClass.PRIOR_UNREPORTED)

    def test_other_providers_are_not_compared(self) -> None:
        self.call(ROUTER, usage_dict(100, 10))
        r = self.call(ROUTER, usage_dict(100, 10))
        self.assertEqual(r.cache_class, CacheClass.UNSUPPORTED_PROVIDER)
        self.assertIsNone(r.cache_prior_tokens)

    def test_changed_model_provider_or_tools_are_not_comparable(self) -> None:
        self.call(usage=usage_dict(100, 0, 100))
        self.assertEqual(self.call(usage=usage_dict(100, 50, 0), model="m2").cache_class, CacheClass.MODEL_CHANGED)
        self.assertEqual(self.call(GPT, usage_dict(100, 50), model="m2").cache_class, CacheClass.PROVIDER_CHANGED)
        self.assertEqual(self.call(GPT, usage_dict(100, 50), model="m2", tools_key=2).cache_class, CacheClass.TOOLS_CHANGED)
        # the new call is the baseline: the next one with the same shape compares again
        self.assertEqual(self.call(GPT, usage_dict(100, 50), model="m2", tools_key=2).cache_class, CacheClass.COMPARABLE)

    def test_failure_breaks_the_chain_and_pairs_nothing_around_it(self) -> None:
        self.call(usage=usage_dict(100, 0, 100))
        failed = self.call(fail=RuntimeError("boom"))
        self.assertEqual((failed.cache_class, failed.outcome), (CacheClass.CALL_INCOMPLETE, CallOutcome.ERROR))
        after = self.call(usage=usage_dict(100, 90, 0))
        self.assertEqual(after.cache_class, CacheClass.AFTER_INCOMPLETE)
        self.assertEqual(self.call(usage=usage_dict(100, 90, 0)).cache_class, CacheClass.COMPARABLE)

    def test_ok_without_usage_breaks_the_chain(self) -> None:
        self.call(usage=usage_dict(100, 0, 100))
        self.assertEqual(self.call(usage=None).cache_class, CacheClass.USAGE_UNKNOWN)
        self.assertEqual(self.call(usage=usage_dict(100, 90, 0)).cache_class, CacheClass.AFTER_INCOMPLETE)

    def test_reset_marks_the_next_call(self) -> None:
        self.call(usage=usage_dict(100, 0, 100))
        self.chain.reset(CacheClass.AFTER_COMPACTION)
        self.assertEqual(self.call(usage=usage_dict(50, 0, 50)).cache_class, CacheClass.AFTER_COMPACTION)
        self.assertEqual(self.call(usage=usage_dict(50, 40, 0)).cache_class, CacheClass.COMPARABLE)

    def test_clear_starts_a_new_conversation(self) -> None:
        self.call(usage=usage_dict(100, 0, 100))
        self.chain.clear()
        self.assertEqual(self.call(usage=usage_dict(100, 90, 0), new_turn=True).cache_class, CacheClass.INITIAL)

    def test_chains_do_not_cross_talk(self) -> None:
        other = CacheChain()
        self.call(usage=usage_dict(100, 0, 100))
        self.assertEqual(self.call(usage=usage_dict(100, 90, 0), chain=other).cache_class, CacheClass.INITIAL)
        self.assertEqual(self.call(usage=usage_dict(100, 90, 0)).cache_class, CacheClass.COMPARABLE)

    def test_concurrent_agents_keep_separate_chains(self) -> None:
        chains = [CacheChain() for _ in range(8)]
        records: list = []
        lock = threading.Lock()
        recorder = CallRecorder(RUN, lambda r: (lock.acquire(), records.append(r), lock.release()))

        def run(chain: CacheChain) -> None:
            for _ in range(20):
                with call_context("user-a", CallFunction.CHAT_TURN, chain=chain, tools_key=1):
                    recorder.call(Provider(CLAUDE), "m1", lambda: {"usage": usage_dict(100, 50, 50)})
        threads = [threading.Thread(target=run, args=(c,)) for c in chains]
        [t.start() for t in threads]
        [t.join(10) for t in threads]
        self.assertEqual(len(records), 160)
        self.assertEqual(sum(r.cache_class is CacheClass.INITIAL for r in records), 8)
        self.assertEqual(sum(r.cache_class is CacheClass.COMPARABLE for r in records), 152)

    def test_calls_without_a_chain_carry_no_cache_figures(self) -> None:
        with call_context("user-a", CallFunction.TITLE):
            self.recorder.call(Provider(CLAUDE), "m1", lambda: {"usage": usage_dict(100, 50, 50)})
        r = self.records[-1]
        self.assertIsNone(r.cache_class)
        self.assertEqual(r.cache_write_tokens, 50)  # a reported figure is kept for any call; only the class needs a chain

    def test_a_chain_failure_never_loses_the_record(self) -> None:
        class Broken(CacheChain):
            def observe(self, *a, **k):
                raise RuntimeError("bug")
        r = self.call(usage=usage_dict(100, 0, 100), chain=Broken())
        self.assertIsNone(r.cache_class)
        self.assertEqual(self.recorder.cache_errors, 1)
        self.assertEqual(r.input_tokens, 100)


class RecordTests(unittest.TestCase):
    def rec(self, **kw) -> ModelCallRecord:
        base = dict(
            run_id=RUN, at=1.0, user_id="user-a", function=CallFunction.CHAT_TURN, provider=ModelProvider.CLAUDE_SUBSCRIPTION,
            model="m", outcome=CallOutcome.OK, duration_ms=1,
        )
        base.update(kw)
        return ModelCallRecord(**base)

    def test_validation(self) -> None:
        ok = dict(cache_class=CacheClass.COMPARABLE, cache_prior_tokens=5, cache_basis=CacheBasis.READ_WRITE)
        self.rec(**ok)
        for kw in (
            dict(cache_prior_tokens=5), dict(cache_class=CacheClass.COMPARABLE), dict(cache_gap_s=1.0),
            dict(cache_class=CacheClass.INITIAL, cache_prior_tokens=5, cache_basis=CacheBasis.READ_WRITE),
            dict(cache_class="comparable"), dict(cache_class=CacheClass.INITIAL, cache_gap_s=-1.0),
            dict(cache_class=CacheClass.INITIAL, cache_gap_s=float("nan")), dict(cache_write_tokens=-1),
            dict(cache_class=CacheClass.COMPARABLE, cache_prior_tokens=5),
        ):
            with self.subTest(kw=kw), self.assertRaises(ValueError):
                self.rec(**kw)


class StoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.path = Path(self._tmp.name) / "obs.db"

    def test_round_trip(self) -> None:
        store = ObservabilityStore(self.path)
        r = ModelCallRecord(
            RUN, 1.0, "user-a", CallFunction.CHAT_TURN, ModelProvider.CLAUDE_SUBSCRIPTION, "m", CallOutcome.OK, 5, 100, 1, 90,
            cache_write_tokens=0, cache_prior_tokens=80, cache_basis=CacheBasis.READ_WRITE,
            cache_class=CacheClass.COMPARABLE, cache_step=CacheStep.TOOL_FOLLOWUP, cache_gap_s=2.5,
        )
        bare = ModelCallRecord(RUN, 2.0, "user-a", CallFunction.TITLE, ModelProvider.OTHER, None, CallOutcome.OK, 5)
        store.insert_model_calls([r, bare])
        self.assertEqual(store.list_model_calls(), [r, bare])

    def test_old_database_upgrades_and_keeps_old_rows(self) -> None:
        old = ObservabilityStore(self.path, migrations=obs.MIGRATIONS[:-1])
        with closing(sqlite3.connect(self.path)) as conn, conn:  # a row written by the code before this schema
            conn.execute(
                "INSERT INTO model_calls (run_id, at, user_id, function, provider, model, outcome, duration_ms, input_tokens)"
                " VALUES (?, 1.0, 'user-a', 'title', 'other', 'm', 'ok', 5, 7)", (RUN,),
            )
        new = ObservabilityStore(self.path)
        self.assertEqual(new.schema_version, obs.SCHEMA_VERSION)
        (kept,) = new.list_model_calls()
        self.assertEqual(kept.input_tokens, 7)
        for name in ("cache_write_tokens", "cache_prior_tokens", "cache_basis", "cache_class", "cache_step", "cache_gap_s"):
            self.assertIsNone(getattr(kept, name))

    def test_failed_migration_rolls_back_and_can_be_retried(self) -> None:
        ObservabilityStore(self.path, migrations=obs.MIGRATIONS[:-1])
        broken = (*obs.MIGRATIONS[:-1], ("ALTER TABLE model_calls ADD COLUMN cache_write_tokens INTEGER", "THIS IS NOT SQL"))
        with self.assertRaises(Exception):
            ObservabilityStore(self.path, migrations=broken)
        with closing(sqlite3.connect(self.path)) as conn:
            self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0], len(obs.MIGRATIONS) - 1)
            cols = {r[1] for r in conn.execute("PRAGMA table_info(model_calls)")}
        self.assertNotIn("cache_write_tokens", cols)
        self.assertEqual(ObservabilityStore(self.path).schema_version, obs.SCHEMA_VERSION)

    def test_stored_columns_hold_no_identity_or_content(self) -> None:
        ObservabilityStore(self.path)
        with closing(sqlite3.connect(self.path)) as conn:
            cols = [r[1] for r in conn.execute("PRAGMA table_info(model_calls)")]
        self.assertEqual([c for c in cols if c.startswith("cache_")], [
            "cache_write_tokens", "cache_prior_tokens", "cache_basis", "cache_class", "cache_step", "cache_gap_s",
        ])
        self.assertFalse({"chat_id", "hash", "tool", "tools", "prior_at", "prior_id"} & set(cols))


class UsageTests(unittest.TestCase):
    def test_usage_reads_cache_write_only_when_reported(self) -> None:
        self.assertEqual(Usage.from_api(usage_dict(10, 5, 3)).cache_write_tokens, 3)
        self.assertIsNone(Usage.from_api(usage_dict(10, 5)).cache_write_tokens)
        self.assertEqual(Usage.from_api(usage_dict(10, 5, 0)).cache_write_tokens, 0)

    def test_claude_adapter_does_not_manufacture_missing_cache_fields(self) -> None:
        admission = SimpleNamespace(used=1, denied=0, unrestored=None)
        full = claude_usage({"input_tokens": 10, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 4}, None, admission)
        self.assertEqual(full["prompt_tokens_details"], {"cached_tokens": 0, "cache_write_tokens": 4})
        self.assertEqual(full["prompt_tokens"], 14)
        bare = claude_usage({"input_tokens": 10, "cache_read_input_tokens": 3}, None, admission)
        self.assertEqual(bare["prompt_tokens_details"], {"cached_tokens": 3})
        self.assertEqual(claude_usage({"input_tokens": 10}, None, admission)["prompt_tokens_details"], {})


class AgentLifecycleTests(unittest.TestCase):
    def test_tool_fingerprint_follows_the_definitions_not_the_list_object(self) -> None:
        a = SimpleNamespace()
        one = [{"name": "t", "x": 1}]
        self.assertEqual(Agent._tools_fingerprint(a, one), Agent._tools_fingerprint(a, [dict(one[0])]))
        self.assertEqual(Agent._tools_fingerprint(a, one), Agent._tools_fingerprint(a, [{"x": 1, "name": "t"}]))
        self.assertNotEqual(Agent._tools_fingerprint(a, one), Agent._tools_fingerprint(a, [{"name": "t", "x": 2}]))
        self.assertEqual(Agent._tools_fingerprint(a, None), 0)
        one[0]["x"] = 5  # a list changed in place is seen as changed
        self.assertNotEqual(Agent._tools_fingerprint(a, one), Agent._tools_fingerprint(a, [{"name": "t", "x": 1}]))

    def test_fingerprint_never_raises(self) -> None:
        class Bad:
            def __str__(self):
                raise ValueError("no")
        circular: dict = {}
        circular["self"] = circular
        for tools in ([{"x": circular}], [{"x": Bad()}], [{1: 1, "a": 2}]):
            with self.subTest(tools=tools):
                stub = SimpleNamespace(config=SimpleNamespace(user_id="user-a"))
                with self.assertLogs(agent_module.logger, level="DEBUG") as logged:
                    self.assertIsNone(Agent._tools_fingerprint(stub, tools))
                self.assertIn("agent.cache.fingerprint_failed", logged.output[0])
                self.assertEqual(logged.records[0].getMessage(), "agent.cache.fingerprint_failed")

    def test_model_call_survives_an_unserialisable_tool_even_without_a_recorder(self) -> None:
        circular: dict = {}
        circular["self"] = circular
        agent = SimpleNamespace(config=SimpleNamespace(user_id="user-a"), _task=None, _cache_chain=CacheChain())
        agent._tools_fingerprint = lambda tools: Agent._tools_fingerprint(agent, tools)
        with Agent._model_call(agent, [{"x": circular}]):
            pass  # no recorder installed: a no-op context, and no exception


if __name__ == "__main__":
    unittest.main()




from tests.observability.test_model_call_wiring import ObservedFixture  # noqa: E402


class ServiceFlow(ObservedFixture):
    """Real Agent and ChatService with fake providers: chains follow the agent, never cross chats or agents."""

    figures = [(1000, 0, 800), (1200, 700, 100), (1500, 900, 0), (900, 0, 900)]

    def setUp(self) -> None:
        super().setUp()
        self.seen = iter(())
        for key, provider in self.providers.items():
            provider._provider.name = CLAUDE
            real = provider._provider.invoke.side_effect

            def respond(messages, model, *, _real=real, **kw):
                stream = kw.get("stream", True)
                items = list(_real(messages, model, **{k: v for k, v in kw.items() if k != "stream"}))
                inp, read, write = next(self.seen)
                final = {"response": "ok", "usage": usage_dict(inp, read, write)}
                if stream:
                    return iter([*[i for i in items if isinstance(i, tuple)], final])
                return final
            provider._provider.invoke.side_effect = respond
        self.records.clear()

    def feed(self, *figures) -> None:
        self.seen = iter(figures)

    def test_streamed_turns_of_one_chat_are_chained_and_new_chats_start_over(self) -> None:
        self.feed(*self.figures)
        list(self._send("one"))
        list(self._send("two"))
        other = self.service.create_chat("user-one", "agent-one")["id"]
        list(self._send("three", chat=other))
        list(self._send("four", chat=other, stream=False))
        got = [(r.cache_class, r.cache_step, r.cache_prior_tokens) for r in self.records]
        self.assertEqual(got, [
            (CacheClass.INITIAL, CacheStep.NEW_TURN, None),
            (CacheClass.COMPARABLE, CacheStep.NEW_TURN, 800),
            (CacheClass.INITIAL, CacheStep.NEW_TURN, None),
            (CacheClass.COMPARABLE, CacheStep.NEW_TURN, 900),
        ])
        self.assertEqual([r.cache_write_tokens for r in self.records], [800, 100, 0, 900])
        self.assertNoCanary()

    def test_two_agents_in_turn_do_not_share_a_chain(self) -> None:
        self.feed((100, 0, 100), (100, 90, 0), (100, 0, 100))
        list(self._send("a1"))
        list(self.service.send("user-one", "agent-two", self.service.create_chat("user-one", "agent-two")["id"], "b1"))
        list(self._send("a2"))
        self.assertEqual(
            [r.cache_class for r in self.records], [CacheClass.INITIAL, CacheClass.INITIAL, CacheClass.COMPARABLE],
        )

    def test_a_failed_turn_breaks_the_chain(self) -> None:
        self.feed((100, 0, 100), (100, 90, 0), (100, 90, 0))
        list(self._send("one"))
        with self.assertRaises(RuntimeError):
            list(self._send("fail"))
        list(self._send("three"))
        list(self._send("four"))
        self.assertEqual(
            [r.cache_class for r in self.records],
            [CacheClass.INITIAL, CacheClass.CALL_INCOMPLETE, CacheClass.AFTER_INCOMPLETE, CacheClass.COMPARABLE],
        )

    def test_opening_another_chat_on_the_same_agent_resets_the_chain(self) -> None:
        self.feed((100, 0, 100), (100, 90, 0))
        list(self._send("one"))
        agent = self.agents[("user-one", "agent-one")]
        agent.open_chat(self.service.create_chat("user-one", "agent-one")["id"])
        list(agent.invoke("two", stream=True))
        self.assertEqual([r.cache_class for r in self.records], [CacheClass.INITIAL, CacheClass.INITIAL])

    def test_a_real_compaction_makes_the_next_call_not_comparable(self) -> None:
        from src.config.models import CompactionConfig
        self.compaction = CompactionConfig(model=None, mode="tokens", trigger=10_000_000, keep_recent=0)
        self.feed((100, 0, 100), (100, 90, 0), (100, 90, 0), (100, 90, 0))
        for i in range(3):
            list(self._send(f"message {i}"))
        agent = self.agents[("user-one", "agent-one")]
        agent.config.compaction = self.compaction
        agent.provider._provider.context_window.return_value = 40_000
        summary = {"response": "summary", "usage": usage_dict(10, 0, 0)}
        agent.provider._provider.invoke.side_effect = lambda *a, **k: summary
        self.assertIsNotNone(agent.compact(manual=True))
        self.records.clear()
        agent.provider._provider.invoke.side_effect = lambda *a, **k: iter([("content", "x"), {"usage": usage_dict(100, 90, 0)}])
        list(agent.invoke("after", stream=True))
        list(agent.invoke("again", stream=True))
        classes = [(r.function, r.cache_class) for r in self.records]
        self.assertEqual(classes, [
            (CallFunction.CHAT_TURN, CacheClass.AFTER_COMPACTION), (CallFunction.CHAT_TURN, CacheClass.COMPARABLE),
        ])


class ToolRounds(ObservedFixture):
    """A reply with a tool round: the follow-up call is chained to the first one, in both stream modes."""

    def setUp(self) -> None:
        super().setUp()
        for provider in self.providers.values():
            provider._provider.name = CLAUDE
        self.agent_key = ("user-one", "agent-one")
        self.spec = [{"type": "function", "function": {"name": "probe", "parameters": {"type": "object", "properties": {}}}}]

    def script(self, *rounds, stream: bool) -> None:
        """Every provider call returns the next (final dict) of `rounds`."""
        it = iter(rounds)

        def respond(messages, model, **kw):
            final = next(it)
            return iter([("content", "x"), final]) if kw.get("stream", True) else final
        self.providers[self.agent_key]._provider.invoke.side_effect = respond

    def run_turn(self, stream: bool) -> None:
        tool = {"response": "", "tool_calls": [{"id": "c1", "name": "probe", "arguments": {}}], "usage": usage_dict(1000, 0, 900)}
        done = {"response": "done", "usage": usage_dict(1300, 850, 100)}
        self.script(tool, done, stream=stream)
        list(self._send("go", stream=stream))  # builds the agent
        self.records.clear()
        agent = self.agents[self.agent_key]
        agent._tool_specs = self.spec
        self.script(tool, done, tool, done, stream=stream)
        list(self._send("again", stream=stream))

    def check(self, stream: bool) -> None:
        self.run_turn(stream)
        got = [(r.cache_class, r.cache_step, r.cache_prior_tokens, r.cache_basis) for r in self.records]
        self.assertEqual(len(got), 2, got)
        # the first call of the second turn follows a reply whose last call carried no tool specs: tools changed
        self.assertEqual(got[0][1], CacheStep.NEW_TURN)
        self.assertEqual(got[1], (CacheClass.COMPARABLE, CacheStep.TOOL_FOLLOWUP, 900, CacheBasis.READ_WRITE))
        self.assertEqual([r.function for r in self.records], [CallFunction.CHAT_TURN] * 2)

    def test_stream(self) -> None:
        self.check(True)

    def test_non_stream(self) -> None:
        self.check(False)


class ModelAndProviderChanges(Case):
    def test_unsafe_model_ids_are_never_comparable_even_when_both_sanitise_to_none(self) -> None:
        self.call(usage=usage_dict(100, 0, 100), model="bad id one")
        r = self.call(usage=usage_dict(100, 90, 0), model="bad id two")
        self.assertEqual((r.model, r.cache_class), (None, CacheClass.MODEL_UNKNOWN))
        same = self.call(usage=usage_dict(100, 90, 0), model="bad id two")
        self.assertEqual(same.cache_class, CacheClass.MODEL_UNKNOWN)  # even the same unsafe id is not trusted
        self.assertEqual(self.call(usage=usage_dict(100, 90, 0), model="m1").cache_class, CacheClass.MODEL_UNKNOWN)
        self.assertEqual(self.call(usage=usage_dict(100, 90, 0), model="m1").cache_class, CacheClass.COMPARABLE)

    def test_unknown_tool_fingerprint_is_not_comparable(self) -> None:
        self.call(usage=usage_dict(100, 0, 100), tools_key=None)
        self.assertEqual(self.call(usage=usage_dict(100, 90, 0), tools_key=None).cache_class, CacheClass.TOOLS_UNKNOWN)
        self.assertEqual(self.call(usage=usage_dict(100, 90, 0), tools_key=3).cache_class, CacheClass.TOOLS_UNKNOWN)
        self.assertEqual(self.call(usage=usage_dict(100, 90, 0), tools_key=3).cache_class, CacheClass.COMPARABLE)

    def test_legitimate_switches_rebaseline_then_compare_again(self) -> None:
        self.call(CLAUDE, usage_dict(100, 0, 100), model="m1")
        for provider, model, expected in (
            (CLAUDE, "m2", CacheClass.MODEL_CHANGED), (GPT, "m2", CacheClass.PROVIDER_CHANGED),
            (CLAUDE, "m1", CacheClass.PROVIDER_CHANGED), (CLAUDE, "m1", CacheClass.COMPARABLE),
        ):
            with self.subTest(provider=provider, model=model):
                self.assertEqual(self.call(provider, usage_dict(100, 90, 10), model=model).cache_class, expected)
