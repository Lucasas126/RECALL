"""A task record may still carry the retired wake state `held` (a data folder that returned after the migration ran,
see migration 0003): everywhere the store reads a wake it counts as `pending`, and nothing writes `held` any more."""

from __future__ import annotations

import json
import unittest
from datetime import datetime, timedelta

from tests.tasks import test_subagents_async as base
from src.service.tasks import TaskManager

USER, AGENT = base.USER, base.AGENT


class HeldWakeTests(base.AsyncFixture):
    def seed(self, task_id: str = "eeeeeeeeeeee", *, wake={"state": "held"}, age_days: int = 40, status: str = "done") -> None:
        ended = (datetime.now().astimezone() - timedelta(days=age_days)).isoformat(timespec="seconds")
        self.manager.store.save({
            "id": task_id, "user_id": USER, "parent": {"agent_id": AGENT, "chat_id": self.chat},
            "child": {"agent_id": AGENT, "chat_id": None}, "status": status, "reason": None, "title": "late",
            "goal": "find X", "created_at": ended, "started_at": ended, "ended_at": ended, "usage": {"in": 1, "out": 1},
            "result": {"text": "RESULT late", "truncated": False}, "error": None, "notify": True,
            **({} if wake is ... else {"wake": wake}),
        })

    def disk(self, task_id: str = "eeeeeeeeeeee") -> dict:
        return json.loads((self.manager.store.folder(USER) / f"{task_id}.json").read_text())

    def fresh(self) -> TaskManager:
        manager = TaskManager(self.service, self.data)
        manager.wake_debounce = 0.05
        self.addCleanup(manager.shutdown)
        return manager

    def test_prune_keeps_an_old_held_result(self) -> None:
        self.seed()
        self.assertEqual(self.manager.prune(USER, force=True), 0)
        self.assertEqual(self.disk()["wake"], {"state": "held"})

    def test_a_late_mounted_held_result_is_delivered_once_and_then_prunable(self) -> None:
        self.seed()
        self.assertEqual(self.manager.prune(USER, force=True), 0)  # the old end date does not drop it first
        self.fresh().recover()
        self.assertTrue(base.until(lambda: self.settled(1)))
        self.assertEqual(self.disk()["wake"]["state"], "delivered")
        self.fresh().recover()
        self.manager.pending_wake(USER, AGENT, self.chat)
        self.assertEqual(len(self.wakes()), 1, "recovering again never wakes twice")
        self.assertEqual(self.manager.prune(USER, force=True), 1)  # delivered: the old record goes now

    def test_held_counts_as_a_result_on_its_way(self) -> None:
        self.seed()
        self.assertTrue(self.manager.pending_wake(USER, AGENT, self.chat))
        self.assertEqual(self.manager.parent_activity_all(USER)[AGENT][self.chat], {"running": 0, "arriving": 1})

    def test_reading_a_held_result_consumes_it(self) -> None:
        self.seed()
        self.manager.consume(USER, "eeeeeeeeeeee")
        self.assertEqual(self.disk()["wake"], {"state": "consumed"})
        self.fresh().recover()
        self.assertEqual(self.wakes(), [])

    def test_a_dead_running_task_with_held_wake_still_tells_the_parent(self) -> None:
        self.seed(status="running", age_days=0)
        self.fresh().recover()
        self.assertTrue(base.until(lambda: self.settled(1)))
        self.assertEqual(self.disk()["reason"], "owner_lost")

    def test_null_wake_is_handled_like_a_missing_one(self) -> None:
        self.seed("111111111111", wake=None)
        self.seed("222222222222", wake=...)
        self.fresh().recover()
        self.assertEqual(self.manager.prune(USER, force=True), 2)
        self.assertFalse(self.manager.pending_wake(USER, AGENT, self.chat))
        self.assertEqual(self.wakes(), [])


if __name__ == "__main__":
    unittest.main()
