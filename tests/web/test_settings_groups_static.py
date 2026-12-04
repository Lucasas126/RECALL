from __future__ import annotations

import re
import unittest
from pathlib import Path

STATIC = Path(__file__).resolve().parents[2] / "src" / "web" / "static"
HTML = (STATIC / "index.html").read_text(encoding="utf-8")
JS = (STATIC / "app.js").read_text(encoding="utf-8")
CSS = (STATIC / "style.css").read_text(encoding="utf-8")

SECTIONS = ("settings-section-general", "settings-section-models", "settings-section-chats", "settings-section-telegram", "connections", "providers-section", "users-admin")


def section(section_id: str) -> str:
    start = HTML.index(f'id="{section_id}"')
    return HTML[start:HTML.index("</section>", start)]


class SettingsGroupsMarkupTests(unittest.TestCase):
    def test_every_section_has_groups(self) -> None:
        for section_id in SECTIONS:
            with self.subTest(section=section_id):
                text = section(section_id)
                self.assertRegex(text, r'<details[^>]*class="[^"]*settings-group[^"]*"[^>]*data-group="[a-z-]+"')
                self.assertIn('class="settings-group-title"', text)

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

    def test_every_tab_has_a_collapse_bar_with_translated_labels(self) -> None:
        for name, section_id in (("general", "settings-section-general"), ("chats", "settings-section-chats"), ("telegram", "settings-section-telegram"),
                                 ("connections", "connections"), ("models", "settings-section-models"), ("providers", "providers-section"), ("users", "users-admin")):
            with self.subTest(tab=name):
                text = HTML[HTML.index(f'id="{section_id}"'):]
                suffix = "" if name == "chats" else f"-{name}"
                for action in ("collapse", "expand"):
                    self.assertEqual(HTML.count(f'id="settings-groups-{action}{suffix}"'), 1)
                    self.assertIn(f'["settings-groups-{action}{suffix}", ', JS)
                self.assertIn(f'id="settings-groups-collapse{suffix}"', text)

    def test_models_groups_keep_the_profile_ids(self) -> None:
        models = HTML[HTML.index('id="settings-section-models"'):HTML.index('id="settings-section-chats"')]
        for key in ("models-profiles", "models-platform"):
            self.assertIn(f'data-group="{key}"', models)
        for element_id in ("settings-stt-language", "settings-profiles", "settings-profiles-editor", "settings-profiles-title", "platform-list", "platform-title"):
            self.assertEqual(HTML.count(f'id="{element_id}"'), 1, element_id)

    def test_state_is_remembered_per_device(self) -> None:
        self.assertIn('"recall.settingsGroups"', JS)
        self.assertIn("toggle", JS)
        self.assertIn("/* Settings groups */", CSS)


if __name__ == "__main__":
    unittest.main()
