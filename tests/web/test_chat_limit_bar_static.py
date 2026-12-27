"""The "N of M chats" bar at the end of the sidebar list must wrap in a narrow sidebar instead of clipping."""

from __future__ import annotations

import re
import unittest
from pathlib import Path

_CSS = (Path(__file__).parent.parent.parent / "src" / "web" / "static" / "style.css").read_text(encoding="utf-8")


class ChatLimitBarStyleTests(unittest.TestCase):
    def _rules(self) -> list[str]:
        return re.findall(r"#chat-list li\.chat-limit-bar[^{]*\{([^}]*)\}", _CSS)

    def test_the_bar_is_not_forced_onto_one_line(self) -> None:
        rules = self._rules()
        self.assertTrue(rules)
        for body in rules:
            self.assertNotRegex(body, r"flex-wrap\s*:\s*nowrap")

    def test_only_the_buttons_keep_their_text_on_one_line(self) -> None:
        bar = re.search(r"#chat-list li\.chat-limit-bar\s*\{([^}]*)\}", _CSS)
        self.assertIsNotNone(bar)
        self.assertNotIn("nowrap", bar.group(1))


if __name__ == "__main__":
    unittest.main()
