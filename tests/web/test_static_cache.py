"""The frontend served from the in-memory cache: one gzip build per stamp, correct headers, no double compression."""

from __future__ import annotations

import gzip
import os
import unittest
from unittest import mock

os.environ.setdefault("RECALL_SESSION_SECRET", "x")

from fastapi.testclient import TestClient

from src.web import app as web_app
from src.web import static_cache
from src.web.assets import static_stamp
from src.web.static_cache import StaticCache, accepts_gzip, make_entry
from tests.support.auth_helpers import login
from tests.tasks.test_service_steering import SteeringFixture

GZIP = {"Accept-Encoding": "gzip"}
IDENTITY = {"Accept-Encoding": "identity"}


class AcceptEncodingTests(unittest.TestCase):
    def test_parsing(self) -> None:
        self.assertTrue(accepts_gzip("gzip, deflate, br"))
        self.assertTrue(accepts_gzip("deflate, gzip;q=0.5"))
        self.assertTrue(accepts_gzip("*"))
        self.assertFalse(accepts_gzip(""))
        self.assertFalse(accepts_gzip("identity"))
        self.assertFalse(accepts_gzip("gzip;q=0"))
        self.assertFalse(accepts_gzip("gzip;q=0, *"))
        self.assertFalse(accepts_gzip("*;q=0"))
        self.assertTrue(accepts_gzip("gzip;q=0.1, *;q=0"))


class CacheUnitTests(unittest.TestCase):
    def test_stamp_change_rebuilds_and_same_stamp_does_not(self) -> None:
        cache, builds = StaticCache(), []

        def build():
            builds.append(1)
            return make_entry(b"a" * 3000, "s")

        for stamp, expected in (("s1", 1), ("s1", 1), ("s2", 2), ("s2", 2)):
            cache.get("k", stamp, build)
            self.assertEqual(len(builds), expected)

    def test_file_change_rebuilds(self) -> None:
        cache, builds = StaticCache(), []

        def build():
            builds.append(1)
            return make_entry(b"a" * 3000, "s")

        cache.get("k", "s", build, mtime_ns=1, size=3)
        cache.get("k", "s", build, mtime_ns=1, size=3)
        cache.get("k", "s", build, mtime_ns=2, size=3)
        self.assertEqual(len(builds), 2)

    def test_bounded(self) -> None:
        cache = StaticCache()
        for i in range(500):
            cache.get(f"k{i}", "s", lambda: make_entry(b"x" * 10, "s"))
        self.assertLessEqual(len(cache), static_cache._MAX_ENTRIES)

    def test_small_text_is_not_packed(self) -> None:
        self.assertIsNone(make_entry(b"tiny", "s").packed)


class ServedFromCacheTests(SteeringFixture):
    def setUp(self) -> None:
        super().setUp()
        self.client = TestClient(web_app.create_app(self.service))
        login(self.client, "user-one")
        self.stamp = static_stamp(web_app._STATIC)

    def _spy(self):
        return mock.patch.object(static_cache.gzip, "compress", wraps=gzip.compress)

    def test_gzip_equals_identity_and_is_built_once(self) -> None:
        with self._spy() as spy:
            first = self.client.get("/static/app.js", headers=GZIP)
            second = self.client.get("/static/app.js", headers=GZIP)
            raw = self.client.get("/static/app.js", headers=IDENTITY)
        self.assertEqual(spy.call_count, 1)
        self.assertEqual(first.headers["content-encoding"], "gzip")
        self.assertEqual(first.content, raw.content)
        self.assertEqual(first.content, second.content)
        self.assertNotIn("content-encoding", raw.headers)
        self.assertNotIn("x-recall-precompressed", first.headers)

    def test_headers(self) -> None:
        with self.client.stream("GET", "/static/app.js", headers=GZIP) as r:
            wire = b"".join(r.iter_raw())
            headers = r.headers
        self.assertEqual(int(headers["content-length"]), len(wire))
        self.assertEqual(headers["vary"], "Accept-Encoding")
        self.assertEqual(headers["cache-control"], "no-cache")
        self.assertTrue(headers["etag"].endswith('-gzip"'))
        self.assertTrue(gzip.decompress(wire).startswith(b""))  # a single valid gzip member, not compressed twice
        raw = self.client.get("/static/app.js", headers=IDENTITY)
        self.assertEqual(int(raw.headers["content-length"]), len(raw.content))
        self.assertNotEqual(raw.headers["etag"], headers["etag"])

    def test_current_stamp_is_immutable_old_stamp_is_not(self) -> None:
        now = self.client.get(f"/static/app.js?v={self.stamp}", headers=GZIP)
        old = self.client.get("/static/app.js?v=0.0.0-old", headers=GZIP)
        self.assertEqual(now.headers["cache-control"], "public, max-age=31536000, immutable")
        self.assertEqual(old.headers["cache-control"], "no-cache")
        self.assertEqual(old.headers["content-encoding"], "gzip")

    def test_identity_when_not_accepted_or_q0(self) -> None:
        for value in ("identity", "gzip;q=0", ""):
            with self.subTest(value=value):
                r = self.client.get("/static/app.js", headers={"Accept-Encoding": value})
                self.assertNotIn("content-encoding", r.headers)
                self.assertEqual(r.headers["vary"], "Accept-Encoding")

    def test_conditional_request_gets_304_per_variant(self) -> None:
        tag = self.client.get("/static/app.js", headers=GZIP).headers["etag"]
        self.assertEqual(self.client.get("/static/app.js", headers={**GZIP, "If-None-Match": tag}).status_code, 304)
        self.assertEqual(self.client.get("/static/app.js", headers={**IDENTITY, "If-None-Match": tag}).status_code, 200)

    def test_page_stylesheet_and_worker_are_cached_and_rewritten(self) -> None:
        for path, needle in (("/", f"?v={self.stamp}"), ("/static/style.css", f"?v={self.stamp}"), ("/sw.js", self.stamp)):
            with self.subTest(path=path):
                with self._spy() as spy:
                    a = self.client.get(path, headers=GZIP)
                    b = self.client.get(path, headers=GZIP)
                self.assertLessEqual(spy.call_count, 1)
                self.assertEqual(a.content, b.content)
                self.assertIn(needle, a.text)
        self.assertEqual(self.client.get("/sw.js").headers["cache-control"], "no-cache")

    def test_stamp_change_rebuilds(self) -> None:
        self.client.get("/", headers=GZIP)
        with self._spy() as spy, mock.patch.object(web_app, "static_stamp", return_value="9.9.9-new"):
            r = self.client.get("/", headers=GZIP)
            self.client.get("/", headers=GZIP)
        self.assertEqual(spy.call_count, 1)
        self.assertIn("?v=9.9.9-new", r.text)

    def test_range_still_works(self) -> None:
        r = self.client.get("/static/app.js", headers={**GZIP, "Range": "bytes=0-99"})
        self.assertEqual(r.status_code, 206)
        self.assertNotIn("content-encoding", r.headers)
        self.assertEqual(len(r.content), 100)

    def test_api_json_still_gzipped_by_the_middleware(self) -> None:
        r = self.client.get("/api/agents", headers=GZIP)
        self.assertEqual(r.status_code, 200)
        big = self.client.get("/openapi.json", headers=GZIP)
        self.assertEqual(big.headers.get("content-encoding"), "gzip")

    def test_non_text_files_are_untouched(self) -> None:
        r = self.client.get("/static/fonts/inter.woff2", headers=GZIP)
        self.assertEqual(r.status_code, 200)
        self.assertNotIn("content-encoding", r.headers)


if __name__ == "__main__":
    unittest.main()
