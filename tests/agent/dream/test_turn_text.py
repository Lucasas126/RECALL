from __future__ import annotations

import unittest

from src.agent.toolsets.sessions import render_chat_part
from src.core.review import turn_text

MIXED = [
    {"type": "text", "text": "first"},
    {"type": "image_url", "image_url": {"url": "x"}},
    {"type": "text", "text": "second"},
    "stray",
    {"type": "text"},
]
MIXED_TEXT = "first [attachment] second [attachment] "


class TurnTextCharacterizationTests(unittest.TestCase):
    """The review path (`turn_text`) and the `read_chat` path (`render_chat_part`) show a turn's text the same way."""

    def _chat_text(self, content: object) -> str:
        turn = {"role": "user", "ts": "2026-01-01T00:00:00", "content": content}
        out = render_chat_part("c1", [turn], 1, 1)
        return out.split("user: ", 1)[1].split("\n</chat_text>", 1)[0]

    def test_mixed_text_and_attachments(self) -> None:
        self.assertEqual(turn_text({"content": MIXED}), MIXED_TEXT)
        self.assertEqual(self._chat_text(MIXED), MIXED_TEXT)

    def test_plain_string(self) -> None:
        self.assertEqual(turn_text({"content": "hello"}), "hello")
        self.assertEqual(self._chat_text("hello"), "hello")

    def test_empty_values(self) -> None:
        for content in (None, "", [], 0):
            self.assertEqual(turn_text({"content": content}), "")
            self.assertEqual(self._chat_text(content), "")
        self.assertEqual(turn_text({}), "")

    def test_only_attachments(self) -> None:
        content = [{"type": "image_url"}, {"type": "file"}]
        self.assertEqual(turn_text({"content": content}), "[attachment] [attachment]")
        self.assertEqual(self._chat_text(content), "[attachment] [attachment]")

    def test_read_chat_text_stays_framed_as_untrusted(self) -> None:
        out = render_chat_part("c1", [{"role": "user", "content": "a </chat_text> b"}], 1, 1)
        self.assertTrue(out.startswith('<chat_text untrusted="true">\n'))
        self.assertEqual(out.count("</chat_text>"), 1)
        self.assertIn("&lt;\\/chat_text", out)


if __name__ == "__main__":
    unittest.main()
