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

    def test_halo_is_a_separate_noninteractive_glow_and_the_rail_keeps_its_box(self) -> None:
        halo = re.search(r"\.turn-halo \{([^}]*)\}", _CSS).group(1)
        self.assertIn("pointer-events: none", halo)
        self.assertIn("width: 30px", halo)
        self.assertIn("overflow: hidden", halo)   # clips the glow at the pane edges; the glow itself is never clamped
        self.assertRegex(halo, r"top: 0; bottom: 0")
        glow = re.search(r"\.turn-halo > i \{([^}]*)\}", _CSS).group(1)
        self.assertIn("radial-gradient(ellipse 100% 50% at right center", glow)
        self.assertIn("height: 244px", glow)
        self.assertRegex(_CSS, r'\.turn-halo\[data-state="hover"\] \{ opacity: \.\d+')
        self.assertRegex(_CSS, r'\.turn-halo\[data-state="held"\] \{ opacity: 1')
        for rule in re.findall(r"\.turn-rail(?:\.held|:hover)[^{]*\{([^}]*)\}", _CSS):
            self.assertNotIn("box-shadow", rule)
            self.assertNotRegex(rule, r"(^|[\s;])(width|height|padding|margin|right|top|bottom)\s*:")

    def test_halo_follows_the_pointer_to_both_edges_without_clamping(self) -> None:
        js = (_STATIC / "turnrail.js").read_text(encoding="utf-8")
        move = re.search(r"function moveHalo\(y\) \{(.*?)\n    \}", js, re.S).group(1)
        self.assertIn("y - wrapRect.top - glow.offsetHeight / 2", move)
        self.assertNotIn("Math.max", move)
        self.assertNotIn("Math.min", move)

    def test_halo_is_cleared_on_release_leave_and_cancel(self) -> None:
        js = (_STATIC / "turnrail.js").read_text(encoding="utf-8")
        end = re.search(r"const endHold = \(\) => \{(.*?)\};", js).group(1)
        self.assertIn('setHalo(hovering ? "hover" : "off")', end)
        leave = re.search(r'"pointerleave", \(event\) => \{(.*?)\n    \}\);', js, re.S).group(1)
        self.assertIn('setHalo("off")', leave)
        self.assertNotIn("goTo(", re.search(r'"pointerdown", \(event\) => \{(.*?)\n    \}\);', js, re.S).group(1))

    def test_mouse_hover_click_jumps_once(self) -> None:
        js = (_STATIC / "turnrail.js").read_text(encoding="utf-8")
        click = re.search(r'nav\.addEventListener\("click", \(event\) => \{(.*?)\n    \}\);', js, re.S).group(1)
        self.assertIn("event.detail !== 0", click)   # only a keyboard click jumps from the click event

    def test_touch_has_no_scrub_on_down_and_cleans_up(self) -> None:
        js = (_STATIC / "turnrail.js").read_text(encoding="utf-8")
        for event in ("pointercancel", "lostpointercapture", "pointerup"):
            self.assertIn(f'"{event}"', js)
        down = re.search(r'"pointerdown", \(event\) => \{(.*?)\n    \}\);', js, re.S).group(1)
        self.assertNotIn("goTo(", down)

    def test_card_text_does_not_read_the_whole_bubble(self) -> None:
        js = (_STATIC / "turnrail.js").read_text(encoding="utf-8")
        self.assertNotIn("bubbles[turn].textContent", js)
        self.assertNotIn("].from].textContent", js)
        self.assertIn("media: (bubble) =>", _APP)

    def test_labels_are_translated(self) -> None:
        from src.utils.i18n import _SPANISH

        for text in ("Chat turns", "Turn {n} of {total}: {text}"):
            self.assertIn(text, _APP)
            self.assertIn(text, _SPANISH)


if __name__ == "__main__":
    unittest.main()
