"""Installable web app: the service worker route and file, and the session cookie that keeps a signed-in phone signed in."""

from __future__ import annotations

import json
import os
import re
import time
import unittest
import unittest.mock
from base64 import b64decode, b64encode
from pathlib import Path

os.environ.setdefault("RECALL_SESSION_SECRET", "x")

import itsdangerous
from fastapi.testclient import TestClient

from src.web import app as web_app
from src.web.app import create_app
from tests.support.auth_helpers import login
from tests.tasks import test_service_steering as steering

SW = Path(__file__).resolve().parents[2] / "src" / "web" / "sw.js"


class ServiceWorkerFileTests(unittest.TestCase):
    """Fails when someone removes a rule that keeps data out of the worker."""

    def setUp(self) -> None:
        self.source = SW.read_text(encoding="utf-8")

    def test_api_and_event_streams_are_never_handled(self) -> None:
        self.assertIn('"/api/"', self.source)
        self.assertIn("text/event-stream", self.source)

    def test_only_get_requests_are_handled(self) -> None:
        self.assertRegex(self.source, r'request\.method\s*!==\s*"GET"')

    def test_responses_with_a_cookie_are_not_cached(self) -> None:
        self.assertIn('headers.has("set-cookie")', self.source)

    def test_ranged_requests_pass_through(self) -> None:
        self.assertIn('headers.has("range")', self.source)

    def test_shell_lists_no_data_path(self) -> None:
        shell = re.search(r"const SHELL = \[(.*?)\];", self.source, re.S).group(1)
        for path in re.findall(r'"([^"]+)"', shell):
            self.assertFalse(path.startswith("/api"), path)
            self.assertTrue(path == "/" or path.startswith("/static/"), path)
        for path in re.findall(r'"(/static/[^"]+)"', shell):
            self.assertTrue((SW.parent / path.removeprefix("/")).is_file(), path)

    def test_shell_caches_the_attachment_cards_script_after_the_file_panel(self) -> None:
        shell = re.search(r"const SHELL = \[(.*?)\];", self.source, re.S).group(1)
        self.assertLess(shell.index("/static/filepanel.js"), shell.index("/static/attachments.js"))
        index = (SW.parent / "static" / "index.html").read_text(encoding="utf-8")
        self.assertLess(index.index("/static/filepanel.js"), index.index("/static/attachments.js"))
        self.assertLess(index.index("/static/attachments.js"), index.index("/static/app.js"))


class PwaFixture(steering.SteeringFixture):
    def setUp(self) -> None:
        super().setUp()
        self.client = TestClient(create_app(self.service), base_url="http://testserver")
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)


class ServiceWorkerRouteTests(PwaFixture):
    def test_served_from_the_root_as_javascript_without_caching(self) -> None:
        response = self.client.get("/sw.js")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.headers["content-type"].startswith("application/javascript"))
        self.assertEqual(response.headers["cache-control"], "no-cache")
        self.assertNotIn("set-cookie", response.headers)

    def test_cache_name_carries_the_running_version(self) -> None:
        body = self.client.get("/sw.js").text
        self.assertNotIn("__RECALL_VERSION__", body)
        self.assertIn(f'"{web_app.app_version()}', body)

    def test_an_unauthenticated_visit_can_fetch_it(self) -> None:
        self.assertEqual(self.client.get("/sw.js").status_code, 200)


class ServiceWorkerUpdateTests(PwaFixture):
    def test_a_new_worker_waits_for_the_page_to_ask(self) -> None:
        body = self.client.get("/sw.js").text
        install = body.split('addEventListener("install"', 1)[1].split('addEventListener("message"', 1)[0]
        self.assertNotIn("skipWaiting", install)
        self.assertIn('event.data.type === "SKIP_WAITING"', body)
        self.assertIn("self.skipWaiting()", body)

    def test_the_worker_answers_which_version_it_is(self) -> None:
        body = self.client.get("/sw.js").text
        self.assertIn('event.data.type === "GET_VERSION"', body)
        self.assertIn("postMessage({ version: VERSION })", body)

    def test_the_page_offers_the_update_in_the_page_without_push(self) -> None:
        static = Path(__file__).resolve().parents[2] / "src" / "web" / "static"
        script = (static / "app.js").read_text(encoding="utf-8")
        html = (static / "index.html").read_text(encoding="utf-8")
        for needle in ('id="update-banner"', 'id="update-reload"', 'id="update-dismiss"'):
            self.assertIn(needle, html)
        self.assertIn('postMessage({ type: "SKIP_WAITING" })', script)
        self.assertIn("controllerchange", script)
        for forbidden in ("pushManager", "PushManager", "applicationServerKey", 'addEventListener("push"'):
            self.assertNotIn(forbidden, script)  # notifications are shown by the page itself, never by a push service


class SessionCookieTests(PwaFixture):
    @staticmethod
    def _cookie_header(response) -> str:
        return next(v for k, v in response.headers.multi_items() if k == "set-cookie" and v.startswith("recall_session="))

    def test_cookie_is_lax_and_lasts_30_days(self) -> None:
        header = self._cookie_header(login(self.client, "user-one")).lower()
        self.assertIn("samesite=lax", header)
        self.assertIn("max-age=2592000", header)
        self.assertIn("httponly", header)
        self.assertNotIn("secure", header)  # plain-HTTP development keeps working

    def test_cookie_is_sent_when_arriving_from_an_outside_link(self) -> None:
        # `lax` keeps the cookie on a top-level GET navigation from another site; `strict` would not.
        login(self.client, "user-one")
        response = self.client.get("/api/me", headers={"Sec-Fetch-Site": "cross-site", "Sec-Fetch-Mode": "navigate"})
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("samesite=strict", self._cookie_header(login(self.client, "user-one")).lower())

    def test_fresh_session_is_not_resigned_on_every_request(self) -> None:
        login(self.client, "user-one")
        response = self.client.get("/api/me")
        self.assertNotIn("recall_session=", response.headers.get("set-cookie", ""))

    def test_old_session_is_renewed_once_while_in_use(self) -> None:
        login(self.client, "user-one")
        stale = time.time() - web_app.SESSION_RENEW_AFTER - 60
        value = self.client.cookies.get("recall_session")
        data = itsdangerous.TimestampSigner(os.environ["RECALL_SESSION_SECRET"]).unsign(value.encode()).decode()
        session = json.loads(b64decode(data))
        session[web_app._SESSION_RENEWED_KEY] = int(stale)
        forged = itsdangerous.TimestampSigner(os.environ["RECALL_SESSION_SECRET"]).sign(b64encode(json.dumps(session).encode())).decode()
        self.client.cookies.clear()
        self.client.cookies.set("recall_session", forged)
        renewed = self.client.get("/api/me")
        self.assertEqual(renewed.status_code, 200)
        self.assertIn("max-age=2592000", self._cookie_header(renewed).lower())
        self.assertNotIn("recall_session=", self.client.get("/api/me").headers.get("set-cookie", ""))

    def test_logout_clears_the_cookie(self) -> None:
        login(self.client, "user-one")
        self.assertIn("1970", self._cookie_header(self.client.post("/api/logout")))


if __name__ == "__main__":
    unittest.main()


class VersionedStaticTests(PwaFixture):
    def stamp(self) -> str:
        return web_app.static_stamp(web_app._STATIC)

    def test_index_links_versioned_static_urls(self) -> None:
        for path in ("/", "/static/index.html"):
            html = self.client.get(path).text
            self.assertIn(f'src="/static/app.js?v={self.stamp()}"', html)
            self.assertIn(f'href="/static/style.css?v={self.stamp()}"', html)
            self.assertIn(f'href="/static/icons/manifest.webmanifest?v={self.stamp()}"', html)
            self.assertNotRegex(html, r'(?:href|src)="/static/[^"?]*"')

    def test_index_stays_revalidated(self) -> None:
        self.assertEqual(self.client.get("/").headers["cache-control"], "no-cache")

    def test_stylesheet_versions_its_fonts(self) -> None:
        css = self.client.get(f"/static/style.css?v={self.stamp()}")
        self.assertIn(f"/static/fonts/inter.woff2?v={self.stamp()}", css.text)
        self.assertNotRegex(css.text, r'url\("/static/[^"?]*"\)')

    def test_current_version_is_immutable(self) -> None:
        for path in ("/static/app.js", "/static/style.css", "/static/fonts/inter.woff2"):
            response = self.client.get(f"{path}?v={self.stamp()}")
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.headers["cache-control"], "public, max-age=31536000, immutable")

    def test_unversioned_and_old_versions_still_served_and_revalidated(self) -> None:
        for url in ("/static/app.js", "/static/app.js?v=0.0.0-old"):
            response = self.client.get(url)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.headers["cache-control"], "no-cache")

    def test_api_is_untouched(self) -> None:
        response = self.client.get(f"/api/version?v={self.stamp()}")
        self.assertNotIn("immutable", response.headers.get("cache-control", ""))

    def test_service_worker_precaches_versioned_urls_and_stays_uncached(self) -> None:
        response = self.client.get("/sw.js")
        self.assertEqual(response.headers["cache-control"], "no-cache")
        self.assertIn(f'const VERSION = "{self.stamp()}"', response.text)
        self.assertIn("?v=${VERSION}", response.text)
        self.assertIn('cache: "reload"', response.text)  # only the page itself is fetched fresh
        self.assertIn("NEVER_PREFIXES", response.text)

    def test_source_checkout_stamp_changes_with_an_edit(self) -> None:
        from src.web import assets
        with unittest.mock.patch.object(assets, "app_build", return_value=None), \
                unittest.mock.patch.object(assets, "_tree_hash", side_effect=["aaaa", "bbbb"]):
            self.assertNotEqual(assets.static_stamp(SW.parent), assets.static_stamp(SW.parent))
