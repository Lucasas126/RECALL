"""The shown running time of a task is its active time: approval waits are excluded, like in its limit."""

from __future__ import annotations

import unittest
from datetime import datetime, timedelta
from types import SimpleNamespace

from tests.tasks import test_subagents_async as base

START = datetime.fromisoformat("2026-12-01T10:00:00+01:00")


def iso(seconds: float) -> str:
    return (START + timedelta(seconds=seconds)).isoformat()


class ElapsedViewTests(base.AsyncFixture):
    def view(self, now: float, **fields) -> dict:
        record = {
            "id": "t1", "user_id": "user-a", "status": "running", "started_at": iso(0), "ended_at": None,
            "limits": {"timeout_s": 100}, **fields,
        }

        class Clock(datetime):
            @classmethod
            def now(cls, tz=None):
                return START + timedelta(seconds=now)

        from unittest.mock import patch
        with patch("src.service.tasks.datetime", Clock):
            return self.manager.view(record)

    def test_old_record_without_the_fields_counts_everything(self) -> None:
        out = self.view(50)
        self.assertEqual((out["elapsed_s"], out["paused_s"], out["waiting_since"]), (50, 0.0, None))

    def test_finished_waits_are_excluded(self) -> None:
        self.assertEqual(self.view(100, paused_s=30)["elapsed_s"], 70)

    def test_a_wait_in_progress_is_excluded_and_exposed(self) -> None:
        out = self.view(100, paused_s=10, paused_since=iso(60), awaiting_approval=1)
        self.assertEqual(out["elapsed_s"], 100 - 10 - 40 - 0)
        self.assertEqual((out["paused_s"], out["waiting_since"], out["pause_cap_s"]), (10.0, iso(60), 200))

    def test_waits_are_capped_like_the_limit(self) -> None:
        self.assertEqual(self.view(500, paused_s=450)["elapsed_s"], 300)  # 2 x 100 s at most
        self.assertEqual(self.view(500, paused_s=50, paused_since=iso(100))["elapsed_s"], 300)

    def test_a_final_task_keeps_its_active_time(self) -> None:
        out = self.view(999, status="done", ended_at=iso(120), paused_s=45)
        self.assertEqual(out["elapsed_s"], 75)

    def test_a_wait_still_open_when_the_task_ends_is_closed(self) -> None:
        from src.service.tasks import _close_wait
        record = {"ended_at": iso(120), "paused_s": 5, "paused_since": iso(100)}
        _close_wait(record)
        self.assertEqual((record["paused_s"], record["paused_since"]), (25.0, None))


class OtherSurfacesTests(unittest.TestCase):
    """The wake block and the Telegram /tasks line show the same active time as `elapsed_s`."""

    def record(self, **fields) -> dict:
        return {
            "id": "abcdef012345", "title": "t", "status": "done", "reason": None, "started_at": iso(0), "ended_at": iso(120),
            "limits": {"timeout_s": 100}, "usage": {"in": 1, "out": 1}, **fields,
        }

    def test_wake_block_excludes_approval_waits(self) -> None:
        from src.service.tasks import wake_block
        self.assertIn(", 120 s,", wake_block(self.record()))
        self.assertIn(", 75 s,", wake_block(self.record(paused_s=45)))
        self.assertIn(", 120 s,", wake_block({k: v for k, v in self.record().items() if k != "limits"}), "no limit: no cap")

    def test_telegram_line_excludes_approval_waits(self) -> None:
        from src.telegram.bot import _task_elapsed
        self.assertEqual(_task_elapsed(self.record(ended_at=iso(80), paused_s=30)), "50s")
        self.assertEqual(_task_elapsed(self.record(ended_at=iso(1000), paused_s=950)), "13m", "waits are capped like the limit")
        self.assertEqual(_task_elapsed({"id": "x"}), "?")

    def test_active_seconds_of_an_open_wait(self) -> None:
        from src.service.tasks import active_seconds_of
        record = self.record(status="running", ended_at=None, paused_since=iso(60))
        self.assertEqual(active_seconds_of(record, START + timedelta(seconds=100)), 60)
        self.assertIsNone(active_seconds_of({}))


class ElapsedPersistenceTests(base.AsyncFixture):
    def setUp(self) -> None:
        super().setUp()
        self.child_behavior = "slow"

    def finish(self, live) -> None:
        self.release_child.set()
        self.assertTrue(base.until(lambda: live.done.is_set()))

    def test_a_wait_is_mirrored_in_the_record_and_closed_when_it_ends(self) -> None:
        live = self.start()
        key = (live.user_id, live.task_id)
        context = SimpleNamespace(user_id=live.user_id)
        task = SimpleNamespace(task_id=live.task_id, parent_agent_id=base.AGENT, parent_chat_id=self.chat, title="t", unattended=False)
        self.manager.bind_worker(context, task)
        context.approval_wait(True)
        record = self.manager.store.get(*key)
        self.assertEqual(record["awaiting_approval"], 1)
        self.assertTrue(record["paused_since"])
        first = record["paused_since"]
        context.approval_wait(True)  # a second approval does not restart the wait
        self.assertEqual(self.manager.store.get(*key)["paused_since"], first)
        context.approval_wait(False)
        self.assertEqual(self.manager.store.get(*key)["paused_since"], first)
        context.approval_wait(False)
        record = self.manager.store.get(*key)
        self.assertIsNone(record["paused_since"])
        self.assertGreaterEqual(record["paused_s"], 0)
        self.finish(live)


if __name__ == "__main__":
    unittest.main()
