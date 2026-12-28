"""OBS-07a: per-request route detail (template, encoding, body_bytes_pre, kind) on http_samples."""
import sqlite3
import tempfile
import time
import unittest
from contextlib import closing
from pathlib import Path
from unittest import mock

from fastapi import FastAPI
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import PlainTextResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.testclient import TestClient

from src.observability import store as obs
from src.observability.http_counters import PRE_BYTES_SCOPE_KEY, HttpCounterMiddleware
from src.observability.records import ContentEncoding, HttpMeasurement, HttpMethod, RouteGroup, TrafficKind
from src.observability.store import ObservabilityStore, RunIdentity

RUN = "c" * 32
CANARY = "canary-chat-7f3a91"


class Recorder:
    def __init__(self):
        self.samples = []

    def record(self, sample):
        self.samples.append(sample)
        return True


class RouteDetailTests(unittest.TestCase):
    def setUp(self):
        self.rec = Recorder()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        app = FastAPI()

        @app.get("/api/chats/{chat_id}/window")
        def window(chat_id: str):
            return {"ok": True}

        @app.get("/api/enc/{name}")
        def enc(name: str):
            return Response(b"abc", headers={"content-encoding": name})

        @app.get("/api/automations/events")
        def events():
            return StreamingResponse(iter(["data: 1\n\n"]), media_type="text/event-stream")

        @app.get("/api/files/{file_id}/raw")
        def media(file_id: str):
            return Response(b"png", media_type="image/png")

        @app.get("/api/version")
        def version():
            return PlainTextResponse("x" * 1000)

        (Path(self.tmp.name) / "a.txt").write_text("hello")
        app.mount("/static", StaticFiles(directory=self.tmp.name))
        self.app = app

    def client(self, gzip_on=False):
        if gzip_on:
            self.app.add_middleware(GZipMiddleware, minimum_size=10)
        self.app.add_middleware(HttpCounterMiddleware, recorder=self.rec, run_id=RUN)
        return TestClient(self.app)

    def test_template_has_placeholder_and_never_the_id(self):
        c = self.client()
        c.get(f"/api/chats/{CANARY}/window?q={CANARY}")
        s = self.rec.samples[-1]
        self.assertEqual(s.template, "/api/chats/{chat_id}/window")
        self.assertEqual(s.kind, TrafficKind.API)
        self.assertNotIn(CANARY, repr(s))

    def test_canary_never_reaches_the_database(self):
        store = ObservabilityStore(Path(self.tmp.name) / "db" / "obs.db")
        store.start_run(RunIdentity.create("web", "1.0.0", "aaaaaaa"))
        run = store.list_runs()[0].run_id
        rec = Recorder()
        self.app.add_middleware(HttpCounterMiddleware, recorder=rec, run_id=run)
        c = TestClient(self.app)
        c.get(f"/api/chats/{CANARY}/window")
        c.get(f"/api/{CANARY}/nope")
        store.insert_http_samples(rec.samples)
        self.assertEqual(store.count_http_samples(), 2)
        with closing(sqlite3.connect(store.path)) as conn:
            dump = "\n".join(conn.iterdump())
        self.assertNotIn(CANARY, dump)

    def test_unmatched_path_has_null_template_and_kind(self):
        self.client().get(f"/api/{CANARY}/nope")
        s = self.rec.samples[-1]
        self.assertEqual((s.status, s.route, s.template, s.kind), (404, RouteGroup.OTHER, None, None))
        self.assertIs(s.encoding, ContentEncoding.IDENTITY)

    def test_encoding_from_response_header(self):
        expected = {"gzip": ContentEncoding.GZIP, "br": ContentEncoding.BR, "deflate": ContentEncoding.DEFLATE,
                    "zstd": ContentEncoding.OTHER, "GZIP": ContentEncoding.GZIP, "identity": ContentEncoding.IDENTITY,
                    "gzip, br": ContentEncoding.OTHER}
        import asyncio

        for name, want in expected.items():
            async def app(scope, receive, send, name=name):
                await send({"type": "http.response.start", "status": 200,
                            "headers": [(b"Content-Encoding", name.encode())]})
                await send({"type": "http.response.body", "body": b"abc"})

            mw = HttpCounterMiddleware(app, self.rec, RUN)
            asyncio.run(mw({"type": "http", "method": "GET", "path": "/", "headers": []}, None, _sink))
            self.assertIs(self.rec.samples[-1].encoding, want, name)
        self.client().get("/api/version", headers={"accept-encoding": "identity"})
        self.assertIs(self.rec.samples[-1].encoding, ContentEncoding.IDENTITY)

    def test_pre_equals_post_for_identity_and_unknown_when_encoded(self):
        c = self.client(gzip_on=True)
        c.get("/api/version", headers={"accept-encoding": "identity"})
        s = self.rec.samples[-1]
        self.assertEqual((s.encoding, s.body_bytes_pre, s.response_bytes), (ContentEncoding.IDENTITY, 1000, 1000))
        c.get("/api/version", headers={"accept-encoding": "gzip"})
        s = self.rec.samples[-1]
        self.assertEqual(s.encoding, ContentEncoding.GZIP)
        self.assertIsNone(s.body_bytes_pre)

    def test_inner_layer_reports_pre_bytes_through_the_scope_key(self):
        class Inner:
            def __init__(self, app):
                self.app = app

            async def __call__(self, scope, receive, send):
                scope[PRE_BYTES_SCOPE_KEY] = 1000
                await self.app(scope, receive, send)

        self.app.add_middleware(Inner)
        c = self.client(gzip_on=True)
        c.get("/api/version", headers={"accept-encoding": "gzip"})
        s = self.rec.samples[-1]
        self.assertEqual((s.encoding, s.body_bytes_pre), (ContentEncoding.GZIP, 1000))
        self.assertLess(s.response_bytes, 1000)

    def test_invalid_pre_bytes_is_unknown(self):
        async def app(scope, receive, send):
            scope[PRE_BYTES_SCOPE_KEY] = -5
            await send({"type": "http.response.start", "status": 200, "headers": [(b"content-encoding", b"gzip")]})
            await send({"type": "http.response.body", "body": b"zz"})

        async def run():
            mw = HttpCounterMiddleware(app, self.rec, RUN)
            await mw({"type": "http", "method": "GET", "path": "/", "headers": []}, None, _sink)

        import asyncio
        asyncio.run(run())
        self.assertIsNone(self.rec.samples[-1].body_bytes_pre)

    def test_kinds(self):
        c = self.client()
        c.get("/api/automations/events")
        self.assertEqual(self.rec.samples[-1].kind, TrafficKind.SSE)
        c.get("/static/a.txt")
        s = self.rec.samples[-1]
        self.assertEqual((s.kind, s.route), (TrafficKind.STATIC, RouteGroup.STATIC))
        self.assertIsNone(s.template)  # mounted apps expose no route template
        c.get("/api/files/abc/raw")
        self.assertEqual(self.rec.samples[-1].kind, TrafficKind.MEDIA)
        c.get("/api/version")
        self.assertEqual(self.rec.samples[-1].kind, TrafficKind.API)

    def test_no_response_means_unknown_detail(self):
        async def boom(scope, receive, send):
            raise RuntimeError("x")

        import asyncio
        mw = HttpCounterMiddleware(boom, self.rec, RUN)
        with self.assertRaises(RuntimeError):
            asyncio.run(mw({"type": "http", "method": "GET", "path": "/", "headers": []}, None, _sink))
        s = self.rec.samples[-1]
        self.assertEqual((s.encoding, s.body_bytes_pre, s.kind), (None, None, None))


async def _sink(message):
    pass


class RecordValidationTests(unittest.TestCase):
    def sample(self, **kw):
        base = dict(run_id=RUN, at=1.0, route=RouteGroup.CHATS, method=HttpMethod.GET, status=200, request_bytes=0,
                    response_bytes=1, duration_s=0.1)
        return HttpMeasurement(**{**base, **kw})

    def test_rejects_bad_detail(self):
        for bad in ({"template": "no-slash"}, {"template": "/" + "a" * 300}, {"encoding": "gzip"},
                    {"kind": "api"}, {"body_bytes_pre": -1}, {"body_bytes_pre": True}):
            with self.assertRaises(ValueError, msg=bad):
                self.sample(**bad)

    def test_defaults_are_unknown(self):
        s = self.sample()
        self.assertEqual((s.template, s.encoding, s.body_bytes_pre, s.kind), (None, None, None, None))


class MigrationTests(unittest.TestCase):
    def test_v5_to_v6_keeps_rows_and_adds_null_columns(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "x" / "obs.db"
            old = ObservabilityStore(path, migrations=obs.MIGRATIONS[:5])
            self.assertEqual(old.schema_version, 5)
            old.start_run(RunIdentity.create("web", "1.0.0", "aaaaaaa"))
            run = old.list_runs()[0].run_id
            with closing(sqlite3.connect(path)) as conn:
                conn.execute(
                    "INSERT INTO http_samples (run_id, at, route, method, status, request_bytes, response_bytes,"
                    " duration_s, incomplete, stream) VALUES (?, 1.0, 'chats', 'GET', 200, 0, 5, 0.1, 0, 0)", (run,))
                conn.commit()
            new = ObservabilityStore(path)
            self.assertEqual(new.schema_version, obs.SCHEMA_VERSION)
            self.assertGreaterEqual(obs.SCHEMA_VERSION, 6)
            (row,) = new.list_http_samples()
            self.assertEqual((row.response_bytes, row.template, row.encoding, row.body_bytes_pre, row.kind),
                             (5, None, None, None, None))
            new.insert_http_samples([HttpMeasurement(
                run, 2.0, RouteGroup.CHATS, HttpMethod.GET, 200, 0, 5, 0.1, template="/api/chats/{chat_id}/window",
                encoding=ContentEncoding.GZIP, body_bytes_pre=50, kind=TrafficKind.API)])
            last = new.list_http_samples()[-1]
            self.assertEqual((last.template, last.encoding, last.body_bytes_pre, last.kind),
                             ("/api/chats/{chat_id}/window", ContentEncoding.GZIP, 50, TrafficKind.API))

    def test_failed_v6_migration_rolls_back(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "bad" / "obs.db"
            ObservabilityStore(path, migrations=obs.MIGRATIONS[:5])
            bad = (*obs.MIGRATIONS[:5], (obs.MIGRATIONS[5][0], "NOT SQL"))
            with self.assertRaises(Exception):
                ObservabilityStore(path, migrations=bad)
            with closing(sqlite3.connect(path)) as conn:
                self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0], 5)
                cols = [r[1] for r in conn.execute("PRAGMA table_info(http_samples)")]
            self.assertNotIn("template", cols)


class OrderTests(unittest.TestCase):
    def test_counter_middleware_is_outermost_with_gzip_and_sessions_inside(self):
        from src.web.app import create_app
        from src.observability import runtime as rt
        from src.config.models import ObservabilityConfig

        with tempfile.TemporaryDirectory() as d:
            runtime = rt.open_runtime("web", Path(d), config=ObservabilityConfig(), env={})
            app = create_app(mock.MagicMock(), dream_scheduler=False, observability=runtime)
            classes = [m.cls for m in app.user_middleware]
            self.assertIs(classes[0], HttpCounterMiddleware)  # first = outermost
            self.assertEqual(classes.count(HttpCounterMiddleware), 1)

    def test_off_adds_nothing(self):
        from src.web.app import create_app

        app = create_app(mock.MagicMock(), dream_scheduler=False)
        self.assertNotIn(HttpCounterMiddleware, [m.cls for m in app.user_middleware])


class Overhead(unittest.TestCase):
    def test_overhead_is_small(self):
        import asyncio

        rec = Recorder()

        async def app(scope, receive, send):
            await send({"type": "http.response.start", "status": 200, "headers": [(b"content-type", b"application/json")]})
            await send({"type": "http.response.body", "body": b"{}"})

        mw = HttpCounterMiddleware(app, rec, RUN)

        async def drive(target, n):
            scope = {"type": "http", "method": "GET", "path": "/", "headers": []}
            t = time.perf_counter()
            for _ in range(n):
                await target(dict(scope), None, _sink)
            return (time.perf_counter() - t) / n

        base = asyncio.run(drive(app, 20000))
        with_mw = asyncio.run(drive(mw, 20000))
        per_request_us = (with_mw - base) * 1e6
        print(f"\noverhead per request: {per_request_us:.1f} us (base {base*1e6:.1f} us)")
        self.assertLess(per_request_us, 200)


if __name__ == "__main__":
    unittest.main()
