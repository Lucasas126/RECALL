"""Shared by the dashboard sections: server-chosen buckets, nearest-rank helpers, deployment markers.

A point is one bucket of one deployment: two builds that share a bucket are never merged into one value.
"""
from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Final

MAX_POINTS: Final = 500
MIN_PERCENTILE_SAMPLES: Final = 5
_BUCKET_SIZES: Final = (60, 300, 900, 1800, 3600, 7200, 21600, 43200, 86400, 172800, 604800)
_TARGET_BUCKETS: Final = 400  # leaves room for the extra points of deployment splits under MAX_POINTS
_MAX_MARKERS: Final = 100
_MARKER_KINDS: Final = {"first": "release", "deploy": "release", "rollback": "rollback", "restart": "restart"}


def choose_bucket_seconds(span_s: float) -> int:
    """The smallest bucket size that keeps a window within the point budget (the largest size when none does)."""
    for size in _BUCKET_SIZES:
        if span_s / size <= _TARGET_BUCKETS:
            return size
    return _BUCKET_SIZES[-1]


def bucket_name(size: int) -> str | None:
    """The chart `bucket` word for a bucket size (None under an hour)."""
    return None if size < 3600 else "hour" if size < 86400 else "day" if size < 604800 else "week"


def cut_span(start: datetime, end: datetime) -> tuple[float, float]:
    """A window cut to the minute, so a repeated request inside it returns the same bytes (the ETag can match)."""
    lo, hi = (math.floor(t.timestamp() / 60) * 60 for t in (start, end))
    return lo, max(hi, lo + 60)


def iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, timezone.utc).isoformat()


def rank(count: int, pct: int) -> int:
    """1-based nearest rank of a percentile among `count` sorted values."""
    return (count * pct + 99) // 100


def ratio(num: float, den: float, scale: float = 1.0) -> float | None:
    return None if not den else num * scale / den


def deployment_markers(conn, start: float, end: float) -> list[dict]:
    """One marker per deployment event (the roles that start together are merged and listed in `info.roles`)."""
    rows = conn.execute(
        "SELECT r.started_at, r.kind, d.version, d.build, r.role FROM runs r JOIN deployments d ON d.id = r.deployment_id"
        " WHERE r.started_at >= ? AND r.started_at < ? ORDER BY r.started_at", (start, end),
    ).fetchall()
    merged: dict[tuple, dict] = {}
    for at, kind, version, build, role in rows:
        if kind not in _MARKER_KINDS:
            continue
        key = (kind, version, build, int(at // 300))
        if key in merged:
            if role not in merged[key]["info"]["roles"]:
                merged[key]["info"]["roles"].append(role)
            continue
        word = {"restart": "Restart", "rollback": "Rollback"}.get(kind, "Deploy")
        merged[key] = {"at": iso(at), "label": f"{word} {version} {str(build)[:7]}", "kind": _MARKER_KINDS[kind],
                       "version": version, "build": build,
                       "info": {"run_kind": kind, "version": version, "build": build, "roles": [role]}}
    return list(merged.values())[-_MAX_MARKERS:]


class Layout:
    """x positions of the points of a window: one per (bucket, deployment), in time order.

    A later build inside a bucket gets its own point (at its first sample) so values are never mixed across builds.
    """

    def __init__(self, firsts: dict[tuple[int, int], float], origin: float, size: int, start: float, end: float) -> None:
        taken: dict[int, float] = {}
        self.xs: dict[tuple[int, int], float] = {}
        for b, dep in sorted(firsts, key=lambda k: (k[0], firsts[k])):
            at = max(origin + b * size, start) if b not in taken else max(math.floor(firsts[(b, dep)]), taken[b] + 1)
            self.xs[(b, dep)] = taken[b] = at
        self.order = sorted(self.xs, key=lambda k: self.xs[k])

    @property
    def truncated(self) -> bool:
        return len(self.order) > MAX_POINTS

    def series(self, key: str, label: str, fn, gaps: bool = False) -> dict:
        """`fn(point key)` is the value (None = unknown). With `gaps`, a build change inside a bucket breaks the line."""
        points: list[list] = []
        for i, k in enumerate(self.order):
            if gaps and i and self.order[i - 1][0] == k[0]:
                points.append([iso(self.xs[k] - 0.5), None])
            points.append([iso(self.xs[k]), fn(k)])
        return {"key": key, "label": label, "points": points[-MAX_POINTS:]}
