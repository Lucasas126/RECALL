"""In-process change notifier for open chats: members of a shared agent see each other's turns at once.

`publish` tells every current subscriber of a chat that something changed (a turn was stored, a reply started or
ended, the chat was renamed or deleted). Nothing is buffered without subscribers, so an unwatched chat costs nothing.
Subscribers get a `SimpleQueue` they read from any thread; the web route turns it into server-sent events.
"""
from __future__ import annotations

import asyncio
import hmac
import secrets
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
ROW_FIELDS = frozenset({"unread", "pending_approvals", "active"})  # what a row patch may carry: the dots, never content
MAX_PENDING_ROWS = 200  # row patches one slow stream may hold; past it the debounced list refetch still reconciles
MAX_USER_STREAMS = 16  # open event streams one person may hold; opening another closes the oldest
CHAT_KINDS = frozenset({"renamed", "deleted", "queue", "turn", "reply_started", "reply_done"})  # what `ChatChanges` publishes
MAX_CHAT_SLOTS = 4  # chats one stream may watch at once (one per visible pane)


class UserStream:
    """One open `/api/events` connection: the kinds that changed since it last read, coalesced into a set."""

    def __init__(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop
        self._lock = threading.Lock()
        self._kinds: set[str] = set()
        self._rows: dict[tuple[str, str], dict] = {}  # (agent, chat) -> the latest fields of that chat's list row
        self._closed = False
        self._wake = asyncio.Event()
        self.user_id = ""
        self.handle = ""  # opaque, unguessable; set when the connection asked to watch chats
        self._generation = 0
        self._slots: dict[int, ChatKey] = {}
        self._chat_kinds: dict[int, set[str]] = {}
        self._gone: set[int] = set()

    def push(self, kinds: Iterable[str]) -> bool:
        """Record kinds from any thread; False when the stream's loop is gone (the caller drops it)."""
        with self._lock:
            self._kinds.update(kinds)
        return self._signal()

    def push_row(self, agent_id: str, chat_id: str, fields: dict) -> bool:
        """Record new values for one chat's list row (later values win); False when the stream's loop is gone."""
        with self._lock:
            if len(self._rows) < MAX_PENDING_ROWS or (agent_id, chat_id) in self._rows:
                self._rows.setdefault((agent_id, chat_id), {}).update(fields)
        return self._signal()

    def drain_rows(self) -> list[dict]:
        """Pending row patches: `{agent_id, chat_id, <fields>}`, one per chat."""
        with self._lock:
            rows = [{"agent_id": agent, "chat_id": chat, **fields} for (agent, chat), fields in self._rows.items()]
            self._rows = {}
        return rows

    def close(self) -> None:
        with self._lock:
            self._closed = True
        self._signal()

    def push_chat(self, key: ChatKey, kind: str) -> bool:
        """Record a chat change for every slot watching `key`; False when the stream's loop is gone."""
        with self._lock:
            for slot, watched in self._slots.items():
                if watched == key:
                    self._chat_kinds.setdefault(slot, set()).add(kind)
        return self._signal()

    def drop_slots(self, key: ChatKey) -> list[ChatKey]:
        """Stop watching `key` (access was lost): its slots report `gone` once and nothing else follows."""
        with self._lock:
            slots = [slot for slot, watched in self._slots.items() if watched == key]
            for slot in slots:
                del self._slots[slot]
                self._chat_kinds.pop(slot, None)
                self._gone.add(slot)
        self._signal()
        return [key] if slots else []

    def drain_chats(self) -> list[dict]:
        """Pending chat notices, one per slot: `{slot, generation, kinds}` or `{slot, generation, gone}`."""
        with self._lock:
            notices = [{"slot": slot, "generation": self._generation, "kinds": sorted(kinds)}
                       for slot, kinds in sorted(self._chat_kinds.items()) if kinds]
            notices += [{"slot": slot, "generation": self._generation, "gone": True} for slot in sorted(self._gone)]
            self._chat_kinds, self._gone = {}, set()
        return notices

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
        self._watchers: dict[ChatKey, set[UserStream]] = {}  # chat -> streams with a slot on it

    def subscribe(self, user_id: str, watch_chats: bool = False) -> UserStream:
        stream = UserStream(asyncio.get_running_loop())
        stream.user_id = user_id
        if watch_chats:
            stream.handle = secrets.token_urlsafe(16)
        with self._lock:
            streams = self._streams.setdefault(user_id, [])
            streams.append(stream)
            evicted = streams[:-MAX_USER_STREAMS]
            del streams[:-MAX_USER_STREAMS]
        for old in evicted:
            self._unwatch(old)
            old.close()
        return stream

    def find(self, user_id: str, handle: str) -> UserStream | None:
        """The person's open stream with this handle (None for any other person's, or an unknown one)."""
        with self._lock:
            streams = list(self._streams.get(user_id, ()))
        return next((s for s in streams if s.handle and hmac.compare_digest(s.handle, handle)), None)

    def set_watch(self, stream: UserStream, generation: int, slots: dict[int, ChatKey]) -> bool:
        """Replace the stream's watched chats; False (nothing changes) unless `generation` is newer than the current one.

        Notices pending for a slot whose chat changed are discarded, so nothing of the old chat arrives under the new one.
        """
        if len(slots) > MAX_CHAT_SLOTS or any(not 0 <= slot < MAX_CHAT_SLOTS for slot in slots):
            raise ValueError("too many chat slots")
        with self._lock:
            with stream._lock:
                if stream._closed or generation <= stream._generation:
                    return False
                previous = stream._slots
                stream._generation, stream._slots = generation, dict(slots)
                for slot in list(stream._chat_kinds):
                    if previous.get(slot) != slots.get(slot):
                        del stream._chat_kinds[slot]
                stream._gone -= set(slots)
            for key in set(previous.values()) - set(slots.values()):
                self._forget(key, stream)
            for key in set(slots.values()):
                self._watchers.setdefault(key, set()).add(stream)
        return True

    def watchers(self, key: ChatKey) -> list[UserStream]:
        with self._lock:
            return list(self._watchers.get(key, ()))

    def publish_chat(self, key: ChatKey, kind: str, allowed: Callable[[str], bool]) -> None:
        """Tell the streams watching `key` that it changed, if `allowed(person)` still holds; others lose the slot."""
        if kind not in CHAT_KINDS:
            raise ValueError(f"unknown chat event kind: {kind!r}")
        for stream in self.watchers(key):
            if not allowed(stream.user_id):
                stream.drop_slots(key)
                with self._lock:
                    self._forget(key, stream)
            elif not stream.push_chat(key, kind):
                self.unsubscribe(stream.user_id, stream)

    def _forget(self, key: ChatKey, stream: UserStream) -> None:
        watching = self._watchers.get(key)
        if watching is not None:
            watching.discard(stream)
            if not watching:
                del self._watchers[key]

    def _unwatch(self, stream: UserStream) -> None:
        with self._lock:
            for key in set(stream._slots.values()):
                self._forget(key, stream)

    def unsubscribe(self, user_id: str, stream: UserStream) -> None:
        self._unwatch(stream)
        with self._lock:
            streams = self._streams.get(user_id)
            if streams is None:
                return
            if stream in streams:
                streams.remove(stream)
            if not streams:
                del self._streams[user_id]

    def publish_row(self, people: Iterable[str], agent_id: str, chat_id: str, fields: dict) -> None:
        """Send one chat's new dot values to the listed people (those who reach the agent; the caller decides who).

        The patch rides next to the usual `chats` notice (which makes the page refetch the list), so a client that
        does not know patches loses nothing. Streams are per person: nobody else ever receives it."""
        unknown = set(fields) - ROW_FIELDS
        if unknown:
            raise ValueError(f"unknown row fields: {sorted(unknown)}")
        for user_id in set(people):
            with self._lock:
                streams = list(self._streams.get(user_id, ()))
            for stream in streams:
                if not stream.push_row(agent_id, chat_id, fields):
                    self.unsubscribe(user_id, stream)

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
