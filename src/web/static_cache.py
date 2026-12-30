"""In-memory copies of the frontend files: rewritten text and a gzip copy are built once per stamp, not per request.

The page, the stylesheet, the service worker and the text files under `/static` are served from `StaticCache`: the bytes
(after the stamp rewrite) and their gzip copy (level `GZIP_LEVEL`, `mtime=0`, so the bytes are reproducible) are built
on the first request and reused until the frontend stamp changes (a release image never changes it, a source checkout
changes it on every edit). The cache is dropped whole on a stamp change and is capped in entries and bytes.

`PrecompressedAwareGZipMiddleware` replaces Starlette's `GZipMiddleware`: answers carrying `PRECOMPRESSED_MARKER` (set
here, removed before the wire) are passed through untouched, so they are neither compressed twice nor compressed when
the client refused gzip; every other answer is handled exactly as before.
"""
from __future__ import annotations

import gzip
import hashlib
import threading
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Callable

from starlette.datastructures import Headers
from starlette.middleware.gzip import GZipMiddleware, GZipResponder, IdentityResponder
from starlette.requests import Request
from starlette.responses import FileResponse, Response
from starlette.staticfiles import StaticFiles
from starlette.types import Message, Receive, Scope, Send

GZIP_LEVEL = 5
GZIP_MIN_BYTES = 1024
PRECOMPRESSED_MARKER = "x-recall-precompressed"

_MAX_ENTRIES = 64
_MAX_TOTAL_BYTES = 32 * 1024 * 1024
_MAX_FILE_BYTES = 4 * 1024 * 1024
_TEXT_SUFFIXES = frozenset({".js", ".css", ".html", ".svg", ".json", ".webmanifest", ".txt"})


def accepts_gzip(accept_encoding: str) -> bool:
    """True when the header allows gzip: named with q > 0, or covered by `*` with q > 0 (an explicit gzip wins)."""
    star: bool | None = None
    for part in accept_encoding.split(","):
        token, _, params = part.partition(";")
        token = token.strip().lower()
        if token not in ("gzip", "x-gzip", "*"):
            continue
        quality = 1.0
        for param in params.split(";"):
            name, _, value = param.partition("=")
            if name.strip().lower() == "q":
                try:
                    quality = float(value.strip())
                except ValueError:
                    quality = 0.0
        if token == "*":
            star = quality > 0
        else:
            return quality > 0
    return bool(star)


@dataclass(frozen=True)
class Entry:
    identity: bytes
    packed: bytes | None  # None when the text is below the compression minimum or gzip does not make it smaller
    etag: str
    stamp: str
    mtime_ns: int | None = None
    size: int | None = None

    @property
    def total(self) -> int:
        return len(self.identity) + len(self.packed or b"")


def make_entry(data: bytes, stamp: str, *, mtime_ns: int | None = None, size: int | None = None) -> Entry:
    packed = None
    if len(data) >= GZIP_MIN_BYTES:
        candidate = gzip.compress(data, GZIP_LEVEL, mtime=0)
        if len(candidate) < len(data):
            packed = candidate
    return Entry(data, packed, hashlib.sha1(data).hexdigest()[:20], stamp, mtime_ns, size)


class StaticCache:
    """Thread-safe `(key, stamp) -> Entry`, bounded, emptied whenever the stamp changes."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._stamp: str | None = None
        self._entries: dict[str, Entry] = {}
        self._bytes = 0

    def get(self, key: str, stamp: str, build: Callable[[], Entry], *, mtime_ns: int | None = None,
            size: int | None = None) -> Entry:
        with self._lock:
            if stamp != self._stamp:
                self._entries.clear()
                self._bytes = 0
                self._stamp = stamp
            entry = self._entries.get(key)
            if entry is not None and entry.mtime_ns == mtime_ns and entry.size == size:
                return entry
            entry = replace(build(), mtime_ns=mtime_ns, size=size)
            old = self._entries.pop(key, None)
            if old is not None:
                self._bytes -= old.total
            if len(self._entries) >= _MAX_ENTRIES or self._bytes + entry.total > _MAX_TOTAL_BYTES:
                self._entries.clear()
                self._bytes = 0
            self._entries[key] = entry
            self._bytes += entry.total
            return entry

    def __len__(self) -> int:
        return len(self._entries)


def respond(request: Request, entry: Entry, media_type: str, *, last_modified: str | None = None) -> Response:
    """200 (gzip or identity, chosen by Accept-Encoding) or 304, with ETag per variant and Vary."""
    use_gzip = entry.packed is not None and accepts_gzip(request.headers.get("accept-encoding", ""))
    etag = f'"{entry.etag}-gzip"' if use_gzip else f'"{entry.etag}"'
    headers = {"ETag": etag, "Vary": "Accept-Encoding", PRECOMPRESSED_MARKER: "1"}
    if last_modified:
        headers["Last-Modified"] = last_modified
    candidates = [t.strip().removeprefix("W/") for t in request.headers.get("if-none-match", "").split(",")]
    if etag in candidates or request.headers.get("if-none-match", "").strip() == "*":
        return Response(status_code=304, headers=headers)
    if use_gzip:
        headers["Content-Encoding"] = "gzip"
        return Response(entry.packed, media_type=media_type, headers=headers)
    return Response(entry.identity, media_type=media_type, headers=headers)


class CachedStaticFiles(StaticFiles):
    """`StaticFiles` that serves its text files (JS, CSS, HTML, SVG, JSON) from the `StaticCache`.

    Range requests, HEAD, other types (fonts, images) and files over the size cap go through Starlette unchanged."""

    def __init__(self, *args, cache: StaticCache, stamp: Callable[[], str], **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._cache = cache
        self._stamp = stamp

    def file_response(self, full_path, stat_result, scope, status_code: int = 200) -> Response:
        path = Path(full_path)
        if (
            scope["method"] != "GET" or status_code != 200 or path.suffix.lower() not in _TEXT_SUFFIXES
            or stat_result.st_size > _MAX_FILE_BYTES or Headers(scope=scope).get("range")
        ):
            return super().file_response(full_path, stat_result, scope, status_code)
        entry = self._cache.get(
            str(path), self._stamp(), lambda: make_entry(path.read_bytes(), self._stamp()),
            mtime_ns=stat_result.st_mtime_ns, size=stat_result.st_size,
        )
        # Reuse Starlette's own header logic (media type, charset, Last-Modified) on an empty-path FileResponse.
        probe = FileResponse(full_path, stat_result=stat_result)
        return respond(
            Request(scope), entry, probe.media_type or "application/octet-stream",
            last_modified=probe.headers.get("last-modified"),
        )


class PrecompressedAwareGZipMiddleware(GZipMiddleware):
    """`GZipMiddleware` that leaves `PRECOMPRESSED_MARKER` answers alone and honours `q=0`."""

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":  # pragma: no cover
            await self.app(scope, receive, send)
            return
        if accepts_gzip(Headers(scope=scope).get("Accept-Encoding", "")):
            responder: IdentityResponder = GZipResponder(
                self.app, self.minimum_size, compresslevel=self.compresslevel,
                thread_minimum_size=self.thread_minimum_size, exclude_content_types=self.exclude_content_types,
            )
        else:
            responder = IdentityResponder(self.app, self.minimum_size, exclude_content_types=self.exclude_content_types)
        responder.send = send
        passthrough = False

        async def gate(message: Message) -> None:
            nonlocal passthrough
            if message["type"] == "http.response.start":
                headers = [(k, v) for k, v in message.get("headers", [])]
                passthrough = any(k.lower() == PRECOMPRESSED_MARKER.encode() for k, _ in headers)
                if passthrough:
                    message = {**message, "headers": [(k, v) for k, v in headers if k.lower() != PRECOMPRESSED_MARKER.encode()]}
            await (send if passthrough else responder.send_with_compression)(message)

        await self.app(scope, receive, gate)
