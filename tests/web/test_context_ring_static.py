"""The context ring under the composer: markup, styles and translations."""
import re
import unittest
from pathlib import Path

from src.utils.i18n import messages

STATIC = Path(__file__).resolve().parents[2] / "src" / "web" / "static"
HTML = (STATIC / "index.html").read_text(encoding="utf-8")
CSS = (STATIC / "style.css").read_text(encoding="utf-8")
JS = (STATIC / "app.js").read_text(encoding="utf-8")


class ContextRingStaticTests(unittest.TestCase):
    def test_markup_sits_in_the_strip_under_the_composer_before_the_usage_button(self) -> None:
        for element_id in ("context-usage", "context-usage-toggle", "context-usage-body", "context-ring-arc"):
            self.assertEqual(len(re.findall(rf'\bid="{element_id}"', HTML)), 1, element_id)
        strip = HTML[HTML.index('id="under-composer"'):]
        self.assertLess(strip.index('id="context-usage"'), strip.index('id="claude-usage"'))
        self.assertIn('aria-expanded="false" aria-controls="context-usage-body"', HTML)

    def test_popover_uses_the_usage_popover_look(self) -> None:
        body = re.search(r"#context-usage-body \{([^}]*)\}", CSS).group(1)
        usage = re.search(r"#claude-usage-body \{([^}]*)\}", CSS).group(1)
        for part in ("border: 1px solid var(--line-strong)", "border-radius: 8px", "background: var(--raised)", "z-index: 30"):
            self.assertIn(part, body)
            self.assertIn(part, usage)

    def test_touch_area_matches_the_other_buttons_and_motion_can_be_reduced(self) -> None:
        self.assertRegex(CSS, r"@media \(pointer: coarse\) \{ #context-usage-toggle \{[^}]*margin: -6px 0;")
        self.assertRegex(CSS, r"prefers-reduced-motion: reduce\) \{ \.context-ring-arc \{ transition: none; \}")
        self.assertIn('.context-ring[data-level="warn"]', CSS)
        self.assertIn('.context-ring[data-level="crit"]', CSS)

    def test_label_sits_inside_the_toggle_with_level_colors_and_tabular_numbers(self) -> None:
        toggle = HTML[HTML.index('id="context-usage-toggle"'):HTML.index('id="context-usage-body"')]
        self.assertIn('id="context-usage-label"', toggle)
        label = re.search(r"\.context-usage-label \{([^}]*)\}", CSS).group(1)
        self.assertIn("tabular-nums", label)
        self.assertIn('.context-usage-label[data-level="warn"]', CSS)
        self.assertIn('.context-usage-label[data-level="crit"]', CSS)
        self.assertIn("function contextLabel(", JS)

    def test_history_and_stream_feed_the_ring(self) -> None:
        self.assertIn('event === "usage_data"', JS)
        self.assertIn("m.usage_data", JS)
        self.assertIn("function renderContextRing()", JS)

    def test_strings_are_translated(self) -> None:
        spanish = messages("es")
        for text in ("Context window", "Breakdown", "Last turn", "Latency", "First token", "Cache read", "Context size is unknown for this model"):
            self.assertIn(text, spanish, text)
            self.assertIn(f'tr("{text}")', JS, text)


if __name__ == "__main__":
    unittest.main()
