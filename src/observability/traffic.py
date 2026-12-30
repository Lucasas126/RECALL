"""Network detail over the HTTP samples and the reply records: routes, sizes before and after encoding, reads after a reply.

Only known values are used. A response size or a size before encoding that is NULL (old rows, unknown) is left out of
every sum and ratio, never counted as 0, and a ratio with no denominator is None.
"""
from __future__ import annotations

from collections import defaultdict
from typing import Final

from src.observability.buckets import MIN_PERCENTILE_SAMPLES, Layout, rank, ratio
from src.observability.charts import format_number

HTTP_FROM: Final = (
    " FROM http_samples s LEFT JOIN runs r ON r.run_id = s.run_id"
    " WHERE s.at >= :start AND s.at < :end AND (:all = 1 OR s.route != 'dashboard')"
)
# a sample with both sizes known and a finished exchange: only these say anything about compression
PAIRED: Final = "(s.body_bytes_pre IS NOT NULL AND s.response_bytes IS NOT NULL AND s.incomplete = 0)"
PAIRED_COLUMNS: Final = (
    f" total({PAIRED}) AS pn, total(CASE WHEN {PAIRED} THEN s.body_bytes_pre END) AS pre,"
    f" total(CASE WHEN {PAIRED} THEN s.response_bytes END) AS sent,"
)
ROUTE_ROWS: Final = 20
ROUTE_COLUMNS: Final = ["Route template", "Requests", "With known size", "Response bytes", "Bytes per response", "Largest response"]
KIND_COLUMNS: Final = ["Traffic kind", "Responses", "With both sizes", "Before encoding", "Sent", "Sent / before encoding"]
OTHER_ROUTES: Final = "(other routes)"
STATIC_FILES: Final = "(static files)"
# windows cut short by a clean stop: the run ended before the window did, so the count is partial
_COMPLETE: Final = " AND (r.ended_at IS NULL OR r.ended_at >= x.at + x.window_s)"
_REPLIES: Final = (
    " FROM replies x LEFT JOIN runs r ON r.run_id = x.run_id WHERE x.at >= :start AND x.at < :end"
)


def _route_label(template: str | None, route: str) -> str:
    if template:
        return template
    return STATIC_FILES if route == "static" else f"(no route template: {route})"


def _table(id: str, title: str, columns: list[str], rows: list[list], window: str | None) -> dict:
    """A dashboard table; `window` ("a" or "b") marks one side of an A/B comparison."""
    return {"id": f"{id}_{window}" if window else id, "title": title, "columns": columns, "rows": rows, **({"window": window.upper()} if window else {})}


def route_table(conn, params: dict, window: str | None = None) -> dict:
    """Response sizes and counts per declared route template, the top `ROUTE_ROWS` by bytes; the rest is one row.

    A request with no declared template (static files, unmatched paths) is grouped by its closed route group.
    """
    rows = conn.execute(
        "SELECT s.template, CASE WHEN s.template IS NULL THEN s.route ELSE '' END, count(*), count(s.response_bytes),"
        " total(s.response_bytes), max(s.response_bytes)" + HTTP_FROM + " GROUP BY 1, 2", params,
    ).fetchall()
    return route_rows_table(rows, window)


def route_rows_table(rows: list[tuple], window: str | None = None) -> dict:
    """The route table from (template, route when no template else '', n, with size, bytes, largest) rows; they may repeat a key."""
    merged: dict[str, list] = defaultdict(lambda: [0, 0, 0.0, None])
    for template, route, n, nb, total, big in rows:
        acc = merged[_route_label(template, route)]
        acc[0] += n
        acc[1] += nb
        acc[2] += total
        acc[3] = big if acc[3] is None or (big is not None and big > acc[3]) else acc[3]
    ranked = sorted(merged.items(), key=lambda kv: (-kv[1][2], -kv[1][0], kv[0]))
    out = [[label, n, nb, format_number(total, "bytes") if nb else None, format_number(total / nb, "bytes") if nb else None,
            format_number(big, "bytes") if big is not None else None] for label, (n, nb, total, big) in ranked[:ROUTE_ROWS]]
    rest = ranked[ROUTE_ROWS:]
    if rest:
        n, nb = sum(v[0] for _, v in rest), sum(v[1] for _, v in rest)
        total, bigs = sum(v[2] for _, v in rest), [v[3] for _, v in rest if v[3] is not None]
        out.append([OTHER_ROUTES, n, nb, format_number(total, "bytes") if nb else None,
                    format_number(total / nb, "bytes") if nb else None, format_number(max(bigs), "bytes") if bigs else None])
    return _table("net_routes", "Responses by route template", ROUTE_COLUMNS, out, window)


def kind_table(conn, params: dict, window: str | None = None) -> dict:
    """Bytes sent against bytes before encoding by traffic kind, over responses that know both sizes."""
    rows = conn.execute(
        "SELECT COALESCE(s.kind, 'unclassified'), count(*)," + PAIRED_COLUMNS.rstrip(",") + HTTP_FROM + " GROUP BY 1 ORDER BY 1", params,
    ).fetchall()
    return kind_rows_table(rows, window)


def kind_rows_table(rows: list[tuple], window: str | None = None) -> dict:
    """The encoding table from (kind, n, paired n, bytes before, bytes sent) rows, one per kind and sorted by kind."""
    out = [[kind, n, int(pn), format_number(pre, "bytes") if pn else None, format_number(sent, "bytes") if pn else None,
            None if ratio(sent, pre) is None else format_number(ratio(sent, pre), "ratio")] for kind, n, pn, pre, sent in rows]
    return _table("net_kinds", "Bytes before and after encoding by traffic kind", KIND_COLUMNS, out, window)


def web_turns(conn, start: float, end: float) -> int:
    """Web turns finished in the window, over every user (HTTP samples carry no user)."""
    return conn.execute("SELECT count(*) FROM turns WHERE channel = 'web' AND at >= ? AND at < ?", (start, end)).fetchone()[0]


def web_turns_by_point(conn, params: dict) -> dict[tuple[int, int], int]:
    """Web turns per (bucket, deployment), the denominator of bytes per web turn."""
    cur = conn.execute(
        "SELECT CAST((t.at - :origin) / :size AS INTEGER), COALESCE(r.deployment_id, 0), count(*)"
        " FROM turns t LEFT JOIN runs r ON r.run_id = t.run_id WHERE t.channel = 'web' AND t.at >= :start AND t.at < :end"
        " GROUP BY 1, 2", {k: params[k] for k in ("origin", "size", "start", "end")})
    return {(b, dep): n for b, dep, n in cur.fetchall()}


def reads_stats(conn, params: dict) -> dict:
    """Reads after a reply in the window: nearest-rank p50 and p95 over complete windows, and the cut-short count."""
    base = {k: params[k] for k in ("start", "end")}
    cut = conn.execute(
        "SELECT count(*)" + _REPLIES + " AND r.ended_at IS NOT NULL AND r.ended_at < x.at + x.window_s", base).fetchone()[0]
    cur = conn.execute(
        "WITH base AS (SELECT x.reads_after AS v" + _REPLIES + _COMPLETE + "),"
        " ranked AS (SELECT v, row_number() OVER (ORDER BY v) AS rn, count(*) OVER () AS cnt FROM base)"
        " SELECT cnt, rn, v FROM ranked WHERE rn IN ((cnt * 50 + 99) / 100, (cnt * 95 + 99) / 100)", base)
    out: dict = {"n": 0, "cut_short": cut}
    for cnt, rn, v in cur.fetchall():
        out["n"] = cnt
        for pct in (50, 95):
            if rn == rank(cnt, pct):
                out[pct] = v
    return out


def reads_value(stats: dict, pct: int):
    """A percentile of the reads, None when unknown and for p95 under the minimum sample count."""
    if stats.get(pct) is None or (pct == 95 and stats["n"] < MIN_PERCENTILE_SAMPLES):
        return None
    return stats[pct]


def reads_series(conn, params: dict, layout_args: tuple) -> tuple[list[dict], int]:
    """p50 and p95 of the reads per point (bucket and deployment) over complete windows, and how many windows were cut short."""
    origin, size, start, end = layout_args
    cur = conn.execute(
        "WITH base AS (SELECT CAST((x.at - :origin) / :size AS INTEGER) AS b, COALESCE(r.deployment_id, 0) AS dep, x.at AS at,"
        " x.reads_after AS v" + _REPLIES + _COMPLETE + "),"
        " ranked AS (SELECT b, dep, v, row_number() OVER (PARTITION BY b, dep ORDER BY v) AS rn,"
        " count(*) OVER (PARTITION BY b, dep) AS cnt, min(at) OVER (PARTITION BY b, dep) AS first_at FROM base)"
        " SELECT b, dep, cnt, first_at, rn, v FROM ranked WHERE rn IN ((cnt * 50 + 99) / 100, (cnt * 95 + 99) / 100)",
        {"start": start, "end": end, "origin": origin, "size": size})
    points: dict[tuple[int, int], dict] = {}
    for b, dep, cnt, first_at, rn, v in cur.fetchall():
        entry = points.setdefault((b, dep), {"n": cnt, "first": first_at})
        for pct in (50, 95):
            if rn == rank(cnt, pct):
                entry[pct] = v
    if not points:
        return [], 0
    layout = Layout({k: p["first"] for k, p in points.items()}, origin, size, start, end)
    return [layout.series("p50", "p50", lambda k: reads_value(points[k], 50), gaps=True),
            layout.series("p95", "p95", lambda k: reads_value(points[k], 95), gaps=True)], len(points)
