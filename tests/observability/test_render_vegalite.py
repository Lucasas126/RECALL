import re
import unittest

from src.observability.charts import empty_chart, make_chart, validate_chart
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
    def test_svg_has_series_labels_and_a_marker_dot(self):
        svg = render_svg(spec(), "dark")
        self.assertTrue(svg.lstrip().startswith("<svg"))
        for text in ("Alpha chat", "Beta tools", "Tokens per day"):
            self.assertIn(text, svg)
        self.assertIn("marker 2026-03-03T00:00:00", svg)

    def test_count_axis_has_whole_number_ticks_only(self):
        days = [f"2026-03-0{d}T00:00:00" for d in range(1, 4)]
        for top in (1, 2, 40, 12000):
            with self.subTest(top=top):
                chart = make_chart("c", "Errors", "line", "time", "count",
                                   [{"key": "a", "label": "Timeout", "points": [[days[0], 0], [days[1], top], [days[2], 0]]}], bucket="day")
                svg = render_svg(chart, "dark")
                ticks = [t for t in re.findall(r'text-anchor="end"[^>]*>([^<]*)</text>', svg)]
                self.assertTrue(ticks)
                for tick in ticks:
                    self.assertNotRegex(tick, r"\d(m|µ|\.\d)", tick)
                self.assertFalse(any(t.endswith("m") for t in ticks), ticks)

    def test_ms_and_bytes_axes_keep_their_units(self):
        days = [f"2026-03-0{d}T00:00:00" for d in range(1, 4)]
        ms = make_chart("m", "Latency", "line", "time", "ms", [{"key": "a", "label": "p50", "points": [[days[0], 120], [days[1], 3500]]}], bucket="day")
        self.assertIn("~s", str(to_vegalite(ms)["layer"][0]["encoding"]["y"]["axis"]))
        raw = make_chart("b", "Size", "line", "time", "bytes", [{"key": "a", "label": "s", "points": [[days[0], 2048], [days[1], 4096]]}], bucket="day")
        self.assertEqual(to_vegalite(raw)["layer"][0]["encoding"]["y"]["axis"]["title"], "KB")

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

    def test_empty_chart_text_follows_the_theme_and_wraps(self):
        reason = "the search step is not timed: only the query model call is recorded and nothing else is measured for it yet, so no figure can be drawn here at all"
        for theme, muted in (("dark", "#a8a8a8"), ("light", "#4a4a45")):
            svg = render_svg(empty_chart("e", "Memory", reason), theme)
            texts = re.findall(r'<text[^>]*role="graphics-symbol"[^>]*fill="([^"]+)"[^>]*>(.*?)</text>', svg)
            body = [t for t in texts if "Not available" in t[1] or "<tspan" in t[1]]
            self.assertEqual({c for c, _ in body}, {muted})
            self.assertIn("Not available", body[0][1])
            lines = re.findall(r"<tspan[^>]*>([^<]*)</tspan>", body[1][1])
            self.assertEqual(len(lines), 2)
            self.assertTrue(lines[1].endswith("\u2026"))
            self.assertTrue(all(len(line) <= 56 for line in lines))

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

    def test_title_centred_and_semibold(self):
        vl = to_vegalite(spec())
        self.assertEqual(vl["title"]["text"], "Tokens per day")
        final_cfg = None
        import src.observability.render_vegalite as rv
        seen = {}
        orig = rv.render_vegalite_svg
        rv.render_vegalite_svg = lambda f: seen.setdefault("f", f) and "<svg/>"
        try:
            rv.render_svg(spec(kind="line"), "light")
        finally:
            rv.render_vegalite_svg = orig
        final_cfg = seen["f"]["config"]["title"]
        self.assertEqual(final_cfg["anchor"], "middle")
        self.assertEqual(final_cfg["fontWeight"], 600)

    def test_markers_are_dots_without_text_and_keep_their_moment_in_the_label(self):
        days = [f"2026-03-{d:02d}T00:00:00" for d in range(1, 11)]
        kinds = ("release", "rollback", "restart")
        chart = make_chart(
            "t", "T", "line", "time", "count",
            [{"key": "a", "label": "A", "points": [[d, i] for i, d in enumerate(days)]}],
            markers=[{"at": days[i + 1], "label": f"Event {i}", "kind": k, "info": {"version": "1.0.0"}} for i, k in enumerate(kinds)],
            bucket="day",
        )
        layers = to_vegalite(chart)["layer"]
        self.assertFalse([l for l in layers if l["mark"]["type"] == "text"])
        points = [l for l in layers if l["mark"]["type"] == "point"]
        self.assertEqual(sorted((l["mark"]["shape"], l["mark"]["filled"]) for l in points),
                         [("circle", False), ("circle", True), ("diamond", True)])
        svg = render_svg(chart, "dark")
        self.assertEqual(len(re.findall(r'aria-label="marker 2026-03-0[234]T00:00:00"', svg)), 3)
        self.assertNotIn("Event 0", svg)


class PolishTests(unittest.TestCase):
    def line(self, n, markers, **extra):
        pts = [[f"2026-03-{1 + i // 24:02d}T{i % 24:02d}:00:00", i % 5] for i in range(n)]
        return make_chart("p", "P", "line", "time", extra.pop("unit", "count"), [{"key": "a", "label": "A", "points": pts}], markers=markers, **extra)

    def test_dense_lines_have_no_dots_and_sparse_ones_do(self):
        self.assertNotIn("point", to_vegalite(self.line(120, []))["layer"][0]["mark"])
        self.assertIn("point", to_vegalite(self.line(10, []))["layer"][0]["mark"])

    def test_duplicate_markers_draw_one_dot_each(self):
        m = {"at": "2026-03-02T00:00:00", "label": "Deploy 1.1.0 bbbbbbb", "kind": "release"}
        dots = [l["data"]["values"] for l in to_vegalite(self.line(60, [m, dict(m), dict(m)]))["layer"] if l["mark"]["type"] == "point"]
        self.assertEqual(sum(len(v) for v in dots), 1)

    def test_rate_axis_is_a_plain_decimal(self):
        axis = to_vegalite(self.line(10, [], unit="rate", y_label="req/min"))["layer"][0]["encoding"]["y"]["axis"]
        self.assertEqual((axis["title"], axis["format"]), ("req/min", ",.2~f"))

    def test_byte_axis_uses_the_unit_of_the_kpi_cards(self):
        pts = [["2026-03-01T00:00:00", 5 * 1024], ["2026-03-02T00:00:00", 20 * 1024]]
        spec = make_chart("b", "B", "line", "time", "bytes", [{"key": "a", "label": "A", "points": pts}])
        vl = to_vegalite(spec)
        self.assertEqual((vl["layer"][0]["encoding"]["y"]["axis"]["title"], [r["y"] for r in vl["data"]["values"]]), ("KB", [5, 20]))
        big = make_chart("b", "B", "line", "time", "bytes", [{"key": "a", "label": "A", "points": [["2026-03-01T00:00:00", 3 * 2**20]]}])
        self.assertEqual(to_vegalite(big)["layer"][0]["encoding"]["y"]["axis"]["title"], "MB")
        small = make_chart("b", "B", "line", "time", "bytes", [{"key": "a", "label": "A", "points": [["2026-03-01T00:00:00", 90]]}])
        self.assertEqual(to_vegalite(small)["layer"][0]["encoding"]["y"]["axis"]["title"], "B")

    def test_bands_are_validated_and_drawn(self):
        band = {"start": "2026-03-01T00:00:00", "end": "2026-03-01T12:00:00", "label": "A"}
        spec = self.line(30, [], bands=[band])
        marks = [l["mark"]["type"] for l in to_vegalite(spec)["layer"]]
        self.assertIn("rect", marks)
        with self.assertRaises(ValueError):
            validate_chart({**spec, "bands": [{"start": "x", "end": "y", "label": "A"}]})

    def test_relative_axis_counts_back_from_the_end(self):
        spec = self.line(10, [], x_relative="day")
        axis = to_vegalite(spec)["layer"][0]["encoding"]["x"]["axis"]
        self.assertIn("labelExpr", axis)
        with self.assertRaises(ValueError):
            validate_chart({**spec, "x": {"type": "time", "relative": "week"}})


class AxisAndSubtitleTests(unittest.TestCase):
    def spec(self, unit="tokens", days=14, subtitle=None):
        from datetime import datetime, timedelta
        start = datetime(2026, 12, 1)
        points = [[(start + timedelta(days=i)).isoformat(), 1000 * i] for i in range(days)]
        return make_chart("c", "T", "line", "time", unit, [{"key": "a", "label": "A", "points": points}], subtitle=subtitle)

    def test_long_subtitle_wraps_to_two_lines_that_fit(self):
        from src.observability.render_vegalite import SUBTITLE_CHARS, SUBTITLE_LINES, to_vegalite
        text = "Input plus output; 1162 calls without usage not counted; showing the latest 500 points and more words " * 2
        lines = to_vegalite(self.spec(subtitle=text))["title"]["subtitle"]
        self.assertLessEqual(len(lines), SUBTITLE_LINES)
        self.assertTrue(all(len(line) <= SUBTITLE_CHARS for line in lines))
        self.assertTrue(lines[-1].endswith("\u2026"))
        short = to_vegalite(self.spec(subtitle="Median"))["title"]["subtitle"]
        self.assertEqual(short, ["Median"])

    def test_time_axis_has_a_bounded_tick_step(self):
        from src.observability.render_vegalite import TICK_TARGET, to_vegalite
        self.assertEqual(to_vegalite(self.spec(days=2))["layer"][0]["encoding"]["x"]["axis"]["tickCount"], TICK_TARGET)
        for days in (5, 14, 60):
            tick = to_vegalite(self.spec(days=days))["layer"][0]["encoding"]["x"]["axis"]["tickCount"]
            self.assertEqual(tick["interval"], "day")
            self.assertLessEqual(days / tick["step"], TICK_TARGET + 1)

    def test_si_axes_draw_zero_as_plain_zero(self):
        from src.observability.render_vegalite import to_vegalite
        axis = to_vegalite(self.spec("tokens"))["layer"][0]["encoding"]["y"]["axis"]
        self.assertIn("datum.value == 0 ? '0'", axis["labelExpr"])
        self.assertNotIn("labelExpr", to_vegalite(self.spec("rate"))["layer"][0]["encoding"]["y"]["axis"])

    def test_it_still_renders(self):
        from src.observability.render_vegalite import render
        svg = render(self.spec(subtitle="x " * 60), "dark")
        self.assertIn("<svg", svg)


class CategoryOrderTests(unittest.TestCase):
    def test_category_axis_keeps_the_order_sent_not_alphabetical(self):


        pts = [["<50%", 1], ["50-80%", 2], ["80-95%", 3], ["95-99%", 4], ["99-100%", 5]]
        spec = make_chart("h", "Histogram", "bar", "category", "count", [{"key": "n", "label": "Calls", "points": pts}])
        vl = to_vegalite(spec)
        enc = vl["layer"][0]["encoding"] if "layer" in vl else vl["encoding"]
        self.assertEqual(enc["x"]["sort"], [p[0] for p in pts])

    def test_long_qualified_labels_get_an_uncut_legend(self):


        label = "ChatGPT \u00b7 gpt-5.4-codex-long-model-id"
        spec = make_chart("l", "Lines", "line", "time", "percent", [{"key": "k", "label": label, "points": [["2026-12-01T00:00:00+00:00", 1]]}])
        vl = to_vegalite(spec)
        enc = (vl["layer"][0] if "layer" in vl else vl)["encoding"]
        self.assertEqual(enc["color"]["legend"]["labelLimit"], 0)
        self.assertEqual(enc["color"]["legend"]["columns"], 1)
