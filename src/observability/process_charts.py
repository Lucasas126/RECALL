"""Process health read models for the dashboard: RSS and CPU per role over time, and unexpected stops."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Final

from src.observability.charts import empty_chart, make_chart

MAX_STOP_ROWS: Final = 50
NO_PROCESS_SAMPLES: Final = "no process samples recorded in this window"
STOP_LABEL: Final = "unexpected stop"


def _iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, timezone.utc).isoformat()


def _series(rows: list[tuple], column: int, origin: float, size: int) -> list[dict]:
    """One series per role from (bucket, role, ...) rows; a missing bucket leaves a gap, never a zero."""
    roles: dict[str, list[list]] = {}
    last: dict[str, int] = {}
    for row in rows:
        bucket, role = row[0], row[1]
        points = roles.setdefault(role, [])
        if role in last and bucket - last[role] > 1:
            points.append([_iso(origin + (last[role] + 1) * size), None])
        last[role] = bucket
        value = row[column]
        points.append([_iso(origin + bucket * size), None if value is None else float(value)])
    return [{"key": role, "label": role, "points": points} for role, points in sorted(roles.items())]


def process_charts(conn, start: float, end: float, origin: float, size: int, markers: list[dict], bucket: str | None) -> list[dict]:
    """`net_rss` and `net_cpu`: the peak RSS and the mean CPU per role in each bucket (empty cards when nothing was sampled)."""
    rows = conn.execute(
        "SELECT CAST((p.at - ?) / ? AS INTEGER) AS b, r.role, max(p.rss_bytes), avg(p.cpu_percent)"
        " FROM process_samples p JOIN runs r ON r.run_id = p.run_id WHERE p.at >= ? AND p.at < ?"
        " GROUP BY b, r.role ORDER BY b, r.role", (origin, size, start, end),
    ).fetchall()
    common = {"bucket": bucket, "markers": markers}
    out = []
    for chart_id, title, unit, column, note in (
        ("net_rss", "Process memory (RSS)", "bytes", 2, "peak per point"),
        ("net_cpu", "Process CPU", "percent", 3, "mean per point; 100% is one core"),
    ):
        series = [s for s in _series(rows, column, origin, size) if any(y is not None for _, y in s["points"])]
        out.append(
            make_chart(chart_id, title, "line", "time", unit, series, subtitle=note, **common) if series
            else empty_chart(chart_id, title, NO_PROCESS_SAMPLES, unit=unit)
        )
    return out


def unexpected_stops(conn, start: float, end: float) -> list[list]:
    """Runs with no clean end that a newer run of the same role followed; rows newest first.

    It cannot tell why the run ended: a crash, a kill, a power loss, or a second process of the same role. The window
    selects by the start of the newer run.
    """
    rows = conn.execute(
        "SELECT r.started_at, r.role, r.version, r.build,"
        " (SELECT max(p.at) FROM process_samples p WHERE p.run_id = r.run_id) AS last_sample,"
        " (SELECT min(n.started_at) FROM runs n WHERE n.role = r.role AND n.started_at > r.started_at) AS next_start"
        " FROM runs r WHERE r.ended_at IS NULL AND next_start >= ? AND next_start < ?"
        " ORDER BY next_start DESC LIMIT ?", (start, end, MAX_STOP_ROWS),
    ).fetchall()
    return [
        [_iso(started), role, version, None if build is None else str(build)[:7], STOP_LABEL,
         None if last is None else _iso(last), _iso(nxt)]
        for started, role, version, build, last, nxt in rows
    ]


STOP_COLUMNS: Final = ["Run started", "Role", "Version", "Build", "Event", "Last sample", "Next run started"]
