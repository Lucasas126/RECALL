"""The platform models panel: its elements exist, it starts hidden and its texts are translated."""

from __future__ import annotations

import re
import unittest
from pathlib import Path

from src.utils.i18n import _SPANISH

STATIC = Path(__file__).resolve().parents[2] / "src" / "web" / "static"
HTML = (STATIC / "index.html").read_text(encoding="utf-8")
SCRIPT = (STATIC / "app.js").read_text(encoding="utf-8")


class PlatformModelsStaticTests(unittest.TestCase):
    def test_every_element_id_exists(self) -> None:
        for element in set(re.findall(r'\$\("(platform-[a-z]+|settings-tab-platform)"\)', SCRIPT)):
            self.assertIn(f'id="{element}"', HTML, element)

    def test_tab_and_panel_start_hidden(self) -> None:
        self.assertIn('id="settings-tab-platform" type="button" data-section="platform" aria-pressed="false" hidden', HTML)
        self.assertRegex(HTML, r'<section id="platform-admin"[^>]*hidden>')

    def test_the_panel_is_separate_from_the_personal_profiles(self) -> None:
        models = HTML.split('<section id="settings-section-models"', 1)[1].split('<section id="settings-section-chats"', 1)[0]
        self.assertNotIn("platform-", models)

    def test_the_panel_only_reads(self) -> None:
        panel = re.search(r"function loadPlatformModels[\s\S]*?\n\}\n", SCRIPT).group(0)
        self.assertIn('api("/api/admin/platform-models")', panel)
        self.assertNotIn("method:", panel)

    def test_texts_are_translated(self) -> None:
        for text in ("Platform models", "Platform secret", "Key variable", "Billed to", "Chat naming", "Telegram orchestrator"):
            self.assertIn(text, _SPANISH, text)
        for element in re.findall(r'\["(platform-[a-z]+|settings-tab-platform-text)", "', SCRIPT):
            self.assertIn(f'["{element}"', SCRIPT)


if __name__ == "__main__":
    unittest.main()
