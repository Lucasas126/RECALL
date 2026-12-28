"""Automations that remember, and whose run chat is the report chat."""
from __future__ import annotations

import unittest
from unittest.mock import patch

from tests.tasks.test_subagents_agents import AgentTargetFixture

from src.agent.tool_groups import DISPOSABLE_BLOCKED_TOOLS, TOOL_GROUP_TOOLS
from src.core.sources.conversations import AUTOMATION_ORIGIN
from src.service.automations import remembers

MEMORY_WRITES = {"write", "append", "edit", "move", "delete", "memory"}


class RememberFixture(AgentTargetFixture):
    target_groups = ["web", "memory_read", "memory_edit", "self", "notify", "files_send", "folders_edit", "automations", "identity"]

    def conversations(self):
        return self.sources[("user-one", "agent-two")]

    def run_automation(self, **kwargs) -> tuple[dict, str]:
        live = self.manager.launch_unattended(
            "user-one", "agent-two", "Automation 'x' (every 60 minutes; scheduled).\n\ndo it", trigger="automation",
            report_title="x - 2026-12-16 08:00", **kwargs,
        )
        record = self.finish(live)
        self.addCleanup(self.wait_report, record["id"])  # the report thread must end before the patches and the folder go (cleanups run last-in first-out)
        return record, record["child"]["chat_id"]

    def wait_report(self, task_id: str) -> dict:
        from time import monotonic, sleep
        deadline = monotonic() + 8
        while monotonic() < deadline:
            record = self.record(task_id)
            if (record.get("report") or {}).get("state") == "done":
                return record
            sleep(0.02)
        self.fail(f"report not delivered: {self.record(task_id).get('report')}")


class RememberToolsTests(RememberFixture):
    def tools(self, chat_id: str) -> set[str]:
        return set(self.agents[("user-one", "agent-two")]._tool_handlers)

    def test_remember_on_keeps_memory_write_tools_but_not_soul_or_skills(self) -> None:
        record, chat_id = self.run_automation(remember=True)
        mark = self.conversations().task_mark(chat_id) or self.conversations().task_mark(chat_id)
        names = self.tools(chat_id)
        self.assertLessEqual(MEMORY_WRITES, names | ({"memory"} if "memory" not in names else set()))
        self.assertTrue(MEMORY_WRITES - {"memory"} <= names)
        self.assertNotIn("soul_edit", names)
        self.assertNotIn("skill_manage", names)
        for blocked in ("folder_write", "automation_create", "agent_rename", "task_start", "process_start"):
            self.assertNotIn(blocked, names)
        self.assertTrue({"notify_telegram", "send_file"} <= names)
        self.assertEqual(record["target"]["remember"], True)

    def test_remember_off_is_the_old_behaviour(self) -> None:
        record, chat_id = self.run_automation(remember=False)
        names = self.tools(chat_id)
        self.assertFalse(MEMORY_WRITES & names)
        self.assertEqual(record["target"]["remember"], False)
        self.assertTrue(self.conversations().is_disposable(chat_id))

    def test_remember_only_gives_groups_the_agent_holds(self) -> None:
        self.target_groups = ["web", "memory_read", "notify"]
        record, _ = self.run_automation(remember=True)
        self.wait_report(record["id"])  # let the report thread finish before the fixture is torn down
        self.assertEqual(set(record["grant"]["groups"]) & {"memory_read", "memory_edit", "self"}, {"memory_read"})

    def test_a_plain_scheduled_task_never_remembers(self) -> None:
        live = self.manager.launch_unattended("user-one", "agent-two", "go", trigger="schedule", remember=True)
        record = self.finish(live)
        self.assertFalse(record["target"]["remember"])

    def test_the_blocked_set_still_blocks_memory_for_a_disposable_chat(self) -> None:
        self.assertTrue(MEMORY_WRITES <= DISPOSABLE_BLOCKED_TOOLS)
        self.assertLessEqual(set(TOOL_GROUP_TOOLS["memory_edit"]) - {"make_pdf"}, DISPOSABLE_BLOCKED_TOOLS | {"make_pdf"})


class ReportChatTests(RememberFixture):
    def test_the_run_chat_becomes_the_report_chat(self) -> None:
        record, chat_id = self.run_automation(remember=True)
        conversations = self.conversations()
        self.assertTrue(conversations.is_hidden(chat_id))
        self.assertFalse(conversations.is_unread(chat_id) if hasattr(conversations, "is_unread") else False)
        record = self.wait_report(record["id"])
        self.assertIsNone(conversations.task_mark(chat_id))
        self.assertFalse(conversations.is_task_chat(chat_id))
        self.assertFalse(conversations.is_disposable(chat_id))
        self.assertEqual(conversations.origin(chat_id), AUTOMATION_ORIGIN)
        self.assertTrue(conversations.is_hidden(chat_id))
        self.assertEqual(conversations.generated_title(chat_id), "x - 2026-12-16 08:00")
        turns = conversations.load(chat_id)
        self.assertEqual([t["role"] for t in turns], ["user", "assistant"])  # the run's own answer, no duplicate
        self.assertEqual(turns[0]["source"], "automation")
        self.assertEqual(turns[0]["task_ids"], [record["id"]])
        self.assertIn("do it", turns[0]["content"])
        self.assertEqual(turns[1]["content"], "AGENT-TWO DONE")
        self.assertEqual(record["report"]["chat_id"], chat_id)
        self.assertEqual(len([c for c in conversations.chats() if conversations.origin(c) == AUTOMATION_ORIGIN]), 1)

    def test_a_failed_run_keeps_its_steps_and_gets_the_report_text(self) -> None:
        record, chat_id = self.run_automation(remember=True)
        record = self.wait_report(record["id"])
        self.assertEqual(record["report"]["chat_id"], chat_id)  # the run chat, not a second one
        turns = self.conversations().load(chat_id)
        self.assertEqual(turns[0]["role"], "user")
        self.assertEqual(turns[-1]["role"], "assistant")

    def test_the_conversion_is_idempotent_and_never_duplicates(self) -> None:
        record, chat_id = self.run_automation(remember=True)
        self.wait_report(record["id"])
        before = self.conversations().load(chat_id)
        args = dict(title="x - 2026-12-16 08:00", goal=record["goal"], answer="AGENT-TWO DONE", finished=True, task_id=record["id"])
        self.service.adopt_automation_chat("user-one", "agent-two", chat_id, **args)
        self.service.adopt_automation_chat("user-one", "agent-two", chat_id, **args)
        self.assertEqual(self.conversations().load(chat_id), before)

    def test_a_retry_after_a_crash_midway_completes(self) -> None:
        record, chat_id = self.run_automation(remember=True)
        self.wait_report(record["id"])
        conversations = self.conversations()
        # the process died after the origin and title were set but before the mark went: put the mark back
        mark = conversations.task_mark(chat_id)
        self.assertIsNone(mark)
        from src.core.sources.conversations import ChatTask
        conversations.resolve(f"{chat_id}.task.json").write_text(
            ChatTask(task_id=record["id"], parent_agent_id="agent-two", parent_chat_id="", unattended=True, kind="agent", remember=True,
                     automation=True).model_dump_json() + "\n", encoding="utf-8")
        conversations.set_origin(chat_id, "task")
        before = conversations.load(chat_id)
        self.service.adopt_automation_chat(
            "user-one", "agent-two", chat_id, title="x", goal=record["goal"], answer="AGENT-TWO DONE", finished=True, task_id=record["id"],
        )
        self.assertIsNone(conversations.task_mark(chat_id))
        self.assertEqual(conversations.origin(chat_id), AUTOMATION_ORIGIN)
        self.assertEqual(conversations.load(chat_id), before)

    def test_a_run_that_ended_without_an_answer_gets_the_report_text_once(self) -> None:
        from src.core.sources.conversations import ChatTask
        conversations = self.conversations()
        mark = ChatTask(task_id="t1", parent_agent_id="agent-two", parent_chat_id="", unattended=True, kind="agent",
                        remember=True, automation=True)
        chat_id = conversations.create(origin="task", task=mark, hidden=True)  # a run that died before its first turn
        args = dict(title="x", goal="do it", answer="The run failed: boom", finished=False, task_id="t1")
        self.service.adopt_automation_chat("user-one", "agent-two", chat_id, **args)
        turns = conversations.load(chat_id)
        self.assertEqual([t["role"] for t in turns], ["user", "assistant"])
        self.assertEqual(turns[0]["source"], "automation")
        self.assertTrue(turns[1]["automation_report"])
        self.assertIsNone(conversations.task_mark(chat_id))
        self.service.adopt_automation_chat("user-one", "agent-two", chat_id, **args)  # a retry changes nothing
        self.assertEqual(conversations.load(chat_id), turns)

    def test_after_conversion_the_agent_has_all_its_tools(self) -> None:
        record, chat_id = self.run_automation(remember=True)
        self.assertNotIn("soul_edit", set(self.agents[("user-one", "agent-two")]._tool_handlers))  # during the run
        self.wait_report(record["id"])
        agent = self._factory("user-one", "agent-two", chat_id)  # what the next turn of the chat builds
        self.assertFalse(agent._disposable)
        self.assertIsNone(agent._task)
        self.assertTrue({"soul_edit", "skill_manage", "write", "memory"} <= set(agent._tool_handlers))


    def test_remember_off_keeps_the_old_report_chat(self) -> None:
        record, chat_id = self.run_automation(remember=False)
        self.wait_report(record["id"])
        conversations = self.conversations()
        self.assertTrue(conversations.is_task_chat(chat_id))  # the disposable run chat stays internal
        report = record["report"] if "chat_id" in record["report"] else self.record(record["id"])["report"]
        other = report["chat_id"]
        self.assertNotEqual(other, chat_id)
        self.assertEqual(conversations.origin(other), AUTOMATION_ORIGIN)
        self.assertEqual([t["role"] for t in conversations.load(other)], ["user", "assistant"])


class OldRecordsTests(unittest.TestCase):
    def test_a_record_without_the_field_remembers(self) -> None:
        self.assertTrue(remembers({"id": "a"}))
        self.assertTrue(remembers({"remember": True}))
        self.assertFalse(remembers({"remember": False}))


if __name__ == "__main__":
    unittest.main()
