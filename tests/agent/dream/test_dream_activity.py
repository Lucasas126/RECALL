from __future__ import annotations

import threading
import unittest
from datetime import datetime
from unittest.mock import Mock

from pydantic import ValidationError

from src.agent.agent import Agent
from src.config.models import AgentConfig, DreamConfig
from src.core.sources.registry import SourceRegistry
from src.service.dream import DreamDependencies, DreamManager
from tests.agent.dream.test_dream import DreamFixture, ScriptedProvider, _config, _finish


class ActivityConfigTests(unittest.TestCase):
    def test_values_validate_without_a_ceiling(self) -> None:
        self.assertEqual(DreamConfig(every_chats=1).every_chats, 1)
        self.assertEqual(DreamConfig(every_messages=10_000_000).every_messages, 10_000_000)
        self.assertTrue(DreamConfig(every_chats=3).activity_trigger)
        self.assertFalse(DreamConfig(cron="0 22 * * thu").activity_trigger)

    def test_invalid_values_are_rejected(self) -> None:
        for field in ("every_chats", "every_messages"):
            for bad in (0, -1, 2.5, "3", True):
                with self.assertRaises(ValidationError, msg=f"{field}={bad!r}"):
                    DreamConfig(**{field: bad})

    def test_only_one_trigger(self) -> None:
        for first, second in (
            ({"every_chats": 3}, {"every_messages": 10}), ({"every_chats": 3}, {"every_hours": 6}),
            ({"every_messages": 3}, {"daily_at": "04:00"}), ({"every_messages": 3}, {"cron": "0 22 * * thu"}),
        ):
            with self.assertRaises(ValidationError):
                DreamConfig(**first, **second)
        with self.assertRaises(ValidationError):
            AgentConfig(id="a", name="A", dream={"every_chats": 2, "every_messages": 5})


class ActivityCounterTests(DreamFixture):
    def test_counts_messages_and_distinct_chats_and_resets(self) -> None:
        self.assertEqual(self.state.activity(), {"messages": 0, "chats": 0})
        for chat_id in ("a", "a", "b"):
            self.state.record_activity(chat_id)
        self.assertEqual(self.state.activity(), {"messages": 3, "chats": 2})
        self.state.update_state(self.state.reset_activity)
        self.assertEqual(self.state.activity(), {"messages": 0, "chats": 0})

    def test_counter_survives_a_new_source_object(self) -> None:
        self.state.record_activity("a")
        again = type(self.state)(self.state.root)
        self.assertEqual(again.activity(), {"messages": 1, "chats": 1})

    def test_old_state_file_without_the_counter_loads(self) -> None:
        self.state.update_state(lambda data: data.pop("activity"))
        self.assertEqual(self.state.activity(), {"messages": 0, "chats": 0})


class ActivityCountingRulesTests(DreamFixture):
    """Every stored user turn counts, in any kind of chat (the agent's `_count_dream_activity`)."""

    def agent(self, chat_id: str, **dream) -> Mock:
        agent = Mock()
        agent.config = _config(enabled=True, every_messages=2, **dream)
        agent.sources = self.sources
        agent.chat_id = chat_id
        return agent

    def count(self, agent: Mock) -> None:
        Agent._count_dream_activity(agent)

    def test_ordinary_chat_counts(self) -> None:
        chat_id = self.chats.create()
        self.count(self.agent(chat_id))
        self.assertEqual(self.state.activity(), {"messages": 1, "chats": 1})

    def test_disposable_hidden_and_task_chats_count_too(self) -> None:
        disposable, hidden = self.chats.create(), self.chats.create()
        self.chats.set_disposable(disposable, True)
        self.chats.set_hidden(hidden, True)
        for chat_id in (disposable, hidden):
            self.count(self.agent(chat_id))
        self.assertEqual(self.state.activity(), {"messages": 2, "chats": 2})

    def test_nothing_counts_when_the_trigger_is_off(self) -> None:
        chat_id = self.chats.create()
        for dream in ({"enabled": False, "every_messages": 2}, {"enabled": True}, {"enabled": True, "every_hours": 3}):
            agent = self.agent(chat_id)
            agent.config = _config(**dream)
            self.count(agent)
        self.assertEqual(self.state.activity(), {"messages": 0, "chats": 0})


class ActivityTriggerTests(DreamFixture):
    def manager(self, provider, config, **deps) -> DreamManager:
        return DreamManager(DreamDependencies(
            resolve_agent=lambda user, agent: config, provider=lambda _: provider,
            registry=lambda _: SourceRegistry.for_agent("u", "a", data_dir=self.root),
            agents=lambda: [("u", "a")], **deps,
        ))

    def _stage(self, **dream) -> tuple:
        self.chat("hello")
        provider = ScriptedProvider([_finish("ok"), _finish("ok")])
        clock = {"now": datetime(2026, 11, 3, 3, 0).astimezone()}
        manager = self.manager(provider, _config(enabled=True, **dream), clock=lambda: clock["now"])
        return manager, provider

    def test_tick_waits_for_the_count_then_starts_once_and_resets(self) -> None:
        manager, _ = self._stage(every_messages=3)
        self.state.record_activity("c1")
        self.state.record_activity("c1")
        self.assertEqual(manager.tick(), [])
        self.state.record_activity("c1")
        started = manager.tick()
        self.assertEqual([item[2]["status"] for item in started], ["started"])
        manager.wait("u", "a", 5)
        self.assertEqual(self.state.activity(), {"messages": 0, "chats": 0})
        self.assertEqual(manager.tick(), [])  # a dream never triggers itself
        self.assertEqual(manager.sessions("u", "a")[0]["status"], "completed")
        self.assertEqual(manager.sessions("u", "a")[0]["trigger"], "activity")

    def test_chat_unit_counts_distinct_chats(self) -> None:
        manager, _ = self._stage(every_chats=2)
        for chat_id in ("c1", "c1", "c1", "c1"):
            self.state.record_activity(chat_id)
        self.assertEqual(manager.tick(), [])
        self.state.record_activity("c2")
        self.assertEqual([item[2]["status"] for item in manager.tick()], ["started"])
        manager.wait("u", "a", 5)

    def test_does_not_stack_while_a_dream_runs(self) -> None:
        manager, provider = self._stage(every_messages=1)
        provider.gate = threading.Event()
        self.addCleanup(provider.gate.set)
        self.assertEqual(manager.start("u", "a")["status"], "started")
        self.state.record_activity("c1")  # a chat message during the dream
        self.assertEqual(manager.tick(), [])
        self.assertEqual(self.state.activity()["messages"], 1)
        provider.gate.set()
        manager.wait("u", "a", 5)
        self.assertEqual([item[2]["status"] for item in manager.tick()], ["started"])
        manager.wait("u", "a", 5)

    def test_automation_report_counts_only_with_the_trigger_on(self) -> None:
        self.manager(ScriptedProvider([]), _config(enabled=True, every_chats=2)).note_activity("u", "a", "c1")
        self.assertEqual(self.state.activity(), {"messages": 1, "chats": 1})
        self.manager(ScriptedProvider([]), _config(enabled=True, every_hours=2)).note_activity("u", "a", "c2")
        self.assertEqual(self.state.activity(), {"messages": 1, "chats": 1})

    def test_manual_start_resets_the_count(self) -> None:
        manager, _ = self._stage(every_messages=5)
        self.state.record_activity("c1")
        manager.start("u", "a")
        manager.wait("u", "a", 5)
        self.assertEqual(self.state.activity(), {"messages": 0, "chats": 0})

    def test_clock_driven_starts_keep_the_count(self) -> None:
        manager, _ = self._stage(every_hours=1)
        self.state.record_activity("c1")
        manager.start("u", "a", trigger="schedule")
        manager.wait("u", "a", 5)
        self.assertEqual(self.state.activity(), {"messages": 1, "chats": 1})

    def test_nothing_pending_spends_the_count_without_a_session(self) -> None:
        manager = self.manager(ScriptedProvider([]), _config(enabled=True, every_messages=1))
        self.state.record_activity("c1")
        self.assertEqual([item[2]["status"] for item in manager.tick()], ["nothing_pending"])
        self.assertEqual(self.state.activity(), {"messages": 0, "chats": 0})
        self.assertEqual(manager.sessions("u", "a"), [])

    def test_disabled_dream_never_starts_and_status_shows_the_count(self) -> None:
        self.chat("hello")
        manager = self.manager(ScriptedProvider([]), _config(enabled=False, every_messages=1))
        self.state.record_activity("c1")
        self.assertEqual(manager.tick(), [])
        status = manager.status("u", "a")
        self.assertEqual(status["activity"], {"messages": 1, "chats": 1})
        self.assertEqual(status["schedule"]["every_messages"], 1)
        self.assertIsNone(status["schedule"]["next_run"])

if __name__ == "__main__":
    unittest.main()
