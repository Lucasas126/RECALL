"""Auto-fold of reasoning and tool steps: the preference is wired in markup, script, defaults and translations."""

from __future__ import annotations

import re
import unittest
from pathlib import Path

from src.utils.i18n import messages

STATIC = Path(__file__).resolve().parents[2] / "src" / "web" / "static"
APP_JS = (STATIC / "app.js").read_text(encoding="utf-8")
INDEX_HTML = (STATIC / "index.html").read_text(encoding="utf-8")
STYLE_CSS = (STATIC / "style.css").read_text(encoding="utf-8")
CHAT_PY = (Path(__file__).resolve().parents[2] / "src" / "service" / "chat.py").read_text(encoding="utf-8")


class AutoFoldStaticTests(unittest.TestCase):
    def test_markup_has_the_checkbox_label_and_hint_once(self) -> None:
        for dom_id in ("settings-auto-fold", "settings-auto-fold-label", "settings-auto-fold-hint"):
            self.assertEqual(len(re.findall(rf'\bid="{dom_id}"', INDEX_HTML)), 1, dom_id)

    def test_script_wires_the_preference_like_the_avatar_one(self) -> None:
        self.assertIn('"show_agent_avatar", "auto_fold_steps"', APP_JS)
        self.assertIn('auto_fold_steps: saved.auto_fold_steps === true', APP_JS)
        self.assertIn('auto_fold_steps: $("settings-auto-fold").checked', APP_JS)
        self.assertIn('$("settings-auto-fold").checked = state.preferences.auto_fold_steps === true', APP_JS)
        self.assertIn('checkboxRow("settings-auto-fold", () => prefDefault("auto_fold_steps"))', APP_JS)
        self.assertIn('"auto_fold_steps": False', CHAT_PY)

    def test_steps_go_into_a_group_while_streaming_when_on(self) -> None:
        self.assertRegex(APP_JS, r'auto_fold_steps === true && node\.matches\(STEP_SELECTOR\)[\s\S]{0,400}newStepGroup\(\)')
        self.assertIn(":scope > details.steps-group > details.action", APP_JS)  # placeApproval sees grouped steps
        self.assertIn(":scope > details.steps-group > details.thinking", APP_JS)

    def test_done_closes_only_when_on_and_at_the_bottom(self) -> None:
        self.assertRegex(APP_JS, r'const fold = !request\.errored && isCurrent\(request\) && stuckToBottom;[\s\S]{0,300}if \(fold\) reply\.foldSteps')
        self.assertIn("!state.foldLast.fold", APP_JS)  # the redraw reopens a reply left open

    def test_history_is_folded_when_on(self) -> None:
        self.assertIn('state.preferences?.auto_fold_steps === true) foldReplySteps(view.el, { history: true })', APP_JS)

    def test_label_hint_and_summary_are_translated_and_styled(self) -> None:
        table = messages("es")
        for text in (
            "Auto-fold reasoning and tool steps",
            "Reasoning and tool steps are grouped in one collapsible block. When a reply finishes and you are at the bottom of the chat, it folds; chats you reopen show it folded. While you read higher up it stays open.",
            "Reasoning and tools · {count} step", "Reasoning and tools · {count} steps",
        ):
            self.assertTrue(table.get(text), text)
        self.assertIn("settings-auto-fold-hint", APP_JS)
        self.assertIn("details.steps-group > summary", STYLE_CSS)


if __name__ == "__main__":
    unittest.main()
