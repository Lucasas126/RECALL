"""ChartSpec to SVG through Vega-Lite; the only module that builds Vega-Lite for the dashboard."""
from __future__ import annotations

import copy
import hashlib
import json
import math
import textwrap
from datetime import datetime
from collections import OrderedDict
from typing import Callable

from src.observability.charts import validate_chart
from src.utils.charts_render import render_vegalite_svg
from src.utils.charts_theme import get_theme, themed_spec

# Logical size close to the card width on a phone, so the SVG is shown near 1:1 and its text stays readable.
WIDTH = 420
HEIGHT = 320
LABEL_SIZE = 13
TITLE_SIZE = 15
CACHE_SIZE = 128  # Network and Tokens draw 13 charts each: 2 themes x 2 sections = 52 for one window, so 64 is lost as soon as the range changes. About 14 KB per SVG, under 2 MB
FONT = "Inter"  # the app UI font, bundled as TTF in utils/chart_fonts (vl-convert cannot read WOFF2)
_MARK = {"line": "line", "stacked_area": "area", "stacked_bar": "bar", "bar": "bar"}
_AXIS_FORMAT = {"percent": ".0f", "tokens": "~s", "bytes": "~s", "count": "~s", "ms": "~s", "rate": ",.2~f", "ratio": ",.2~f"}
MARKER_COLOR = "#E76F51"
SUBTITLE_CHARS = 56  # characters of subtitle that fit the chart width at LABEL_SIZE
SUBTITLE_LINES = 2
TICK_TARGET = 4  # date labels on a time axis, few enough not to collide on a phone
POINTS_MAX = 40  # lines show a dot per point only below this many points; denser lines are plain


_BYTE_UNITS = ((1 << 30, "GB"), (1 << 20, "MB"), (1 << 10, "KB"))  # binary steps, the same as format_number and the KPI cards


def _byte_scale(spec: dict) -> tuple[int, str]:
    """Divisor and unit name of a byte axis: the largest drawn value (stack total when stacked) picks KB, MB or GB."""
    if spec["y"]["unit"] != "bytes" or spec["y"].get("stack") == "normalized":
        return 1, ""
    if spec["kind"] in ("stacked_area", "stacked_bar") and spec["y"].get("stack", "none") != "none":
        totals: dict = {}
        for s in spec["series"]:
            for x, y in s["points"]:
                totals[x] = totals.get(x, 0) + (y or 0)
        top = max(totals.values(), default=0)
    else:
        top = max((abs(y) for s in spec["series"] for _, y in s["points"] if y is not None), default=0)
    for limit, name in _BYTE_UNITS:
        if top >= limit:
            return limit, name
    return 1, "B"


def _rows(spec: dict) -> list[dict]:
    divisor, _ = _byte_scale(spec)
    return [
        {"x": x, "y": y if y is None or divisor == 1 else y / divisor, "series": s["label"]}
        for s in spec["series"] for x, y in s["points"]
    ]


def _y_axis(spec: dict) -> dict:
    stack = spec["y"].get("stack", "none")
    unit = spec["y"]["unit"]
    title = spec["y"].get("label") or unit
    if stack == "normalized":
        return {"title": f"{title} (%)", "format": ".0%"}
    name = _byte_scale(spec)[1]
    if name:
        return {"title": name, "format": ",.2~f"}
    axis = {"title": title, "format": _AXIS_FORMAT[unit]}
    if unit == "count":
        # counts are whole numbers: no tick between two integers (SI would draw "500m"); thousands and up keep the SI suffix
        axis["tickMinStep"] = 1
        axis["labelExpr"] = "abs(datum.value) < 1000 ? format(datum.value, ',d') : format(datum.value, '~s')"
    elif axis["format"] == "~s":
        axis["labelExpr"] = "datum.value == 0 ? '0' : format(datum.value, '~s')"  # SI format would draw "0k" at zero
    return axis


def _tick_interval(spec: dict):
    """A tick setting that gives about TICK_TARGET labels: a whole-day step over days, plain tick count under two days."""
    times = [datetime.fromisoformat(x).timestamp() for s in spec["series"] for x, _ in s["points"]]
    span_days = ((max(times) - min(times)) / 86400) if times else 0
    if span_days <= 2:
        return TICK_TARGET
    if span_days <= 180:
        return {"interval": "day", "step": math.ceil(span_days / TICK_TARGET)}
    return {"interval": "month", "step": math.ceil(span_days / 30 / TICK_TARGET)}


def _wrap_subtitle(text: str) -> list[str]:
    """The subtitle as at most SUBTITLE_LINES lines that fit the chart width (the last line ends with an ellipsis if cut)."""
    lines = textwrap.wrap(text, SUBTITLE_CHARS) or [text]
    if len(lines) > SUBTITLE_LINES:
        lines = lines[:SUBTITLE_LINES]
        lines[-1] = lines[-1][: SUBTITLE_CHARS - 1].rstrip() + "\u2026"
    return lines


def _x_axis(spec: dict, time: bool) -> dict:
    axis = {"title": spec["x"].get("label"), "labelAngle": 0 if time else -35, "labelOverlap": True}
    if time and spec["x"].get("relative"):
        # points sit at (epoch + offset from the window end): the axis counts days or hours back from that end
        unit, step = (86400000, "day") if spec["x"]["relative"] == "day" else (3600000, "h")
        axis.update({"labelExpr": f"datum.value == 0 ? 'end' : format(datum.value / {unit}, '.0f') + '{step[0] if step == 'h' else 'd'}'",
                     "tickCount": 7, "labelFlush": True})
    elif time:
        tick = _tick_interval(spec)
        axis.update({"format": "%b %d", "tickCount": tick, "labelFlush": True})
    return axis


def _unique_markers(markers: list[dict]) -> list[dict]:
    """One marker per (moment, label): the same deployment never draws its rule and label twice."""
    seen: set[tuple[str, str]] = set()
    out = []
    for m in sorted(markers, key=lambda m: m["at"]):
        key = (m["at"], m["label"])
        if key not in seen:
            seen.add(key)
            out.append(m)
    return out


def _empty_vl(spec: dict) -> dict:
    """An empty chart: a 'Not available' heading, then the reason wrapped to at most SUBTITLE_LINES lines."""
    centre = {"x": {"value": {"expr": "width / 2"}}}
    return {
        "width": WIDTH, "height": 120, "data": {"values": [{"t": "Not available", "why": _wrap_subtitle(spec["empty_reason"])}]},
        "layer": [
            {"mark": {"type": "text", "fontSize": LABEL_SIZE, "fontWeight": 600, "dy": -16}, "encoding": {**centre, "y": {"value": 52}, "text": {"field": "t"}}},
            {"mark": {"type": "text", "fontSize": LABEL_SIZE, "baseline": "top", "lineHeight": LABEL_SIZE + 4}, "encoding": {**centre, "y": {"value": 62}, "text": {"field": "why"}}},
        ],
        "title": spec["title"],
    }


def to_vegalite(spec: dict) -> dict:
    """The Vega-Lite spec (no theme) that draws a validated, non-kpi ChartSpec."""
    validate_chart(spec)
    if spec["kind"] == "kpi":
        raise ValueError("kpi charts are shown as cards and have no drawing")
    if not spec["series"]:
        return _empty_vl(spec)
    time = spec["x"]["type"] == "time"
    x_enc = {"field": "x", "type": "temporal" if time else "nominal", "axis": _x_axis(spec, time)}
    if not time:  # categories keep the order the backend sent (a histogram is ordered by value, not alphabetically)
        x_enc["sort"] = list(dict.fromkeys(p[0] for s in spec["series"] for p in s["points"]))
    if time and spec["x"].get("relative"):
        x_enc["scale"] = {"type": "utc"}
    stack = spec["y"].get("stack", "none")
    y_enc = {"field": "y", "type": "quantitative", "axis": _y_axis(spec)}
    if spec["kind"] in ("stacked_area", "stacked_bar") and stack != "none":
        y_enc["stack"] = "normalize" if stack == "normalized" else "zero"
    elif spec["kind"] in ("stacked_area", "stacked_bar"):
        y_enc["stack"] = "zero"
    else:
        y_enc["stack"] = None
    longest = max((len(s["label"]) for s in spec["series"]), default=0)
    # a long qualified label ("Provider · model") gets a column of its own and is never cut: the whole text is the point
    legend = {"title": None, "orient": "bottom", "columns": 1 if longest > 24 else 2, "symbolSize": 90, "padding": 6}
    if longest > 24:
        legend["labelLimit"] = 0
    color = {"field": "series", "type": "nominal", "legend": legend,
             "sort": [s["label"] for s in spec["series"]], "scale": {"domain": [s["label"] for s in spec["series"]]}}
    mark_type = _MARK[spec["kind"]]
    mark = {"type": mark_type, "tooltip": False}
    if mark_type == "line" and max((len(s["points"]) for s in spec["series"]), default=0) < POINTS_MAX:
        mark["point"] = {"size": 30}
    elif mark_type == "area":
        mark["opacity"] = 0.85
    layers: list[dict] = [{"mark": mark, "encoding": {"x": x_enc, "y": y_enc, "color": color}}]
    bands = spec.get("bands") or []
    palette = ("#7c9cd6", "#ff6b9d")
    for i, band in enumerate(bands):
        data = [{"start": band["start"], "end": band["end"], "label": band["label"]}]
        layers.insert(0, {
            "data": {"values": data}, "mark": {"type": "rect", "opacity": 0.07, "color": palette[i % 2]},
            "encoding": {"x": {"field": "start", "type": "temporal"}, "x2": {"field": "end"}},
        })
        layers.append({
            "data": {"values": data},
            "mark": {"type": "text", "align": "left", "baseline": "bottom", "dx": 4, "dy": -4, "fontSize": LABEL_SIZE - 1, "opacity": 0.8, "color": palette[i % 2]},
            "encoding": {"x": {"field": "start", "type": "temporal"}, "y": {"value": {"expr": "height"}}, "text": {"field": "label"}},
        })
    markers = _unique_markers(spec.get("markers") or [])
    if markers and time:
        # a thin rule and a small dot on the top edge; no text, so nothing overlaps. The browser attaches the tooltip to the dots
        # (their aria-label is `marker <at>`); filled circle = release, diamond = rollback, hollow circle = restart.
        data = [{"at": m["at"], "kind": m["kind"], "tag": f"marker {m['at']}"} for m in markers]
        layers.append({
            "data": {"values": data},
            "mark": {"type": "rule", "strokeWidth": 1, "opacity": 0.45},
            "encoding": {"x": {"field": "at", "type": "temporal"}, "color": {"value": MARKER_COLOR}},
        })
        for kinds, shape, filled in ((("release", "config", "note", "reset"), "circle", True), (("rollback",), "diamond", True), (("restart",), "circle", False)):
            rows = [d for d in data if d["kind"] in kinds]
            if rows:
                layers.append({
                    "data": {"values": rows},
                    "mark": {"type": "point", "shape": shape, "filled": filled, "size": 70, "strokeWidth": 1.8, "opacity": 1, "tooltip": False},
                    "encoding": {"x": {"field": "at", "type": "temporal"}, "y": {"value": 6}, "color": {"value": MARKER_COLOR},
                                 "description": {"field": "tag"}},
                })
    title = {"text": spec["title"], "fontSize": TITLE_SIZE}
    if spec.get("subtitle"):
        title["subtitle"] = _wrap_subtitle(spec["subtitle"])
    return {
        "$schema": "https://vega.github.io/schema/vega-lite/v5.json",
        # fixed outer size: every card gets the same SVG box whatever the subtitle or legend rows, so the
        # dashboard grid scales all charts alike (the plot area gives up the room instead)
        "width": WIDTH, "height": HEIGHT, "autosize": {"type": "fit", "contains": "padding"},
        "padding": {"left": 2, "right": 10, "top": 6, "bottom": 4},
        "title": title, "data": {"values": _rows(spec)}, "layer": layers,
    }


# The app's own colours (style.css tokens) so a chart sits in the dashboard like the cards around it; the bundled
# chart themes (cream background) stay for chart images sent to chats.
_DASHBOARD_THEMES = {
    "dark": {"text": "#ededed", "muted": "#a8a8a8", "grid": "#252b32",
             "palette": ["#5fd0e0", "#ff6b9d", "#e9c46a", "#6fbf8e", "#b79cff", "#e97b32"]},
    "light": {"text": "#161616", "muted": "#4a4a45", "grid": "#dcdcd6",
              "palette": ["#3b5ba5", "#b0205e", "#a8761a", "#277340", "#5b3fc4", "#a84e12"]},
}


def dashboard_theme(name: str) -> dict:
    """The bundled chart theme named `name` with the dashboard's app-matched colours on top."""
    base = get_theme(name)
    key = (name or "").strip().lower() or "dark"
    return {**base, **_DASHBOARD_THEMES[key], "background": "transparent"}


_cache: "OrderedDict[tuple[str, str], str]" = OrderedDict()


def render_svg(spec: dict, theme: str = "") -> str:
    """SVG text of a ChartSpec in the theme (cached by spec hash and theme)."""
    palette = dashboard_theme(theme)
    digest = hashlib.sha256(json.dumps(spec, sort_keys=True, default=str).encode()).hexdigest()
    key = (digest, theme or "")
    if key in _cache:
        _cache.move_to_end(key)
        return _cache[key]
    final = themed_spec(to_vegalite(copy.deepcopy(spec)), palette)
    config = final["config"]
    config["background"] = "transparent"  # transparent: the card behind it shows the app theme
    config["font"] = FONT
    config["axis"].update({"labelPadding": 3, "titlePadding": 4, "labelFont": FONT, "titleFont": FONT, "labelFontSize": LABEL_SIZE, "titleFontSize": LABEL_SIZE, "labelColor": palette["muted"], "titleColor": palette["muted"]})
    config["text"] = {**config.get("text", {}), "color": palette["muted"]}  # empty-chart text: the same muted grey as the axis labels
    config["legend"].update({"labelFont": FONT, "titleFont": FONT, "labelFontSize": LABEL_SIZE, "labelLimit": 180})
    config["title"].update({"anchor": "middle", "fontWeight": 600, "subtitleFontWeight": 400, "font": FONT, "subtitleFont": FONT, "fontSize": TITLE_SIZE, "subtitleFontSize": LABEL_SIZE, "subtitleColor": palette["muted"]})
    svg = render_vegalite_svg(final)
    _cache[key] = svg
    while len(_cache) > CACHE_SIZE:
        _cache.popitem(last=False)
    return svg


RENDERERS: dict[str, Callable[[dict, str], str]] = {"vegalite_svg": render_svg}
DEFAULT_RENDERER = "vegalite_svg"


def render(spec: dict, theme: str = "", renderer: str = DEFAULT_RENDERER) -> str:
    if renderer not in RENDERERS:
        raise ValueError(f"unknown renderer {renderer!r}: use one of {', '.join(RENDERERS)}")
    return RENDERERS[renderer](spec, theme)
