import re
import unittest

from src.observability.charts import empty_chart, make_chart
from src.observability.render_vegalite import RENDERERS, render, render_svg, to_vegalite


def spec(kind="stacked_area", points_b=None):
    days = [f"2026-03-0{d}T00:00:00" for d in range(1, 6)]
    return make_chart(
        "t", "Tokens per day", kind, "time", "tokens",
        [
            {"key": "a", "label": "Alpha chat", "points": [[d, 100 * (i + 1)] for i, d in enumerate(days)]},
            {"key": "b", "label": "Beta tools", "points": points_b or [[d, 50] for d in days]},
        ],
        stack="absolute" if kind.startswith("stacked") else "none",
        markers=[{"at": days[2], "label": "Release 1.2", "kind": "release"}], bucket="day",
    )


class RenderVegaLiteTests(unittest.TestCase):
    def test_svg_has_series_and_marker_labels(self):
        svg = render_svg(spec(), "dark")
        self.assertTrue(svg.lstrip().startswith("<svg"))
        for text in ("Alpha chat", "Beta tools", "Release 1.2", "Tokens per day"):
            self.assertIn(text, svg)

    def test_themes_differ(self):
        self.assertNotEqual(render_svg(spec(), "dark"), render_svg(spec(), "light"))

    def test_none_points_become_gaps(self):
        days = [f"2026-03-0{d}T00:00:00" for d in range(1, 6)]
        sp = spec("line", [[d, None if d.endswith("3T00:00:00") else 5] for d in days])
        rows = to_vegalite(sp)["data"]["values"]
        self.assertEqual(sum(r["y"] is None for r in rows), 1)
        svg = render_svg(sp, "light")
        self.assertIn("Beta tools", svg)
        # the broken line has two sub-paths for the series
        paths = re.findall(r'<path[^>]* d="(M[^"]*)"', svg)
        self.assertTrue(any(p.count("M") >= 2 for p in paths))

    def test_normalized_stack_uses_percent_axis(self):
        sp = spec()
        sp["y"]["stack"] = "normalized"
        vl = to_vegalite(sp)
        self.assertEqual(vl["layer"][0]["encoding"]["y"]["stack"], "normalize")

    def test_empty_chart_shows_reason(self):
        self.assertIn("not available on this platform", render_svg(empty_chart("e", "RSS", "not available on this platform"), "dark"))

    def test_kpi_and_unknown_renderer_rejected(self):
        kpi = make_chart("k", "K", "kpi", "category", "count", [{"key": "k", "label": "K", "points": [["now", 3]]}])
        with self.assertRaises(ValueError):
            to_vegalite(kpi)
        with self.assertRaises(ValueError):
            render(spec(), "dark", renderer="nope")
        self.assertIn("vegalite_svg", RENDERERS)

    def test_cache_returns_same_object(self):
        self.assertIs(render_svg(spec(), "dark"), render_svg(spec(), "dark"))


if __name__ == "__main__":
    unittest.main()


class TypographyTests(unittest.TestCase):
    def test_font_is_inter_everywhere(self):
        svg = render_svg(spec(), "dark")
        families = set(re.findall(r'font-family="([^"]+)"', svg))
        self.assertTrue(families)
        for family in families:
            self.assertIn("Inter", family)
        self.assertNotIn("Open Sans", svg)

    def test_inter_ttf_is_bundled(self):
        from src.utils.charts_theme import FONT_DIR
        for name in ("Inter-Regular.ttf", "Inter-SemiBold.ttf", "LICENSE-OFL-Inter.txt"):
            self.assertTrue((FONT_DIR / name).is_file(), name)
