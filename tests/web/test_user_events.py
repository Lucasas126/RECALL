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
