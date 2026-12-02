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

    def test_done_folds_only_when_on_and_at_the_bottom(self) -> None:
        self.assertIn("foldReplySteps([...container.querySelectorAll", APP_JS)  # the re-render after the stream folds again
        self.assertRegex(APP_JS, r'auto_fold_steps === true && !request\.errored && isCurrent\(request\) && stuckToBottom\) \{[\s\S]{0,300}reply\.foldSteps')

    def test_label_hint_and_summary_are_translated_and_styled(self) -> None:
        table = messages("es")
        for text in (
            "Auto-fold reasoning and tool steps",
            "When a reply finishes and you are at the bottom of the chat, the reasoning and tool steps fold into one line, leaving only the reply text.",
            "Reasoning and tools · {count} step", "Reasoning and tools · {count} steps",
        ):
            self.assertTrue(table.get(text), text)
        self.assertIn("settings-auto-fold-hint", APP_JS)
        self.assertIn("details.steps-group > summary", STYLE_CSS)


if __name__ == "__main__":
    unittest.main()
