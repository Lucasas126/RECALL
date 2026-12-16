"""A folded approval card keeps room around its one-line row and off the text above it."""
import re
import unittest
from pathlib import Path

CSS = (Path(__file__).resolve().parents[2] / "src" / "web" / "static" / "style.css").read_text(encoding="utf-8")


class ApprovalCardSpacingTests(unittest.TestCase):
    def test_folded_card_has_vertical_padding(self) -> None:
        rule = re.search(r"^\.approval-card\.collapsed \{([^}]*)\}", CSS, re.M)
        self.assertIsNotNone(rule)
        self.assertIn("padding: 6px 10px", rule.group(1))

    def test_top_margin_is_the_same_folded_or_open(self) -> None:
        # a card must not move when toggled: no margin-top on the collapsed rule, one shared base margin
        rule = re.search(r"^\.approval-card\.collapsed \{([^}]*)\}", CSS, re.M)
        self.assertNotIn("margin-top", rule.group(1))
        self.assertNotRegex(rule.group(1), r"margin:\s*\d+px \d+px \d+px")
        self.assertIn(".approval-card { margin: 5px 0 10px;", CSS)
        self.assertIn(".approval-card + .approval-card { margin-top: 0; }", CSS)

    def test_font_sizes(self) -> None:
        # approval cards use the shared step size; tool steps keep the original --s-1; user-chosen output/command sizes
        self.assertIn("--step-size: .875rem;", CSS)
        card = next(l for l in CSS.splitlines() if l.startswith(".approval-card {"))
        self.assertIn("var(--step-size)", card)
        for selector in ("details.action {", "details.steps-group {"):
            line = next(l for l in CSS.splitlines() if l.startswith(selector))
            self.assertIn("var(--s-1)", line, selector)
        self.assertRegex(CSS, r"details\.action pre \{[^}]*font: 400 \.78125rem/1\.6")
        self.assertRegex(CSS, r"\.approval-command \{[^}]*font: 12px/1\.4")


if __name__ == "__main__":
    unittest.main()
