"""Paste as file: the two limits are wired in markup, script, search index, defaults and translations."""

from __future__ import annotations

import unittest
from pathlib import Path

from src.utils.i18n import messages

STATIC = Path(__file__).resolve().parents[2] / "src" / "web" / "static"
APP_JS = (STATIC / "app.js").read_text(encoding="utf-8")
INDEX_HTML = (STATIC / "index.html").read_text(encoding="utf-8")
SEARCH_JS = (STATIC / "settings-search.js").read_text(encoding="utf-8")


class PasteAsFileStaticTests(unittest.TestCase):
    def test_markup_script_and_search_index(self) -> None:
        for name in ("chars", "lines"):
            for suffix in ("", "-label", "-hint"):
                self.assertIn(f'id="settings-paste-{name}{suffix}"', INDEX_HTML)
            self.assertIn(f'"settings-paste-{name}"', SEARCH_JS)
            self.assertIn(f'paste_as_file_{name}: number("settings-paste-{name}", "paste_as_file_{name}")', APP_JS)
            self.assertIn(f'numberRow("settings-paste-{name}"', APP_JS)
        self.assertIn('"group:general-pasting"', SEARCH_JS)
        self.assertIn('data-group="general-pasting"', INDEX_HTML)
        self.assertIn('"auto_fold_steps", "paste_as_file_chars", "paste_as_file_lines"', APP_JS)
        self.assertIn('"paste_as_file_chars", "paste_as_file_lines",\n', APP_JS)  # nullable: null follows the default

    def test_texts_are_translated(self) -> None:
        table = messages("es")
        for text in ("Pasting", "Attach long pasted text above (characters)", "Attach long pasted text above (lines)", "lines", "off"):
            self.assertTrue(table.get(text), text)
        for label in ("settings-paste-chars-hint", "settings-paste-lines-hint"):
            self.assertIn(label, APP_JS)
        # every English text of the new rows has a translation
        for line in APP_JS.splitlines():
            if line.strip().startswith('["settings-paste-') or line.strip().startswith('["settings-group-pasting"'):
                text = line.split('", "', 1)[1].rsplit('"]', 1)[0]
                self.assertTrue(table.get(text), text)


if __name__ == "__main__":
    unittest.main()
