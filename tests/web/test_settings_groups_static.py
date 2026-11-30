from __future__ import annotations

import re
import unittest
from pathlib import Path

STATIC = Path(__file__).resolve().parents[2] / "src" / "web" / "static"
HTML = (STATIC / "index.html").read_text(encoding="utf-8")
JS = (STATIC / "app.js").read_text(encoding="utf-8")
CSS = (STATIC / "style.css").read_text(encoding="utf-8")

SECTIONS = ("settings-section-general", "settings-section-chats", "settings-section-telegram", "connections", "providers-section", "users-admin")


def section(section_id: str) -> str:
    start = HTML.index(f'id="{section_id}"')
    return HTML[start:HTML.index("</section>", start)]


class SettingsGroupsMarkupTests(unittest.TestCase):
    def test_every_section_but_models_has_groups(self) -> None:
        for section_id in SECTIONS:
            with self.subTest(section=section_id):
                text = section(section_id)
                self.assertRegex(text, r'<details[^>]*class="[^"]*settings-group[^"]*"[^>]*data-group="[a-z-]+"')
                self.assertIn('class="settings-group-title"', text)
        self.assertNotIn("settings-group", section("settings-section-models"))

    def test_group_keys_are_unique(self) -> None:
        keys = re.findall(r'data-group="([^"]+)"', HTML)
        self.assertEqual(len(keys), len(set(keys)))

    def test_general_groups_hold_the_appearance_settings(self) -> None:
        general = section("settings-section-general")
        groups = re.split(r'<details class="settings-group"', general)[1:]
        by_key = {re.search(r'data-group="([^"]+)"', g).group(1): g for g in groups}
        for element_id in ("settings-thinking", "settings-agent-avatar", "settings-theme", "accent-panel", "settings-avatar"):
            self.assertIn(f'id="{element_id}"', by_key["general-appearance"])
        self.assertIn('id="settings-language"', by_key["general-language"])
        self.assertIn('id="settings-default-agent"', by_key["general-defaults"])

    def test_existing_ids_are_kept(self) -> None:
        for element_id in ("settings-reviewer-prompt", "settings-assoc-max", "settings-disposable-days", "settings-approval-mode",
                           "settings-orchestrator", "settings-core-agent", "connection-list", "user-add", "user-wizard", "users-list",
                           "openrouter-key", "claude-login", "chatgpt-login", "settings-save", "settings-note"):
            self.assertEqual(HTML.count(f'id="{element_id}"'), 1, element_id)

    def test_collapse_all_lives_in_sections_with_many_groups(self) -> None:
        self.assertIn("data-groups-action", section("settings-section-chats"))

    def test_state_is_remembered_per_device(self) -> None:
        self.assertIn('"recall.settingsGroups"', JS)
        self.assertIn("toggle", JS)
        self.assertIn("/* Settings groups */", CSS)


if __name__ == "__main__":
    unittest.main()
