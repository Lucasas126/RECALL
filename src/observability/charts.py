"""Library-agnostic chart contract: plain JSON-serialisable dicts produced by the backend, validated here."""
from __future__ import annotations

import math
from datetime import datetime
from typing import Any, Final

KINDS: Final = ("line", "stacked_area", "stacked_bar", "bar", "kpi")
X_TYPES: Final = ("time", "category")
UNITS: Final = ("tokens", "count", "percent", "ms", "bytes", "rate", "ratio")  # rate: a per-minute (or per-second) rate shown as a plain decimal
STACKS: Final = ("none", "absolute", "normalized")
MARKER_KINDS: Final = ("release", "rollback", "restart", "config", "note", "reset")
BUCKETS: Final = ("hour", "day", "week")


def _fail(path: str, message: str) -> None:
    raise ValueError(f"chart spec {path}: {message}")


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _check_iso(value: Any, path: str) -> None:
    if not isinstance(value, str):
        _fail(path, "must be an ISO datetime string")
    try:
        datetime.fromisoformat(value)
    except ValueError:
        _fail(path, f"{value!r} is not an ISO datetime")


def _check_text(spec: dict, key: str, path: str, optional: bool = False) -> None:
    value = spec.get(key)
    if value is None and optional:
        return
    if not isinstance(value, str) or (not optional and not value):
        _fail(f"{path}.{key}", "must be a non-empty string" if not optional else "must be a string or null")


def validate_chart(spec: Any) -> dict:
    """Return `spec` when it follows the contract; raise ValueError naming the first problem."""
    if not isinstance(spec, dict):
        _fail("", "must be a dict")
    _check_text(spec, "id", "")
    _check_text(spec, "title", "")
    _check_text(spec, "subtitle", "", optional=True)
    if spec.get("kind") not in KINDS:
        _fail(".kind", f"must be one of {', '.join(KINDS)}")
    x, y = spec.get("x"), spec.get("y")
    if not isinstance(x, dict) or x.get("type") not in X_TYPES:
        _fail(".x.type", f"must be one of {', '.join(X_TYPES)}")
    _check_text(x, "label", ".x", optional=True)
    if x.get("relative") not in (None, "day", "hour"):
        _fail(".x.relative", "must be null, 'day' or 'hour'")
    if not isinstance(y, dict) or y.get("unit") not in UNITS:
        _fail(".y.unit", f"must be one of {', '.join(UNITS)}")
    _check_text(y, "label", ".y", optional=True)
    if y.get("stack", "none") not in STACKS:
        _fail(".y.stack", f"must be one of {', '.join(STACKS)}")
    if spec.get("bucket") not in (None, *BUCKETS):
        _fail(".bucket", f"must be null or one of {', '.join(BUCKETS)}")
    _check_text(spec, "empty_reason", "", optional=True)
    bands = spec.get("bands", [])
    if not isinstance(bands, list):
        _fail(".bands", "must be a list")
    for i, band in enumerate(bands):
        where = f".bands[{i}]"
        if not isinstance(band, dict):
            _fail(where, "must be a dict")
        _check_iso(band.get("start"), f"{where}.start")
        _check_iso(band.get("end"), f"{where}.end")
        _check_text(band, "label", where)
    series, markers = spec.get("series"), spec.get("markers", [])
    if not isinstance(series, list):
        _fail(".series", "must be a list")
    if not isinstance(markers, list):
        _fail(".markers", "must be a list")
    if not series and not spec.get("empty_reason"):
        _fail(".series", "is empty and 'empty_reason' is not set")
    keys: set[str] = set()
    for i, item in enumerate(series):
        where = f".series[{i}]"
        if not isinstance(item, dict):
            _fail(where, "must be a dict")
        _check_text(item, "key", where)
        _check_text(item, "label", where)
        if item["key"] in keys:
            _fail(f"{where}.key", f"duplicate series key {item['key']!r}")
        keys.add(item["key"])
        points = item.get("points")
        if not isinstance(points, list):
            _fail(f"{where}.points", "must be a list")
        for j, point in enumerate(points):
            at = f"{where}.points[{j}]"
            if not isinstance(point, (list, tuple)) or len(point) != 2:
                _fail(at, "must be [x, y]")
            if x["type"] == "time":
                _check_iso(point[0], f"{at}[0]")
            elif not isinstance(point[0], str):
                _fail(f"{at}[0]", "must be a string category")
            if point[1] is not None and not _is_number(point[1]):
                _fail(f"{at}[1]", "must be a finite number or null (unknown), never text")
    for i, marker in enumerate(markers):
        where = f".markers[{i}]"
        if not isinstance(marker, dict):
            _fail(where, "must be a dict")
        _check_iso(marker.get("at"), f"{where}.at")
        _check_text(marker, "label", where)
        if marker.get("kind") not in MARKER_KINDS:
            _fail(f"{where}.kind", f"must be one of {', '.join(MARKER_KINDS)}")
        if not isinstance(marker.get("info", {}), dict):
            _fail(f"{where}.info", "must be a dict of details shown in the marker tooltip")
    return spec


def make_chart(id: str, title: str, kind: str, x_type: str, unit: str, series: list[dict], *, subtitle: str | None = None,
               x_label: str | None = None, y_label: str | None = None, stack: str = "none", markers: list[dict] | None = None,
               bucket: str | None = None, empty_reason: str | None = None, bands: list[dict] | None = None,
               x_relative: str | None = None) -> dict:
    """Build and validate a ChartSpec."""
    return validate_chart({
        "id": id, "title": title, "subtitle": subtitle, "kind": kind,
        "x": {"type": x_type, "label": x_label, **({"relative": x_relative} if x_relative else {})},
        "y": {"unit": unit, "label": y_label, "stack": stack},
        "series": series, "markers": markers or [], "bucket": bucket, "empty_reason": empty_reason,
        **({"bands": bands} if bands else {}),
    })


def empty_chart(id: str, title: str, reason: str, *, kind: str = "line", unit: str = "count", x_type: str = "time") -> dict:
    return make_chart(id, title, kind, x_type, unit, [], empty_reason=reason)


def format_number(value: float | int | None, unit: str = "count") -> str:
    """Human text for a value: tokens as k / M, percent with %, bytes in KB / MB / GB, ms as ms or s; None is an en dash."""
    if value is None:
        return "\u2013"
    if unit == "percent":
        return f"{value:.1f}%"
    if unit == "bytes":
        for limit, suffix in ((1 << 30, "GB"), (1 << 20, "MB"), (1 << 10, "KB")):
            if abs(value) >= limit:
                return f"{value / limit:.1f} {suffix}"
        return f"{value:.0f} B"
    if unit == "usd":
        return f"${value:.2f}" if abs(value) >= 1 else f"${value:.4f}"
    if unit == "ratio":
        return f"{value:.2f}"
    if unit == "rate":
        return f"{value:.2f}".rstrip("0").rstrip(".") if abs(value) < 100 else f"{value:.0f}"
    if unit == "ms":
        return f"{value / 1000:.1f} s" if abs(value) >= 1000 else f"{value:.0f} ms"
    for limit, suffix in ((1_000_000, "M"), (1_000, "k")):
        if abs(value) >= limit:
            return f"{value / limit:.1f}".rstrip("0").rstrip(".") + suffix
    return f"{value:.0f}" if float(value).is_integer() else f"{value:.1f}"
