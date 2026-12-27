"""HTTP compression: text answers are gzipped, streams, media and Range answers are left alone."""

from __future__ import annotations

import gzip
import os
import unittest

os.environ.setdefault("RECALL_SESSION_SECRET", "x")

from fastapi import FastAPI
from fastapi.responses import Response, StreamingResponse
from fastapi.testclient import TestClient
from starlette.middleware.gzip import GZipMiddleware

from src.web import app as web_app
from src.web.app import create_app
from tests.support.auth_helpers import login
from tests.tasks.test_service_steering import SteeringFixture

GZIP = {"Accept-Encoding": "gzip"}
IDENTITY = {"Accept-Encoding": "identity"}


def _probe_app() -> FastAPI:
    """A tiny app wearing the same middleware settings as the real one."""
    app = FastAPI()
    app.add_middleware(
        GZipMiddleware, minimum_size=web_app._GZIP_MIN_BYTES, compresslevel=web_app._GZIP_LEVEL,
        exclude_content_types=web_app._NO_GZIP_CONTENT_TYPES,
    )
    big = ("x" * 4000).encode()

    @app.get("/json")
    def json_big():
        return {"text": "y" * 4000}

    @app.get("/small")
    def small():
        return {"ok": True}

    @app.get("/sse")
    def sse():
        return StreamingResponse(iter([b"data: " + big + b"\n\n"] * 2), media_type="text/event-stream")

    @app.get("/ndjson")
    def ndjson():
        return StreamingResponse(iter([big + b"\n"] * 2), media_type="application/x-ndjson")

    @app.get("/pdf")
    def pdf():
        return Response(big, media_type="application/pdf")

    @app.get("/font")
    def font():
        return Response(big, media_type="font/woff2")

    @app.get("/png")
    def png():
        return Response(big, media_type="image/png")

    @app.get("/audio")
    def audio():
        return Response(big, media_type="audio/wav")

    @app.get("/range")
    def ranged():
        return Response(big, status_code=206, media_type="text/plain")

    return app


class CompressionPolicyTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(_probe_app())

    def test_json_is_gzipped_when_accepted(self) -> None:
        r = self.client.get("/json", headers=GZIP)
        self.assertEqual(r.headers["content-encoding"], "gzip")
        self.assertIn("accept-encoding", r.headers["vary"].lower())
        self.assertEqual(r.json(), {"text": "y" * 4000})

    def test_identity_when_not_accepted(self) -> None:
        r = self.client.get("/json", headers=IDENTITY)
        self.assertNotIn("content-encoding", r.headers)
        self.assertEqual(len(r.content), len(r.text))

    def test_small_bodies_are_untouched(self) -> None:
        self.assertNotIn("content-encoding", self.client.get("/small", headers=GZIP).headers)

    def test_streams_and_media_are_never_compressed(self) -> None:
        for path in ("/sse", "/ndjson", "/pdf", "/font", "/png", "/audio", "/range"):
            with self.subTest(path=path):
                self.assertNotIn("content-encoding", self.client.get(path, headers=GZIP).headers)

    def test_stream_events_are_flushed_one_by_one_and_unmodified(self) -> None:
        with self.client.stream("GET", "/sse", headers=GZIP) as r:
            chunks = list(r.iter_raw())
        self.assertGreaterEqual(len(chunks), 2)
        self.assertTrue(all(c.startswith(b"data: x") for c in chunks))


class RealAppTests(SteeringFixture):
    """The wiring in create_app: the static frontend, JSON answers and the real event streams."""

    def setUp(self) -> None:
        super().setUp()
        self.client = TestClient(create_app(self.service))
        login(self.client, "user-one")

    def test_reply_stream_is_not_compressed_and_arrives_as_events(self) -> None:
        r = self.client.post(
            f"/api/agents/agent-one/chats/{self.chat}/messages", json={"content": "Hello"}, headers=GZIP,
        )
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.headers["content-type"].startswith("text/event-stream"))
        self.assertNotIn("content-encoding", r.headers)
        self.assertIn("event: done", r.text)


    def test_frontend_script_is_gzipped_and_round_trips(self) -> None:
        raw = self.client.get("/static/app.js", headers=IDENTITY)
        packed = self.client.get("/static/app.js", headers=GZIP)
        self.assertEqual(packed.headers["content-encoding"], "gzip")
        self.assertIn("accept-encoding", packed.headers["vary"].lower())
        self.assertNotIn("content-encoding", raw.headers)
        self.assertEqual(packed.content, raw.content)  # the client decodes transparently
        self.assertEqual(packed.headers["cache-control"], "no-cache")

    def test_stylesheet_and_page_are_gzipped(self) -> None:
        for path in ("/static/style.css", "/"):
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path, headers=GZIP).headers.get("content-encoding"), "gzip")

    def test_fonts_are_not_recompressed(self) -> None:
        r = self.client.get("/static/fonts/inter.woff2", headers=GZIP)
        self.assertEqual(r.status_code, 200)
        self.assertNotIn("content-encoding", r.headers)

    def test_range_requests_are_not_compressed(self) -> None:
        r = self.client.get("/static/app.js", headers={**GZIP, "Range": "bytes=0-4095"})
        self.assertEqual(r.status_code, 206)
        self.assertNotIn("content-encoding", r.headers)
        self.assertEqual(len(r.content), 4096)

    def test_raw_bytes_on_the_wire_are_valid_gzip(self) -> None:
        with self.client.stream("GET", "/static/app.js", headers=GZIP) as r:
            body = b"".join(r.iter_raw())
        self.assertEqual(gzip.decompress(body), self.client.get("/static/app.js", headers=IDENTITY).content)


if __name__ == "__main__":
    unittest.main()
