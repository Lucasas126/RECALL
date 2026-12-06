"""Speech-to-text of a web recording started as soon as the recording stops, before the message is sent.

The web UI uploads a finished recording when the person has turned on "Transcribe voice notes as soon as I record
them"; the server transcribes it in the background and hands back an id at once. The page polls the id to show what
was heard, and the message that finally carries the recording names the id so the turn reuses that text instead of
transcribing again.

Everything here is best effort: an entry that failed, expired, was evicted or belongs to someone else is simply not
found, and the send path transcribes the recording as it always did. Entries live in memory only, scoped to
(owner, person, agent), so nobody can read or consume another person's result.
"""
from __future__ import annotations

import hashlib
import secrets
import threading
from concurrent.futures import CancelledError, Future, ThreadPoolExecutor
from dataclasses import dataclass
from time import monotonic
from typing import Callable

# who an entry belongs to: (data owner, the person who recorded it, agent)
Scope = tuple[str, str, str]
# what the transcription was made with: (model, language, zdr, prompt); a result is reused only for the same settings
Settings = tuple[str, str, bool, str]

ID_PATTERN = r"^[A-Za-z0-9_-]{8,64}$"


class VoiceTranscriptsFull(RuntimeError):
    """Too many transcriptions still running for this person (or in total)."""


def audio_digest(data: bytes) -> str:
    """A fingerprint of a recording's bytes, so a result is only used for the very same audio."""
    return hashlib.sha256(data).hexdigest()


@dataclass
class _Entry:
    scope: Scope
    born: float
    digest: str
    settings: Settings
    future: Future


class VoiceTranscripts:
    """Bounded in-memory store of early transcriptions: at most `MAX_PER_USER` per person and `MAX` in total, each
    forgotten `TTL` seconds after it started. Finished entries make room for new ones; running ones are never evicted."""

    TTL = 30 * 60
    MAX = 128
    MAX_PER_USER = 8
    WAIT = 120  # longest a send waits for a transcription still running before transcribing again itself

    def __init__(self, workers: int = 2) -> None:
        self._lock = threading.Lock()
        self._entries: dict[str, _Entry] = {}
        self._pool = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="voice-stt")

    def _expire(self, now: float) -> None:
        for key in [key for key, entry in self._entries.items() if now - entry.born > self.TTL]:
            self._entries.pop(key).future.cancel()

    def _make_room(self, keys: list[str], limit: int) -> bool:
        """Drop the oldest finished entries among `keys` until fewer than `limit` remain; False if that is not enough."""
        finished = sorted((k for k in keys if self._entries[k].future.done()), key=lambda k: self._entries[k].born)
        while len(keys) >= limit and finished:
            oldest = finished.pop(0)
            self._entries.pop(oldest)
            keys.remove(oldest)
        return len(keys) < limit

    def start(self, scope: Scope, digest: str, settings: Settings, work: Callable[[], str]) -> str:
        """Run `work` in the background and return the new entry's id. Raises `VoiceTranscriptsFull` when no room."""
        now = monotonic()
        with self._lock:
            self._expire(now)
            mine = [k for k, entry in self._entries.items() if entry.scope[:2] == scope[:2]]
            if not self._make_room(mine, self.MAX_PER_USER) or not self._make_room(list(self._entries), self.MAX):
                raise VoiceTranscriptsFull("too many voice transcriptions are running")
            key = secrets.token_urlsafe(16)
            try:
                future = self._pool.submit(work)
            except RuntimeError as exc:  # the pool is shut down: the service is closing
                raise VoiceTranscriptsFull("the service is closing") from exc
            self._entries[key] = _Entry(scope, now, digest, settings, future)
            return key

    def _find(self, scope: Scope, key: str) -> _Entry | None:
        entry = self._entries.get(key)
        if entry is None or entry.scope != scope:
            return None
        if monotonic() - entry.born > self.TTL:
            self._entries.pop(key).future.cancel()
            return None
        return entry

    def status(self, scope: Scope, key: str) -> dict | None:
        """`{id, status, text}` with status pending, done or failed (an empty result counts as failed); None if unknown."""
        with self._lock:
            entry = self._find(scope, key)
        if entry is None:
            return None
        if not entry.future.done():
            return {"id": key, "status": "pending", "text": ""}
        try:
            text = (entry.future.result() or "").strip()
        except (Exception, CancelledError):
            text = ""
        return {"id": key, "status": "done" if text else "failed", "text": text}

    def discard(self, scope: Scope, key: str) -> bool:
        """Forget an entry (the recording was removed): a transcription not started yet is cancelled, a running one's
        result is dropped when it arrives."""
        with self._lock:
            entry = self._find(scope, key)
            if entry is None:
                return False
            self._entries.pop(key)
        entry.future.cancel()
        return True

    def take(self, scope: Scope, key: str, digest: str, settings: Settings) -> str | None:
        """The heard text for this exact recording and settings, waiting for it if still running; the entry is used
        once. None when unknown, someone else's, for other audio or settings, failed, empty or too slow."""
        with self._lock:
            entry = self._find(scope, key)
            if entry is None:
                return None
            self._entries.pop(key)
        if entry.digest != digest or entry.settings != settings:
            entry.future.cancel()
            return None
        try:
            return (entry.future.result(timeout=self.WAIT) or "").strip() or None
        except (Exception, CancelledError):  # failed or too slow: the caller transcribes as usual
            return None

    def close(self) -> None:
        with self._lock:
            for entry in self._entries.values():
                entry.future.cancel()
            self._entries.clear()
        self._pool.shutdown(wait=False, cancel_futures=True)
