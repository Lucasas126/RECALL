"""Passive ASGI counters: one HttpMeasurement per HTTP exchange, never reading, buffering or altering traffic."""
from __future__ import annotations

import time
from typing import Callable, Protocol

from src.observability.sessions import SessionTracker
from src.observability.records import (
    ContentEncoding, HttpMeasurement, HttpMethod, MAX_TEMPLATE_LENGTH, RouteGroup, TrafficKind,
)


# Scope extension for a future compressing middleware placed INSIDE this one: before it replaces the body it sets
# `scope[PRE_BYTES_SCOPE_KEY]` to the response body size it received (an int >= 0, written once the body is complete,
# on the same scope dict). This middleware stays outermost, so response_bytes is what actually left the process;
# without the key, body_bytes_pre equals response_bytes only for identity encoding, else it is unknown (NULL).
PRE_BYTES_SCOPE_KEY = "recall.obs.pre_bytes"
_MEDIA_TYPES = (b"image/", b"audio/", b"video/")


class MeasurementRecorder(Protocol):
    """Where finished measurements go; False means the sample was dropped."""

    def record(self, sample: HttpMeasurement) -> bool: ...


# Route templates (never raw paths), matched on whole path segments; the longest prefix wins.
_TEMPLATE_GROUPS: dict[str, RouteGroup] = {
    "/": RouteGroup.PAGE,
    "/sw.js": RouteGroup.PAGE,
    "/favicon.ico": RouteGroup.PAGE,
    "/apple-touch-icon.png": RouteGroup.PAGE,
    "/static": RouteGroup.STATIC,
    "/api/admin/dashboard": RouteGroup.DASHBOARD,
    "/api/admin": RouteGroup.ADMIN,
    "/api/login": RouteGroup.AUTH,
    "/api/logout": RouteGroup.AUTH,
    "/api/agents": RouteGroup.AGENTS,
    "/api/agents/{agent_id}/dream": RouteGroup.DREAMS,
    "/api/dreams": RouteGroup.DREAMS,
    "/api/tool-groups": RouteGroup.AGENTS,
    "/api/me": RouteGroup.ACCOUNT,
    "/api/preferences": RouteGroup.ACCOUNT,
    "/api/invitations": RouteGroup.ACCOUNT,
    "/api/levels": RouteGroup.ACCOUNT,
    "/api/localization": RouteGroup.ACCOUNT,
    "/api/chatgpt": RouteGroup.PROVIDERS,
    "/api/claude": RouteGroup.PROVIDERS,
    "/api/openrouter": RouteGroup.PROVIDERS,
    "/api/providers": RouteGroup.PROVIDERS,
    "/api/speech-to-text": RouteGroup.PROVIDERS,
    "/api/agents/{agent_id}/chats": RouteGroup.CHATS,
    "/api/chats": RouteGroup.CHATS,
    "/api/files": RouteGroup.FILES,
    "/api/models": RouteGroup.MODELS,
    "/api/model-profiles": RouteGroup.MODELS,
    "/api/automations": RouteGroup.AUTOMATIONS,
    "/api/tasks": RouteGroup.TASKS,
    "/api/mcp": RouteGroup.MCP,
    "/api/version": RouteGroup.VERSION,
}
# Mounted apps expose no route template; only these fixed prefixes of the request path may select a group.
_MOUNT_GROUPS: dict[str, RouteGroup] = {"/static": RouteGroup.STATIC}


def _under(prefix: str, path: str) -> bool:
    return path == prefix or (prefix != "/" and path.startswith(prefix + "/"))


def route_group(scope: dict) -> RouteGroup:
    """Bounded group of a finished request: from the matched route template, else the fixed mount table."""
    template = getattr(scope.get("route"), "path", None)
    if isinstance(template, str):
        best = max((p for p in _TEMPLATE_GROUPS if _under(p, template)), key=len, default=None)
        return _TEMPLATE_GROUPS[best] if best is not None else RouteGroup.OTHER
    path = scope.get("path", "")
    for prefix, group in _MOUNT_GROUPS.items():
        if _under(prefix, path):
            return group
    return RouteGroup.OTHER


def route_template(scope: dict) -> str | None:
    """The matched route's declared path (placeholders, never the request path); None when no route matched."""
    template = getattr(scope.get("route"), "path", None)
    if isinstance(template, str) and template.startswith("/") and len(template) <= MAX_TEMPLATE_LENGTH:
        return template
    return None


def traffic_kind(group: RouteGroup, sse: bool, media: bool) -> TrafficKind | None:
    """Closed kind from the route group and the response type; None for unmatched routes (group other)."""
    if sse:
        return TrafficKind.SSE
    if media:
        return TrafficKind.MEDIA
    if group is RouteGroup.STATIC:
        return TrafficKind.STATIC
    if group is RouteGroup.PAGE:
        return TrafficKind.PAGE
    if group is RouteGroup.OTHER:
        return None
    return TrafficKind.API


class HttpCounterMiddleware:
    """Pure ASGI wrapper counting body bytes actually received and sent. Websocket and lifespan pass through.

    Request bytes come from http.request events the app consumed; response bytes from http.response.body
    events whose send completed. A byte count is None when unknown (body declared but not fully consumed,
    or nothing observed of the response). `incomplete` marks aborted exchanges (disconnect, send error,
    app error, cancellation, response never finished). Recorder failures never reach the application.
    """

    def __init__(
        self,
        app,
        recorder: MeasurementRecorder,
        run_id: str,
        *,
        monotonic: Callable[[], float] = time.monotonic,
        wall: Callable[[], float] = time.time,
        sessions: SessionTracker | None = None,
    ) -> None:
        self.app = app
        self.sessions = sessions  # per-hour session aggregates and reads after a reply; None = not tracked
        self.recorder = recorder
        self.run_id = run_id
        self._monotonic = monotonic
        self._wall = wall
        self.record_errors = 0  # samples that could not be built or recorded (exceptions, not drops)
        self.dropped = 0  # samples the recorder refused

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        started = self._monotonic()
        started_wall, key = self._track_start(scope)
        headers = scope.get("headers") or ()
        declared = any(
            (k == b"content-length" and v.strip() not in (b"0", b"")) or k == b"transfer-encoding" for k, v in headers
        )
        st = {"req": 0, "req_done": False, "status": None, "res": 0, "res_done": False, "sse": False,
              "has_length": False, "multi": False, "send_failed": False, "enc": None, "media": False}

        async def counted_receive():
            message = await receive()
            if message["type"] == "http.request":
                st["req"] += len(message.get("body") or b"")
                if not message.get("more_body", False):
                    st["req_done"] = True
            return message

        async def counted_send(message):
            try:
                await send(message)
            except BaseException:
                st["send_failed"] = True
                raise
            kind = message["type"]
            if kind == "http.response.start":
                st["status"] = message["status"]
                for k, v in message.get("headers") or ():
                    name = k.lower()
                    if name == b"content-type":
                        lowered = v.lower()
                        st["sse"] = lowered.startswith(b"text/event-stream")
                        if st["sse"]:
                            self._track_stream(scope, st, key)
                        st["media"] = lowered.startswith(_MEDIA_TYPES)
                    elif name == b"content-length":
                        st["has_length"] = True
                    elif name == b"content-encoding":
                        st["enc"] = v.decode("latin-1")
                st["encoding"] = ContentEncoding.from_header(st["enc"])
            elif kind == "http.response.body" and st["status"] is not None:
                st["res"] += len(message.get("body") or b"")
                if message.get("more_body", False):
                    st["multi"] = True
                else:
                    st["res_done"] = True

        failed = False
        try:
            await self.app(scope, counted_receive, counted_send)
        except BaseException:
            failed = True
            raise
        finally:
            self._finish(scope, st, declared, failed, started)
            self._track(scope, st, key, started_wall)

    def _track_start(self, scope) -> tuple[float, bytes | None]:
        """The wall start and in-memory session key of one request; (0.0, None) when untracked or on any failure."""
        if self.sessions is None:
            return 0.0, None
        try:
            return self.sessions.now(), self.sessions.session_key(scope.get("headers"))
        except Exception:
            self.record_errors += 1
            return 0.0, None

    def _track_stream(self, scope, st, key) -> None:
        """Marks the session as connected while its SSE stream is open; never raises."""
        if self.sessions is None or key is None:
            return
        try:
            if route_group(scope) is not RouteGroup.DASHBOARD:
                self.sessions.stream_opened(key)
                st["stream_key"] = key
        except Exception:
            self.record_errors += 1

    def _track(self, scope, st, key, started_wall: float) -> None:
        """Session-hour and reply-window accounting for one finished exchange; never raises."""
        if self.sessions is None:
            return
        if st.get("stream_key") is not None:
            try:
                self.sessions.stream_closed(st["stream_key"])
            except Exception:
                self.record_errors += 1
        try:
            self.sessions.request_finished(
                key, dashboard=route_group(scope) is RouteGroup.DASHBOARD,
                response_bytes=None if st["status"] is None else st["res"], template=route_template(scope),
                method=scope.get("method", ""), status=st["status"], started=started_wall,
            )
        except Exception:
            self.record_errors += 1

    def _finish(self, scope, st, declared: bool, failed: bool, started: float) -> None:
        try:
            incomplete = failed or st["send_failed"] or not st["res_done"]
            response_bytes = None if st["status"] is None else st["res"]
            # A declared body the app never read is unknown, not zero.
            request_bytes = None if declared and not st["req_done"] and st["req"] == 0 else st["req"]
            group = route_group(scope)
            encoding = st.get("encoding")  # None until a response started
            pre = scope.get(PRE_BYTES_SCOPE_KEY)
            if isinstance(pre, bool) or not isinstance(pre, int) or pre < 0:
                pre = None
            if pre is None and encoding is ContentEncoding.IDENTITY:
                pre = response_bytes
            sample = HttpMeasurement(
                run_id=self.run_id,
                at=self._wall(),
                route=group,
                method=HttpMethod.normalize(scope.get("method", "")),
                status=st["status"],
                request_bytes=request_bytes,
                response_bytes=response_bytes,
                duration_s=max(0.0, self._monotonic() - started),
                incomplete=incomplete,
                stream=st["sse"] or (not st["has_length"] and st["multi"]),
                template=route_template(scope),
                encoding=encoding,
                body_bytes_pre=pre,
                kind=None if st["status"] is None else traffic_kind(group, st["sse"], st["media"]),
            )
            if not self.recorder.record(sample):
                self.dropped += 1
        except Exception:
            self.record_errors += 1
