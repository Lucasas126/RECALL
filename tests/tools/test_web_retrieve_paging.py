from __future__ import annotations

import unittest
from unittest.mock import patch

from src.config.models import TavilyConfig
from src.providers.tavily import TavilyClient


class WebRetrievePagingTests(unittest.TestCase):
    def test_a_long_page_is_read_part_by_part_to_its_end(self) -> None:
        text = "".join(f"{i:07d}" for i in range(9000))  # 63000 chars
        client = TavilyClient("key", TavilyConfig(max_content_chars=16000))
        post = {"results": [{"url": "https://example.com/a", "raw_content": text}]}
        with patch.object(client, "_post", return_value=post):
            parts, offset = [], 0
            while True:
                page = client.retrieve("https://example.com/a", "", offset)
                self.assertLessEqual(len(page.raw_content), 16000)
                parts.append(page.raw_content)
                if not page.truncated:
                    self.assertIsNone(page.next_offset)
                    break
                offset = page.next_offset
        self.assertEqual("".join(parts), text)
        self.assertEqual(len(parts), 4)


if __name__ == "__main__":
    unittest.main()
