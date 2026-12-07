"""The cache of chat agents is bounded: idle agents and the least recently used ones beyond the cap are dropped."""

import unittest
from unittest.mock import Mock, patch

from tests.tasks import test_service_steering as steering
from tests.tasks import test_subagents as subagents

from src.service import chat as chat_module


class AgentCacheTests(steering.SteeringFixture):
    def setUp(self) -> None:
        super().setUp()
        self.key = ("user-one", "agent-one")

    def fill(self, agent_id: str, chats: dict[str, float]):
        """Put a cached agent for each chat, last used at the given monotonic time."""
        slot = self.service._slot("user-one", agent_id)
        for chat_id, used in chats.items():
            slot.agents[chat_id] = Mock()
            slot.fingerprints[chat_id] = "f"
            slot.used[chat_id] = used
        return slot

    def test_an_idle_agent_is_dropped_and_a_recent_one_kept(self) -> None:
        slot = self.fill("agent-one", {"old": 0.0, "recent": 5000.0})
        dropped = self.service.sweep_agents(now=chat_module._AGENT_IDLE_SECONDS + 1.0)
        self.assertEqual(dropped, 1)
        self.assertEqual(set(slot.agents), {"recent"})
        self.assertNotIn("old", slot.fingerprints)
        self.assertNotIn("old", slot.used)

    def test_a_busy_chat_keeps_its_agent_however_old(self) -> None:
        slot = self.fill("agent-one", {"busy": 0.0})
        slot.active["busy"] = Mock()
        self.service.sweep_agents(now=chat_module._AGENT_IDLE_SECONDS * 10)
        self.assertIn("busy", slot.agents)

    def test_beyond_the_cap_the_least_recently_used_go_first_across_agents(self) -> None:
        with patch.object(chat_module, "_AGENT_CACHE_MAX", 3):
            first = self.fill("agent-one", {"a1": 100.0, "a2": 400.0})
            second = self.fill("agent-two", {"b1": 200.0, "b2": 300.0, "b3": 500.0})
            dropped = self.service.sweep_agents(now=600.0)
        self.assertEqual(dropped, 2)
        self.assertEqual(set(first.agents) | set(second.agents), {"a2", "b2", "b3"})

    def test_busy_agents_count_toward_the_cap_but_are_never_dropped(self) -> None:
        with patch.object(chat_module, "_AGENT_CACHE_MAX", 1):
            slot = self.fill("agent-one", {"busy": 10.0, "idle": 20.0})
            slot.pending["busy"] = [Mock()]
            self.service.sweep_agents(now=30.0)
        self.assertEqual(set(slot.agents), {"busy"})

    def test_release_drops_an_idle_chat_agent_only(self) -> None:
        slot = self.fill("agent-one", {"done": 10.0, "working": 10.0})
        slot.active["working"] = Mock()
        self.service.release_chat_agent("user-one", "agent-one", "done")
        self.service.release_chat_agent("user-one", "agent-one", "working")
        self.assertEqual(set(slot.agents), {"working"})

    def test_a_reply_marks_use_and_a_dropped_agent_is_rebuilt_with_its_history(self) -> None:
        list(self._send("First"))
        slot = self.service._slot(*self.key)
        self.assertIn(self.chat, slot.agents)
        self.assertIn(self.chat, slot.used)
        before = slot.agents[self.chat]
        self.service.sweep_agents(now=slot.used[self.chat] + chat_module._AGENT_IDLE_SECONDS + 1.0)
        self.assertNotIn(self.chat, slot.agents)
        list(self._send("Second"))
        rebuilt = slot.agents[self.chat]
        self.assertIsNot(rebuilt, before)
        texts = [str(m.get("content")) for m in rebuilt.messages]
        self.assertTrue(any("First" in t for t in texts), "the rebuilt agent reloads the earlier turns")

    def test_a_sweep_forgets_use_marks_of_agents_dropped_elsewhere(self) -> None:
        slot = self.fill("agent-one", {"gone": 10.0})
        slot.agents.pop("gone")
        self.service.sweep_agents(now=20.0)
        self.assertNotIn("gone", slot.used)


class TaskChatReleaseTests(subagents.SubagentFixture):
    def test_a_finished_task_releases_its_worker_agent(self) -> None:
        result = self.run_task()
        record = self.record(result["id"])
        child = record["child"]
        slot = self.service._slot("user-one", child["agent_id"])
        self.assertEqual(record["status"], "done")
        self.assertNotIn(child["chat_id"], slot.agents)


if __name__ == "__main__":
    unittest.main()
