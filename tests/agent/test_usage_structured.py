"""The structured usage payload that feeds the web context ring."""
import unittest

from src.agent import usage


class StructuredUsageTests(unittest.TestCase):
    def test_turn_payload_has_context_breakdown_cache_and_latency(self) -> None:
        context = [
            {"role": "system", "content": "s" * 400},
            {"role": "user", "content": "u" * 400},
            {"role": "assistant", "content": "a" * 400},
        ]
        breakdown, approx = usage.turn_breakdown(context, "reply", "", 1200, 80, None)
        data = usage.structured(
            breakdown, approx, 10_000, cache=(900, 0), cost=0.0123,
            latency={"ttft_seconds": 0.4321, "total_seconds": 2.5, "tokens_per_second": None},
        )
        self.assertEqual(data["context_tokens"], 1200)
        self.assertEqual(data["max_context"], 10_000)
        self.assertEqual(data["pct"], 12.0)
        self.assertEqual((data["in"], data["out"]), (1200, 80))
        self.assertEqual((data["cache_read"], data["cache_write"]), (900, 0))
        self.assertEqual(data["cost"], 0.0123)
        self.assertEqual(sum(data["breakdown"][k] for k in ("system", "tools", "history")), 1200)
        self.assertEqual(data["latency"], {"ttft_seconds": 0.432, "total_seconds": 2.5, "tokens_per_second": None})
        self.assertFalse(data["approx"])

    def test_unknown_window_and_missing_extras_are_null(self) -> None:
        breakdown, approx = usage.context_breakdown([{"role": "system", "content": "x" * 40}], 50, None)
        data = usage.structured(breakdown, approx, None)
        self.assertIsNone(data["max_context"])
        self.assertIsNone(data["pct"])
        self.assertIsNone(data["cache_read"])
        self.assertIsNone(data["cost"])
        self.assertNotIn("latency", data)


if __name__ == "__main__":
    unittest.main()
