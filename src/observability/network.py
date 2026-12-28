"""Network section of the admin dashboard: read-only aggregates over the HTTP samples, never raw rows."""
from __future__ import annotations

import math
import time
from collections.abc import Callable
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any, Final

from src.observability.charts import empty_chart, make_chart
from src.observability.process_charts import STOP_COLUMNS, STOP_LABEL, process_charts, unexpected_stops
from src.observability.process_sampler import DEFAULT_INTERVAL_S
from src.observability.source import NO_DATA, MetricsFilter, NullSource
from src.observability.store import ObservabilityStore

MAX_POINTS: Final = 500
MIN_PERCENTILE_SAMPLES: Final = 5
_BUCKET_SIZES: Final = (60, 300, 900, 1800, 3600, 7200, 21600, 43200, 86400, 172800, 604800)
_TARGET_BUCKETS: Final = 400  # leaves room for the extra points of deployment splits under MAX_POINTS
_MAX_MARKERS: Final = 100
NOT_INSTRUMENTED: Final = "denominator not instrumented yet"
_FEW_SAMPLES: Final = f"fewer than {MIN_PERCENTILE_SAMPLES} samples"
_MARKER_KINDS: Final = {"first": "release", "deploy": "release", "rollback": "rollback", "restart": "restart"}

_FROM = (
    " FROM http_samples s LEFT JOIN runs r ON r.run_id = s.run_id"
    " WHERE s.at >= :start AND s.at < :end AND (:all = 1 OR s.route != 'dashboard')"
)


def choose_bucket_seconds(span_s: float) -> int:
    """The smallest bucket size that keeps a window within the point budget (the largest size when none does)."""
    for size in _BUCKET_SIZES:
        if span_s / size <= _TARGET_BUCKETS:
            return size
    return _BUCKET_SIZES[-1]


def _iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, timezone.utc).isoformat()


def _rank(count: int, pct: int) -> int:
    return (count * pct + 99) // 100


def _ratio(num: float, den: float, scale: float = 1.0) -> float | None:
    return None if not den else num * scale / den


def _aggregate(conn, params: dict) -> list[dict]:
    cur = conn.execute(
        "SELECT CAST((s.at - :origin) / :size AS INTEGER) AS b, COALESCE(r.deployment_id, 0) AS dep, s.route AS route,"
        " s.stream AS st, count(*) AS n, total(s.response_bytes) AS bytes, count(s.response_bytes) AS nb,"
        " total(s.incomplete) AS inc, total(s.status = 304) AS n304, total(s.status >= 400 AND s.status < 500) AS n4,"
        " total(s.status >= 500) AS n5, count(s.status) AS ns, min(s.at) AS first_at" + _FROM + " GROUP BY b, dep, route, st",
        params,
    )
    names = [c[0] for c in cur.description]
    return [dict(zip(names, row)) for row in cur.fetchall()]


def _percentiles(conn, params: dict, by_bucket: bool) -> dict[tuple[int, int, int], dict[int, float | int]]:
    """Exact nearest-rank p50 and p95 of the durations, computed from the stored rows inside SQL."""
    part, sel = ("b, dep, st", "b, dep, st") if by_bucket else ("st", "-1 AS b, -1 AS dep, st")
    cur = conn.execute(
        "WITH base AS (SELECT CAST((s.at - :origin) / :size AS INTEGER) AS b, COALESCE(r.deployment_id, 0) AS dep,"
        f" s.stream AS st, s.duration_s AS d{_FROM}),"
        f" ranked AS (SELECT b, dep, st, d, row_number() OVER (PARTITION BY {part} ORDER BY d) AS rn,"
        f" count(*) OVER (PARTITION BY {part}) AS cnt FROM base)"
        f" SELECT {sel}, cnt, rn, d FROM ranked WHERE rn IN ((cnt * 50 + 99) / 100, (cnt * 95 + 99) / 100)",
        params,
    )
    out: dict[tuple[int, int, int], dict] = {}
    for b, dep, st, cnt, rn, d in cur.fetchall():
        entry = out.setdefault((b, dep, st), {"n": cnt})
        for pct in (50, 95):
            if rn == _rank(cnt, pct):
                entry[pct] = d
    return out


class _Group:
    """Samples of one bucket and one deployment, summed over route groups."""

    def __init__(self) -> None:
        self.n = self.inc = self.n304 = self.n4 = self.n5 = self.ns = self.nb = 0
        self.bytes = 0.0
        self.streams = self.stream_inc = 0
        self.first_at = math.inf
        self.route_bytes: dict[str, float] = defaultdict(float)

    def add(self, row: dict) -> None:
        self.n += row["n"]
        self.inc += int(row["inc"])
        self.n304 += int(row["n304"])
        self.n4 += int(row["n4"])
        self.n5 += int(row["n5"])
        self.ns += row["ns"]
        self.nb += row["nb"]
        self.bytes += row["bytes"]
        if row["st"]:
            self.streams += row["n"]
            self.stream_inc += int(row["inc"])
        self.route_bytes[row["route"]] += row["bytes"]
        self.first_at = min(self.first_at, row["first_at"])


class StoreSource(NullSource):
    """MetricsSource backed by the observability store; only the network section has data, the rest stays empty."""

    def __init__(
        self, store: ObservabilityStore, *, include_dashboard: bool = False, process_sample_s: float = DEFAULT_INTERVAL_S,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._store = store
        self._sample_s = process_sample_s
        self._clock = clock
        self._all = int(include_dashboard)

    # ------------------------------------------------------------------ queries
    def _params(self, start: float, end: float, size: float, origin: float) -> dict:
        return {"start": start, "end": end, "size": size, "origin": origin, "all": self._all}

    def _window_stats(self, conn, start: float, end: float) -> dict:
        """Window totals and percentiles; `samples` counts are per metric, `values` are null when unknown."""
        span = max(end - start, 1.0)
        params = self._params(start, end, span, start)
        total, builds = _Group(), defaultdict(int)
        for row in _aggregate(conn, params):
            total.add(row)
            builds[row["dep"]] += row["n"]
        pcts = _percentiles(conn, params, by_bucket=False)
        http, stream = pcts.get((-1, -1, 0), {"n": 0}), pcts.get((-1, -1, 1), {"n": 0})
        hours = int((end - 1) // 3600 - start // 3600) + 1
        covered = conn.execute("SELECT count(DISTINCT CAST(s.at / 3600 AS INTEGER))" + _FROM, params).fetchone()[0]
        n_http, n_stream = http["n"], stream["n"]
        metrics = {
            "response_bytes": (total.bytes if total.nb else None, total.nb, "bytes", "response bytes (known sizes)"),
            "requests_per_min": (_ratio(total.n, span, 60) if total.n else None, total.n, "count", "requests per minute"),
            "bytes_per_request": (_ratio(total.bytes, total.nb), total.nb, "bytes", "response bytes per request"),
            "http_p50_ms": (http[50] * 1000 if http.get(50) is not None else None, n_http, "ms", "HTTP latency p50"),
            "http_p95_ms": (None if http.get(95) is None or n_http < MIN_PERCENTILE_SAMPLES else http[95] * 1000, n_http, "ms", "HTTP latency p95"),
            "error_rate": (_ratio(total.n5, total.ns, 100), total.ns, "percent", "server error rate (5xx)"),
            "client_error_rate": (_ratio(total.n4, total.ns, 100), total.ns, "percent", "client error rate (4xx)"),
            "incomplete_share": (_ratio(total.inc, total.n, 100), total.n, "percent", "incomplete exchanges"),
            "not_modified_share": (_ratio(total.n304, total.ns, 100), total.ns, "percent", "304 share"),
            "streams_finished": (total.streams if total.n else None, total.n, "count", "finished streams"),
            "stream_p50_ms": (stream[50] * 1000 if stream.get(50) is not None else None, n_stream, "ms", "stream duration p50"),
            "stream_p95_ms": (None if stream.get(95) is None or n_stream < MIN_PERCENTILE_SAMPLES else stream[95] * 1000, n_stream, "ms", "stream duration p95"),
        }
        return {
            "start": start, "end": end, "samples": total.n, "hours": hours, "covered_hours": covered,
            "builds": dict(builds), "metrics": metrics,
        }

    def _markers(self, conn, start: float, end: float) -> list[dict]:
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
            merged[key] = {"at": _iso(at), "label": f"{word} {version} {str(build)[:7]}", "kind": _MARKER_KINDS[kind],
                           "version": version, "build": build,
                           "info": {"run_kind": kind, "version": version, "build": build, "roles": [role]}}
        return list(merged.values())[-_MAX_MARKERS:]

    # ------------------------------------------------------------------ section
    def _span(self, filters: MetricsFilter) -> tuple[float, float]:
        # cut to the minute so a repeated request inside it returns the same bytes (the ETag can match)
        start, end = (math.floor(t.timestamp() / 60) * 60 for t in (filters.start, filters.end))
        end = max(end, start + 60)
        return start, end

    def network(self, filters: MetricsFilter) -> dict:
        start, end = self._span(filters)
        if filters.windows is None:
            built = self._built(start, end, filters)
            return built if isinstance(built, dict) else {"kpis": self._kpis(built[0]), "tables": [], "charts": built[1]}
        spans = [self._span(MetricsFilter(None, lo, hi, "day")) for lo, hi in filters.windows]
        if filters.overlay:
            built = [self._built(lo, hi, filters) for lo, hi in spans]
            if any(isinstance(item, dict) for item in built):
                return next(item for item in built if isinstance(item, dict))
            return {"kpis": self._kpis(built[1][0]), "tables": [], "charts": self._overlay(built[0][1], built[1][1], spans[0][1], spans[1][1])}
        built = self._built(start, end, filters)
        if isinstance(built, dict):
            return built
        return {"kpis": self._kpis(built[0]), "tables": [], "charts": self._with_bands(built[1], *spans)}

    def _built(self, start: float, end: float, filters: MetricsFilter):
        size = choose_bucket_seconds(end - start)
        origin = math.floor(start / size) * size
        params = self._params(start, end, size, origin)
        with self._store.reader() as conn:
            stats = self._window_stats(conn, start, end)
            if not stats["samples"]:
                return self._no_data(stats)
            groups: dict[tuple[int, int], _Group] = defaultdict(_Group)
            for row in _aggregate(conn, params):
                groups[(row["b"], row["dep"])].add(row)
            pcts = _percentiles(conn, params, by_bucket=True)
            markers = self._markers(conn, start, end)
            process = process_charts(conn, start, end, origin, size, markers, self._bucket_name(size))
        return stats, self._charts(groups, pcts, origin, size, start, end, markers, filters, process)

    @staticmethod
    def _bucket_name(size: int) -> str | None:
        return None if size < 3600 else "hour" if size < 86400 else "day" if size < 604800 else "week"

    def system(self, filters: MetricsFilter) -> dict:
        """Process memory and CPU per role over time, and the runs that stopped without a clean end."""
        start, end = self._span(filters)
        size = choose_bucket_seconds(end - start)
        origin = math.floor(start / size) * size
        with self._store.reader() as conn:
            markers = self._markers(conn, start, end)
            charts = process_charts(conn, start, end, origin, size, markers, self._bucket_name(size))
            rows = unexpected_stops(conn, start, end, self._clock(), self._sample_s)
        stops = [row for row in rows if row[4] == STOP_LABEL]
        charts = [{**c, "id": c["id"].replace("net_", "system_")} for c in charts]
        kpi = {"id": "unexpected_stops", "label": "unexpected stops", "value": len(stops), "unit": "count", "samples": len(stops)}
        table = {"id": "unexpected_stops", "title": "Runs without a clean end, followed by a newer run (cause unknown)",
                 "columns": STOP_COLUMNS, "rows": rows}
        return {"kpis": [kpi], "tables": [table] if rows else [], "charts": charts}

    @staticmethod
    def _with_bands(charts: list[dict], a: tuple[float, float], b: tuple[float, float]) -> list[dict]:
        bands = [{"start": _iso(lo), "end": _iso(hi), "label": label} for label, (lo, hi) in (("A", a), ("B", b))]
        return [{**c, "bands": bands} if c["series"] else c for c in charts]

    @staticmethod
    def _overlay(a_charts: list[dict], b_charts: list[dict], a_end: float, b_end: float) -> list[dict]:
        """A and B on one relative axis: every point sits at its distance from the end of its own window (day -7 .. 0)."""
        by_id = {c["id"]: c for c in a_charts}

        def rel(items: list[list], end: float) -> list[list]:
            return [[_iso(datetime.fromisoformat(x).timestamp() - end), y] for x, y in items]

        def marks(chart: dict, end: float, tag: str) -> list[dict]:
            return [{**m, "at": _iso(datetime.fromisoformat(m["at"]).timestamp() - end), "label": f"{tag}: {m['label']}",
                     "info": {**m.get("info", {}), "effective_at": m["at"], "window": tag}} for m in chart["markers"]]

        out = []
        for chart in b_charts:
            a = by_id.get(chart["id"])
            if not chart["series"] or a is None or not a["series"]:
                out.append(chart)
                continue
            keep = (lambda s: s["key"] == "p95") if chart["id"] == "net_latency" else (lambda s: True)  # four latency lines are noise
            series = [{**s, "key": f"a_{s['key']}", "label": f"{s['label']} A", "points": rel(s["points"], a_end)} for s in a["series"] if keep(s)]
            series += [{**s, "key": f"b_{s['key']}", "label": f"{s['label']} B", "points": rel(s["points"], b_end)} for s in chart["series"] if keep(s)]
            longest = max(b_end - datetime.fromisoformat(min(x for s in chart["series"] for x, _ in s["points"])).timestamp(), 0)
            out.append({**chart, "series": series, "markers": marks(a, a_end, "A") + marks(chart, b_end, "B"),
                        "subtitle": "windows aligned at their end", "bands": [],
                        "x": {**chart["x"], "relative": "day" if longest > 2 * 86400 else "hour"}})
        return out

    @staticmethod
    def _no_data(stats: dict) -> dict:
        return {"kpis": StoreSource._kpis(stats), "tables": [],
                "charts": [empty_chart("network_empty", "Network", NO_DATA, unit="bytes")]}

    @staticmethod
    def _kpis(stats: dict) -> list[dict]:
        kpis = []
        for key, (value, samples, unit, label) in stats["metrics"].items():
            kpi: dict[str, Any] = {"id": key, "label": label, "value": value, "unit": unit, "samples": samples}
            if value is None:
                kpi["reason"] = NO_DATA if not samples else _FEW_SAMPLES if key.endswith("p95_ms") else "no denominator"
            kpis.append(kpi)
        kpis.append({"id": "streams_open", "label": "open streams", "value": None, "unit": "count", "samples": 0,
                     "reason": "samples are written when an exchange finishes; open streams are not recorded"})
        for key, label, unit in (("bytes_per_message", "bytes per message", "bytes"), ("bytes_per_idle_hour", "bytes per idle hour", "bytes")):
            kpis.append({"id": key, "label": label, "value": None, "unit": unit, "samples": 0, "reason": NOT_INSTRUMENTED})
        return kpis

    def _charts(self, groups, pcts, origin, size, start, end, markers, filters, process) -> list[dict]:
        keys = sorted(groups)
        # x of a point: the bucket start, or the first sample when a later build shares the bucket (never merged)
        xs: dict[tuple[int, int], float] = {}
        taken: dict[int, float] = {}
        for b, dep in sorted(keys, key=lambda k: (k[0], groups[k].first_at)):
            at = max(origin + b * size, start) if b not in taken else max(math.floor(groups[(b, dep)].first_at), taken[b] + 1)
            xs[(b, dep)] = taken[b] = at
        order = sorted(keys, key=lambda k: xs[k])

        def series(key: str, label: str, fn, gaps: bool = False) -> dict:
            points: list[list] = []
            for i, k in enumerate(order):
                if gaps and i and order[i - 1][0] == k[0]:  # a build change inside a bucket: do not join the two sides
                    points.append([_iso(xs[k] - 0.5), None])
                points.append([_iso(xs[k]), fn(k, groups[k])])
            return {"key": key, "label": label, "points": points[-MAX_POINTS:]}

        def line(key: str, label: str, fn) -> dict:
            return series(key, label, fn, gaps=True)

        covered: dict[tuple[int, int], float] = {}  # seconds each point stands for: up to the next build in the bucket or its end
        for i, k in enumerate(order):
            nxt = xs[order[i + 1]] if i + 1 < len(order) and order[i + 1][0] == k[0] else min(origin + (k[0] + 1) * size, end)
            covered[k] = max(nxt - xs[k], 1.0)

        def pc(st: int, pct: int, scale: float = 1000.0):
            def fn(k, g):
                p = pcts.get((k[0], k[1], st))
                return None if not p or p.get(pct) is None or (pct == 95 and p["n"] < MIN_PERCENTILE_SAMPLES) else p[pct] * scale
            return fn

        def span_min(k) -> float:
            return covered[k] / 60

        shape = "stacked_bar" if (end - start) / 86400 <= 14 else "stacked_area"
        bucket = self._bucket_name(size)
        common = {"bucket": bucket, "markers": markers}
        routes = sorted({r for g in groups.values() for r in g.route_bytes},
                        key=lambda r: -sum(g.route_bytes.get(r, 0.0) for g in groups.values()))
        truncated = len(order) > MAX_POINTS
        note = f"showing the latest {MAX_POINTS} points" if truncated else None
        route_series = [series(r, r, lambda k, g, r=r: g.route_bytes.get(r, 0.0) if g.nb else None) for r in routes]
        return [
            make_chart("net_bytes_route", "Response bytes by route group", shape, "time", "bytes", route_series, stack="absolute",
                       subtitle=note, **common),
            make_chart("net_bytes_request", "Download per request", "line", "time", "bytes",
                       [line("bytes_per_request", "Bytes per request", lambda k, g: _ratio(g.bytes, g.nb))], **common),
            make_chart("net_requests", "Requests per minute", "line", "time", "rate",
                       [line("requests", "Requests", lambda k, g: g.n / span_min(k))], y_label="req/min", **common),
            make_chart("net_latency", "HTTP latency (streams excluded)", "line", "time", "ms",
                       [line("p50", "p50", pc(0, 50)), line("p95", "p95", pc(0, 95))], **common),
            make_chart("net_rates", "Errors, incomplete and 304 share", "line", "time", "percent", [
                line("errors_5xx", "Server errors (5xx)", lambda k, g: _ratio(g.n5, g.ns, 100)),
                line("errors_4xx", "Client errors (4xx)", lambda k, g: _ratio(g.n4, g.ns, 100)),
                line("incomplete", "Incomplete", lambda k, g: _ratio(g.inc, g.n, 100)),
                line("not_modified", "304 share", lambda k, g: _ratio(g.n304, g.ns, 100)),
            ], **common),
            make_chart("net_streams", "Finished streams", "bar", "time", "count", [
                series("finished", "Finished", lambda k, g: g.streams),
                series("incomplete", "Ended early", lambda k, g: g.stream_inc),
            ], subtitle="open streams are not recorded", **common),
            make_chart("net_stream_duration", "Stream duration", "line", "time", "ms",
                       [line("p50", "p50", pc(1, 50)), line("p95", "p95", pc(1, 95))], **common),
            *process,
            make_chart("net_samples", "Samples per point", "bar", "time", "count",
                       [series("samples", "Samples", lambda k, g: g.n)], **common),
        ]

    # ------------------------------------------------------------------ A/B comparison
    def network_compare(self, a: tuple[datetime, datetime], b: tuple[datetime, datetime]) -> dict:
        """Two UTC windows [start, end) side by side: absolute values, deltas, percent change, samples and coverage."""
        spans = []
        for name, (lo, hi) in (("a", a), ("b", b)):
            if lo.tzinfo is None or hi.tzinfo is None:
                raise ValueError(f"window {name} needs timezone-aware UTC datetimes")
            if hi <= lo:
                raise ValueError(f"window {name} must end after it starts")
            spans.append((lo.timestamp(), hi.timestamp()))
        with self._store.reader() as conn:
            stats = [self._window_stats(conn, lo, hi) for lo, hi in spans]
            names = {row[0]: (row[1], row[2]) for row in conn.execute("SELECT id, version, build FROM deployments")}
            markers = [self._markers(conn, lo, hi) for lo, hi in spans]
        windows = {}
        for key, (lo, hi), st, mk in zip("ab", spans, stats, markers):
            builds = [{"version": names[d][0], "build": names[d][1], "samples": n} if d in names
                      else {"version": None, "build": None, "samples": n} for d, n in sorted(st["builds"].items())]
            windows[key] = {
                "start": _iso(lo), "end": _iso(hi), "samples": st["samples"], "builds": builds, "markers": mk,
                "coverage": {"hours": st["hours"], "hours_with_samples": st["covered_hours"],
                             "share": _ratio(st["covered_hours"], st["hours"])},
            }
        metrics = [self._compare_row(key, stats[0]["metrics"][key], stats[1]["metrics"][key]) for key in stats[0]["metrics"]]
        for key, label in (("bytes_per_message", "bytes per message"), ("bytes_per_idle_hour", "bytes per idle hour")):
            empty = {"value": None, "samples": 0}
            metrics.append({"id": key, "label": label, "unit": "bytes", "a": empty, "b": empty, "delta": None, "percent": None,
                            "reason": NOT_INSTRUMENTED})
        return {"windows": windows, "metrics": metrics}

    @staticmethod
    def _compare_row(key: str, a: tuple, b: tuple) -> dict:
        (va, na, unit, label), (vb, nb, _, _) = a, b
        delta = None if va is None or vb is None else vb - va
        percent = None if delta is None or va == 0 else delta / abs(va) * 100
        return {"id": key, "label": label, "unit": unit, "a": {"value": va, "samples": na}, "b": {"value": vb, "samples": nb},
                "delta": delta, "percent": percent}
