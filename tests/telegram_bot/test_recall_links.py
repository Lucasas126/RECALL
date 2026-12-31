"""Explorer links only open in the web UI: Telegram shows the label and the address as inline code."""
from __future__ import annotations

import unittest

from src.telegram.bot import _convert_markdown, _recall_links_as_code


class RecallLinksTests(unittest.TestCase):
    def test_file_link_becomes_label_and_code(self) -> None:
        self.assertEqual(
            _recall_links_as_code("See [the recipe](recall:notes:Recipes/pasta.md) now."),
            "See the recipe `notes:Recipes/pasta.md` now.",
        )

    def test_angle_brackets_and_percent_encoding(self) -> None:
        self.assertEqual(_recall_links_as_code("[a](<recall:notes:dir/a b.md>)"), "a `notes:dir/a b.md`")
        self.assertEqual(_recall_links_as_code("[a](recall:notes:dir/a%20b.md#L3)"), "a `notes:dir/a b.md#L3`")

    def test_folder_and_backend_paths(self) -> None:
        self.assertEqual(_recall_links_as_code("[work](recall:atlas:~/work/)"), "work `atlas:~/work/`")

    def test_label_equal_to_address_is_not_repeated(self) -> None:
        self.assertEqual(_recall_links_as_code("[notes:a.md](recall:notes:a.md)"), "`notes:a.md`")

    def test_other_links_are_left_alone(self) -> None:
        text = "[site](https://example.com) and [x](recallx:a)"
        self.assertEqual(_recall_links_as_code(text), text)

    def test_conversion_has_no_link_entity_and_keeps_code(self) -> None:
        plain, entities = _convert_markdown("Open [the recipe](recall:notes:Recipes/pasta.md)")
        self.assertIn("notes:Recipes/pasta.md", plain)
        kinds = {e.type for e in entities}
        self.assertIn("code", kinds)
        self.assertNotIn("text_link", kinds)


if __name__ == "__main__":
    unittest.main()
