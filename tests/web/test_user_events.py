"""`/api/events`: one authenticated change stream per person, coalesced kinds, no data, isolated between people."""

from __future__ import annotations

import asyncio
import threading
import unittest

from src.service.live import MAX_USER_STREAMS, UserChanges
from src.web.app import _user_events_stream
from tests.web.test_shared_agents_web import SHARED, SPACE, SharedAgentFixture


class _Request:
    def __init__(self) -> None:
        self.gone = False

    async def is_disconnected(self) -> bool:
        return self.gone


class UserChangesTests(unittest.IsolatedAsyncioTestCase):
    async def test_publish_reaches_only_the_listed_people_and_coalesces(self) -> None:
        changes = UserChanges()
        first, other = changes.subscribe("user-a"), changes.subscribe("user-b")
        changes.publish(["user-a"], "chats")
        changes.publish(["user-a"], "chats", "invitations")
        self.assertEqual(await first.next(1), (["chats", "invitations"], False))
        self.assertEqual(await other.next(0.05), ([], False))

    async def test_row_patches_reach_only_the_listed_people_and_merge_per_chat(self) -> None:
        changes = UserChanges()
        first, other = changes.subscribe("user-a"), changes.subscribe("user-b")
        changes.publish_row(["user-a"], "atlas", "c1", {"unread": True})
        changes.publish_row(["user-a"], "atlas", "c1", {"active": False})
        changes.publish_row(["user-a"], "atlas", "c2", {"pending_approvals": 2})
        self.assertEqual(first.drain_rows(), [
            {"agent_id": "atlas", "chat_id": "c1", "unread": True, "active": False},
            {"agent_id": "atlas", "chat_id": "c2", "pending_approvals": 2},
        ])
        self.assertEqual(first.drain_rows(), [])
        self.assertEqual(other.drain_rows(), [])
        with self.assertRaises(ValueError):
            changes.publish_row(["user-a"], "atlas", "c1", {"title": "secret"})

    async def test_generator_sends_rows_with_the_change_and_plain_changes_stay_as_before(self) -> None:
        changes, request = UserChanges(), _Request()
        stream = changes.subscribe("user-a")
        body = _user_events_stream(stream, lambda: None, request, heartbeat=0.05)
        self.assertEqual(await anext(body), ": open\n\n")
        changes.publish_row(["user-a"], "atlas", "c1", {"unread": False})
        changes.publish(["user-a"], "chats")
        self.assertEqual(
            await anext(body),
            'event: change\ndata: {"kinds": ["chats"], "rows": [{"agent_id": "atlas", "chat_id": "c1", "unread": false}]}\n\n',
        )
        changes.publish(["user-a"], "chats")
        self.assertEqual(await anext(body), 'event: change\ndata: {"kinds": ["chats"]}\n\n')
        await body.aclose()

    async def test_unknown_kind_is_refused(self) -> None:
        with self.assertRaises(ValueError):
            UserChanges().publish(["user-a"], "secret-title")

    async def test_publish_from_another_thread_wakes_the_stream(self) -> None:
        changes = UserChanges()
        stream = changes.subscribe("user-a")
        thread = threading.Thread(target=changes.publish, args=(["user-a"], "preferences"))
        thread.start()
        self.assertEqual(await stream.next(5), (["preferences"], False))
        thread.join()

    async def test_oldest_stream_is_closed_past_the_cap(self) -> None:
        changes = UserChanges()
        streams = [changes.subscribe("user-a") for _ in range(MAX_USER_STREAMS + 1)]
        self.assertEqual((await streams[0].next(1))[1], True)
        self.assertEqual(changes.watching(), MAX_USER_STREAMS)

    async def test_generator_delivers_keepalive_closes_and_unsubscribes(self) -> None:
        changes, request = UserChanges(), _Request()
        stream = changes.subscribe("user-a")
        left: list[bool] = []
        body = _user_events_stream(stream, lambda: (changes.unsubscribe("user-a", stream), left.append(True)), request, heartbeat=0.05)
        self.assertEqual(await anext(body), ": open\n\n")
        self.assertEqual(await anext(body), ": keepalive\n\n")
        changes.publish(["user-a"], "chats")
        self.assertEqual(await anext(body), 'event: change\ndata: {"kinds": ["chats"]}\n\n')
        request.gone = True
        with self.assertRaises(StopAsyncIteration):
            await anext(body)
        self.assertEqual((left, changes.watching()), ([True], 0))

    async def test_cancelling_the_reader_unsubscribes(self) -> None:
        changes = UserChanges()
        stream = changes.subscribe("user-a")
        body = _user_events_stream(stream, lambda: changes.unsubscribe("user-a", stream), _Request(), heartbeat=30)
        await anext(body)
        task = asyncio.ensure_future(anext(body))
        await asyncio.sleep(0.05)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        await body.aclose()
        self.assertEqual(changes.watching(), 0)


class UserEventsRouteTests(SharedAgentFixture):
    def test_the_route_needs_a_session(self) -> None:
        from fastapi.testclient import TestClient
        from src.web.app import create_app
        self.assertEqual(TestClient(create_app(self.service)).get("/api/events").status_code, 401)


    def test_service_actions_notify_the_right_people(self) -> None:
        async def scenario() -> dict[str, list[str]]:
            streams = {user: self.service.user_changes.subscribe(user) for user in ("user-one", "user-two", "user-three")}
            await asyncio.get_running_loop().run_in_executor(None, self._act)
            return {user: (await s.next(0.2))[0] for user, s in streams.items()}

        seen = asyncio.run(scenario())
        self.assertIn("chats", seen["user-one"])
        self.assertIn("chats", seen["user-two"])  # a member of the shared agent hears about its chats
        self.assertEqual(seen["user-three"], [])  # not a member: nothing, not even a timing hint

    def test_dot_changes_carry_a_row_patch_for_members_only(self) -> None:
        async def scenario() -> dict[str, list[dict]]:
            streams = {user: self.service.user_changes.subscribe(user) for user in ("user-one", "user-two", "user-three")}

            def act() -> None:
                chat = self.service.create_chat(SPACE, SHARED)["id"]
                self.service.mark_chat_read(SPACE, SHARED, chat)
                self.service._mark_unread(SPACE, SHARED, chat)
                self.service._chat_changed(SPACE, SHARED, chat, "reply_started")

            await asyncio.get_running_loop().run_in_executor(None, act)
            return {user: s.drain_rows() for user, s in streams.items()}

        rows = asyncio.run(scenario())
        for user in ("user-one", "user-two"):
            self.assertEqual(len(rows[user]), 1)
            self.assertEqual(rows[user][0]["agent_id"], SHARED)
            self.assertEqual({k: v for k, v in rows[user][0].items() if k not in ("agent_id", "chat_id")},
                             {"unread": True, "active": True})
        self.assertEqual(rows["user-three"], [])

    def _act(self) -> None:
        chat = self.service.create_chat(SPACE, SHARED)["id"]
        self.service.rename_chat(SPACE, SHARED, chat, "Renamed")
        self.service.mark_chat_read(SPACE, SHARED, chat)

    def test_preferences_and_invitations_notify_both_sides(self) -> None:
        from unittest.mock import patch

        from src.config.preferences import UserPreferences
        from src.service.invitations import InvitationStore

        self.service._invitations = InvitationStore(self.root)
        (self.config / SPACE / "agents").mkdir(exist_ok=True)
        (self.config / SPACE / "agents" / f"{SHARED}.yaml").write_text(f"id: {SHARED}\nname: Nova\n", encoding="utf-8")
        patch("src.service.chat.DATA_DIR", self.root).start()
        self.addCleanup(patch.stopall)

        async def scenario() -> dict[str, list[str]]:
            streams = {user: self.service.user_changes.subscribe(user) for user in ("user-one", "user-three")}
            await asyncio.get_running_loop().run_in_executor(None, self._invite_and_prefer, UserPreferences)
            return {user: (await s.next(0.2))[0] for user, s in streams.items()}

        seen = asyncio.run(scenario())
        self.assertEqual(seen["user-one"], ["invitations", "preferences"])
        self.assertEqual(seen["user-three"], ["invitations"])

    def _invite_and_prefer(self, preferences) -> None:
        self.service.invite("user-one", SHARED, "user-three")
        self.service.update_preferences("user-one", preferences(language="es"))

    def _process_registry(self):
        """A registry in the test folder wired to the service's hooks the way its own registry is."""
        from src.terminal.processes import ProcessRegistry

        registry = ProcessRegistry(self.root)
        registry.subscribe_start(self.service._notify_process)
        registry.subscribe_finish(self.service._notify_process)
        return registry

    def test_process_and_task_events_reach_the_owner_and_members_only(self) -> None:
        import sys

        from src.terminal.backends import scrubbed_env

        registry = self._process_registry()

        async def scenario() -> dict[str, list[str]]:
            streams = {user: self.service.user_changes.subscribe(user) for user in ("user-one", "user-two", "user-three")}

            def act() -> None:
                record = registry.start_local(
                    user_id=SPACE, agent_id=SHARED, chat_id="c1", backend="box", command="x",
                    argv=[sys.executable, "-c", "print(1)"], cwd=str(self.root), env=scrubbed_env(),
                )
                registry.wait(SPACE, record["id"], 20)
                self.service.tasks._emit("task_started", SPACE, task_id="t1", agent_id=SHARED, chat_id="c1")

            await asyncio.get_running_loop().run_in_executor(None, act)
            return {user: (await s.next(0.5))[0] for user, s in streams.items()}

        seen = asyncio.run(scenario())
        self.assertEqual(seen["user-one"], ["processes", "tasks"])
        self.assertEqual(seen["user-two"], ["processes", "tasks"])
        self.assertEqual(seen["user-three"], [])

    def test_a_private_owner_notifies_only_themself_and_a_closed_service_stops_listening(self) -> None:
        async def scenario() -> tuple[list[str], list[str]]:
            one = self.service.user_changes.subscribe("user-one")
            two = self.service.user_changes.subscribe("user-two")
            self.service._notify_process({"user": "user-one"})
            self.service._notify_task_event({"user_id": "user-one"})
            return (await one.next(0.2))[0], (await two.next(0.1))[0]

        self.assertEqual(asyncio.run(scenario()), (["processes", "tasks"], []))
        from src.agent.toolsets.processes import process_registry
        from src.service import chat as chat_module

        registry = process_registry(chat_module.DATA_DIR)
        before = (len(registry._on_start), len(registry._on_finish), len(self.service.tasks._listeners))
        self.service.close()
        self.service.close()  # closing twice is harmless
        after = (len(registry._on_start), len(registry._on_finish), len(self.service.tasks._listeners))
        self.assertEqual([b - a for b, a in zip(before, after)], [1, 1, 1])

    def test_real_server_delivers_and_frees_the_subscription_on_disconnect(self) -> None:
        import socket
        import time

        import httpx
        import uvicorn

        from src.web.app import create_app
        from tests.support.auth_helpers import TEST_PASSWORD

        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(create_app(self.service), host="127.0.0.1", port=port, log_config=None))
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 10)
        self.addCleanup(setattr, server, "should_exit", True)
        base = f"http://127.0.0.1:{port}"
        for _ in range(200):
            if server.started:
                break
            time.sleep(0.02)
        self.assertTrue(server.started)
        with httpx.Client(base_url=base) as client:
            client.post("/api/login", json={"user_id": "user-one", "password": TEST_PASSWORD}).raise_for_status()
            with client.stream("GET", "/api/events", timeout=10) as response:
                self.assertEqual(response.headers["content-type"], "text/event-stream; charset=utf-8")
                self.assertNotIn("content-encoding", response.headers)
                lines = response.iter_lines()
                self.assertEqual(next(lines), ": open")
                for _ in range(200):
                    if self.service.user_changes.watching():
                        break
                    time.sleep(0.02)
                self.service.create_chat(SPACE, SHARED)
                data = next(line for line in lines if line.startswith("data:"))
                self.assertEqual(data, 'data: {"kinds": ["chats"]}')
            for _ in range(200):  # the client left: the server notices at its next keepalive or write
                if not self.service.user_changes.watching():
                    break
                time.sleep(0.05)
        self.assertEqual(self.service.user_changes.watching(), 0)


if __name__ == "__main__":
    unittest.main()
