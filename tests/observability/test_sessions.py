"""Session-hours and reads after reply: fake clock, active versus idle, canary cookie, bounds, flush at stop, off."""
from __future__ import annotations

import logging
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import PlainTextResponse, StreamingResponse
from fastapi.testclient import TestClient

from src.observability.http_counters import HttpCounterMiddleware
from src.observability.records import ReplyRecord, SessionHourRecord
from src.observability.sessions import READ_WINDOW_S, SEND_TEMPLATE, SessionTracker
from src.observability.store import ObservabilityStore, RunIdentity
from src.observability.writer import MetricsWriter

RUN = "c" * 32
HOUR0 = 1_800_000_000 // 3600 * 3600
CANARY = "CANARY-session-cookie-7f3a91"
READ = "/api/agents/{agent_id}/chats/{chat_id}"


class Clock:
    def __init__(self, t: float) -> None:
        self.t = float(t)

    def __call__(self) -> float:
        return self.t


def cookie(value: str) -> list:
    return [(b"cookie", f"theme=dark; recall_session={value}".encode())]


class TrackerCase(unittest.TestCase):
    def setUp(self) -> None:
        self.clock = Clock(HOUR0)
        self.out: list = []
        self.tracker = SessionTracker(RUN, self.out.append, clock=self.clock)

    def key(self, value: str):
        return self.tracker.session_key(cookie(value))

    def finish(self, value, *, template="/api/me", method="GET", size=100, status=200, dashboard=False, at=None):
        self.tracker.request_finished(
            self.key(value) if value else None, dashboard=dashboard, response_bytes=size, template=template,
            method=method, status=status, started=self.clock.t if at is None else at,
        )

    def hours(self) -> list[SessionHourRecord]:
        return [r for r in self.out if isinstance(r, SessionHourRecord)]

    def replies(self) -> list[ReplyRecord]:
        return [r for r in self.out if isinstance(r, ReplyRecord)]


class SessionHourTests(TrackerCase):
    def test_rollover_flushes_one_aggregate_with_active_and_idle(self) -> None:
        self.finish("a", template=SEND_TEMPLATE, method="POST", size=500)
        self.finish("a", size=100)
        self.finish("b", size=40)
        self.finish("b", size=60)
        self.finish("b", size=0, dashboard=True)  # dashboard traffic is not counted
        self.finish(None, size=7)  # no cookie: anonymous
        self.assertEqual(self.hours(), [])
        self.clock.t = HOUR0 + 3600 + 5
        self.tracker.tick()
        (row,) = self.hours()
        self.assertEqual(
            (row.hour_start, row.sessions_active, row.sessions_idle, row.requests_active, row.requests_idle,
             row.bytes_active, row.bytes_idle, row.anonymous_requests, row.anonymous_bytes, row.partial),
            (HOUR0, 1, 1, 2, 2, 600, 100, 1, 7, False),
        )
        self.finish("a")  # the next hour starts clean
        self.clock.t = HOUR0 + 2 * 3600
        self.tracker.tick()
        self.assertEqual([(h.hour_start, h.sessions_idle, h.sessions_active) for h in self.hours()],
                         [(HOUR0, 1, 1), (HOUR0 + 3600, 1, 0)])

    def test_sse_only_session_is_idle_and_connected(self) -> None:
        key = self.key("sse-only")
        self.tracker.stream_opened(key)
        self.clock.t = HOUR0 + 3600 + 1
        self.tracker.tick()  # the stream is still open into the next hour
        self.clock.t = HOUR0 + 7200 + 1
        self.tracker.tick()
        self.tracker.stream_closed(key)
        self.assertEqual([(h.sessions_idle, h.sessions_active, h.requests_idle) for h in self.hours()], [(1, 0, 0), (1, 0, 0)])

    def test_stop_flushes_partial_hour_and_ignores_later_events(self) -> None:
        self.finish("a", size=10)
        self.clock.t += 600
        self.tracker.stop()
        (row,) = self.hours()
        self.assertEqual((row.partial, row.sessions_idle, row.bytes_idle), (True, 1, 10))
        self.finish("a")
        self.tracker.stop()
        self.assertEqual(len(self.hours()), 1)

    def test_process_started_mid_hour_flags_first_hour_partial(self) -> None:
        clock = Clock(HOUR0 + 900)
        out: list = []
        tracker = SessionTracker(RUN, out.append, clock=clock)
        tracker.request_finished(tracker.session_key(cookie("a")), dashboard=False, response_bytes=1, template=None,
                                 method="GET", status=200, started=clock.t)
        clock.t = HOUR0 + 3600
        tracker.tick()
        self.assertTrue(out[0].partial)

    def test_empty_hours_write_nothing(self) -> None:
        self.clock.t = HOUR0 + 5 * 3600
        self.tracker.tick()
        self.tracker.stop()
        self.assertEqual(self.out, [])

    def test_memory_is_bounded_and_overflow_counted(self) -> None:
        tracker = SessionTracker(RUN, self.out.append, clock=self.clock, max_sessions=3)
        for i in range(10):
            tracker.request_finished(tracker.session_key(cookie(f"s{i}")), dashboard=False, response_bytes=10,
                                     template=None, method="GET", status=200, started=self.clock.t)
        self.assertEqual(len(tracker._sessions), 3)
        tracker.stop()
        (row,) = self.hours()
        self.assertEqual((row.sessions_idle, row.requests_idle, row.overflow_requests, row.overflow_bytes), (3, 3, 7, 70))

    def test_key_is_salted_per_process_and_not_the_cookie(self) -> None:
        other = SessionTracker(RUN, self.out.append, clock=self.clock)
        key = self.key("same")
        self.assertEqual(key, self.key("same"))
        self.assertNotEqual(key, other.session_key(cookie("same")))
        self.assertNotIn(b"same", key)
        self.assertIsNone(self.tracker.session_key([(b"cookie", b"other=1")]))
        self.assertIsNone(self.tracker.session_key([(b"cookie", b"recall_session=")]))


class ReadsAfterTests(TrackerCase):
    def send(self, who="a", status=200):
        self.finish(who, template=SEND_TEMPLATE, method="POST", status=status)

    def read(self, who="a", template=READ, at=None, method="GET"):
        self.finish(who, template=template, method=method, at=at)

    def test_reads_inside_window_counted_for_the_same_session_only(self) -> None:
        self.send("a")
        self.send("b")
        self.clock.t += 2
        self.read("a")
        self.read("a", template="/api/chats")
        self.read("a", template="/api/agents/{agent_id}/chats")
        self.read("b", template="/api/agents/{agent_id}/chats/{chat_id}/models")  # not a read template
        self.read("a", template="/api/me")  # not a chat read
        self.read("a", method="POST")
        self.read("c")  # no window of its own
        self.clock.t += READ_WINDOW_S  # outside the window now
        self.read("a", at=self.clock.t)
        self.clock.t += 60
        self.tracker.tick()
        self.assertEqual(sorted(r.reads_after for r in self.replies()), [0, 3])
        self.assertTrue(all(r.window_s == READ_WINDOW_S and r.at == HOUR0 for r in self.replies()))

    def test_failed_send_opens_no_window_and_new_send_closes_the_old(self) -> None:
        self.send("a", status=500)
        self.read("a")
        self.send("a")
        self.read("a")
        self.send("a")
        self.assertEqual([r.reads_after for r in self.replies()], [1])
        self.tracker.stop()
        self.assertEqual([r.reads_after for r in self.replies()], [1, 0])

    def test_open_windows_are_bounded(self) -> None:
        tracker = SessionTracker(RUN, self.out.append, clock=self.clock, max_windows=2)
        for i in range(5):
            tracker.request_finished(tracker.session_key(cookie(f"s{i}")), dashboard=False, response_bytes=1,
                                     template=SEND_TEMPLATE, method="POST", status=200, started=self.clock.t)
        self.assertEqual((len(tracker._windows), tracker.window_overflow), (2, 3))


class MiddlewareTests(unittest.TestCase):
    def build(self, tracker):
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

        @app.get("/api/admin/dashboard/overview")
        def dash():
            return PlainTextResponse("d" * 99)

        class Rec:
            def record(self, sample):
                return True

        app.add_middleware(HttpCounterMiddleware, recorder=Rec(), run_id=RUN, sessions=tracker)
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
            clock = Clock(HOUR0 + 10)
            tracker = SessionTracker(run, writer.record, clock=clock)
            client = self.build(tracker)
            client.cookies.set("recall_session", CANARY)
            client.get("/api/me")
            client.get("/api/admin/dashboard/overview")
            client.post("/api/agents/a1/chats/c1/messages")
            client.get("/api/agents/a1/chats/c1")
            anonymous = TestClient(client.app)
            anonymous.get("/api/me")
            tracker.stop()
            writer.stop(5)
            (row,) = store.list_session_hours()
            self.assertEqual((row.sessions_active, row.sessions_idle, row.requests_active, row.anonymous_requests),
                             (1, 0, 3, 1))
            self.assertTrue(row.partial)
            self.assertEqual([r.reads_after for r in store.list_replies()], [1])
            raw = b""
            for f in Path(tmp).iterdir():
                raw += f.read_bytes()
            self.assertNotIn(CANARY.encode(), raw)
            with closing(sqlite3.connect(path)) as conn:
                dump = "\n".join(conn.iterdump())
            self.assertNotIn(CANARY, dump)
            self.assertNotIn(CANARY, repr(vars(tracker).keys()) + repr(logs.output))

    def test_injected_tracker_failures_never_break_requests_or_streams(self) -> None:
        for name in ("now", "session_key", "stream_opened", "stream_closed", "request_finished"):
            with self.subTest(failing=name):
                tracker = SessionTracker(RUN, lambda record: True, clock=Clock(HOUR0))

                def boom(*args, **kwargs):
                    raise RuntimeError("injected")

                setattr(tracker, name, boom)
                client = self.build(tracker)
                client.cookies.set("recall_session", CANARY)
                self.assertEqual(client.get("/api/me").text, "x" * 50)
                with client.stream("POST", "/api/agents/a1/chats/c1/messages") as response:
                    self.assertEqual(response.status_code, 200)
                    self.assertEqual(b"".join(response.iter_bytes()), b"data: hi\n\n")

    def test_off_tracker_none_adds_no_work(self) -> None:
        client = self.build(None)
        self.assertEqual(client.get("/api/me").status_code, 200)


if __name__ == "__main__":
    unittest.main()
