"""Reads after a web reply: fake clock, bounded windows, lazy expiry, flush at stop, no timer, canary cookie, fail-open."""
from __future__ import annotations

import logging
import sqlite3
import tempfile
import threading
import unittest
from contextlib import closing
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import PlainTextResponse, StreamingResponse
from fastapi.testclient import TestClient

import src.observability.replies as replies_module
from src.observability.http_counters import HttpCounterMiddleware
from src.observability.records import ReplyRecord
from src.observability.replies import READ_WINDOW_S, SEND_TEMPLATE, WINDOW_GRACE_S, ReplyWindows
from src.observability.store import ObservabilityStore, RunIdentity
from src.observability.writer import MetricsWriter

RUN = "c" * 32
T0 = 1_800_000_000
CANARY = "CANARY-session-cookie-7f3a91"
READ = "/api/agents/{agent_id}/chats/{chat_id}"


class Clock:
    def __init__(self, t: float) -> None:
        self.t = float(t)

    def __call__(self) -> float:
        return self.t


def cookie(value: str) -> list:
    return [(b"cookie", f"theme=dark; recall_session={value}".encode())]


class WindowCase(unittest.TestCase):
    def setUp(self) -> None:
        self.clock = Clock(T0)
        self.out: list = []
        self.windows = ReplyWindows(RUN, self.out.append, clock=self.clock)

    def key(self, value: str):
        return self.windows.session_key(cookie(value))

    def finish(self, value, *, template="/api/me", method="GET", status=200, dashboard=False, at=None):
        self.windows.request_finished(
            self.key(value) if value else None, dashboard=dashboard, template=template, method=method, status=status,
            started=self.clock.t if at is None else at,
        )

    def send(self, who="a", status=200):
        self.finish(who, template=SEND_TEMPLATE, method="POST", status=status)

    def read(self, who="a", template=READ, at=None, method="GET"):
        self.finish(who, template=template, method=method, at=at)


class ReadsAfterTests(WindowCase):
    def test_reads_inside_window_counted_for_the_same_cookie_only(self) -> None:
        self.send("a")
        self.send("b")
        self.clock.t += 2
        self.read("a")
        self.read("a", template="/api/chats")
        self.read("a", template="/api/agents/{agent_id}/chats")
        self.read("b", template="/api/agents/{agent_id}/chats/{chat_id}/models")  # not a read template
        self.read("a", template="/api/me")  # not a chat read
        self.read("a", method="POST")
        self.finish("a", template=READ, dashboard=True)
        self.read("c")  # no window of its own
        self.clock.t += READ_WINDOW_S  # outside the window now
        self.read("a", at=self.clock.t)
        self.clock.t += 60
        self.read("c")  # any later request expires the finished windows
        self.assertEqual(sorted(r.reads_after for r in self.out), [0, 3])
        self.assertTrue(all(r.window_s == READ_WINDOW_S and r.at == T0 for r in self.out))

    def test_failed_send_opens_no_window_and_new_send_closes_the_old(self) -> None:
        self.send("a", status=500)
        self.read("a")
        self.send("a")
        self.read("a")
        self.send("a")
        self.assertEqual([r.reads_after for r in self.out], [1])
        self.windows.stop()
        self.assertEqual([r.reads_after for r in self.out], [1, 0])

    def test_requests_without_cookie_open_nothing(self) -> None:
        self.send(None)
        self.read(None)
        self.windows.stop()
        self.assertEqual(self.out, [])


class BoundsAndExpiryTests(WindowCase):
    def test_open_windows_are_bounded_and_overflow_counted(self) -> None:
        windows = ReplyWindows(RUN, self.out.append, clock=self.clock, max_windows=2)
        for i in range(5):
            windows.request_finished(windows.session_key(cookie(f"s{i}")), dashboard=False, template=SEND_TEMPLATE,
                                     method="POST", status=200, started=self.clock.t)
        self.assertEqual((len(windows._windows), windows.window_overflow), (2, 3))

    def test_windows_expire_lazily_on_the_next_request_not_before(self) -> None:
        self.send("a")
        self.clock.t += READ_WINDOW_S + WINDOW_GRACE_S - 1
        self.read("b")
        self.assertEqual(self.out, [])  # still open: grace not over
        self.clock.t += 1
        self.assertEqual(self.out, [])  # idle: nothing is written until a request arrives
        self.read("b")
        self.assertEqual([r.reads_after for r in self.out], [0])

    def test_stop_flushes_incomplete_windows_and_ignores_later_events(self) -> None:
        self.send("a")
        self.clock.t += 3
        self.read("a")
        self.windows.stop()
        self.assertEqual([(r.at, r.reads_after, r.window_s) for r in self.out], [(T0, 1, READ_WINDOW_S)])
        self.send("a")
        self.windows.stop()
        self.assertEqual(len(self.out), 1)

    def test_no_timer_or_thread_and_no_session_hour_api(self) -> None:
        before = {t.name for t in threading.enumerate()}
        windows = ReplyWindows(RUN, self.out.append, clock=self.clock)
        self.assertEqual({t.name for t in threading.enumerate()}, before)
        for name in ("tick", "stream_opened", "stream_closed"):
            self.assertFalse(hasattr(windows, name), name)
        for name in ("SessionTracker", "SessionTicker", "TICK_S", "MAX_SESSIONS_PER_HOUR"):
            self.assertFalse(hasattr(replies_module, name), name)

    def test_key_is_salted_per_process_and_not_the_cookie(self) -> None:
        other = ReplyWindows(RUN, self.out.append, clock=self.clock)
        key = self.key("same")
        self.assertEqual(key, self.key("same"))
        self.assertNotEqual(key, other.session_key(cookie("same")))
        self.assertNotIn(b"same", key)
        self.assertIsNone(self.windows.session_key([(b"cookie", b"other=1")]))
        self.assertIsNone(self.windows.session_key([(b"cookie", b"recall_session=")]))

    def test_sink_failure_is_counted_not_raised(self) -> None:
        def boom(record):
            raise RuntimeError("sink down")

        windows = ReplyWindows(RUN, boom, clock=self.clock)
        key = windows.session_key(cookie("a"))
        windows.request_finished(key, dashboard=False, template=SEND_TEMPLATE, method="POST", status=200, started=T0)
        windows.stop()
        self.assertEqual(windows.sink_errors, 1)


class MiddlewareTests(unittest.TestCase):
    def build(self, replies):
        app = FastAPI()

        @app.get("/api/me")
        def me():
            return PlainTextResponse("x" * 50)

        @app.get("/api/agents/{agent_id}/chats/{chat_id}")
        def chat(agent_id: str, chat_id: str):
            return PlainTextResponse("y" * 20)

        @app.post("/api/agents/{agent_id}/chats/{chat_id}/messages")
        def send(agent_id: str, chat_id: str):
            return StreamingResponse(iter([b"data: hi\n\n"]), media_type="text/event-stream")

        class Rec:
            def record(self, sample):
                return True

        app.add_middleware(HttpCounterMiddleware, recorder=Rec(), run_id=RUN, replies=replies)
        return TestClient(app)

    def test_end_to_end_with_real_store_and_canary_cookie(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, self.assertLogs(level=logging.DEBUG) as logs:
            logging.getLogger().debug("start")
            path = Path(tmp) / "obs.db"
            store = ObservabilityStore(path)
            store.start_run(RunIdentity.create("web", "1.0.0", "abc1234"))
            run = store.list_runs()[0].run_id
            writer = MetricsWriter(store)
            writer.start()
            replies = ReplyWindows(run, writer.record, clock=Clock(T0 + 10))
            client = self.build(replies)
            client.cookies.set("recall_session", CANARY)
            client.get("/api/me")
            client.post("/api/agents/a1/chats/c1/messages")
            client.get("/api/agents/a1/chats/c1")
            replies.stop()
            writer.stop(5)
            self.assertEqual([r.reads_after for r in store.list_replies()], [1])
            raw = b""
            for f in Path(tmp).iterdir():
                raw += f.read_bytes()
            self.assertNotIn(CANARY.encode(), raw)
            with closing(sqlite3.connect(path)) as conn:
                dump = "\n".join(conn.iterdump())
                tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            self.assertNotIn(CANARY, dump)
            self.assertNotIn("session_hours", tables)
            self.assertNotIn(CANARY, repr(vars(replies).keys()) + repr(logs.output))

    def test_injected_failures_never_break_requests_or_streams(self) -> None:
        for name in ("now", "session_key", "request_finished"):
            with self.subTest(failing=name):
                replies = ReplyWindows(RUN, lambda record: True, clock=Clock(T0))

                def boom(*args, **kwargs):
                    raise RuntimeError("injected")

                setattr(replies, name, boom)
                client = self.build(replies)
                client.cookies.set("recall_session", CANARY)
                self.assertEqual(client.get("/api/me").text, "x" * 50)
                with client.stream("POST", "/api/agents/a1/chats/c1/messages") as response:
                    self.assertEqual(response.status_code, 200)
                    self.assertEqual(b"".join(response.iter_bytes()), b"data: hi\n\n")

    def test_disabled_adds_no_work(self) -> None:
        client = self.build(None)
        self.assertEqual(client.get("/api/me").status_code, 200)


if __name__ == "__main__":
    unittest.main()
