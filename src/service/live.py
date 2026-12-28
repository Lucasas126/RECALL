"""In-process change notifier for open chats: members of a shared agent see each other's turns at once.

`publish` tells every current subscriber of a chat that something changed (a turn was stored, a reply started or
ended, the chat was renamed or deleted). Nothing is buffered without subscribers, so an unwatched chat costs nothing.
Subscribers get a `SimpleQueue` they read from any thread; the web route turns it into server-sent events.
"""
from __future__ import annotations

import asyncio
import threading
from collections.abc import Callable, Iterable
from queue import SimpleQueue

ChatKey = tuple[str, str, str]  # (owner, agent, chat)


class ChatChanges:
    def __init__(self, listener: Callable[[str, str, str, str], None] | None = None) -> None:
        self._lock = threading.Lock()
        self._subscribers: dict[ChatKey, list[SimpleQueue]] = {}
        self._listener = listener  # told of every change, watched or not (feeds the per-person event stream)

    def subscribe(self, owner: str, agent_id: str, chat_id: str) -> SimpleQueue:
        queue: SimpleQueue = SimpleQueue()
        with self._lock:
            self._subscribers.setdefault((owner, agent_id, chat_id), []).append(queue)
        return queue

    def unsubscribe(self, owner: str, agent_id: str, chat_id: str, queue: SimpleQueue) -> None:
        key = (owner, agent_id, chat_id)
        with self._lock:
            queues = self._subscribers.get(key)
            if queues is None:
                return
            if queue in queues:
                queues.remove(queue)
            if not queues:
                del self._subscribers[key]

    def publish(self, owner: str, agent_id: str, chat_id: str, kind: str) -> None:
        with self._lock:
            queues = list(self._subscribers.get((owner, agent_id, chat_id), ()))
        for queue in queues:
            queue.put(kind)
        if self._listener is not None:
            self._listener(owner, agent_id, chat_id, kind)

    def watched(self) -> int:
        """Number of chats with at least one subscriber (tests, diagnostics)."""
        with self._lock:
            return len(self._subscribers)


USER_EVENT_KINDS = frozenset({"chats", "agents", "invitations", "preferences", "tasks", "processes"})
MAX_USER_STREAMS = 16  # open event streams one person may hold; opening another closes the oldest


class UserStream:
    """One open `/api/events` connection: the kinds that changed since it last read, coalesced into a set."""

    def __init__(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop
        self._lock = threading.Lock()
        self._kinds: set[str] = set()
        self._closed = False
        self._wake = asyncio.Event()

    def push(self, kinds: Iterable[str]) -> bool:
        """Record kinds from any thread; False when the stream's loop is gone (the caller drops it)."""
        with self._lock:
            self._kinds.update(kinds)
        return self._signal()

    def close(self) -> None:
        with self._lock:
            self._closed = True
        self._signal()

    def _signal(self) -> bool:
        try:
            self._loop.call_soon_threadsafe(self._wake.set)
        except RuntimeError:
            return False
        return True

    async def next(self, timeout: float) -> tuple[list[str], bool]:
        """Wait up to `timeout` for changes: `(sorted kinds, closed)`; no kinds and not closed means the wait timed out."""
        try:
            await asyncio.wait_for(self._wake.wait(), timeout)
        except asyncio.TimeoutError:
            pass
        with self._lock:
            kinds, self._kinds = sorted(self._kinds), set()
            closed = self._closed
            self._wake.clear()
        return kinds, closed


class UserChanges:
    """In-process notifier of what changed for a person (chat lists, invitations, preferences), never any content.

    Streams are per person: `publish` reaches only the listed people, so nobody learns of changes to agents they
    cannot reach. Kinds are a fixed small set and repeated ones coalesce, so a slow client costs one set.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._streams: dict[str, list[UserStream]] = {}

    def subscribe(self, user_id: str) -> UserStream:
        stream = UserStream(asyncio.get_running_loop())
        with self._lock:
            streams = self._streams.setdefault(user_id, [])
            streams.append(stream)
            evicted = streams[:-MAX_USER_STREAMS]
            del streams[:-MAX_USER_STREAMS]
        for old in evicted:
            old.close()
        return stream

    def unsubscribe(self, user_id: str, stream: UserStream) -> None:
        with self._lock:
            streams = self._streams.get(user_id)
            if streams is None:
                return
            if stream in streams:
                streams.remove(stream)
            if not streams:
                del self._streams[user_id]

    def publish(self, user_ids: Iterable[str], *kinds: str) -> None:
        unknown = set(kinds) - USER_EVENT_KINDS
        if unknown:
            raise ValueError(f"unknown user event kinds: {sorted(unknown)}")
        for user_id in set(user_ids):
            with self._lock:
                streams = list(self._streams.get(user_id, ()))
            for stream in streams:
                if not stream.push(kinds):
                    self.unsubscribe(user_id, stream)

    def watching(self) -> int:
        """Number of open streams (tests, diagnostics)."""
        with self._lock:
            return sum(len(streams) for streams in self._streams.values())
