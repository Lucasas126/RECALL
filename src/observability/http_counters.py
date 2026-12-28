"""Passive ASGI counters: one HttpMeasurement per HTTP exchange, never reading, buffering or altering traffic."""
from __future__ import annotations

import time
from typing import Callable, Protocol

from src.observability.records import HttpMeasurement, HttpMethod, RouteGroup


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
    ) -> None:
        self.app = app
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
        headers = scope.get("headers") or ()
        declared = any(
            (k == b"content-length" and v.strip() not in (b"0", b"")) or k == b"transfer-encoding" for k, v in headers
        )
        st = {"req": 0, "req_done": False, "status": None, "res": 0, "res_done": False, "sse": False,
              "has_length": False, "multi": False, "send_failed": False}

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
                    if k.lower() == b"content-type" and v.lower().startswith(b"text/event-stream"):
                        st["sse"] = True
                    elif k.lower() == b"content-length":
                        st["has_length"] = True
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

    def _finish(self, scope, st, declared: bool, failed: bool, started: float) -> None:
        try:
            incomplete = failed or st["send_failed"] or not st["res_done"]
            response_bytes = None if st["status"] is None else st["res"]
            # A declared body the app never read is unknown, not zero.
            request_bytes = None if declared and not st["req_done"] and st["req"] == 0 else st["req"]
            sample = HttpMeasurement(
                run_id=self.run_id,
                at=self._wall(),
                route=route_group(scope),
                method=HttpMethod.normalize(scope.get("method", "")),
                status=st["status"],
                request_bytes=request_bytes,
                response_bytes=response_bytes,
                duration_s=max(0.0, self._monotonic() - started),
                incomplete=incomplete,
                stream=st["sse"] or (not st["has_length"] and st["multi"]),
            )
            if not self.recorder.record(sample):
                self.dropped += 1
        except Exception:
            self.record_errors += 1
