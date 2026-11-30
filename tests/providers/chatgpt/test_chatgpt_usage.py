from __future__ import annotations

import unittest
from unittest import mock

import httpx

from src.providers.chatgpt_subscription import usage
from src.providers.chatgpt_subscription.errors import NotSignedIn

CREDS = type("C", (), {"access_token": "fake-token", "account_id": "acct", "residency": None})()


def win(seconds, used, reset=1900000000):
    return {"limit_window_seconds": seconds, "used_percent": used, "reset_at": reset}


def run(handler):
    client = httpx.Client(transport=httpx.MockTransport(handler))
    with mock.patch.object(usage.CredentialsSource, "current", return_value=CREDS):
        return usage.fetch_usage("u1", client=client)


class ChatGPTUsageTest(unittest.TestCase):
    def test_reordered_windows_are_told_apart_by_length(self):
        body = {"email": "x@example.com", "rate_limit": {"primary_window": win(604800, 0), "secondary_window": win(18000, 12.5)}}
        seen = {}

        def handler(request):
            seen["url"], seen["auth"] = str(request.url), request.headers["authorization"]
            return httpx.Response(200, json=body)

        result = run(handler)
        self.assertEqual(seen["url"], usage.USAGE_URL)
        self.assertEqual([(w["key"], w["percent"]) for w in result["windows"]], [("session", 12.5), ("week", 0.0)])
        self.assertTrue(result["windows"][0]["resets_at"].startswith("2030"))
        self.assertNotIn("x@example.com", repr(result))
        self.assertNotIn("fake-token", repr(result))

    def test_absent_and_invalid_windows_are_skipped(self):
        parse = usage.parse_usage
        self.assertEqual(parse({"rate_limit": {"primary_window": win(18000, True)}}), [])
        self.assertEqual(parse({"rate_limit": {"primary_window": win(18000, float("nan"))}}), [])
        self.assertEqual(parse({"rate_limit": {"primary_window": win(18000, 101)}}), [])
        self.assertEqual(parse({"rate_limit": {"primary_window": win(3600, 5)}}), [])
        self.assertEqual(parse({"rate_limit": {"primary_window": {"limit_window_seconds": 18000}}}), [])
        self.assertEqual(parse({"rate_limit": [], "x": 1}), [])
        self.assertEqual(parse(None), [])
        only = parse({"rate_limit": {"secondary_window": win(604800, 3, "bad")}})
        self.assertEqual(only, [{"key": "week", "percent": 3.0, "resets_at": None}])

    def test_failures(self):
        self.assertEqual(run(lambda r: httpx.Response(401))["reason"], "unauthorized")
        self.assertEqual(run(lambda r: httpx.Response(302, headers={"location": "https://evil.example"}))["reason"], "unreachable")
        self.assertEqual(run(lambda r: httpx.Response(200, text="not json"))["reason"], "unreachable")
        self.assertEqual(run(lambda r: httpx.Response(200, json={"rate_limit": {}}))["available"], False)

        def boom(request):
            raise httpx.ConnectError("down")
        self.assertEqual(run(boom)["reason"], "unreachable")

    def test_not_signed_in(self):
        with mock.patch.object(usage.CredentialsSource, "current", side_effect=NotSignedIn("no")):
            self.assertEqual(usage.fetch_usage("u1"), {"available": False, "reason": "not_signed_in"})


if __name__ == "__main__":
    unittest.main()
