"""The turn rail script is shipped, cached by the service worker, loaded before app.js, and its column stays reserved in CSS."""

from __future__ import annotations

import re
import unittest
from pathlib import Path

_STATIC = Path(__file__).parent.parent.parent / "src" / "web" / "static"
_SW = (_STATIC.parent / "sw.js").read_text(encoding="utf-8")
_INDEX = (_STATIC / "index.html").read_text(encoding="utf-8")
_CSS = (_STATIC / "style.css").read_text(encoding="utf-8")
_APP = (_STATIC / "app.js").read_text(encoding="utf-8")


class TurnRailStaticTests(unittest.TestCase):
    def test_script_exists_and_loads_before_app(self) -> None:
        self.assertTrue((_STATIC / "turnrail.js").is_file())
        self.assertLess(_INDEX.index("/static/turnrail.js"), _INDEX.index("/static/app.js"))

    def test_service_worker_caches_it(self) -> None:
        shell = re.search(r"const SHELL = \[(.*?)\];", _SW, re.S).group(1)
        self.assertIn('"/static/turnrail.js"', shell)

    def test_text_never_sits_under_the_rail(self) -> None:
        self.assertRegex(_CSS, r"#messages-wrap\.has-rail > #messages \{[^}]*padding-right:")
        rail = re.search(r"\.turn-rail \{([^}]*)\}", _CSS).group(1)
        self.assertIn("width: 16px", rail)

    def test_touch_hold_shadow_keeps_the_hitbox(self) -> None:
        held = re.search(r"\.turn-rail\.held \{([^}]*)\}", _CSS).group(1)
        self.assertIn("inset", held)
        for forbidden in ("width", "height", "padding", "margin", "right", "top", "bottom"):
            self.assertNotRegex(held, rf"(^|[\s;]){forbidden}\s*:")

    def test_mouse_hover_is_fainter_than_press_and_click_jumps_once(self) -> None:
        self.assertRegex(_CSS, r"@media \(hover: hover\) and \(pointer: fine\) \{ \.turn-rail:hover \{ box-shadow: inset")
        js = (_STATIC / "turnrail.js").read_text(encoding="utf-8")
        click = re.search(r'nav\.addEventListener\("click", \(event\) => \{(.*?)\n    \}\);', js, re.S).group(1)
        self.assertIn("event.detail !== 0", click)   # only a keyboard click jumps from the click event

    def test_touch_has_no_scrub_on_down_and_cleans_up(self) -> None:
        js = (_STATIC / "turnrail.js").read_text(encoding="utf-8")
        for event in ("pointercancel", "lostpointercapture", "pointerup"):
            self.assertIn(f'"{event}"', js)
        down = re.search(r'"pointerdown", \(event\) => \{(.*?)\n    \}\);', js, re.S).group(1)
        self.assertNotIn("goTo(", down)

    def test_labels_are_translated(self) -> None:
        from src.utils.i18n import _SPANISH

        for text in ("Chat turns", "Turn {n} of {total}: {text}"):
            self.assertIn(text, _APP)
            self.assertIn(text, _SPANISH)


if __name__ == "__main__":
    unittest.main()
