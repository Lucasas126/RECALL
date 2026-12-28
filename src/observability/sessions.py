"""Per-hour session aggregates and reads after a web reply, kept in memory and flushed as aggregate rows.

A session is identified only by HMAC(per-process random salt, cookie value): the key lives in memory for the current
UTC hour, is never written or logged and is gone after the flush. Only sums leave this module: one `SessionHourRecord`
per hour (no per-session rows) and one `ReplyRecord` per reply. Memory is bounded by `MAX_SESSIONS_PER_HOUR`,
`MAX_OPEN_WINDOWS` and the open-stream map; anything beyond is counted in the overflow columns, never grown.
"""
from __future__ import annotations

import hashlib
import hmac
import secrets
import threading
import time
from collections.abc import Callable
from typing import Final

from src.observability.records import ReplyRecord, SessionHourRecord

HOUR_S: Final = 3600
READ_WINDOW_S: Final = 10
MAX_SESSIONS_PER_HOUR: Final = 10_000
MAX_OPEN_WINDOWS: Final = 1_000
WINDOW_GRACE_S: Final = 30  # a read that started inside the window may finish a little later
TICK_S: Final = 5.0

SEND_TEMPLATE: Final = "/api/agents/{agent_id}/chats/{chat_id}/messages"
# GET routes the page calls to read chat state: the chat itself (its messages window), one agent's list, all chats.
READ_TEMPLATES: Final = frozenset({
    "/api/agents/{agent_id}/chats/{chat_id}",
    "/api/agents/{agent_id}/chats",
    "/api/chats",
})


class _Session:
    __slots__ = ("requests", "bytes", "had_turn")

    def __init__(self) -> None:
        self.requests = 0
        self.bytes = 0
        self.had_turn = False


class _Window:
    __slots__ = ("start", "reads")

    def __init__(self, start: float) -> None:
        self.start = start
        self.reads = 0


class SessionTracker:
    """Accumulates session-hours and reply windows; `sink` receives the finished records (a writer's `record`)."""

    def __init__(
        self, run_id: str, sink: Callable[[SessionHourRecord | ReplyRecord], object], *, cookie_name: str = "recall_session",
        clock: Callable[[], float] = time.time, max_sessions: int = MAX_SESSIONS_PER_HOUR,
        max_windows: int = MAX_OPEN_WINDOWS,
    ) -> None:
        self.run_id = run_id
        self._sink = sink
        self._cookie = cookie_name.encode()
        self._clock = clock
        self._max_sessions = max_sessions
        self._max_windows = max_windows
        self._salt = secrets.token_bytes(32)  # per process, memory only
        self._lock = threading.Lock()
        self._active = True
        self._hour = self._hour_of(self._clock())
        self._partial = self._clock() > self._hour  # this process did not see the first hour from its start
        self._sessions: dict[bytes, _Session] = {}
        self._streams: dict[bytes, int] = {}  # open SSE connections per session key
        self._windows: dict[bytes, _Window] = {}
        self._anon_requests = self._anon_bytes = self._overflow_requests = self._overflow_bytes = 0
        self.sink_errors = 0
        self.window_overflow = 0  # reply windows not opened because too many were open

    def now(self) -> float:
        """The tracker's clock, so request starts and reply windows share one time base."""
        return self._clock()

    # ------------------------------------------------------------ keys
    @staticmethod
    def _hour_of(now: float) -> int:
        return int(now) // HOUR_S * HOUR_S

    def session_key(self, headers) -> bytes | None:
        """The in-memory key of the session cookie in raw ASGI `headers`, None when there is no such cookie."""
        for name, value in headers or ():
            if name == b"cookie":
                for part in value.split(b";"):
                    key, _, cookie = part.strip().partition(b"=")
                    if key == self._cookie and cookie:
                        return hmac.new(self._salt, cookie, hashlib.sha256).digest()[:16]
        return None

    # ------------------------------------------------------------ events (called by the HTTP middleware)
    def stream_opened(self, key: bytes | None) -> None:
        if key is None:
            return
        with self._lock:
            if not self._active:
                return
            out = self._roll()
            if key in self._streams or len(self._streams) < self._max_sessions:
                self._streams[key] = self._streams.get(key, 0) + 1
                self._touch(key)
        self._emit(out)

    def stream_closed(self, key: bytes | None) -> None:
        if key is None:
            return
        with self._lock:
            count = self._streams.get(key, 0)
            if count > 1:
                self._streams[key] = count - 1
            else:
                self._streams.pop(key, None)

    def request_finished(
        self, key: bytes | None, *, dashboard: bool, response_bytes: int | None, template: str | None, method: str,
        status: int | None, started: float,
    ) -> None:
        """One finished request (its stream ended); `started` is the epoch second it began."""
        if dashboard:
            return
        size = response_bytes or 0
        turn = method == "POST" and template == SEND_TEMPLATE
        with self._lock:
            if not self._active:
                return
            out = self._roll()
            now = self._clock()
            if key is None:
                self._anon_requests += 1
                self._anon_bytes += size
            else:
                session = self._touch(key)
                if session is None:
                    self._overflow_requests += 1
                    self._overflow_bytes += size
                else:
                    session.requests += 1
                    session.bytes += size
                    if turn:
                        session.had_turn = True
                self._web_reply(key, template, method, status, started, now, turn, out)
        self._emit(out)

    def _web_reply(self, key, template, method, status, started, now, turn, out) -> None:
        window = self._windows.get(key)
        if turn and status == 200:
            if window is not None:
                out.append(self._close(window))
            if key in self._windows or len(self._windows) < self._max_windows:
                self._windows[key] = _Window(now)
            else:
                self._windows.pop(key, None)
                self.window_overflow += 1
        elif window is not None and method == "GET" and template in READ_TEMPLATES:
            if window.start <= started <= window.start + READ_WINDOW_S:
                window.reads += 1

    def _close(self, window: _Window) -> ReplyRecord:
        return ReplyRecord(self.run_id, window.start, window.reads, READ_WINDOW_S)

    # ------------------------------------------------------------ time
    def tick(self) -> None:
        """Roll the hour and close expired reply windows; called by a timer, so quiet periods still flush."""
        with self._lock:
            if not self._active:
                return
            out = self._roll()
        self._emit(out)

    def stop(self) -> None:
        """Clean stop: flush every open window and the running hour (flagged partial). Later events are ignored."""
        with self._lock:
            if not self._active:
                return
            out = self._roll()
            self._active = False
            out.extend(self._close(w) for w in self._windows.values())
            self._windows.clear()
            out.extend(self._hour_records(partial=True))
            self._sessions.clear()
            self._streams.clear()
        self._emit(out)

    # ------------------------------------------------------------ internals (lock held)
    def _touch(self, key: bytes) -> _Session | None:
        session = self._sessions.get(key)
        if session is None:
            if len(self._sessions) >= self._max_sessions:
                return None
            session = self._sessions[key] = _Session()
        return session

    def _roll(self) -> list:
        """Expire reply windows and, when the UTC hour changed, flush the finished hour. Returns records to emit."""
        now = self._clock()
        out: list = []
        for key in [k for k, w in self._windows.items() if now >= w.start + READ_WINDOW_S + WINDOW_GRACE_S]:
            out.append(self._close(self._windows.pop(key)))
        hour = self._hour_of(now)
        if hour > self._hour:
            out.extend(self._hour_records(partial=self._partial))
            self._hour, self._partial = hour, False
            self._sessions.clear()
            for key in list(self._streams):  # a stream still open is connected in the new hour too
                self._touch(key)
        return out

    def _hour_records(self, *, partial: bool) -> list[SessionHourRecord]:
        """The running hour as one aggregate row; none when nothing happened in it."""
        active = [s for s in self._sessions.values() if s.had_turn]
        idle = [s for s in self._sessions.values() if not s.had_turn]
        record = SessionHourRecord(
            self.run_id, self._hour, len(active), len(idle),
            sum(s.requests for s in active), sum(s.requests for s in idle),
            sum(s.bytes for s in active), sum(s.bytes for s in idle),
            self._anon_requests, self._anon_bytes, self._overflow_requests, self._overflow_bytes, partial,
        )
        self._anon_requests = self._anon_bytes = self._overflow_requests = self._overflow_bytes = 0
        idle_only = not self._sessions and not record.anonymous_requests and not record.overflow_requests
        return [] if idle_only else [record]

    def _emit(self, records: list) -> None:
        for record in records:
            try:
                self._sink(record)
            except Exception:  # noqa: BLE001 - observing must never break a request
                self.sink_errors += 1


class SessionTicker:
    """Daemon thread calling `tracker.tick` every few seconds until stopped."""

    def __init__(self, tracker: SessionTracker, interval_s: float = TICK_S) -> None:
        self._tracker = tracker
        self._interval = interval_s
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread is None:
            self._thread = threading.Thread(target=self._loop, name="obs-sessions", daemon=True)
            self._thread.start()

    def stop(self, timeout_s: float = 2.0) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout_s)

    def _loop(self) -> None:
        while not self._stop.wait(self._interval):
            self._tracker.tick()
