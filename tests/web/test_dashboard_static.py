"""The dashboard tab: markup, wiring, admin-only visibility and translations exist."""

from __future__ import annotations

import re
import unittest
from pathlib import Path

from src.utils.i18n import messages

STATIC = Path(__file__).resolve().parents[2] / "src" / "web" / "static"
APP_JS = (STATIC / "app.js").read_text(encoding="utf-8")
DASH_JS = (STATIC / "dashboard.js").read_text(encoding="utf-8")
INDEX_HTML = (STATIC / "index.html").read_text(encoding="utf-8")
STYLE_CSS = (STATIC / "style.css").read_text(encoding="utf-8")


class DashboardStaticTests(unittest.TestCase):
    def test_markup_ids_exist_once(self) -> None:
        for element_id in ("tab-dashboard", "dashboard-view", "dashboard-nav", "dashboard-user", "dashboard-range", "dashboard-body"):
            self.assertEqual(len(re.findall(rf'\bid="{element_id}"', INDEX_HTML)), 1, element_id)
        self.assertIn('/static/dashboard.js', INDEX_HTML)

    def test_tab_is_admin_only(self) -> None:
        self.assertIn('$("tab-dashboard").hidden = !isAdministrator(state.user)', APP_JS)
        self.assertIn('if (tab === "dashboard" && !isAdministrator(state.user)) tab = "chats"', APP_JS)
        self.assertRegex(INDEX_HTML, r'<button id="tab-dashboard"[^>]*\bhidden\b')

    def test_svg_is_sanitized_and_no_emoji(self) -> None:
        self.assertIn("sanitizeSvg", DASH_JS)
        self.assertIn("DOMPurify.sanitize", APP_JS[APP_JS.index("function dashboardView"):][:600])
        for text in (DASH_JS, INDEX_HTML[INDEX_HTML.index('id="dashboard-view"'):][:2500]):
            self.assertIsNone(re.search("[\U0001F300-\U0001FAFF\u2600-\u27BF]", text))

    def test_styles_cover_mobile(self) -> None:
        self.assertIn(".dash-card", STYLE_CSS)
        self.assertRegex(STYLE_CSS, r"@media \(max-width: 640px\) \{\s*#dashboard-view")

    def test_labels_are_translated(self) -> None:
        catalog = messages("es")
        labels = [label for _id, label in re.findall(r'\["([a-z-]+)", "([^"]+)"\]', DASH_JS[:400])]
        labels += [lab for lab in re.findall(r'\["[a-z-]+", "([^"]+)"\]', DASH_JS[:600])]
        for label in set(labels) | {"Dashboard", "Period", "All users", "Dashboard sections", "Loading…", "Refresh", "Performance", "Network"}:
            self.assertIn(label, catalog, label)

    def test_network_strings_are_translated_and_lazy(self) -> None:
        catalog = messages("es")
        for text in re.findall(r'\btr\("((?:[^"\\]|\\.)*)"', DASH_JS):
            self.assertIn(text, catalog, text)
        for label in re.findall(r'\["[a-z_0-9]+", "([^"]+)", "[a-z]+", (?:true|false|null)\]', DASH_JS):
            self.assertIn(label, catalog, label)
        for label in re.findall(r'\["[a-z]+:\d+", "([^"]+)"\]', DASH_JS):
            self.assertIn(label, catalog, label)
        self.assertIn("If-None-Match", APP_JS)  # conditional GET lives where fetch does
        self.assertEqual(DASH_JS.count("fetchNetwork("), 2)  # defined and called only from run(): nothing fetched before the tab opens

    def test_auto_refresh_selector_is_labelled_translated_and_fits_phones(self) -> None:
        self.assertEqual(len(re.findall(r'\bid="dashboard-auto"', INDEX_HTML)), 1)
        self.assertIn('id="dashboard-auto-label"', INDEX_HTML)
        catalog = messages("es")
        for text in ("Auto refresh", "Manual"):
            self.assertIn(text, catalog)
        self.assertIn('"dashboard-auto-label", "Auto refresh"', APP_JS)
        self.assertIn("pagehide", DASH_JS)
        self.assertIn("visibilitychange", DASH_JS)
        self.assertRegex(STYLE_CSS, r"\.dash-filters label \{ flex: 1 1 30%; min-width: 0; \}")

    def test_sections_live_in_the_sidebar(self) -> None:
        side = INDEX_HTML[INDEX_HTML.index('<aside id="sidebar">'):INDEX_HTML.index('<div class="sidebar-footer">')]
        self.assertIn('id="dashboard-nav"', side)
        self.assertIn("#dashboard-nav button", APP_JS)   # choosing a section closes the phone drawer
        self.assertIn("prefers-reduced-motion", STYLE_CSS[STYLE_CSS.index(".dash-spinner"):])
        self.assertIn('aria-busy', DASH_JS)
        self.assertEqual(DASH_JS.count("get(compareUrl(a, b))"), 1)  # only the compare mode asks for the comparison

    def test_switch_placeholders_and_resolved_dates(self) -> None:
        self.assertIn('busy(true, true)', DASH_JS)   # a section switch is busy while the placeholders show
        self.assertIn('el("div", "dash-skel-chart")', DASH_JS)   # not a .dash-card: the grid would strip its look
        self.assertRegex(STYLE_CSS, r"\.dash-skel-chart \{ min-height: 2\d\d")
        self.assertIn("prefers-reduced-motion: reduce) { .dash-spinner { animation: none; }", STYLE_CSS)
        self.assertIn("dash-net-span", DASH_JS)
        self.assertIn("net.spans = { a, b };", DASH_JS)   # the dates shown are the ones sent in the request

    def test_phone_friendly_markers_and_drawer(self) -> None:
        # the dashboard tab closes the sidebar drawer on a phone, or the charts stay hidden behind it
        self.assertIn('$("tab-dashboard").addEventListener("click", () => { showTab("dashboard"); setNav(false); });', APP_JS)
        # a marker has a pointer target well above 24px, touch does not open the tip through hover, Esc closes it
        self.assertIn("HIT_SIZE = 32", DASH_JS)
        self.assertIn('pointerType !== "touch"', DASH_JS)
        self.assertIn('event.key === "Escape"', DASH_JS)
        self.assertIn(".dash-marker-hit", STYLE_CSS)


if __name__ == "__main__":
    unittest.main()


class DashboardDomChainingTest(unittest.TestCase):
    def test_no_chaining_on_append_return_value(self):
        # Element.append returns undefined: chaining on it broke every chart card in the browser.
        source = (Path(__file__).resolve().parents[2] / "src/web/static/dashboard.js").read_text(encoding="utf-8")
        self.assertNotRegex(source, r"\.append\([^;]*\)\s*\.")
