"""ChartSpec to SVG through Vega-Lite; the only module that builds Vega-Lite for the dashboard."""
from __future__ import annotations

import copy
import hashlib
import json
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
CACHE_SIZE = 64
FONT = "Inter"  # the app UI font, bundled as TTF in utils/chart_fonts (vl-convert cannot read WOFF2)
_MARK = {"line": "line", "stacked_area": "area", "stacked_bar": "bar", "bar": "bar"}
_AXIS_FORMAT = {"percent": ".0f", "tokens": "~s", "bytes": "~s", "count": "~s", "ms": "~s", "rate": ",.2~f"}
POINTS_MAX = 40  # lines show a dot per point only below this many points; denser lines are plain


def _rows(spec: dict) -> list[dict]:
    return [
        {"x": x, "y": y, "series": s["label"]}
        for s in spec["series"] for x, y in s["points"]
    ]


def _y_axis(spec: dict) -> dict:
    stack = spec["y"].get("stack", "none")
    unit = spec["y"]["unit"]
    title = spec["y"].get("label") or unit
    if stack == "normalized":
        return {"title": f"{title} (%)", "format": ".0%"}
    return {"title": title, "format": _AXIS_FORMAT[unit]}


def _x_axis(spec: dict, time: bool) -> dict:
    axis = {"title": spec["x"].get("label"), "labelAngle": 0 if time else -35, "labelOverlap": True}
    if time:
        axis.update({"format": "%b %d", "tickCount": 4, "labelFlush": True})
    return axis


def _flip_labels(markers: list[dict], spec: dict) -> set[str]:
    """Marker `at` values in the last quarter of the x range: their label goes left of the rule so it is not cut."""
    xs = [datetime.fromisoformat(x) for s in spec["series"] for x, _ in s["points"]]
    if not xs:
        return set()
    lo, hi = min(xs), max(xs)
    span = (hi - lo).total_seconds()
    if span <= 0:
        return set()
    return {m["at"] for m in markers if (datetime.fromisoformat(m["at"]) - lo).total_seconds() / span > 0.75}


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
    return {
        "width": WIDTH, "height": 120, "data": {"values": [{"t": spec["empty_reason"]}]},
        "mark": {"type": "text", "fontSize": LABEL_SIZE, "opacity": 0.8}, "encoding": {"text": {"field": "t"}},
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
    stack = spec["y"].get("stack", "none")
    y_enc = {"field": "y", "type": "quantitative", "axis": _y_axis(spec)}
    if spec["kind"] in ("stacked_area", "stacked_bar") and stack != "none":
        y_enc["stack"] = "normalize" if stack == "normalized" else "zero"
    elif spec["kind"] in ("stacked_area", "stacked_bar"):
        y_enc["stack"] = "zero"
    else:
        y_enc["stack"] = None
    color = {"field": "series", "type": "nominal", "legend": {"title": None, "orient": "bottom", "columns": 2, "symbolSize": 90, "padding": 6},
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
        flip = _flip_labels(markers, spec)
        # labels alternate between two rows so neighbouring markers never print over each other
        data = [{"at": m["at"], "label": m["label"], "kind": m["kind"], "side": "right" if m["at"] in flip else "left", "row": i % 2}
                for i, m in enumerate(markers)]
        rule_enc = {"x": {"field": "at", "type": "temporal"}, "strokeDash": {"field": "kind", "type": "nominal", "legend": None}}
        layers.append({
            "data": {"values": data},
            "mark": {"type": "rule", "strokeWidth": 1.5, "opacity": 0.8},
            "encoding": {**rule_enc, "color": {"value": "#E76F51"}},
        })
        for side, align, dx in (("left", "left", 3), ("right", "right", -3)):
            for row in (0, 1):
                rows = [d for d in data if d["side"] == side and d["row"] == row]
                if rows:
                    layers.append({
                        "data": {"values": rows},
                        "mark": {"type": "text", "align": align, "baseline": "top", "dx": dx, "dy": 2 + row * (LABEL_SIZE + 2), "fontSize": LABEL_SIZE - 1, "angle": 0},
                        "encoding": {"x": {"field": "at", "type": "temporal"}, "y": {"value": 0}, "text": {"field": "label"},
                                     "color": {"value": "#E76F51"}},
                    })
    title = {"text": spec["title"], "fontSize": TITLE_SIZE}
    if spec.get("subtitle"):
        title["subtitle"] = spec["subtitle"]
    return {
        "$schema": "https://vega.github.io/schema/vega-lite/v5.json",
        # fixed outer size: every card gets the same SVG box whatever the subtitle or legend rows, so the
        # dashboard grid scales all charts alike (the plot area gives up the room instead)
        "width": WIDTH, "height": HEIGHT, "autosize": {"type": "fit", "contains": "padding"},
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
    config["axis"].update({"labelFont": FONT, "titleFont": FONT, "labelFontSize": LABEL_SIZE, "titleFontSize": LABEL_SIZE, "labelColor": palette["muted"], "titleColor": palette["muted"]})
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
