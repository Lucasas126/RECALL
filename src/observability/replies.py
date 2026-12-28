"""Reads after a web reply: a bounded in-memory window per session cookie, flushed as one `ReplyRecord` per reply.

The cookie is only ever held as HMAC(per-process random salt, cookie value) in memory, for the life of one reply window:
the key is never written, logged or turned into a metric. There is no session duration or presence accounting and no
timer: windows expire lazily when the next request arrives and are flushed at a clean shutdown (incomplete windows
are written as they stand). While nothing arrives, a finished window stays in memory, so its row is persisted late.
Memory is bounded by `MAX_OPEN_WINDOWS`; beyond it a reply opens no window and is counted in `window_overflow`.
"""
from __future__ import annotations

import hashlib
import hmac
import secrets
import threading
import time
from collections.abc import Callable
from typing import Final

from src.observability.records import ReplyRecord

READ_WINDOW_S: Final = 10
MAX_OPEN_WINDOWS: Final = 1_000
WINDOW_GRACE_S: Final = 30  # a read that started inside the window may finish a little later

SEND_TEMPLATE: Final = "/api/agents/{agent_id}/chats/{chat_id}/messages"
# GET routes the page calls to read chat state: the chat itself (its messages window), one agent's list, all chats.
READ_TEMPLATES: Final = frozenset({
    "/api/agents/{agent_id}/chats/{chat_id}",
    "/api/agents/{agent_id}/chats",
    "/api/chats",
})


class _Window:
    __slots__ = ("start", "reads")

    def __init__(self, start: float) -> None:
        self.start = start
        self.reads = 0


class ReplyWindows:
    """Counts chat reads made by a session cookie right after its web reply; `sink` receives the finished records."""

    def __init__(
        self, run_id: str, sink: Callable[[ReplyRecord], object], *, cookie_name: str = "recall_session",
        clock: Callable[[], float] = time.time, max_windows: int = MAX_OPEN_WINDOWS,
    ) -> None:
        self.run_id = run_id
        self._sink = sink
        self._cookie = cookie_name.encode()
        self._clock = clock
        self._max_windows = max_windows
        self._salt = secrets.token_bytes(32)  # per process, memory only
        self._lock = threading.Lock()
        self._active = True
        self._windows: dict[bytes, _Window] = {}
        self.sink_errors = 0
        self.window_overflow = 0  # reply windows not opened because too many were open

    def now(self) -> float:
        """The tracker's clock, so request starts and reply windows share one time base."""
        return self._clock()

    def session_key(self, headers) -> bytes | None:
        """The in-memory key of the session cookie in raw ASGI `headers`, None when there is no such cookie."""
        for name, value in headers or ():
            if name == b"cookie":
                for part in value.split(b";"):
                    key, _, cookie = part.strip().partition(b"=")
                    if key == self._cookie and cookie:
                        return hmac.new(self._salt, cookie, hashlib.sha256).digest()[:16]
        return None

    def request_finished(
        self, key: bytes | None, *, dashboard: bool, template: str | None, method: str, status: int | None, started: float,
    ) -> None:
        """One finished request (its stream ended); `started` is the epoch second it began. Expires old windows first."""
        with self._lock:
            if not self._active:
                return
            now = self._clock()
            out = self._expire(now)
            if key is not None and not dashboard:
                window = self._windows.get(key)
                if method == "POST" and template == SEND_TEMPLATE and status == 200:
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
        self._emit(out)

    def stop(self) -> None:
        """Clean stop: flush every open window as it stands (some are shorter than the full window). Later events are ignored."""
        with self._lock:
            if not self._active:
                return
            out = self._expire(self._clock())
            self._active = False
            out.extend(self._close(w) for w in self._windows.values())
            self._windows.clear()
        self._emit(out)

    def _expire(self, now: float) -> list[ReplyRecord]:
        return [self._close(self._windows.pop(k)) for k, w in list(self._windows.items())
                if now >= w.start + READ_WINDOW_S + WINDOW_GRACE_S]

    def _close(self, window: _Window) -> ReplyRecord:
        return ReplyRecord(self.run_id, window.start, window.reads, READ_WINDOW_S)

    def _emit(self, records: list[ReplyRecord]) -> None:
        for record in records:
            try:
                self._sink(record)
            except Exception:  # noqa: BLE001 - observing must never break a request
                self.sink_errors += 1
