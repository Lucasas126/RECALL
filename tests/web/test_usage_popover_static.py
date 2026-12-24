"""The Claude plan usage sits under the composer next to the debug usage and opens as a floating panel."""
import re
import unittest
from pathlib import Path

STATIC = Path(__file__).resolve().parents[2] / "src" / "web" / "static"
HTML = (STATIC / "index.html").read_text(encoding="utf-8")
CSS = (STATIC / "style.css").read_text(encoding="utf-8")
JS = (STATIC / "app.js").read_text(encoding="utf-8")


class UsagePopoverTests(unittest.TestCase):
    def test_dots_sit_in_the_row_under_the_composer_beside_the_approval_mode(self) -> None:
        row = re.search(r'<div id="under-composer">(.*?)\n      </div>\n      </div>', HTML, re.S).group(1)
        self.assertLess(row.index('id="approval-mode"'), row.index('id="claude-usage"'))
        self.assertNotIn('id="usage"', HTML)
        self.assertIn('id="claude-usage-toggle"', row)
        self.assertIn('id="claude-usage-body"', row)
        self.assertLess(HTML.index('id="composer-row"'), HTML.index('id="under-composer"'))

    def test_panel_floats_above_the_dots_without_pushing_the_chat(self) -> None:
        self.assertRegex(CSS, r"#claude-usage-body \{ position: absolute; [^}]*bottom: calc\(100% \+ 6px\)")
        self.assertIn("#claude-usage-body[hidden] { display: none; }", CSS)

    def test_panel_closes_on_outside_click_escape_and_second_click(self) -> None:
        self.assertIn('addEventListener("pointerdown"', JS)
        self.assertIn('event.key === "Escape"', JS)
        self.assertIn('const open = $("claude-usage-body").hidden;', JS)
        self.assertIn("setClaudeUsageOpen(open);", JS)

    def test_dots_button_keeps_one_line_height_on_touch_screens(self) -> None:
        # the touch rule gives every button min-height 44px; the dots must opt out and keep their tap area with borders
        self.assertRegex(CSS, r"#claude-usage-toggle \{ display: flex; min-height: 21px; min-width: 0;")
        self.assertRegex(CSS, r"@media \(pointer: coarse\) \{ #claude-usage-toggle \{ min-height: 0;[^}]*margin: -6px 0;")

    def test_old_folded_state_is_gone(self) -> None:
        self.assertNotIn("usage-chevron", CSS + HTML)
        self.assertNotIn('localStorage.setItem("claude-usage-open"', JS)

    def test_two_subscriptions_are_told_apart_by_colour_and_tag(self) -> None:
        self.assertIn("usage-dot-group", JS)
        self.assertIn("usage-badge", JS)
        self.assertIn('.usage-provider[data-provider="chatgpt_subscription"]', CSS)
        self.assertIn("border-left: 3px solid var(--prov", CSS)

    def test_context_panel_stays_on_screen_on_narrow_screens(self) -> None:
        block = CSS[CSS.rindex("@media (max-width: 800px) {\n  #under-composer { position: relative; }"):]
        self.assertIn("#context-usage { position: static; }", block)
        self.assertIn("#context-usage-body { left: 0; right: auto; }", block)


    def test_many_profiles_use_a_drop_down(self) -> None:
        self.assertIn("if (config.profiles.length > 2) {", JS)
        self.assertIn("activateModelProfile(select.value)", JS)

    def test_one_profile_has_no_switch_and_no_off_action(self) -> None:
        self.assertIn("if (config.profiles.length < 2) return;", JS)
        self.assertNotIn("deactivate", JS)
        self.assertNotIn("Profiles off", JS + HTML)
        self.assertNotIn("No active profile", JS + HTML)


if __name__ == "__main__":
    unittest.main()
