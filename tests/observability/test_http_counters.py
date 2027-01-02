import asyncio
import gzip
import unittest

from fastapi import FastAPI, Request
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import PlainTextResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.testclient import TestClient

from src.observability.http_counters import HttpCounterMiddleware, route_group
from src.observability.records import HttpMethod, RouteGroup

RUN = "b" * 32


class Recorder:
    def __init__(self, result=True, raises=None):
        self.samples = []
        self.result = result
        self.raises = raises

    def record(self, sample):
        if self.raises:
            raise self.raises
        self.samples.append(sample)
        return self.result


class Ticker:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        self.t += 0.5
        return self.t


def drive(app, scope_extra=None, request_chunks=(b"",), disconnect_after_send=False):
    """Run one ASGI http exchange against `app`; returns the sent messages."""
    sent = []
    chunks = list(request_chunks)

    async def receive():
        if chunks:
            body = chunks.pop(0)
            return {"type": "http.request", "body": body, "more_body": bool(chunks)}
        await asyncio.sleep(3600)

    async def send(message):
        sent.append(message)

    scope = {"type": "http", "method": "POST", "path": "/x", "headers": []}
    scope.update(scope_extra or {})
    asyncio.run(app(scope, receive, send))
    return sent


def raw_app(status=200, chunks=(b"abc",), headers=(), read=True):
    async def app(scope, receive, send):
        if read:
            while (await receive()).get("more_body"):
                pass
        await send({"type": "http.response.start", "status": status, "headers": list(headers)})
        for i, c in enumerate(chunks):
            await send({"type": "http.response.body", "body": c, "more_body": i < len(chunks) - 1})
        if not chunks:
            await send({"type": "http.response.body", "body": b""})

    return app


class RawAsgiTests(unittest.TestCase):
    def setUp(self):
        self.rec = Recorder()

    def wrap(self, app):
        return HttpCounterMiddleware(app, self.rec, RUN, monotonic=Ticker(), wall=lambda: 1_800_000_000.0)

    def one(self):
        self.assertEqual(len(self.rec.samples), 1)
        return self.rec.samples[0]

    def test_known_sizes_and_duration(self):
        drive(self.wrap(raw_app(chunks=(b"hello", b"world!"), headers=[(b"content-length", b"11")])), request_chunks=(b"1234", b"567"))
        s = self.one()
        self.assertEqual((s.request_bytes, s.response_bytes, s.status), (7, 11, 200))
        self.assertEqual((s.incomplete, s.stream, s.method), (False, False, HttpMethod.POST))
        self.assertEqual(s.duration_s, 0.5)
        self.assertEqual(s.at, 1_800_000_000.0)
        self.assertEqual(s.route, RouteGroup.OTHER)

    def test_not_modified_counts_zero_body(self):
        drive(self.wrap(raw_app(status=304, chunks=())), {"method": "GET"})
        s = self.one()
        self.assertEqual((s.status, s.response_bytes, s.request_bytes, s.incomplete), (304, 0, 0, False))

    def test_unread_declared_body_is_unknown_not_zero(self):
        scope = {"headers": [(b"content-length", b"50")]}
        drive(self.wrap(raw_app(read=False)), scope, request_chunks=(b"x" * 50,))
        self.assertIsNone(self.one().request_bytes)

    def test_no_body_declared_is_zero(self):
        drive(self.wrap(raw_app(read=False)), {"method": "GET"})
        self.assertEqual(self.one().request_bytes, 0)

    def test_event_stream_flag(self):
        app = raw_app(chunks=(b"data: 1\n\n", b"data: 2\n\n"), headers=[(b"content-type", b"text/event-stream")])
        drive(self.wrap(app), {"method": "GET"})
        s = self.one()
        self.assertTrue(s.stream)
        self.assertEqual(s.response_bytes, 18)

    def test_chunked_without_length_is_stream_and_with_length_is_not(self):
        drive(self.wrap(raw_app(chunks=(b"a", b"b"))))
        self.assertTrue(self.rec.samples[-1].stream)
        drive(self.wrap(raw_app(chunks=(b"a", b"b"), headers=[(b"content-length", b"2")])))
        self.assertFalse(self.rec.samples[-1].stream)

    def test_send_failure_marks_incomplete_and_reraises(self):
        async def failing_send(message):
            if message["type"] == "http.response.body":
                raise OSError("client gone")

        async def receive():
            return {"type": "http.request", "body": b"", "more_body": False}

        mw = self.wrap(raw_app())
        with self.assertRaises(OSError):
            asyncio.run(mw({"type": "http", "method": "GET", "path": "/", "headers": []}, receive, failing_send))
        s = self.one()
        self.assertTrue(s.incomplete)
        self.assertEqual(s.response_bytes, 0)  # the failed body event is not counted

    def test_exception_before_response(self):
        async def boom(scope, receive, send):
            raise RuntimeError("secret detail")

        with self.assertRaises(RuntimeError):
            drive(self.wrap(boom))
        s = self.one()
        self.assertIsNone(s.status)
        self.assertIsNone(s.response_bytes)
        self.assertTrue(s.incomplete)

    def test_exception_after_partial_response(self):
        async def app(scope, receive, send):
            await send({"type": "http.response.start", "status": 200, "headers": []})
            await send({"type": "http.response.body", "body": b"abcd", "more_body": True})
            raise RuntimeError("late")

        with self.assertRaises(RuntimeError):
            drive(self.wrap(app))
        s = self.one()
        self.assertEqual((s.status, s.response_bytes, s.incomplete), (200, 4, True))

    def test_cancellation_marks_incomplete(self):
        async def app(scope, receive, send):
            await send({"type": "http.response.start", "status": 200, "headers": [(b"content-type", b"text/event-stream")]})
            await send({"type": "http.response.body", "body": b"data: 1\n\n", "more_body": True})
            await asyncio.sleep(3600)

        async def run():
            mw = self.wrap(app)
            task = asyncio.create_task(mw({"type": "http", "method": "GET", "path": "/", "headers": []}, _idle, _sink))
            await asyncio.sleep(0.05)
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task

        asyncio.run(run())
        s = self.one()
        self.assertTrue(s.incomplete and s.stream)
        self.assertEqual(s.response_bytes, 9)

    def test_response_never_finished_without_error(self):
        async def app(scope, receive, send):
            await send({"type": "http.response.start", "status": 200, "headers": []})
            await send({"type": "http.response.body", "body": b"ab", "more_body": True})

        drive(self.wrap(app))
        self.assertTrue(self.one().incomplete)

    def test_recorder_exception_never_reaches_app(self):
        self.rec = Recorder(raises=RuntimeError("db down"))
        mw = self.wrap(raw_app())
        sent = drive(mw)
        self.assertEqual(sent[-1]["type"], "http.response.body")
        self.assertEqual(mw.record_errors, 1)

    def test_recorder_saturated_counts_drop(self):
        self.rec = Recorder(result=False)
        mw = self.wrap(raw_app())
        drive(mw)
        self.assertEqual(mw.dropped, 1)
        self.assertEqual(mw.record_errors, 0)

    def test_messages_pass_through_unchanged(self):
        app = raw_app(chunks=(b"a", b"b"), headers=[(b"x-test", b"1")])
        plain = drive(app, request_chunks=(b"q",))
        wrapped = drive(self.wrap(app), request_chunks=(b"q",))
        self.assertEqual(plain, wrapped)

    def test_websocket_and_lifespan_untouched(self):
        seen = []

        async def app(scope, receive, send):
            seen.append((scope["type"], receive, send))

        mw = self.wrap(app)
        for kind in ("websocket", "lifespan"):
            r, s = object(), object()
            asyncio.run(mw({"type": kind}, r, s))
            self.assertIs(seen[-1][1], r)
            self.assertIs(seen[-1][2], s)
        self.assertEqual(self.rec.samples, [])


async def _idle():
    await asyncio.sleep(3600)


async def _sink(message):
    pass


class RouteGroupTests(unittest.TestCase):
    class R:
        def __init__(self, path):
            self.path = path

    def group(self, template=None, path="/raw/secret-name.txt"):
        return route_group({"route": self.R(template) if template else None, "path": path})

    def test_templates(self):
        cases = {
            "/": RouteGroup.PAGE,
            "/api/version": RouteGroup.VERSION,
            "/api/agents": RouteGroup.AGENTS,
            "/api/agents/{agent_id}/chats/{chat_id}/messages": RouteGroup.CHATS,
            "/api/agents/{agent_id}/memories/{target}": RouteGroup.AGENTS,
            "/api/files/content": RouteGroup.FILES,
            "/api/admin/dashboard/{section}": RouteGroup.DASHBOARD,
            "/api/admin/users": RouteGroup.ADMIN,
            "/api/models/favorites/{model_id:path}": RouteGroup.MODELS,
            "/api/login": RouteGroup.AUTH,
            "/api/events": RouteGroup.ACCOUNT,
            "/api/events/chats": RouteGroup.CHATS,
            "/api/versions-new": RouteGroup.OTHER,
            "/unknown/{x}": RouteGroup.OTHER,
        }
        for template, expected in cases.items():
            self.assertEqual(self.group(template), expected, template)

    def test_unmatched_and_mount(self):
        self.assertEqual(self.group(None, "/api/admin/dashboard/x"), RouteGroup.OTHER)
        self.assertEqual(self.group(None, "/static/app.js"), RouteGroup.STATIC)
        self.assertEqual(self.group(None, "/staticfoo"), RouteGroup.OTHER)


# Closed table: every route of the real app and its intended group. A new route fails the test until it is added
# here, so the group is a decision. OTHER is only for framework routes that are deliberately not measured by group.
EXPECTED_GROUPS = {
    "/": RouteGroup.PAGE,
    "/api/admin/agent-templates": RouteGroup.ADMIN,
    "/api/admin/dashboard/network/compare": RouteGroup.DASHBOARD,
    "/api/admin/dashboard/{section}": RouteGroup.DASHBOARD,
    "/api/admin/platform-models": RouteGroup.ADMIN,
    "/api/admin/users": RouteGroup.ADMIN,
    "/api/admin/users/{target_id}": RouteGroup.ADMIN,
    "/api/admin/users/{target_id}/agents": RouteGroup.ADMIN,
    "/api/admin/users/{target_id}/claude/login/code": RouteGroup.ADMIN,
    "/api/admin/users/{target_id}/claude/login/start": RouteGroup.ADMIN,
    "/api/admin/users/{target_id}/max-level": RouteGroup.ADMIN,
    "/api/admin/users/{target_id}/models": RouteGroup.ADMIN,
    "/api/admin/users/{target_id}/provider-key": RouteGroup.ADMIN,
    "/api/agents": RouteGroup.AGENTS,
    "/api/agents/defaults": RouteGroup.AGENTS,
    "/api/agents/{agent_id}": RouteGroup.AGENTS,
    "/api/agents/{agent_id}/approval-rules": RouteGroup.AGENTS,
    "/api/agents/{agent_id}/approval-rules/effective": RouteGroup.AGENTS,
    "/api/agents/{agent_id}/approval-rules/reset": RouteGroup.AGENTS,
    "/api/agents/{agent_id}/approval-rules/{index}": RouteGroup.AGENTS,
    "/api/agents/{agent_id}/avatar": RouteGroup.AGENTS,
    "/api/agents/{agent_id}/chats": RouteGroup.CHATS,
    "/api/agents/{agent_id}/chats/{chat_id}": RouteGroup.CHATS,
    "/api/agents/{agent_id}/chats/{chat_id}/approval-mode": RouteGroup.CHATS,
    "/api/agents/{agent_id}/chats/{chat_id}/approvals": RouteGroup.CHATS,
    "/api/agents/{agent_id}/chats/{chat_id}/approvals/{approval_id}": RouteGroup.CHATS,
    "/api/agents/{agent_id}/chats/{chat_id}/compaction": RouteGroup.CHATS,
    "/api/agents/{agent_id}/chats/{chat_id}/disposable": RouteGroup.CHATS,
    "/api/agents/{agent_id}/chats/{chat_id}/errors/dismiss": RouteGroup.CHATS,
    "/api/agents/{agent_id}/chats/{chat_id}/errors/{error_id}/retry": RouteGroup.CHATS,
    "/api/agents/{agent_id}/chats/{chat_id}/events": RouteGroup.CHATS,
    "/api/agents/{agent_id}/chats/{chat_id}/hidden": RouteGroup.CHATS,
    "/api/agents/{agent_id}/chats/{chat_id}/media/{ref}": RouteGroup.CHATS,
    "/api/agents/{agent_id}/chats/{chat_id}/messages": RouteGroup.CHATS,
    "/api/agents/{agent_id}/chats/{chat_id}/model": RouteGroup.CHATS,
    "/api/agents/{agent_id}/chats/{chat_id}/models": RouteGroup.CHATS,
    "/api/agents/{agent_id}/chats/{chat_id}/processes": RouteGroup.CHATS,
    "/api/agents/{agent_id}/chats/{chat_id}/processes/{process_id}/stop": RouteGroup.CHATS,
    "/api/agents/{agent_id}/chats/{chat_id}/queue": RouteGroup.CHATS,
    "/api/agents/{agent_id}/chats/{chat_id}/queue/hold": RouteGroup.CHATS,
    "/api/agents/{agent_id}/chats/{chat_id}/queue/send": RouteGroup.CHATS,
    "/api/agents/{agent_id}/chats/{chat_id}/queue/{item_id}": RouteGroup.CHATS,
    "/api/agents/{agent_id}/chats/{chat_id}/read": RouteGroup.CHATS,
    "/api/agents/{agent_id}/chats/{chat_id}/reasoning-effort": RouteGroup.CHATS,
    "/api/agents/{agent_id}/chats/{chat_id}/stop": RouteGroup.CHATS,
    "/api/agents/{agent_id}/chats/{chat_id}/stream": RouteGroup.CHATS,
    "/api/agents/{agent_id}/chats/{chat_id}/title": RouteGroup.CHATS,
    "/api/agents/{agent_id}/chats/{chat_id}/uploads": RouteGroup.CHATS,
    "/api/agents/{agent_id}/dream/cancel": RouteGroup.DREAMS,
    "/api/agents/{agent_id}/dream/schedule-preview": RouteGroup.DREAMS,
    "/api/agents/{agent_id}/dream/sessions": RouteGroup.DREAMS,
    "/api/agents/{agent_id}/dream/sessions/{session_id}": RouteGroup.DREAMS,
    "/api/agents/{agent_id}/dream/settings": RouteGroup.DREAMS,
    "/api/agents/{agent_id}/dream/start": RouteGroup.DREAMS,
    "/api/agents/{agent_id}/dream/status": RouteGroup.DREAMS,
    "/api/agents/{agent_id}/index": RouteGroup.AGENTS,
    "/api/agents/{agent_id}/index/reindex": RouteGroup.AGENTS,
    "/api/agents/{agent_id}/invitations": RouteGroup.AGENTS,
    "/api/agents/{agent_id}/leave": RouteGroup.AGENTS,
    "/api/agents/{agent_id}/memories/{target}": RouteGroup.AGENTS,
    "/api/agents/{agent_id}/soul": RouteGroup.AGENTS,
    "/api/agents/{agent_id}/soul/history": RouteGroup.AGENTS,
    "/api/agents/{agent_id}/soul/history/{version}": RouteGroup.AGENTS,
    "/api/agents/{agent_id}/soul/history/{version}/restore": RouteGroup.AGENTS,
    "/api/agents/{agent_id}/unshare": RouteGroup.AGENTS,
    "/api/agents/{agent_id}/voice/transcriptions": RouteGroup.AGENTS,
    "/api/agents/{agent_id}/voice/transcriptions/{transcription_id}": RouteGroup.AGENTS,
    "/api/automations": RouteGroup.AUTOMATIONS,
    "/api/automations/events": RouteGroup.AUTOMATIONS,
    "/api/automations/{automation_id}": RouteGroup.AUTOMATIONS,
    "/api/automations/{automation_id}/pause": RouteGroup.AUTOMATIONS,
    "/api/automations/{automation_id}/resume": RouteGroup.AUTOMATIONS,
    "/api/chatgpt/login": RouteGroup.PROVIDERS,
    "/api/chatgpt/login/poll": RouteGroup.PROVIDERS,
    "/api/chatgpt/login/start": RouteGroup.PROVIDERS,
    "/api/chatgpt/usage": RouteGroup.PROVIDERS,
    "/api/chats": RouteGroup.CHATS,
    "/api/claude/login": RouteGroup.PROVIDERS,
    "/api/claude/login/code": RouteGroup.PROVIDERS,
    "/api/claude/login/start": RouteGroup.PROVIDERS,
    "/api/claude/usage": RouteGroup.PROVIDERS,
    "/api/dreams": RouteGroup.DREAMS,
    "/api/files/content": RouteGroup.FILES,
    "/api/files/git/commit": RouteGroup.FILES,
    "/api/files/git/compare": RouteGroup.FILES,
    "/api/files/git/diff": RouteGroup.FILES,
    "/api/files/git/history": RouteGroup.FILES,
    "/api/files/git/pins": RouteGroup.FILES,
    "/api/files/git/project": RouteGroup.FILES,
    "/api/files/git/status": RouteGroup.FILES,
    "/api/files/grant": RouteGroup.FILES,
    "/api/files/info": RouteGroup.FILES,
    "/api/files/list": RouteGroup.FILES,
    "/api/files/pdf-page": RouteGroup.FILES,
    "/api/files/resolve": RouteGroup.FILES,
    "/api/files/roots": RouteGroup.FILES,
    "/api/invitations": RouteGroup.ACCOUNT,
    "/api/invitations/{invitation_id}/accept": RouteGroup.ACCOUNT,
    "/api/invitations/{invitation_id}/decline": RouteGroup.ACCOUNT,
    "/api/invitations/{invitation_id}/revoke": RouteGroup.ACCOUNT,
    "/api/levels": RouteGroup.ACCOUNT,
    "/api/localization": RouteGroup.ACCOUNT,
    "/api/login": RouteGroup.AUTH,
    "/api/logout": RouteGroup.AUTH,
    "/api/mcp": RouteGroup.MCP,
    "/api/mcp/{server_id}/connect": RouteGroup.MCP,
    "/api/mcp/{server_id}/connection": RouteGroup.MCP,
    "/api/mcp/{server_id}/refresh": RouteGroup.MCP,
    "/api/mcp/{server_id}/token": RouteGroup.MCP,
    "/api/mcp/{server_id}/tools": RouteGroup.MCP,
    "/api/me": RouteGroup.ACCOUNT,
    "/api/events": RouteGroup.ACCOUNT,
    "/api/events/chats": RouteGroup.CHATS,
    "/api/me/avatar": RouteGroup.ACCOUNT,
    "/api/model-profiles": RouteGroup.MODELS,
    "/api/task-complexity-models": RouteGroup.MODELS,
    "/api/model-profiles/active": RouteGroup.MODELS,
    "/api/models": RouteGroup.MODELS,
    "/api/models/catalog": RouteGroup.MODELS,
    "/api/models/favorites": RouteGroup.MODELS,
    "/api/models/favorites/{model_id:path}": RouteGroup.MODELS,
    "/api/openrouter/key": RouteGroup.PROVIDERS,
    "/api/openrouter/usage": RouteGroup.PROVIDERS,
    "/api/preferences": RouteGroup.ACCOUNT,
    "/api/providers/status": RouteGroup.PROVIDERS,
    "/api/speech-to-text/models": RouteGroup.PROVIDERS,
    "/api/tasks": RouteGroup.TASKS,
    "/api/tasks/{task_id}": RouteGroup.TASKS,
    "/api/tasks/{task_id}/chat": RouteGroup.TASKS,
    "/api/tasks/{task_id}/git": RouteGroup.TASKS,
    "/api/tasks/{task_id}/steer": RouteGroup.TASKS,
    "/api/tasks/{task_id}/stop": RouteGroup.TASKS,
    "/api/tasks/{task_id}/stream": RouteGroup.TASKS,
    "/api/tool-groups": RouteGroup.AGENTS,
    "/api/version": RouteGroup.VERSION,
    "/apple-touch-icon.png": RouteGroup.PAGE,
    "/health": RouteGroup.OTHER,  # Only the GET bypasses instrumentation.
    "/docs": RouteGroup.OTHER,
    "/docs/oauth2-redirect": RouteGroup.OTHER,
    "/favicon.ico": RouteGroup.PAGE,
    "/openapi.json": RouteGroup.OTHER,
    "/redoc": RouteGroup.OTHER,
    "/static": RouteGroup.STATIC,
    "/static/index.html": RouteGroup.STATIC,
    "/static/style.css": RouteGroup.STATIC,
    "/sw.js": RouteGroup.PAGE,
}


def real_routes(routes):
    for route in routes:
        if hasattr(route, "original_router"):  # routers included into the app
            yield from real_routes(route.original_router.routes)
        else:
            yield route


class RealAppHealthTests(unittest.TestCase):
    def setUp(self):
        from unittest.mock import MagicMock

        from src.web.app import create_app

        self.rec = Recorder()
        self.runtime = MagicMock(run_id=RUN)
        self.runtime.record.side_effect = self.rec.record
        app = create_app(MagicMock(), dream_scheduler=False, observability=self.runtime)
        self.client = TestClient(app, follow_redirects=False)
        self.addCleanup(self.client.close)

    def test_public_health_is_plain_ok_and_unmeasured(self):
        response = self.client.get("/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content, b"OK")
        self.assertEqual(response.headers["content-type"], "text/plain; charset=utf-8")
        self.assertEqual(self.rec.samples, [])
        self.runtime.replies.session_key.assert_not_called()
        self.runtime.replies.request_finished.assert_not_called()

    def test_other_methods_and_paths_are_still_measured(self):
        for method, path, status, group in (
            ("GET", "/", 200, RouteGroup.PAGE),
            ("POST", "/health", 405, RouteGroup.OTHER),
            ("HEAD", "/health", 405, RouteGroup.OTHER),
            ("GET", "/health/", 307, RouteGroup.OTHER),
            ("GET", "/health/extra", 404, RouteGroup.OTHER),
        ):
            with self.subTest(method=method, path=path):
                self.rec.samples.clear()
                response = self.client.request(method, path)
                self.assertEqual(response.status_code, status)
                self.assertEqual(len(self.rec.samples), 1)
                sample = self.rec.samples[0]
                self.assertEqual((sample.method, sample.status, sample.route), (HttpMethod[method], status, group))


class RealAppRouteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from unittest.mock import MagicMock

        from src.web.app import create_app

        cls.app = create_app(MagicMock(), dream_scheduler=False)

    def test_every_real_route_has_an_intended_group(self):
        actual = {r.path: route_group({"route": r, "path": r.path}) for r in real_routes(self.app.routes)}
        self.assertEqual(sorted(set(actual) - set(EXPECTED_GROUPS)), [], "new route: decide its group")
        self.assertEqual(sorted(set(EXPECTED_GROUPS) - set(actual)), [], "stale entry in the table")
        wrong = {p: (g.name, EXPECTED_GROUPS[p].name) for p, g in actual.items() if g != EXPECTED_GROUPS[p]}
        self.assertEqual(wrong, {})

    def test_other_is_only_health_and_framework_routes(self):
        others = sorted(p for p, g in EXPECTED_GROUPS.items() if g is RouteGroup.OTHER)
        self.assertEqual(others, ["/docs", "/docs/oauth2-redirect", "/health", "/openapi.json", "/redoc"])

    def test_real_requests_resolve_the_matched_template(self):
        seen = []

        class Probe:
            def __init__(self, app):
                self.app = app

            async def __call__(self, scope, receive, send):
                await self.app(scope, receive, send)
                seen.append(route_group(scope))

        self.app.add_middleware(Probe)
        try:
            client = TestClient(self.app)
            for path in ("/api/version", "/api/files/roots", "/api/me", "/api/nope"):
                client.get(path)
        finally:
            self.app.user_middleware.pop(0)
            self.app.middleware_stack = None
        self.assertEqual(seen, [RouteGroup.VERSION, RouteGroup.FILES, RouteGroup.ACCOUNT, RouteGroup.OTHER])


class FastApiTests(unittest.TestCase):
    def setUp(self):
        self.rec = Recorder()
        app = FastAPI()

        @app.get("/api/version")
        def version():
            return PlainTextResponse("x" * 1000)

        @app.post("/api/files/upload-test")
        async def upload(request: Request):
            body = await request.body()
            return {"n": len(body)}

        @app.get("/api/boom")
        def boom():
            raise RuntimeError("secret")

        @app.get("/api/automations/events")
        def events():
            def gen():
                yield "data: 1\n\n"
                yield "data: 2\n\n"

            return StreamingResponse(gen(), media_type="text/event-stream")

        @app.get("/api/admin/dashboard/{section}")
        def dash(section: str):
            return {}

        self.app = app
        self.tmp = None

    def client(self, gzip_on=False, **kw):
        if gzip_on:
            self.app.add_middleware(GZipMiddleware, minimum_size=10)
        self.app.add_middleware(HttpCounterMiddleware, recorder=self.rec, run_id=RUN)
        return TestClient(self.app, **kw)

    def test_known_response_size_and_group(self):
        r = self.client().get("/api/version?token=abc")
        self.assertEqual(r.status_code, 200)
        s = self.rec.samples[-1]
        self.assertEqual((s.route, s.response_bytes, s.request_bytes, s.status), (RouteGroup.VERSION, 1000, 0, 200))
        self.assertFalse(s.incomplete or s.stream)

    def test_gzip_counts_sent_bytes(self):
        c = self.client(gzip_on=True)
        r = c.get("/api/version", headers={"accept-encoding": "gzip"})
        self.assertEqual(r.headers["content-encoding"], "gzip")
        wire = len(gzip.compress(b"x" * 1000))
        s = self.rec.samples[-1]
        self.assertLess(s.response_bytes, 1000)
        self.assertAlmostEqual(s.response_bytes, wire, delta=30)
        self.assertEqual(s.response_bytes, int(r.headers["content-length"]))

    def test_upload_counts_received_bytes(self):
        r = self.client().post("/api/files/upload-test", content=b"z" * 5000)
        self.assertEqual(r.json(), {"n": 5000})
        s = self.rec.samples[-1]
        self.assertEqual((s.request_bytes, s.route, s.method), (5000, RouteGroup.FILES, HttpMethod.POST))

    def test_exception_in_app(self):
        with self.assertRaises(RuntimeError):
            self.client(raise_server_exceptions=True).get("/api/boom")
        s = self.rec.samples[-1]
        self.assertTrue(s.incomplete)
        self.assertIsNone(s.status)

    def test_unmatched_is_other_and_dashboard_separate(self):
        c = self.client()
        c.get("/api/nope/secret-file.txt")
        self.assertEqual(self.rec.samples[-1].route, RouteGroup.OTHER)
        self.assertEqual(self.rec.samples[-1].status, 404)
        c.get("/api/admin/dashboard/overview")
        self.assertEqual(self.rec.samples[-1].route, RouteGroup.DASHBOARD)

    def test_sse_stream_complete(self):
        self.client().get("/api/automations/events")
        s = self.rec.samples[-1]
        self.assertTrue(s.stream)
        self.assertEqual((s.response_bytes, s.incomplete), (18, False))

    def test_static_mount(self):
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "a.txt").write_text("hello")
            self.app.mount("/static", StaticFiles(directory=d))
            c = self.client()
            c.get("/static/a.txt")
            self.assertEqual((self.rec.samples[-1].route, self.rec.samples[-1].response_bytes), (RouteGroup.STATIC, 5))
            etag = c.get("/static/a.txt").headers["etag"]
            r = c.get("/static/a.txt", headers={"if-none-match": etag})
            self.assertEqual(r.status_code, 304)
            s = self.rec.samples[-1]
            self.assertEqual((s.status, s.response_bytes), (304, 0))

    def test_recorder_failure_does_not_break_requests(self):
        self.rec.raises = RuntimeError("down")
        self.assertEqual(self.client().get("/api/version").status_code, 200)


class SseDisconnectTests(unittest.TestCase):
    def test_client_disconnect_mid_stream(self):
        rec = Recorder()

        async def app(scope, receive, send):
            await send({"type": "http.response.start", "status": 200, "headers": [(b"content-type", b"text/event-stream")]})
            await send({"type": "http.response.body", "body": b"data: 1\n\n", "more_body": True})
            while (await receive())["type"] != "http.disconnect":
                pass  # an SSE handler waiting for the client to leave

        queue: asyncio.Queue = asyncio.Queue()

        async def receive():
            return await queue.get()

        async def run():
            mw = HttpCounterMiddleware(app, rec, RUN)
            task = asyncio.create_task(mw({"type": "http", "method": "GET", "path": "/", "headers": []}, receive, _sink))
            await asyncio.sleep(0.02)
            self.assertEqual(rec.samples, [])  # still open: nothing recorded yet
            await queue.put({"type": "http.disconnect"})
            await task

        asyncio.run(run())
        s = rec.samples[-1]
        self.assertTrue(s.stream and s.incomplete)
        self.assertEqual(s.response_bytes, 9)


if __name__ == "__main__":
    unittest.main()
