"""The closeout turns a worker gets after a timeout, the token cap or an empty result."""

from __future__ import annotations

import unittest
from dataclasses import replace
from time import monotonic
from unittest.mock import Mock, patch

from tests.tasks import test_subagents as base
from tests.tasks.test_subagents import LIMITS

from src.service.tasks import _LiveTask, wake_block


class CloseoutTests(base.SubagentFixture):
    def test_a_timeout_ends_with_the_closeout_summary(self) -> None:
        self.child_behavior = "slow"
        result = self.run_task(limits=replace(LIMITS, timeout_seconds=1))
        self.assertEqual((result["status"], result["reason"]), ("timed_out", "timeout"))
        self.assertIn("CLOSEOUT summary 1", result["result"])
        self.assertEqual(result["closeout"], {"attempts": 1, "ok": True})
        self.assertIn("closeout summary", result["hint"])
        self.assertEqual(len(self.closeouts), 1)
        self.assertIn("time budget", self.closeouts[0])
        self.assertIn("60 seconds", self.closeouts[0])
        self.assertIn("commit", self.closeouts[0])
        record = self.record(result["id"])
        self.assertEqual(record["closeout"], {"attempts": 1, "ok": True})
        self.assertIn("closeout summary included", wake_block(record))

    def test_the_token_cap_gets_a_closeout_with_its_own_allowance(self) -> None:
        self.child_behavior = "tokens"
        result = self.run_task(limits=replace(LIMITS, max_tokens=100))
        self.assertEqual((result["status"], result["reason"]), ("timed_out", "token_limit"))
        self.assertIn("CLOSEOUT summary 1", result["result"])
        self.assertIn("token budget", self.closeouts[0])
        self.assertEqual(result["tokens"], 135)  # the closeout tokens are counted too

    def test_a_closeout_allowance_covers_the_context_it_resends(self) -> None:
        # Every closeout call resends the worker's whole context. A fixed allowance smaller than that context cut
        # the attempt on its first call, before the worker wrote its summary.
        live = _LiveTask("u", "aaaaaaaaaaaa", "a", "c", LIMITS, 60, Mock())
        self.manager._live[("u", "aaaaaaaaaaaa")] = live
        self.addCleanup(self.manager._live.pop, ("u", "aaaaaaaaaaaa"), None)
        with patch.object(self.manager.store, "update"):
            self.manager.usage_hook("u", "aaaaaaaaaaaa")(200_000, 300)  # the latest call sent a 200k-token context
        self.assertEqual(live.last_call_in, 200_000)
        allowance = self.manager._closeout_allowance(live)
        self.assertGreaterEqual(allowance, 2 * 200_000 + self.manager.closeout_tokens)  # room for a commit and a summary

    def test_the_allowance_is_the_base_plus_three_times_the_last_context(self) -> None:
        live = _LiveTask("u", "bbbbbbbbbbbb", "a", "c", LIMITS, 60, Mock())
        live.last_call_in = 50_000
        self.assertEqual(self.manager._closeout_allowance(live), self.manager.closeout_tokens + 3 * 50_000)

    def test_the_allowance_is_the_base_alone_before_any_model_call(self) -> None:
        live = _LiveTask("u", "bbbbbbbbbbbb", "a", "c", LIMITS, 60, Mock())
        self.assertEqual(live.last_call_in, 0)
        self.assertEqual(self.manager._closeout_allowance(live), self.manager.closeout_tokens)

    def test_a_second_attempt_runs_when_the_first_gives_no_answer(self) -> None:
        self.child_behavior = "slow"
        self.closeout_plan = ["silent", "answer"]
        result = self.run_task(limits=replace(LIMITS, timeout_seconds=1))
        self.assertEqual((result["status"], result["closeout"]), ("timed_out", {"attempts": 2, "ok": True}))
        self.assertIn("CLOSEOUT summary 2", result["result"])
        self.assertEqual(len(self.closeouts), 2)

    def test_when_both_attempts_fail_the_partial_text_is_kept(self) -> None:
        self.child_behavior = "slow"
        self.closeout_plan = ["silent", "silent"]
        result = self.run_task(limits=replace(LIMITS, timeout_seconds=1))
        self.assertEqual((result["status"], result["reason"]), ("timed_out", "timeout"))
        self.assertEqual(result["closeout"], {"attempts": 2, "ok": False})
        self.assertIn("RESULT for: find X", result["result"])
        self.assertNotIn("CLOSEOUT", result["result"])
        self.assertIn("closeout got no summary", wake_block(self.record(result["id"])))

    def test_an_empty_result_recovered_by_a_retry_is_done(self) -> None:
        self.child_behavior = "empty"
        self.closeout_plan = ["silent", "answer"]
        result = self.run_task()
        self.assertEqual(result["status"], "done")
        self.assertEqual(result["closeout"], {"attempts": 2, "ok": True})
        self.assertIn("CLOSEOUT summary 2", result["result"])
        self.assertIn("without a final answer", self.closeouts[0])

    def test_an_empty_result_stays_failed_when_both_attempts_fail(self) -> None:
        self.child_behavior = "empty"
        self.closeout_plan = ["silent", "silent"]
        result = self.run_task()
        self.assertEqual((result["status"], result["reason"]), ("failed", "empty_result"))
        self.assertEqual(result["closeout"], {"attempts": 2, "ok": False})

    def test_a_normal_task_has_no_closeout(self) -> None:
        result = self.run_task()
        self.assertEqual(result["status"], "done")
        self.assertNotIn("closeout", result)
        self.assertEqual(self.closeouts, [])

    def test_the_closeout_can_be_switched_off(self) -> None:
        self.manager.closeout_attempts = 0
        self.child_behavior = "empty"
        result = self.run_task()
        self.assertEqual((result["status"], result["reason"]), ("failed", "empty_result"))
        self.assertEqual(self.closeouts, [])

    def test_stopping_the_task_does_not_start_a_closeout(self) -> None:
        self.child_behavior = "slow"
        live = self.launch(wake=False)
        self.assertTrue(base_until(lambda: self.child_calls >= 1))
        self.assertTrue(self.manager.stop("user-one", live.task_id))
        self.assertTrue(live.done.wait(8))
        self.assertEqual(self.record(live.task_id)["status"], "cancelled")
        self.assertEqual(self.closeouts, [])

    def test_a_cancelled_parent_does_not_start_a_closeout(self) -> None:
        self.child_behavior = "slow"
        live = self.launch(wake=False)
        self.assertTrue(base_until(lambda: self.child_calls >= 1))
        self.manager._request_stop(live, "parent_cancelled")
        self.assertTrue(live.done.wait(8))
        record = self.record(live.task_id)
        self.assertEqual((record["status"], record["reason"]), ("cancelled", "parent_cancelled"))
        self.assertEqual(self.closeouts, [])

    def test_a_rate_limit_does_not_start_a_closeout(self) -> None:
        self.child_behavior = "limit"
        result = self.run_task()
        self.assertEqual(result["reason"], "rate_limit")
        self.assertEqual(self.closeouts, [])

    def test_the_watchdog_ends_a_hung_closeout(self) -> None:
        self.child_behavior = "slow"
        self.closeout_plan = ["hang"]
        self.manager.closeout_seconds = 1
        started = monotonic()
        with patch("src.service.tasks._WATCH_GRACE_SECONDS", 0.3):
            result = self.run_task(limits=replace(LIMITS, timeout_seconds=1))
        self.assertLess(monotonic() - started, 3.1)  # the hung call alone would last 3.5 s
        self.assertEqual((result["status"], result["reason"]), ("timed_out", "timeout"))
        self.assertIn("RESULT for: find X", result["result"])

    def setUp(self) -> None:
        super().setUp()
        self.closeout_metas: list[dict] = []
        real = self.service.send

        def send(*args, **kwargs):
            if "task_message" in (kwargs.get("meta") or {}):
                self.closeout_metas.append(dict(kwargs["meta"]))
            return real(*args, **kwargs)

        patcher = patch.object(self.service, "send", side_effect=send)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_a_cut_attempt_ending_on_a_tool_step_is_no_summary_and_the_next_one_runs_without_tools(self) -> None:
        self.child_behavior = "slow"
        self.closeout_plan = ["tool", "answer"]
        self.manager.closeout_tokens = 1  # the first attempt is cut after its tool round
        result = self.run_task(limits=replace(LIMITS, timeout_seconds=1))
        self.assertEqual(result["closeout"], {"attempts": 2, "ok": True})
        self.assertIn("CLOSEOUT summary 2", result["result"])
        self.assertNotIn("Quick fixes", result["result"])
        self.assertIn("commit", self.closeouts[0])
        self.assertIn("No tools, write the final message now", self.closeouts[1])
        self.assertEqual([m.get("no_tools") for m in self.closeout_metas], [None, True])  # only the second has no tools

    def test_when_every_attempt_fails_the_result_says_so_with_automatic_facts(self) -> None:
        self.child_behavior = "slow"
        self.closeout_plan = ["tool", "silent"]
        self.manager.closeout_tokens = 1
        result = self.run_task(limits=replace(LIMITS, timeout_seconds=1))
        self.assertEqual((result["status"], result["reason"]), ("timed_out", "timeout"))
        self.assertEqual(result["closeout"], {"attempts": 2, "ok": False})
        text = result["result"]
        self.assertIn("closeout produced no real summary", text)
        self.assertIn("Automatic facts", text)
        self.assertIn("last text so far", text)
        self.assertLessEqual(len(text), 2000)
        self.assertNotIn("CLOSEOUT summary", text)
        self.assertIn("closeout got no summary", wake_block(self.record(result["id"])))

    def test_the_automatic_facts_are_bounded(self) -> None:
        live = _LiveTask("u", "dddddddddddd", "a", "c", LIMITS, 60, Mock())
        turns = [{"role": "assistant", "content": "x" * 5000, "actions": [
            {"name": "terminal", "arguments": {"command": "y" * 500 + str(i)}} for i in range(30)]}]
        with patch.object(self.manager._service, "_conversations") as conversations:
            conversations.return_value.load.return_value = turns
            text = self.manager._no_summary_text(live, "")
        self.assertLessEqual(len(text), 2000)
        self.assertEqual(text.count("terminal:"), 8)
        self.assertNotIn("y" * 101, text)

    def test_the_allowance_still_cuts_an_attempt_that_keeps_working(self) -> None:
        self.child_behavior = "slow"
        self.closeout_plan = ["tool", "tool"]
        self.manager.closeout_tokens = 1
        result = self.run_task(limits=replace(LIMITS, timeout_seconds=1))
        self.assertEqual(len(self.closeouts), 2)  # each attempt was cut after its tool round, not left to run
        self.assertEqual([m.get("no_tools") for m in self.closeout_metas], [None, True])

    def test_an_empty_result_retry_has_no_tools(self) -> None:
        self.child_behavior = "empty"
        self.closeout_plan = ["answer"]
        self.run_task()
        self.assertEqual([m.get("no_tools") for m in self.closeout_metas], [True])


def base_until(condition, timeout: float = 8.0) -> bool:
    deadline = monotonic() + timeout
    while monotonic() < deadline:
        if condition():
            return True
        base.sleep(0.02)
    return bool(condition())


if __name__ == "__main__":
    unittest.main()
