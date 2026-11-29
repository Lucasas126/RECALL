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
        self.assertIn('"disposable_retention_days", "approval_mode"]', JS)

    def test_each_mode_has_an_icon_on_the_button_and_in_the_menu(self) -> None:
        for name in ("lock", "shield", "brain", "warning"):
            self.assertRegex(JS, rf"\n  {name}: \"<svg class=")
        self.assertIn('id="approval-mode-icon"', HTML)
        self.assertIn('$("approval-mode-icon").innerHTML = approvalModeIcon(', JS)
        self.assertIn('className: "approval-mode-icon"', JS)
        self.assertIn('.approval-mode-item[data-mode="unrestricted"] .approval-mode-icon { color: var(--danger); }', CSS)
        self.assertIn('toggle.setAttribute("aria-label"', JS)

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


if __name__ == "__main__":
    unittest.main()
