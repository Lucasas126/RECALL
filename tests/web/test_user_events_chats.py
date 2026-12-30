"""`/api/events?chats=1` + `POST /api/events/chats`: per-pane chat notices on the person's one stream, no ids on the wire."""

from __future__ import annotations

import asyncio
import socket
import threading
import time
import unittest

from src.service.chat import StaleWatch
from src.service.live import MAX_CHAT_SLOTS, UserChanges
from src.web.app import _user_events_stream
from tests.web.test_shared_agents_web import SHARED, SPACE, SharedAgentFixture


class _Request:
    async def is_disconnected(self) -> bool:
        return False


class WatchChatsServiceTests(SharedAgentFixture):
    def _chat(self, owner: str = SPACE, agent: str = SHARED) -> str:
        return self.service.create_chat(owner, agent)["id"]

    def _open(self, person: str):
        stream = self.service.user_changes.subscribe(person, watch_chats=True)
        self.assertTrue(stream.handle)
        return stream

    def test_a_watched_chat_notice_carries_slot_generation_and_kinds_only(self) -> None:
        async def scenario():
            chat = self._chat()
            stream = self._open("user-one")
            self.service.watch_chats("user-one", stream.handle, 1, {2: (SHARED, chat)})
            self.service.changes.publish(SPACE, SHARED, chat, "turn")
            await stream.next(1)
            return stream.drain_chats()

        notices = asyncio.run(scenario())
        self.assertEqual(notices, [{"slot": 2, "generation": 1, "kinds": ["turn"]}])

    def test_a_burst_keeps_queue_apart_from_other_kinds_and_stays_bounded(self) -> None:
        async def scenario():
            chat = self._chat()
            stream = self._open("user-one")
            self.service.watch_chats("user-one", stream.handle, 1, {0: (SHARED, chat)})
            for _ in range(500):
                for kind in ("queue", "turn", "reply_started", "queue"):
                    self.service.changes.publish(SPACE, SHARED, chat, kind)
            return stream.drain_chats()

        (notice,) = asyncio.run(scenario())
        self.assertEqual(notice["kinds"], ["queue", "reply_started", "turn"])

    def test_two_panes_on_one_chat_and_a_split_each_get_their_notice(self) -> None:
        async def scenario():
            first, second = self._chat(), self._chat()
            stream = self._open("user-one")
            self.service.watch_chats("user-one", stream.handle, 1, {0: (SHARED, first), 1: (SHARED, first), 2: (SHARED, second)})
            self.service.changes.publish(SPACE, SHARED, first, "queue")
            return stream.drain_chats()

        self.assertEqual([n["slot"] for n in asyncio.run(scenario())], [0, 1])

    def test_a_newer_generation_replaces_slots_and_drops_pending_notices_of_a_changed_chat(self) -> None:
        async def scenario():
            old, new = self._chat(), self._chat()
            stream = self._open("user-one")
            self.service.watch_chats("user-one", stream.handle, 1, {0: (SHARED, old)})
            self.service.changes.publish(SPACE, SHARED, old, "turn")
            self.service.watch_chats("user-one", stream.handle, 2, {0: (SHARED, new)})
            self.assertEqual(stream.drain_chats(), [])  # the old chat's notice never arrives under the new slot
            self.service.changes.publish(SPACE, SHARED, old, "turn")
            self.assertEqual(stream.drain_chats(), [])
            self.service.changes.publish(SPACE, SHARED, new, "turn")
            self.assertEqual(stream.drain_chats(), [{"slot": 0, "generation": 2, "kinds": ["turn"]}])
            with self.assertRaises(StaleWatch):
                self.service.watch_chats("user-one", stream.handle, 2, {0: (SHARED, old)})
            with self.assertRaises(StaleWatch):
                self.service.watch_chats("user-one", stream.handle, 1, {0: (SHARED, old)})
            self.assertEqual(self.service.user_changes.watchers((SPACE, SHARED, old)), [])

        asyncio.run(scenario())

    def test_nothing_is_delivered_for_an_unwatched_or_foreign_chat(self) -> None:
        async def scenario():
            mine, other = self._chat(), self._chat("user-three", "agent-one")
            stream = self._open("user-one")
            self.service.watch_chats("user-one", stream.handle, 1, {0: (SHARED, mine)})
            self.service.changes.publish("user-three", "agent-one", other, "turn")
            return stream.drain_chats()

        self.assertEqual(asyncio.run(scenario()), [])

    def test_a_person_cannot_watch_a_chat_or_stream_they_do_not_reach(self) -> None:
        async def scenario():
            chat, private = self._chat(), self._chat("user-three", "agent-one")
            one, three = self._open("user-one"), self._open("user-three")
            from src.service.chat import UnknownAgent, UnknownChat
            with self.assertRaises(UnknownAgent):  # not a member of the space
                self.service.watch_chats("user-three", three.handle, 1, {0: (SHARED, chat)})
            with self.assertRaises(UnknownChat):  # own agent, someone else's chat id
                self.service.watch_chats("user-one", one.handle, 1, {0: ("agent-one", private)})
            with self.assertRaises(StaleWatch):  # another person's handle looks like an unknown one
                self.service.watch_chats("user-three", one.handle, 1, {0: ("agent-one", private)})
            with self.assertRaises(UnknownChat):  # one bad slot refuses the whole request
                self.service.watch_chats("user-one", one.handle, 1, {0: (SHARED, chat), 1: (SHARED, "nope")})
            self.service.changes.publish(SPACE, SHARED, chat, "turn")
            self.assertEqual(one.drain_chats(), [])  # the refused request subscribed nothing
            self.assertEqual(three.drain_chats(), [])

        asyncio.run(scenario())

    def test_an_agent_the_person_does_not_own_is_refused_even_with_a_residual_transcript(self) -> None:
        async def scenario():
            self._add_agent("user-three", SHARED)  # leftover data under the person's own id; the agent is not in their config
            residual = self.sources[("user-three", SHARED)].create()
            stream = self._open("user-three")
            from src.service.chat import UnknownAgent
            with self.assertRaises(UnknownAgent):
                self.service.watch_chats("user-three", stream.handle, 1, {0: (SHARED, residual)})
            self.assertEqual(self.service.user_changes.watchers(("user-three", SHARED, residual)), [])

        asyncio.run(scenario())

    def test_too_many_slots_are_refused(self) -> None:
        async def scenario():
            chat = self._chat()
            stream = self._open("user-one")
            with self.assertRaises(ValueError):
                self.service.user_changes.set_watch(stream, 1, {i: (SPACE, SHARED, chat) for i in range(MAX_CHAT_SLOTS + 1)})
            with self.assertRaises(ValueError):
                self.service.user_changes.set_watch(stream, 1, {MAX_CHAT_SLOTS: (SPACE, SHARED, chat)})

        asyncio.run(scenario())

    def test_revoked_member_gets_gone_once_and_nothing_after(self) -> None:
        async def scenario():
            chat = self._chat()
            stream = self._open("user-two")
            self.service.watch_chats("user-two", stream.handle, 1, {1: (SHARED, chat)})
            self._write_space(["user-one"])  # user-two leaves the space
            from src.config import spaces
            spaces.clear_spaces_cache()
            self.service.changes.publish(SPACE, SHARED, chat, "turn")
            self.assertEqual(stream.drain_chats(), [{"slot": 1, "generation": 1, "gone": True}])
            self.service.changes.publish(SPACE, SHARED, chat, "turn")
            self.assertEqual(stream.drain_chats(), [])
            self.assertEqual(self.service.user_changes.watchers((SPACE, SHARED, chat)), [])

        asyncio.run(scenario())

    def test_concurrent_tabs_are_independent_and_closing_one_frees_only_its_slots(self) -> None:
        async def scenario():
            chat = self._chat()
            tab_a, tab_b = self._open("user-one"), self._open("user-one")
            self.assertNotEqual(tab_a.handle, tab_b.handle)
            self.service.watch_chats("user-one", tab_a.handle, 1, {0: (SHARED, chat)})
            self.service.watch_chats("user-one", tab_b.handle, 1, {3: (SHARED, chat)})  # same generation number, other tab
            self.service.user_changes.unsubscribe("user-one", tab_a)
            self.service.changes.publish(SPACE, SHARED, chat, "reply_done")
            self.assertEqual(tab_a.drain_chats(), [])
            self.assertEqual(tab_b.drain_chats(), [{"slot": 3, "generation": 1, "kinds": ["reply_done"]}])
            self.service.user_changes.unsubscribe("user-one", tab_b)
            self.assertEqual(self.service.user_changes.watchers((SPACE, SHARED, chat)), [])
            with self.assertRaises(StaleWatch):
                self.service.watch_chats("user-one", tab_b.handle, 2, {0: (SHARED, chat)})

        asyncio.run(scenario())

    def test_a_stream_evicted_past_the_cap_releases_its_slots(self) -> None:
        async def scenario():
            chat = self._chat()
            first = self._open("user-one")
            self.service.watch_chats("user-one", first.handle, 1, {0: (SHARED, chat)})
            for _ in range(16):
                self.service.user_changes.subscribe("user-one")
            self.assertEqual(self.service.user_changes.watchers((SPACE, SHARED, chat)), [])

        asyncio.run(scenario())

    def test_a_plain_stream_has_no_handle_and_gets_no_chat_notices(self) -> None:
        async def scenario():
            stream = self.service.user_changes.subscribe("user-one")
            self.assertEqual(stream.handle, "")
            with self.assertRaises(StaleWatch):
                self.service.watch_chats("user-one", "", 1, {})

        asyncio.run(scenario())

    def test_the_generator_sends_ready_then_chat_notices_in_one_stream(self) -> None:
        async def scenario():
            chat = self._chat()
            stream = self._open("user-one")
            body = _user_events_stream(stream, lambda: self.service.user_changes.unsubscribe("user-one", stream), _Request(), heartbeat=5)
            self.assertEqual(await anext(body), ": open\n\n")
            self.assertEqual(await anext(body), f'event: ready\ndata: {{"handle": "{stream.handle}"}}\n\n')
            self.service.watch_chats("user-one", stream.handle, 1, {0: (SHARED, chat)})
            await asyncio.get_running_loop().run_in_executor(None, self.service.changes.publish, SPACE, SHARED, chat, "queue")
            first = await anext(body)
            second = await anext(body) if "event: chat" not in first else ""
            text = first + second
            self.assertIn('event: change\ndata: {"kinds": ["chats"]}', text)
            self.assertIn('event: chat\ndata: {"notices": [{"slot": 0, "generation": 1, "kinds": ["queue"]}]}', text)
            self.assertNotIn(chat, text)
            await body.aclose()

        asyncio.run(scenario())


class WatchChatsRouteTests(SharedAgentFixture):
    def test_the_post_needs_a_session_and_validates_its_body(self) -> None:
        from fastapi.testclient import TestClient
        from src.web.app import create_app
        body = {"handle": "x", "generation": 1, "slots": []}
        self.assertEqual(TestClient(create_app(self.service)).post("/api/events/chats", json=body).status_code, 401)
        client = self._client_as("user-one")
        self.assertEqual(client.post("/api/events/chats", json=body).status_code, 409)  # unknown handle
        bad = {"handle": "x", "generation": 1, "slots": [{"slot": i, "agent_id": SHARED, "chat_id": "c"} for i in range(5)]}
        self.assertEqual(client.post("/api/events/chats", json=bad).status_code, 422)
        self.assertEqual(client.post("/api/events/chats", json={**body, "generation": 0}).status_code, 422)
        dup = {"handle": "x", "generation": 1, "slots": [{"slot": 0, "agent_id": SHARED, "chat_id": "c"}] * 2}
        self.assertEqual(client.post("/api/events/chats", json=dup).status_code, 400)

    def test_real_sse_end_to_end_split_replacement_revoke_and_disconnect(self) -> None:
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
        for _ in range(200):
            if server.started:
                break
            time.sleep(0.02)
        self.assertTrue(server.started)
        first = self.service.create_chat(SPACE, SHARED)["id"]
        second = self.service.create_chat(SPACE, SHARED)["id"]
        with httpx.Client(base_url=f"http://127.0.0.1:{port}") as client, httpx.Client(base_url=f"http://127.0.0.1:{port}") as other:
            client.post("/api/login", json={"user_id": "user-one", "password": TEST_PASSWORD}).raise_for_status()
            other.post("/api/login", json={"user_id": "user-three", "password": TEST_PASSWORD}).raise_for_status()
            with client.stream("GET", "/api/events?chats=1", timeout=10) as response:
                self.assertNotIn("content-encoding", response.headers)
                lines = (line for line in response.iter_lines() if line)
                self.assertEqual(next(lines), ": open")
                self.assertEqual(next(lines), "event: ready")
                import json
                handle = json.loads(next(lines)[len("data: "):])["handle"]

                def post(who, generation, chats, h=handle):
                    slots = [{"slot": i, "agent_id": SHARED, "chat_id": c} for i, c in enumerate(chats)]
                    return who.post("/api/events/chats", json={"handle": h, "generation": generation, "slots": slots})

                self.assertEqual(other.post("/api/events/chats", json={"handle": handle, "generation": 1, "slots": []}).status_code, 409)
                self.assertEqual(post(other, 1, [first]).status_code, 409)  # not their stream, not their agent
                self.assertEqual(post(client, 1, [first, second]).status_code, 204)

                def next_chat():
                    for line in lines:
                        if line.startswith("data:") and "notices" in line:
                            return json.loads(line[len("data: "):])["notices"]

                self.service.changes.publish(SPACE, SHARED, first, "queue")
                self.service.changes.publish(SPACE, SHARED, first, "turn")
                seen: set[str] = set()
                while not {"queue", "turn"} <= seen:  # the burst may arrive as one notice or two
                    (notice,) = next_chat()
                    self.assertEqual((notice["slot"], notice["generation"]), (0, 1))
                    seen.update(notice["kinds"])
                self.assertEqual(post(client, 2, [second]).status_code, 204)
                self.assertEqual(post(client, 1, [first]).status_code, 409)  # stale replacement
                self.service.changes.publish(SPACE, SHARED, first, "turn")
                self.service.changes.publish(SPACE, SHARED, second, "reply_done")
                self.assertEqual(next_chat(), [{"slot": 0, "generation": 2, "kinds": ["reply_done"]}])
            for _ in range(200):
                if not self.service.user_changes.watching():
                    break
                time.sleep(0.05)
        self.assertEqual(self.service.user_changes.watching(), 0)
        self.assertEqual(self.service.user_changes.watchers((SPACE, SHARED, second)), [])


if __name__ == "__main__":
    unittest.main()
