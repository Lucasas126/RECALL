"""Associative step recording through the real recall(), RecallJob and Agent paths, with fake providers and index."""
from __future__ import annotations

import threading
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from src.agent import associative
from src.observability.records import StepKind, StepOutcome
from src.observability.steps import StepRecorder, install_step_recorder, uninstall_step_recorder
from src.providers.cancellation import CancellationToken, GenerationCancelled
from src.providers.provider import LLMProvider
from tests.agent import test_associative_parallel as parallel

RUN = "f" * 32
CANARY = "CANARY-5b1e77-do-not-record"
HIT = {"address": f"notes:{CANARY}.md", "context": CANARY, "body": f"fragment {CANARY}", "document": "", "score": 0.9}
LOW = {"address": "notes:low.md", "context": "", "body": f"weak {CANARY}", "document": "", "score": 0.0}


class StepCase(unittest.TestCase):
    def setUp(self) -> None:
        self.rows: list = []
        self.recorder = StepRecorder(RUN, self.rows.append)
        install_step_recorder(self.recorder)
        self.addCleanup(uninstall_step_recorder, self.recorder)

    def pairs(self) -> list[tuple[str, str, int | None]]:
        return [(r.step.value, r.outcome.value, r.count) for r in self.rows]

    def assertNoCanary(self) -> None:
        self.assertNotIn(CANARY, repr(self.rows))

    def agent(self, found=None, *, mode="llm", parallel_mode=True, model_text=f"cats {CANARY[:6]}", search_error=None):
        def query_memory(query, top_k, *, exclude_chat=None, cancellation=None):
            if search_error is not None:
                raise search_error
            return list(found or [])

        provider = Mock(spec=LLMProvider)

        def stream(*args, **kwargs):
            yield "content", model_text
            yield {"response": model_text}

        provider.invoke.side_effect = stream
        agent = SimpleNamespace(
            config=SimpleNamespace(user_id="user-a", associative_memory=mode), messages=[{"role": "system", "content": "s"}],
            query_memory=query_memory, _assoc_parallel=parallel_mode, provider=provider,
        )
        patcher = patch.object(associative, "_query_model", return_value=(provider, "vendor/small", False))
        patcher.start()
        self.addCleanup(patcher.stop)
        return agent

    def job(self, agent, text=f"my {CANARY}") -> associative.RecallJob:
        job = associative.RecallJob(agent, [], text).start()
        self.assertTrue(job.wait(5))
        return job


class OutcomeTests(StepCase):
    def test_none_answer_is_declined_without_count(self) -> None:
        self.job(self.agent(model_text="NONE"))
        self.assertEqual(self.pairs(), [("associative", "declined", None)])
        self.assertEqual(self.rows[0].kind, "parallel")

    def test_unusable_output_is_discarded_not_declined(self) -> None:
        self.job(self.agent(model_text=f"## {CANARY} heading"))
        self.assertEqual(self.pairs(), [("associative", "discarded", None)])
        self.assertNoCanary()

    def test_no_match_counts_zero_and_records_the_search(self) -> None:
        self.job(self.agent([LOW]))
        self.assertEqual(self.pairs(), [("associative_search", "ok", 1), ("associative", "no_match", 0)])

    def test_found_counts_the_selected_hits_not_the_candidates(self) -> None:
        self.job(self.agent([HIT, LOW]))
        self.assertEqual(self.pairs(), [("associative_search", "ok", 2), ("associative", "found", 1)])
        self.assertNoCanary()

    def test_error_keeps_the_class_name_only(self) -> None:
        with self.assertLogs("recall", level="ERROR"):
            self.job(self.agent(search_error=RuntimeError(f"index offline {CANARY}")))
        self.assertEqual(self.pairs(), [("associative_search", "error", None), ("associative", "error", None)])
        self.assertEqual({r.error_type for r in self.rows}, {"RuntimeError"})
        self.assertNoCanary()

    def test_cancelled_search_and_job(self) -> None:
        self.job(self.agent(search_error=GenerationCancelled()))
        self.assertEqual(self.pairs(), [("associative_search", "cancelled", None), ("associative", "cancelled", None)])

    def test_cancelled_while_proposing(self) -> None:
        agent = self.agent()
        agent.provider.invoke.side_effect = GenerationCancelled()
        self.job(agent)
        self.assertEqual(self.pairs(), [("associative", "cancelled", None)])

    def test_question_only_mode_has_no_query_model_and_empty_question_is_declined(self) -> None:
        self.job(self.agent([HIT], mode="question_only"), "   ")
        self.assertEqual(self.pairs(), [("associative", "declined", None)])
        agent = self.agent([HIT], mode="question_only")
        self.job(agent)
        self.assertEqual(self.pairs()[-1], ("associative", "found", 1))
        agent.provider.invoke.assert_not_called()

    def test_sequential_mode_is_the_kind(self) -> None:
        self.job(self.agent([HIT], parallel_mode=False))
        self.assertEqual({r.kind for r in self.rows}, {"sequential"})

    def test_duration_covers_the_job(self) -> None:
        job = self.job(self.agent([HIT]))
        total = round((job.finished_at - job.started_at) * 1000)
        step = next(r for r in self.rows if r.step is StepKind.ASSOCIATIVE)
        self.assertLessEqual(abs(step.duration_ms - total), 2)


class UseTests(StepCase):
    def uses(self) -> list[str]:
        return [r.outcome.value for r in self.rows if r.step is StepKind.ASSOCIATIVE_USE]

    def test_taken_hit_is_used(self) -> None:
        job = self.job(self.agent([HIT]))
        job.settle(True)
        job.settle(False)  # only the first decision counts
        self.assertEqual(self.uses(), ["used"])

    def test_hit_that_finishes_after_the_turn_is_late(self) -> None:
        release = threading.Event()
        agent = self.agent([HIT])
        inner = agent.query_memory

        def slow(*args, **kwargs):
            release.wait(5)
            return inner(*args, **kwargs)

        agent.query_memory = slow
        job = associative.RecallJob(agent, [], "q").start()
        job.settle(False)
        self.assertEqual(self.uses(), [])  # nothing found yet
        release.set()
        self.assertTrue(job.wait(5))
        self.assertEqual(self.uses(), ["late"])

    def test_no_use_row_without_a_hit(self) -> None:
        job = self.job(self.agent([LOW]))
        job.settle(False)
        self.assertEqual(self.uses(), [])


class AgentPathTests(StepCase):
    """The real Agent decides used or late: `_take_assoc_result` and `_close_assoc_job`."""

    def setUp(self) -> None:
        parallel.ParallelRecallTests.setUp(self)  # builds self.agent with a fake provider and sources
        StepCase.setUp(self)

    def _job(self, found) -> None:
        self.agent.query_memory = lambda *a, **k: list(found)
        with patch.object(associative, "_propose_query", return_value="cats"):
            self.agent._assoc_parallel = True
            self.agent._assoc_job = associative.RecallJob(self.agent, [], "q").start()
            self.assertTrue(self.agent._assoc_job.wait(5))

    def test_taking_the_result_marks_it_used(self) -> None:
        self._job([HIT])
        list(self.agent._take_assoc_result())
        self.agent._close_assoc_job()
        self.assertEqual([r.outcome.value for r in self.rows if r.step is StepKind.ASSOCIATIVE_USE], ["used"])

    def test_closing_without_taking_marks_it_late(self) -> None:
        self._job([HIT])
        self.agent._close_assoc_job()
        self.assertEqual([r.outcome.value for r in self.rows if r.step is StepKind.ASSOCIATIVE_USE], ["late"])


class StoredCanaryTests(StepCase):
    def test_nothing_of_the_query_or_fragments_reaches_the_database(self) -> None:
        import sqlite3
        import tempfile
        from contextlib import closing
        from pathlib import Path

        from src.observability.store import ObservabilityStore

        self.job(self.agent([HIT, LOW]), f"tell me about {CANARY}")
        self.job(self.agent(model_text=f"## {CANARY}"))
        with tempfile.TemporaryDirectory() as tmp:
            store = ObservabilityStore(Path(tmp) / "o" / "obs.sqlite3")
            store.insert_agent_steps(self.rows)
            with closing(sqlite3.connect(store.path)) as conn:
                dump = repr(conn.execute("SELECT * FROM agent_steps").fetchall())
        self.assertNotIn(CANARY, dump)
        self.assertNotIn("CANARY", dump)
        self.assertEqual(len(self.rows), 3)


class DisabledTests(unittest.TestCase):
    def test_nothing_is_recorded_and_the_config_is_not_read_when_off(self) -> None:
        agent = SimpleNamespace(
            config=SimpleNamespace(associative_memory="question_only"), _assoc_parallel=False,
            query_memory=lambda q, k, *, exclude_chat=None: [HIT], messages=[],
        )
        result = associative.recall(agent, "q")  # no user_id on the config: it is never touched
        self.assertEqual(result[1], 1)



if __name__ == "__main__":
    unittest.main()
