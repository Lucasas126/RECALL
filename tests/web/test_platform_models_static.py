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
        for element in set(re.findall(r'\$\("((?:platform-[a-z]+)|(?:models-(?:switch|pane)-[a-z]+))"\)', SCRIPT)):
            self.assertIn(f'id="{element}"', HTML, element)

    def test_the_separate_platform_tab_is_gone(self) -> None:
        self.assertNotIn("settings-tab-platform", HTML)
        self.assertNotIn("settings-tab-platform", SCRIPT)
        self.assertNotIn('data-section="platform"', HTML)

    def test_panel_is_inside_models_and_the_second_option_starts_hidden(self) -> None:
        models = HTML.split('<section id="settings-section-models"', 1)[1].split('<section id="settings-section-chats"', 1)[0]
        self.assertIn('<section id="platform-admin"', models)
        self.assertRegex(HTML, r'<section id="platform-admin"[^>]*hidden>')
        self.assertRegex(HTML, r'<button id="models-switch-platform"[^>]*hidden>')
        self.assertNotRegex(HTML, r'<button id="models-switch-profiles"[^>]*hidden')

    def test_the_profiles_pane_has_the_editor_and_the_voice_language(self) -> None:
        pane = HTML.split('id="models-pane-profiles"', 1)[1].split('id="platform-admin"', 1)[0]
        for element in ("settings-stt-language", "settings-profiles-editor", "settings-profiles-delete", "settings-profiles-active"):
            self.assertIn(f'id="{element}"', pane, element)
        for element in ("settings-llm", "settings-stt", "settings-defaults-title", "settings-llm-effective", "settings-stt-effective"):
            self.assertNotIn(f'id="{element}"', HTML, element)

    def test_the_panel_loads_and_saves_overrides(self) -> None:
        panel = re.search(r"function loadPlatformModels[\s\S]*?\n\}\n", SCRIPT).group(0)
        self.assertIn('api("/api/admin/platform-models"', panel)
        self.assertNotIn("method:", panel)
        save = re.search(r"async function savePlatformOverride[\s\S]*?\n\}\n", SCRIPT).group(0)
        self.assertIn('method: "PUT"', save)
        self.assertIn("overrides", save)

    def test_texts_are_translated(self) -> None:
        for text in ("Platform models", "Platform secret", "Key variable", "Billed to", "Chat naming", "Telegram orchestrator"):
            self.assertIn(text, _SPANISH, text)
        for text in ("Profiles", "Change", "Reset", "overridden"):
            self.assertIn(text, _SPANISH, text)
        for element in re.findall(r'\["(platform-[a-z]+|models-switch-[a-z]+)", "', SCRIPT):
            self.assertIn(f'["{element}"', SCRIPT)


if __name__ == "__main__":
    unittest.main()
