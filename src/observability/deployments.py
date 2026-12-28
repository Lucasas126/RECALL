"""Deployments read model: which builds ran, how many runs each role had and how many runs stopped without a clean end."""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone
from typing import Final

MAX_DEPLOYMENTS: Final = 50
MAX_RUNS: Final = 100
DEPLOYMENT_COLUMNS: Final = ["Version", "Build", "First seen", "Last seen", "Runs per role", "Unexpected stops"]
RUN_COLUMNS: Final = ["Run started", "Role", "Version", "Build", "Kind", "Ended", "Stop reason"]


def _iso(ts: float | None) -> str | None:
    return None if ts is None else datetime.fromtimestamp(ts, timezone.utc).isoformat()


def deployments_section(conn, start: float, end: float, now: float, sample_s: float) -> dict:
    """Deployments seen in [start, end) with their runs (all time), and the runs that started in the window, newest first.

    A run is an unexpected stop when it has no stop record, a newer run of the same role exists and its last sign of life
    is older than three process sample intervals (same rule as the system section)."""
    deps = conn.execute(
        "SELECT id, version, build, first_seen_at, last_seen_at FROM deployments"
        " WHERE last_seen_at >= ? AND first_seen_at < ? ORDER BY first_seen_at DESC, id DESC LIMIT ?", (start, end, MAX_DEPLOYMENTS),
    ).fetchall()
    runs = conn.execute(
        "SELECT r.deployment_id, r.role, r.ended_at,"
        " (SELECT max(p.at) FROM process_samples p WHERE p.run_id = r.run_id), r.started_at,"
        " (SELECT min(n.started_at) FROM runs n WHERE n.role = r.role AND n.started_at > r.started_at)"
        " FROM runs r WHERE r.deployment_id IN (%s)" % ",".join("?" * len(deps)), [d[0] for d in deps],
    ).fetchall() if deps else []
    roles: dict[int, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    stops: dict[int, int] = defaultdict(int)
    for dep, role, ended, last, started, nxt in runs:
        roles[dep][role] += 1
        if ended is None and nxt is not None and max(started, last or started) < now - 3 * sample_s:
            stops[dep] += 1
    rows = [[version, str(build)[:7], _iso(first), _iso(last),
             ", ".join(f"{role} {n}" for role, n in sorted(roles[dep].items())), stops[dep]]
            for dep, version, build, first, last in deps]
    timeline = conn.execute(
        "SELECT started_at, role, version, build, kind, ended_at, stop_reason FROM runs"
        " WHERE started_at >= ? AND started_at < ? ORDER BY started_at DESC, rowid DESC LIMIT ?", (start, end, MAX_RUNS),
    ).fetchall()
    run_rows = [[_iso(s), role, version, None if build is None else str(build)[:7], kind, _iso(ended), reason]
                for s, role, version, build, kind, ended, reason in timeline]
    kpis = [
        {"id": "deployments", "label": "deployments", "value": len(rows), "unit": "count", "samples": len(rows)},
        {"id": "runs", "label": "runs", "value": len(run_rows), "unit": "count", "samples": len(run_rows)},
        {"id": "unexpected_stops", "label": "unexpected stops", "value": sum(stops.values()), "unit": "count", "samples": len(runs)},
    ]
    tables = []
    if rows:
        tables.append({"id": "deployments", "title": "Deployments", "columns": DEPLOYMENT_COLUMNS, "rows": rows})
    if run_rows:
        tables.append({"id": "runs", "title": "Runs in this window", "columns": RUN_COLUMNS, "rows": run_rows})
    return {"kpis": kpis, "tables": tables}
