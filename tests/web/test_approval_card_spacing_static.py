"""A folded approval card keeps room around its one-line row and off the text above it."""
import re
import unittest
from pathlib import Path

CSS = (Path(__file__).resolve().parents[2] / "src" / "web" / "static" / "style.css").read_text(encoding="utf-8")


class ApprovalCardSpacingTests(unittest.TestCase):
    def test_folded_card_has_vertical_padding_and_top_margin(self) -> None:
        rule = re.search(r"^\.approval-card\.collapsed \{([^}]*)\}", CSS, re.M)
        self.assertIsNotNone(rule)
        self.assertIn("padding: 6px 10px", rule.group(1))
        self.assertIn("margin: 10px 0 3px", rule.group(1))

    def test_run_of_folded_cards_keeps_the_tight_gap(self) -> None:
        self.assertIn(".approval-card.collapsed + .approval-card.collapsed { margin-top: 0; }", CSS)


if __name__ == "__main__":
    unittest.main()
