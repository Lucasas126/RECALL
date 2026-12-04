import unittest

import httpx

from src.providers.openrouter_usage import CREDITS_URL, KEY_URL, fetch_usage, parse_credits, parse_key

CREDITS = {"data": {"total_credits": 50, "total_usage": 12.5}}
KEY = {"data": {"limit": None, "limit_remaining": None, "usage": 3.5, "usage_daily": 0.25,
                "usage_weekly": 1.5, "usage_monthly": 2.75, "is_free_tier": False, "byok_usage": 0}}
SECRET = "sk-or-v1-test-placeholder-0000"


def client(credits=(200, CREDITS), key=(200, KEY), seen=None):
    def handler(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append((str(request.url), request.headers.get("authorization")))
        status, body = credits if str(request.url) == CREDITS_URL else key
        return httpx.Response(status, json=body) if isinstance(body, (dict, list)) else httpx.Response(status, text=body)
    return httpx.Client(transport=httpx.MockTransport(handler))


class ParseTests(unittest.TestCase):
    def test_credits_balance_and_percent(self):
        self.assertEqual(parse_credits(CREDITS), {
            "credits_total": 50.0, "credits_used": 12.5, "credits_remaining": 37.5, "remaining_percent": 75.0})

    def test_overspent_credits_clamp_the_percent(self):
        out = parse_credits({"data": {"total_credits": 10, "total_usage": 12}})
        self.assertEqual(out["remaining_percent"], 0.0)
        self.assertEqual(out["credits_remaining"], -2.0)

    def test_zero_total_has_no_division(self):
        self.assertEqual(parse_credits({"data": {"total_credits": 0, "total_usage": 0}})["remaining_percent"], 0.0)

    def test_bad_credit_shapes_are_rejected(self):
        for payload in (None, [], {}, {"data": []}, {"data": {"total_credits": "5", "total_usage": 1}},
                        {"data": {"total_credits": True, "total_usage": 1}}, {"data": {"total_credits": 5}},
                        {"data": {"total_credits": -1, "total_usage": 0}},
                        {"data": {"total_credits": float("nan"), "total_usage": 0}}):
            self.assertIsNone(parse_credits(payload), payload)

    def test_key_spend_and_limit(self):
        out = parse_key(KEY)
        self.assertEqual((out["spend_day"], out["spend_week"], out["spend_month"], out["spend_total"]), (0.25, 1.5, 2.75, 3.5))
        self.assertIsNone(out["key_limit"])
        with_limit = parse_key({"data": {"usage": 1, "limit": 10, "limit_remaining": 9}})
        self.assertEqual((with_limit["key_limit"], with_limit["key_limit_remaining"]), (10.0, 9.0))

    def test_key_without_numbers_is_rejected(self):
        for payload in (None, {}, {"data": {"label": "x"}}, {"data": {"usage": "1"}}):
            self.assertIsNone(parse_key(payload), payload)


class FetchTests(unittest.TestCase):
    def test_full_answer_uses_the_key_only_towards_openrouter(self):
        seen = []
        result = fetch_usage(SECRET, client=client(seen=seen))
        self.assertTrue(result["available"])
        self.assertEqual((result["provider"], result["label"]), ("openrouter", "OpenRouter"))
        self.assertEqual((result["credits_remaining"], result["remaining_percent"], result["spend_day"]), (37.5, 75.0, 0.25))
        self.assertEqual({url for url, _ in seen}, {CREDITS_URL, KEY_URL})
        self.assertTrue(all(auth == f"Bearer {SECRET}" for _, auth in seen))
        self.assertNotIn(SECRET, repr(result))

    def test_credits_refused_falls_back_to_the_key(self):
        result = fetch_usage(SECRET, client=client(credits=(403, {"error": {}}),
                                                   key=(200, {"data": {"usage": 4, "usage_daily": 1, "limit": 10, "limit_remaining": 6}})))
        self.assertTrue(result["available"])
        self.assertIsNone(result["credits_total"])
        self.assertIsNone(result["remaining_percent"])
        self.assertEqual((result["spend_day"], result["key_limit_remaining"]), (1.0, 6.0))

    def test_both_refused_is_unauthorized(self):
        self.assertEqual(fetch_usage(SECRET, client=client(credits=(401, {}), key=(401, {}))),
                         {"available": False, "reason": "unauthorized"})

    def test_server_error_is_unreachable(self):
        self.assertEqual(fetch_usage(SECRET, client=client(credits=(500, {}), key=(502, {}))),
                         {"available": False, "reason": "unreachable"})

    def test_invalid_json_is_unreachable(self):
        self.assertEqual(fetch_usage(SECRET, client=client(credits=(200, "<html>"), key=(200, "oops"))),
                         {"available": False, "reason": "unreachable"})

    def test_network_error_is_unreachable(self):
        def boom(request):
            raise httpx.ConnectError("down")
        result = fetch_usage(SECRET, client=httpx.Client(transport=httpx.MockTransport(boom)))
        self.assertEqual(result, {"available": False, "reason": "unreachable"})

    def test_no_key_makes_no_request(self):
        seen = []
        self.assertEqual(fetch_usage("  ", client=client(seen=seen)), {"available": False, "reason": "no_key"})
        self.assertEqual(seen, [])

    def test_failure_text_never_holds_the_key(self):
        result = fetch_usage(SECRET, client=client(credits=(401, {"echo": SECRET}), key=(403, {"echo": SECRET})))
        self.assertNotIn(SECRET, repr(result))


if __name__ == "__main__":
    unittest.main()
