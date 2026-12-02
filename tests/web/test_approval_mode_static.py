"""The approval-mode selector under the composer and the default-mode setting: markup, wiring and translations."""
import re
import unittest
from pathlib import Path

from src.utils.i18n import messages

STATIC = Path(__file__).resolve().parents[2] / "src" / "web" / "static"
HTML = (STATIC / "index.html").read_text(encoding="utf-8")
CSS = (STATIC / "style.css").read_text(encoding="utf-8")
JS = (STATIC / "app.js").read_text(encoding="utf-8")


class ApprovalModeStaticTests(unittest.TestCase):
    def test_selector_replaces_the_usage_disclosure_and_keeps_the_claude_usage(self) -> None:
        self.assertNotIn('id="usage"', HTML)
        self.assertNotIn('$("usage")', JS)
        for element_id in ("approval-mode", "approval-mode-toggle", "approval-mode-menu", "claude-usage"):
            self.assertEqual(len(re.findall(rf'\bid="{element_id}"', HTML)), 1, element_id)

    def test_usage_reports_are_still_recorded(self) -> None:
        self.assertIn("state.usages.set(", JS)
        self.assertIn("function showUsage(report)", JS)

    def test_selector_calls_the_chat_endpoint_and_is_disabled_without_a_chat(self) -> None:
        self.assertIn("/approval-mode`", JS)
        self.assertIn("toggle.disabled = !mode || approvalModeBusy", JS)
        self.assertIn("state.approvalMode = models.approval_mode", JS)

    def test_default_setting_is_a_preference_with_four_options(self) -> None:
        select = re.search(r'<select id="settings-approval-mode">(.*?)</select>', HTML, re.S).group(1)
        self.assertEqual(re.findall(r'<option value="(\w+)"', select), ["manual", "normal", "smart", "unrestricted"])
        self.assertIn('"disposable_retention_days", "approval_mode", "approval_timeout_minutes", "approval_review_prompt"]', JS)

    def test_each_mode_has_an_icon_on_the_button_and_in_the_menu(self) -> None:
        for name in ("lock", "shield", "brain", "warning"):
            self.assertRegex(JS, rf"\n  {name}: \"<svg class=")
        self.assertIn('id="approval-mode-icon"', HTML)
        self.assertIn('$("approval-mode-icon").innerHTML = approvalModeIcon(', JS)
        self.assertIn('className: "approval-mode-icon"', JS)
        self.assertIn('.approval-mode-item[data-mode="unrestricted"] .approval-mode-icon { color: var(--danger); }', CSS)
        self.assertIn('toggle.setAttribute("aria-label"', JS)

    def test_icon_and_text_are_centred_on_the_same_line(self) -> None:
        # measured in the browser lab: the icon sat 0.8px (button) and 0.3px (rows) below the text centre before this rule
        self.assertRegex(CSS, r"\.approval-mode-icon \{[^}]*display: inline-flex;[^}]*align-items: center;[^}]*line-height: 0;")
        self.assertRegex(CSS, r"\.approval-mode-icon \.icon \{ display: block;")
        self.assertIn("#approval-mode-label { display: block; line-height: 1; }", CSS)
        self.assertRegex(CSS, r"\.approval-mode-item \{[^}]*align-items: center;")

    def test_menu_tags_the_default_mode(self) -> None:
        self.assertIn('mode?.default === item.id', JS)
        self.assertIn('className: "approval-mode-tag", textContent: tr("Default")', JS)
        self.assertIn("Default", messages("es"))

    def test_texts_are_translated(self) -> None:
        catalog = messages("es")
        for text in re.findall(r'\{ id: "\w+", label: "([^"]+)", hint: "([^"]+)" \}', JS):
            for item in text:
                self.assertIn(item, catalog, item)
        for text in (
            "Enable Unrestricted mode?", "Enable", "Approval mode", "Approval mode for new chats",
            "Denied by your rules - asking because this chat is Unrestricted",
            "This chat follows your default mode.", "Set for this chat only.", "Chat setting",
        ):
            self.assertIn(text, catalog, text)

    def test_reviewer_instructions_field_is_wired_and_translated(self) -> None:
        area = re.search(r'<textarea id="settings-reviewer-prompt"[^>]*>', HTML).group(0)
        self.assertIn('maxlength="4000"', area)
        self.assertEqual(len(re.findall(r'id="settings-reviewer-prompt-count"', HTML)), 1)
        self.assertIn('registerRow("settings-reviewer-prompt"', JS)
        self.assertIn('approval_review_prompt: $("settings-reviewer-prompt").value.trim()', JS)
        catalog = messages("es")
        for text in ("Reviewer instructions", "{count} / {max} characters", "the built-in guidance"):
            self.assertIn(text, catalog, text)
        hint = re.search(r'\["settings-reviewer-prompt-hint", "([^"]+)"\]', JS).group(1)
        self.assertIn(hint, catalog)

    def test_touch_tap_area_and_menu_height_are_bounded(self) -> None:
        css = CSS
        coarse = re.search(r"@media \(pointer: coarse\) \{ #approval-mode-toggle \{([^}]*)\}", css).group(1)
        # the same measures as the usage button: 3px padding + 6px transparent border, pulled back by the margin
        self.assertIn("border-top: 6px solid transparent", coarse)
        self.assertIn("margin: -6px 0", coarse)
        self.assertIn("min-height: 0", coarse)
        self.assertIn("background-clip: padding-box", coarse)
        menu = re.search(r"#approval-mode-menu \{([^}]*)\}", css).group(1)
        self.assertIn("max-height: calc(100dvh - 140px)", menu)
        self.assertIn("overflow-y: auto", menu)


if __name__ == "__main__":
    unittest.main()
