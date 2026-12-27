"""The Appearance block of the settings (accent and the two backgrounds) has Spanish text for every label, note and tooltip."""

from __future__ import annotations

import re
import unittest
from pathlib import Path

from src.utils.i18n import _SPANISH

_STATIC = Path(__file__).parent.parent.parent / "src" / "web" / "static"
_HTML = (_STATIC / "index.html").read_text(encoding="utf-8")
_JS = (_STATIC / "appearance.js").read_text(encoding="utf-8")
_APP = (_STATIC / "app.js").read_text(encoding="utf-8")


def _block() -> str:
    start = _HTML.index('<div class="appearance"')
    return _HTML[start:_HTML.index('id="settings-avatar"', start)]


class AppearanceTranslationTests(unittest.TestCase):
    def _texts(self) -> set[str]:
        block = _block()
        found = set(re.findall(r"<(?:h3|legend)[^>]*>([^<]+)<", block))
        found |= {t.strip() for t in re.findall(r'<p class="model-note">([^<]+)<', block)}
        found |= set(re.findall(r'<button[^>]*class="icon-btn"[^>]*>([^<]+)<', block))
        found |= set(re.findall(r'<span>([^<]+)</span>', block))
        found |= set(re.findall(r'(?:aria-label|title)="([^"]+)"', block))
        found |= set(re.findall(r'name: "([^"]+)"', _JS))
        found |= set(re.findall(r'\bt\("([^"]+)"\)', _JS))
        return found

    def test_the_block_has_texts(self) -> None:
        self.assertGreater(len(self._texts()), 30)

    def test_every_text_has_a_spanish_translation(self) -> None:
        missing = sorted(text for text in self._texts() if text not in _SPANISH)
        self.assertEqual(missing, [])

    def test_the_page_translates_the_block(self) -> None:
        self.assertIn("function translateAppearance", _APP)
        self.assertIn("translateAppearance();", _APP)


if __name__ == "__main__":
    unittest.main()
