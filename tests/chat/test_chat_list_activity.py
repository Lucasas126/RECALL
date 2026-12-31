from __future__ import annotations

import json
from unittest.mock import patch

from src.agent.toolsets.processes import process_registry
from src.service import chat as chat_module
from src.service.tasks import TaskStore
from tests.web.test_shared_agents_web import SHARED, SPACE, SharedAgentFixture


class ChatListActivityTests(SharedAgentFixture):
    """Processes, subagent tasks and approvals are read once per list request and land on the right chat and agent."""

    def setUp(self) -> None:
        super().setUp()
        self.data = self.root / "data"
        for target in ("src.service.chat.DATA_DIR",):
            patcher = patch(target, self.data)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.service._tasks.store = TaskStore(self.data)
        recover = patch.object(process_registry(self.data), "recover")  # fake records have no live process to keep them running
        recover.start()
        self.addCleanup(recover.stop)
        yaml = self.config / "user-one" / "user.yaml"
        yaml.write_text(yaml.read_text(encoding="utf-8").replace("[agent-one]", "[agent-one, agent-two]"), encoding="utf-8")
        self._add_agent("user-one", "agent-two")
        self.chats = {}
        for owner, agent in (("user-one", "agent-one"), ("user-one", "agent-two"), (SPACE, SHARED)):
            self.chats[(owner, agent)] = self.service.create_chat(owner, agent)["id"]
            self.sources[(owner, agent)].append(self.chats[(owner, agent)], "user", "hello")

    def _process(self, owner: str, agent: str, chat: str, state: str = "running", number: int = 1) -> None:
        folder = process_registry(self.data).folder(owner)
        record = {"id": f"p{len(owner) * 16 + len(agent):02x}{number:06x}", "user": owner, "agent": agent, "chat_id": chat, "state": state, "started": number}
        (folder / f"{record['id']}.json").write_text(json.dumps(record), encoding="utf-8")

    def _task(self, owner: str, agent: str, chat: str, number: int, status: str = "done", wake: str = "delivered", alive: bool = True) -> None:
        folder = self.service._tasks.store.folder(owner)
        record = {"id": f"{number:012x}", "user_id": owner, "parent": {"agent_id": agent, "chat_id": chat},
                  "child": {"agent_id": agent, "chat_id": None}, "status": status,
                  "created_at": f"2026-01-01T00:00:{number:02d}+00:00", "wake": {"state": wake}}
        (folder / f"{record['id']}.json").write_text(json.dumps(record), encoding="utf-8")
        if status == "running" and alive:  # an executor holds the run lock, so the dead-task sweep leaves it alone
            lock = self.service._tasks.store.run_lock(owner, record["id"])
            self.assertTrue(lock.acquire())
            self.addCleanup(lock.release)

    def _row(self, owner: str, agent: str, person: str = "user-one") -> dict:
        chats, _ = self.service.list_all_chats_page(person)
        return next(c for c in chats if c["id"] == self.chats[(owner, agent)] and c["agent_id"] == agent)

    def test_counts_land_on_their_own_chat_and_agent(self) -> None:
        one, two = self.chats[("user-one", "agent-one")], self.chats[("user-one", "agent-two")]
        self._process("user-one", "agent-one", one, number=1)
        self._process("user-one", "agent-one", one, number=2)
        self._process("user-one", "agent-two", two, state="exited", number=3)
        self._task("user-one", "agent-two", two, 1, status="running")
        self._task("user-one", "agent-two", two, 2, status="done", wake="pending")
        first, second = self._row("user-one", "agent-one"), self._row("user-one", "agent-two")
        self.assertEqual((first["processes"], first["tasks"], first["task_results"]), (2, 0, 0))
        self.assertEqual((second["processes"], second["tasks"], second["task_results"]), (0, 1, 1))

    def test_shared_agent_activity_comes_from_the_space_not_the_person(self) -> None:
        shared = self.chats[(SPACE, SHARED)]
        self._process(SPACE, SHARED, shared)
        self._process("user-one", "agent-one", shared, number=9)  # a person's own record naming the same chat id
        for person in ("user-one", "user-two"):
            self.assertEqual(self._row(SPACE, SHARED, person)["processes"], 1)
        self.assertEqual(self._row("user-one", "agent-one")["processes"], 0)

    def test_pending_approvals_are_counted_per_agent_and_chat(self) -> None:
        approvals = self.service._approvals
        pending = {
            "a": type("P", (), {"user_id": "user-one", "agent_id": "agent-one", "chat_id": self.chats[("user-one", "agent-one")]})(),
            "b": type("P", (), {"user_id": "user-one", "agent_id": "agent-one", "chat_id": self.chats[("user-one", "agent-one")]})(),
            "c": type("P", (), {"user_id": "user-two", "agent_id": "agent-one", "chat_id": "x"})(),
        }
        with patch.dict(approvals._pending, pending):
            self._check_approvals(approvals)

    def _check_approvals(self, approvals) -> None:
        self.assertEqual(approvals.pending_counts_all("user-one"), {"agent-one": {self.chats[("user-one", "agent-one")]: 2}})
        self.assertEqual(self._row("user-one", "agent-one")["pending_approvals"], 2)
        self.assertEqual(self._row("user-one", "agent-two")["pending_approvals"], 0)

    def test_attention_beyond_the_limit_keeps_a_working_chat(self) -> None:
        source = self.sources[("user-one", "agent-one")]
        old = self.chats[("user-one", "agent-one")]
        for index in range(4):
            newer = source.create()
            source.append(newer, "user", f"later {index}")
        self._process("user-one", "agent-one", old)
        chats, _ = self.service.list_all_chats_page("user-one", limit=1)
        self.assertIn(old, [c["id"] for c in chats])

    def test_one_registry_read_and_one_task_read_per_request(self) -> None:
        registry = process_registry(self.data)
        with patch.object(registry, "running", wraps=registry.running) as running, \
                patch.object(self.service._tasks, "parent_activity_all", wraps=self.service._tasks.parent_activity_all) as tasks, \
                patch.object(self.service._approvals, "pending_counts_all", wraps=self.service._approvals.pending_counts_all) as approvals:
            self.service.list_all_chats_page("user-one")
        # the person's own agents and the one space: one read per owner, whatever the number of agents
        self.assertEqual((running.call_count, tasks.call_count, approvals.call_count), (2, 2, 2))

    def test_the_dead_task_sweep_runs_only_while_a_task_is_not_final(self) -> None:
        self._task("user-one", "agent-one", self.chats[("user-one", "agent-one")], 1, status="done")
        with patch.object(self.service._tasks, "_fail_dead") as sweep:
            self.service._tasks.parent_activity_all("user-one")
            self.assertEqual(sweep.call_count, 0)
            self._task("user-one", "agent-one", self.chats[("user-one", "agent-one")], 2, status="running")
            self.service._tasks.parent_activity_all("user-one")
            self.assertEqual(sweep.call_count, 1)

    def test_a_dead_task_is_failed_when_listed(self) -> None:
        chat = self.chats[("user-one", "agent-one")]
        self._task("user-one", "agent-one", chat, 1, status="running", alive=False)  # nobody holds its run lock
        row = self._row("user-one", "agent-one")
        self.assertEqual(row["tasks"], 0)
        self.assertEqual(self.service._tasks.store.get("user-one", f"{1:012x}")["status"], "failed")
