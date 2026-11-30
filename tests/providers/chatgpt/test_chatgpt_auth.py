"""ChatGPT subscription auth: device flow, store guard, refresh under lock, status, web endpoints."""
import json
import os
import stat
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient

from src.providers.chatgpt_subscription import auth, signin, store
from src.providers.chatgpt_subscription.status import login_status
from src.providers.chatgpt_subscription.store import ChatGPTCredentials, ChatGPTUnavailable
from src.providers.provider import ProviderUnavailable
from src.utils.i18n import InputError
from tests.providers.chatgpt.fake_auth_server import FakeAuth, make_jwt


class Base(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.config = Path(tmp.name) / "config"
        (self.config / "user-a").mkdir(parents=True)
        patcher = patch("src.providers.chatgpt_subscription.store.settings.CONFIG_DIR", self.config)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.server = FakeAuth()
        self.addCleanup(self.server.close)
        self.addCleanup(signin._sessions.clear)

    def seed(self, expires_in: float, refresh: str = "refresh-seed", user: str = "user-a") -> None:
        store.save(user, ChatGPTCredentials(
            access_token=make_jwt(time.time() + expires_in), account_id="acct-1", refresh_token=refresh, plan="plus",
            expires_at=time.time() + expires_in))


class StoreTests(Base):
    def test_unsafe_ids_are_refused(self) -> None:
        for bad in (None, "", "..", "../user-a", "a/b", ".hidden", "user-a/../x", "/abs"):
            with self.assertRaises(ChatGPTUnavailable, msg=repr(bad)):
                store.login_dir(bad)
            self.assertEqual(login_status(bad), {"available": False, "reason": "no_own_login"})
            with self.assertRaises(ChatGPTUnavailable):
                auth.CredentialsSource(bad).current()

    def test_symlink_escape_is_refused(self) -> None:
        outside = Path(self.config.parent) / "outside"
        outside.mkdir()
        (self.config / "user-a" / "chatgpt").symlink_to(outside)
        with self.assertRaises(ChatGPTUnavailable):
            store.login_dir("user-a")

    def test_file_is_private_and_tokens_stay_out_of_repr(self) -> None:
        self.seed(3600)
        path = store.credentials_path("user-a")
        self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o600)
        self.assertEqual(list(path.parent.glob(".credentials-*")), [])
        self.assertNotIn("refresh-seed", repr(store.load("user-a")))

    def test_corrupt_file_asks_to_sign_in_again(self) -> None:
        self.seed(3600)
        store.credentials_path("user-a").write_text("{nope", encoding="utf-8")
        with self.assertRaises(ChatGPTUnavailable):
            store.load("user-a")

    def test_error_is_a_provider_unavailable(self) -> None:
        self.assertTrue(issubclass(ChatGPTUnavailable, ProviderUnavailable))
        with self.assertRaises(ProviderUnavailable):
            auth.CredentialsSource("user-a").current()


class DeviceFlowTests(Base):
    def test_full_sign_in(self) -> None:
        self.server.poll_answers = [403, 404, 200]
        info = signin.start("user-a", issuer=self.server.url)
        self.assertEqual(info["user_code"], "ABCD-1234")
        self.assertTrue(info["verification_url"].endswith("/codex/device"))
        self.assertEqual(signin.poll("user-a", issuer=self.server.url), {"status": "pending"})
        self.assertEqual(signin.poll("user-a", issuer=self.server.url), {"status": "pending"})
        done = signin.poll("user-a", issuer=self.server.url)
        self.assertEqual(done["status"], "ok")
        self.assertEqual((done["logged_in"], done["plan"]), (True, "plus"))
        exchange = [b for p, b in self.server.requests if p == "/oauth/token"][0]
        self.assertEqual(exchange["code_verifier"], "verifier-1")
        self.assertEqual(exchange["redirect_uri"], f"{self.server.url}/deviceauth/callback")
        self.assertEqual(exchange["client_id"], auth.CLIENT_ID)
        creds = auth.CredentialsSource("user-a", issuer=self.server.url).current()
        self.assertEqual(creds.account_id, "acct-1")
        self.assertNotIn("access_token", json.dumps(done))
        with self.assertRaises(InputError):  # session consumed
            signin.poll("user-a", issuer=self.server.url)

    def test_usercode_refusal_mentions_device_login_setting(self) -> None:
        self.server.usercode_status = 404
        with self.assertRaises(InputError) as caught:
            signin.start("user-a", issuer=self.server.url)
        self.assertIn("device code", str(caught.exception))
        self.assertEqual(caught.exception.code, "chatgpt_device_code_refused")

    def test_poll_without_start_and_expired_session(self) -> None:
        with self.assertRaises(InputError):
            signin.poll("user-a", issuer=self.server.url)
        signin.start("user-a", issuer=self.server.url)
        signin._sessions["user-a"].deadline = time.monotonic() - 1
        with self.assertRaises(InputError) as caught:
            signin.poll("user-a", issuer=self.server.url)
        self.assertEqual(caught.exception.code, "chatgpt_login_expired")

    def test_sign_out_removes_credentials(self) -> None:
        self.seed(3600)
        self.assertTrue(signin.sign_out("user-a")["available"])
        self.assertFalse(login_status("user-a")["logged_in"])
        self.assertFalse(store.credentials_path("user-a").exists())

    def test_jwt_claims_are_decoded_without_network(self) -> None:
        creds = auth.credentials_from_tokens({"access_token": make_jwt(2_000_000_000, "acct-9", "pro"), "refresh_token": "r"})
        self.assertEqual((creds.account_id, creds.plan, creds.expires_at), ("acct-9", "pro", 2_000_000_000.0))
        self.assertEqual(auth.jwt_claims("garbage"), {})


class RefreshTests(Base):
    def source(self) -> auth.CredentialsSource:
        return auth.CredentialsSource("user-a", issuer=self.server.url)

    def test_fresh_token_is_not_refreshed(self) -> None:
        self.seed(3600)
        self.source().current()
        self.assertEqual(self.server.refresh_count, 0)

    def test_expiring_token_is_refreshed_form_encoded_and_rotated(self) -> None:
        self.seed(60)
        creds = self.source().current()
        self.assertEqual(self.server.refresh_count, 1)
        body = self.server.requests[-1][1]
        self.assertEqual((body["grant_type"], body["refresh_token"]), ("refresh_token", "refresh-seed"))
        self.assertEqual(store.load("user-a").refresh_token, "refresh-1")
        self.assertGreater(creds.expires_at, time.time() + 3000)

    def test_concurrent_refresh_posts_once(self) -> None:
        self.seed(10)
        self.server.refresh_delay = 0.3
        results, errors = [], []

        def work() -> None:
            try:
                results.append(self.source().current())
            except Exception as exc:  # noqa: BLE001 - collected for the assertion
                errors.append(exc)

        threads = [threading.Thread(target=work) for _ in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(errors, [])
        self.assertEqual(self.server.refresh_count, 1)
        self.assertEqual({c.refresh_token for c in results}, {"refresh-1"})

    def test_quota_is_not_a_relogin(self) -> None:
        self.seed(10)
        self.server.refresh_status = 429
        with self.assertRaises(ChatGPTUnavailable) as caught:
            self.source().current()
        self.assertEqual(caught.exception.code, "chatgpt_quota")
        self.assertEqual(store.load("user-a").refresh_token, "refresh-seed")

    def test_other_failure_asks_to_sign_in_again(self) -> None:
        self.seed(10)
        self.server.refresh_status = 401
        with self.assertRaises(ChatGPTUnavailable) as caught:
            self.source().current()
        self.assertEqual(caught.exception.code, "chatgpt_not_signed_in")

    def test_unreachable_server(self) -> None:
        self.seed(10)
        self.server.close()
        with self.assertRaises(ChatGPTUnavailable) as caught:
            self.source().current()
        self.assertEqual(caught.exception.code, "chatgpt_unreachable")

    def test_no_refresh_token_fails_closed(self) -> None:
        self.seed(10, refresh="")
        with self.assertRaises(ChatGPTUnavailable):
            self.source().current()

    def test_other_users_do_not_share_credentials(self) -> None:
        (self.config / "user-b").mkdir()
        self.seed(3600)
        with self.assertRaises(ChatGPTUnavailable):
            auth.CredentialsSource("user-b", issuer=self.server.url).current()


class EndpointTests(Base):
    def setUp(self) -> None:
        super().setUp()
        from src.service.chat import ChatService
        from src.web.app import create_app
        from tests.support.auth_helpers import login
        from tests.support.auth_helpers import TEST_PASSWORD_HASH
        (self.config / "user-a" / "agents").mkdir()
        (self.config / "user-a" / "user.yaml").write_text(
            f"id: user-a\nname: User A\nmax_level: admin\npassword_hash: '{TEST_PASSWORD_HASH}'\n"
            "provider:\n  name: openrouter\n  api_key: OPENROUTER_TEST_KEY\nagents: []\n", encoding="utf-8")
        for target in ("src.service.chat.CONFIG_DIR", "src.config.loader.CONFIG_DIR"):
            patcher = patch(target, self.config)
            patcher.start()
            self.addCleanup(patcher.stop)
        service = ChatService(agent_factory=Mock(), dream=Mock())
        self.client = TestClient(create_app(service, dream_scheduler=False))
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)
        login(self.client, "user-a")
        self.issuer = patch.object(auth, "ISSUER", self.server.url)
        self.issuer.start()
        self.addCleanup(self.issuer.stop)

    def test_requires_login(self) -> None:
        self.client.cookies.clear()
        self.assertEqual(self.client.get("/api/chatgpt/login").status_code, 401)
        self.assertEqual(self.client.post("/api/chatgpt/login/start").status_code, 401)
        self.assertEqual(self.client.post("/api/chatgpt/login/poll").status_code, 401)
        self.assertEqual(self.client.delete("/api/chatgpt/login").status_code, 401)

    def test_status_start_poll_sign_out(self) -> None:
        self.assertEqual(self.client.get("/api/chatgpt/login").json()["logged_in"], False)
        with patch.object(signin, "start", lambda u: _start(u, self.server.url)), \
                patch.object(signin, "poll", lambda u: _poll(u, self.server.url)):
            started = self.client.post("/api/chatgpt/login/start").json()
            self.assertEqual(started["user_code"], "ABCD-1234")
            done = self.client.post("/api/chatgpt/login/poll")
            self.assertEqual(done.json()["status"], "ok")
        status = self.client.get("/api/chatgpt/login")
        self.assertEqual(status.json()["plan"], "plus")
        for secret in ("refresh-0", "access_token", "acct-1"):
            self.assertNotIn(secret, status.text)
        self.assertEqual(self.client.delete("/api/chatgpt/login").json()["logged_in"], False)

    def test_poll_without_start_is_a_client_error(self) -> None:
        self.assertEqual(self.client.post("/api/chatgpt/login/poll").status_code, 400)

    def test_start_failure_carries_hint(self) -> None:
        self.server.usercode_status = 403
        with patch.object(signin, "start", lambda u: _start(u, self.server.url)):
            response = self.client.post("/api/chatgpt/login/start")
        self.assertEqual(response.status_code, 400)
        self.assertIn("device code", json.dumps(response.json()))


_real_start, _real_poll = signin.start, signin.poll


def _start(user_id: str, issuer: str) -> dict:
    return _real_start(user_id, issuer=issuer)


def _poll(user_id: str, issuer: str) -> dict:
    return _real_poll(user_id, issuer=issuer)


if __name__ == "__main__":
    unittest.main()
