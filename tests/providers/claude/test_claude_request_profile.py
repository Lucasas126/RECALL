from __future__ import annotations

import json
import unittest

from src.providers.claude_subscription.admission import request_profile


class RequestProfileTests(unittest.TestCase):
    def test_reports_sizes_and_the_biggest_messages_without_content(self) -> None:
        body = {
            "system": "rules",
            "tools": [{"name": "a"}, {"name": "b"}],
            "messages": [
                {"role": "user", "content": "hi"},
                {"role": "assistant", "content": "x" * 500},
                {"role": "user", "content": "y" * 50},
            ],
        }
        payload = json.dumps(body).encode()
        profile = request_profile(payload, top=2)
        self.assertEqual(profile["bytes"], len(payload))
        self.assertEqual((profile["tools"], profile["messages"]), (2, 3))
        self.assertEqual([m["index"] for m in profile["biggest"]], [1, 2])
        self.assertEqual(profile["biggest"][0]["role"], "assistant")
        self.assertNotIn("xxxx", json.dumps(profile))

    def test_unparseable_body_still_reports_its_size(self) -> None:
        self.assertEqual(request_profile(b"not json"), {"bytes": 8, "parsed": False})
        self.assertEqual(request_profile(b"[1, 2]"), {"bytes": 6, "parsed": False})


if __name__ == "__main__":
    unittest.main()
