"""Network section of the admin dashboard: read-only aggregates over the HTTP samples, never raw rows."""
from __future__ import annotations

import math
import time
from collections.abc import Callable
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any, Final

from src.observability.buckets import (  # noqa: F401  (re-exported for callers and tests)
    MAX_POINTS, MIN_PERCENTILE_SAMPLES, choose_bucket_seconds, deployment_markers, iso as _iso, ratio as _ratio, rank as _rank,
)
from src.observability.calls import CallsSections
from src.observability.charts import empty_chart, make_chart
from src.observability.deployments import deployments_section
from src.observability.process_charts import STOP_COLUMNS, STOP_LABEL, process_charts, unexpected_stops
from src.observability.process_sampler import DEFAULT_INTERVAL_S
from src.observability.source import NO_DATA, MetricsFilter, NullSource
from src.observability.traffic import (
    PAIRED_COLUMNS, kind_rows_table, kind_table, reads_series, reads_stats, reads_value, route_rows_table, route_table, web_turns, web_turns_by_point,
)
from src.observability.store import ObservabilityStore

_FEW_SAMPLES: Final = f"fewer than {MIN_PERCENTILE_SAMPLES} samples"
_FROM = (
    " FROM http_samples s LEFT JOIN runs r ON r.run_id = s.run_id"
    " WHERE s.at >= :start AND s.at < :end AND (:all = 1 OR s.route != 'dashboard')"
)


class _Scan:
    """Everything the network section needs from the HTTP samples of one window, from two passes over the rows.

    `rows` are sums per bucket, deployment, route group, stream flag, route template and traffic kind (every figure is a
    count, a sum, a min or a max, so any coarser grouping is an exact sum of them). `durations` are the raw durations per
    (bucket, deployment, stream) for the exact nearest-rank percentiles, sorted in place when asked for.
    """

    def __init__(self, conn, params: dict) -> None:
        cur = conn.execute(
            "SELECT CAST((s.at - :origin) / :size AS INTEGER) AS b, COALESCE(r.deployment_id, 0) AS dep, s.route AS route,"
            " s.stream AS st, s.template AS tpl, s.kind AS tkind, count(*) AS n, total(s.response_bytes) AS bytes,"
            " count(s.response_bytes) AS nb, max(s.response_bytes) AS big, total(s.incomplete) AS inc,"
            " total(s.status = 304) AS n304, total(s.status >= 400 AND s.status < 500) AS n4, total(s.status >= 500) AS n5,"
            " count(s.status) AS ns," + PAIRED_COLUMNS + " min(s.at) AS first_at" + _FROM
            + " GROUP BY b, dep, route, st, tpl, tkind", params)
        names = [c[0] for c in cur.description]
        self.rows = [dict(zip(names, row)) for row in cur.fetchall()]
        self.durations: dict[tuple[int, int, int], list[float]] = defaultdict(list)
        if self.rows:  # the second pass is skipped for an empty window
            cur = conn.execute(
                "SELECT CAST((s.at - :origin) / :size AS INTEGER), COALESCE(r.deployment_id, 0), s.stream, s.duration_s" + _FROM, params)
            for b, dep, st, d in cur.fetchall():
                self.durations[(b, dep, st)].append(d)

    @staticmethod
    def _entry(values: list[float]) -> dict:
        values.sort()
        n = len(values)
        return {"n": n, 50: values[_rank(n, 50) - 1], 95: values[_rank(n, 95) - 1]}

    def route_table(self) -> dict:
        return route_rows_table([(r["tpl"], r["route"] if r["tpl"] is None else "", r["n"], r["nb"], r["bytes"], r["big"])
                                 for r in self.rows])

    def kind_table(self) -> dict:
        kinds: dict[str, list] = {}
        for r in self.rows:
            acc = kinds.setdefault(r["tkind"] if r["tkind"] is not None else "unclassified", [0, 0.0, 0.0, 0.0])
            acc[0] += r["n"]
            acc[1] += r["pn"]
            acc[2] += r["pre"]
            acc[3] += r["sent"]
        return kind_rows_table([(kind, n, pn, pre, sent) for kind, (n, pn, pre, sent) in sorted(kinds.items())])

    def by_bucket(self) -> dict[tuple[int, int, int], dict]:
        """Exact nearest-rank p50 and p95 per (bucket, deployment, stream flag)."""
        return {key: self._entry(values) for key, values in self.durations.items()}

    def window(self) -> dict[tuple[int, int, int], dict]:
        """Exact nearest-rank p50 and p95 over the whole window per stream flag, keyed (-1, -1, stream flag)."""
        merged: dict[int, list[float]] = defaultdict(list)
        for (_, _, st), values in self.durations.items():
            merged[st].extend(values)
        return {(-1, -1, st): self._entry(values) for st, values in merged.items()}


def _covered_hours(conn, params: dict) -> int:
    """Distinct clock hours with at least one sample: one index seek per covered hour instead of a scan of every row."""
    cur = conn.execute(
        "WITH RECURSIVE hrs(h) AS (SELECT (SELECT CAST(min(s.at) / 3600 AS INTEGER) FROM http_samples s"
        " WHERE s.at >= :start AND s.at < :end AND (:all = 1 OR s.route != 'dashboard'))"
        " UNION ALL SELECT (SELECT CAST(min(s.at) / 3600 AS INTEGER) FROM http_samples s"
        " WHERE s.at >= (hrs.h + 1) * 3600 AND s.at < :end AND (:all = 1 OR s.route != 'dashboard'))"
        " FROM hrs WHERE hrs.h IS NOT NULL) SELECT count(h) FROM hrs", params)
    return cur.fetchone()[0]


class _Group:
    """Samples of one bucket and one deployment, summed over route groups."""

    def __init__(self) -> None:
        self.n = self.inc = self.n304 = self.n4 = self.n5 = self.ns = self.nb = 0
        self.bytes = 0.0
        self.streams = self.stream_inc = 0
        self.pn = 0
        self.pre = self.sent = 0.0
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
        self.pn += int(row["pn"])
        self.pre += row["pre"]
        self.sent += row["sent"]
        if row["st"]:
            self.streams += row["n"]
            self.stream_inc += int(row["inc"])
        self.route_bytes[row["route"]] += row["bytes"]
        self.first_at = min(self.first_at, row["first_at"])


class StoreSource(CallsSections, NullSource):
    """MetricsSource backed by the observability store: network, system and the model call sections have data."""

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

    def _window_stats(self, conn, start: float, end: float, scan: _Scan | None = None) -> dict:
        """Window totals and percentiles; `samples` counts are per metric, `values` are null when unknown.

        `scan` is the window's scan when the caller already has it (any bucket size gives the same totals).
        """
        span = max(end - start, 1.0)
        params = self._params(start, end, span, start)
        scan = scan or _Scan(conn, params)
        params = {**params, "size": span, "origin": start}
        total, builds = _Group(), defaultdict(int)
        for row in scan.rows:
            total.add(row)
            builds[row["dep"]] += row["n"]
        pcts = scan.window()
        http, stream = pcts.get((-1, -1, 0), {"n": 0}), pcts.get((-1, -1, 1), {"n": 0})
        hours = int((end - 1) // 3600 - start // 3600) + 1
        covered = _covered_hours(conn, params)
        n_http, n_stream = http["n"], stream["n"]
        reads = reads_stats(conn, params)
        turns = web_turns(conn, start, end)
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
            "encoded_ratio": (_ratio(total.sent, total.pre), total.pn, "ratio", "sent bytes per byte before encoding"),
            "reads_p50": (reads_value(reads, 50), reads["n"], "count", "reads after a reply p50 (approximate)"),
            "reads_p95": (reads_value(reads, 95), reads["n"], "count", "reads after a reply p95 (approximate)"),
            "web_turns": (turns or None, turns, "count", "web turns"),
            "bytes_per_web_turn": (_ratio(total.bytes, turns) if total.nb else None, turns, "bytes", "response bytes per web turn (aggregate ratio)"),
        }
        reasons = {
            "encoded_ratio": "no response knows its size before and after encoding",
            "reads_p50": "no complete reply window recorded", "reads_p95": _FEW_SAMPLES if reads["n"] else "no complete reply window recorded",
            "web_turns": "no web turn recorded", "bytes_per_web_turn": "no web turn recorded" if not turns else "no sample with a usable value",
        }
        return {"reasons": reasons, "reads": reads,
            "start": start, "end": end, "samples": total.n, "hours": hours, "covered_hours": covered,
            "builds": dict(builds), "metrics": metrics,
        }

    def _markers(self, conn, start: float, end: float) -> list[dict]:
        return deployment_markers(conn, start, end)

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
            return built if isinstance(built, dict) else {"kpis": self._kpis(built[0]), "tables": built[2], "charts": built[1]}
        spans = [self._span(MetricsFilter(None, lo, hi, "day")) for lo, hi in filters.windows]
        if filters.overlay:
            built = [self._built(lo, hi, filters) for lo, hi in spans]
            if any(isinstance(item, dict) for item in built):
                return next(item for item in built if isinstance(item, dict))
            return {"kpis": self._kpis(built[1][0]), "tables": built[1][2], "charts": self._overlay(built[0][1], built[1][1], spans[0][1], spans[1][1])}
        built = self._built(start, end, filters)
        if isinstance(built, dict):
            return built
        return {"kpis": self._kpis(built[0]), "tables": built[2], "charts": self._with_bands(built[1], *spans)}

    def _built(self, start: float, end: float, filters: MetricsFilter):
        size = choose_bucket_seconds(end - start)
        origin = math.floor(start / size) * size
        params = self._params(start, end, size, origin)
        with self._store.reader() as conn:
            scan = _Scan(conn, params)
            stats = self._window_stats(conn, start, end, scan)
            if not stats["samples"]:
                return self._no_data(stats)
            groups: dict[tuple[int, int], _Group] = defaultdict(_Group)
            for row in scan.rows:
                groups[(row["b"], row["dep"])].add(row)
            pcts = scan.by_bucket()
            markers = self._markers(conn, start, end)
            process = process_charts(conn, start, end, origin, size, markers, self._bucket_name(size))
            reads, cut = reads_series(conn, params, (origin, size, start, end))
            turns = web_turns_by_point(conn, params)
            tables = self._tables(conn, params, filters, scan)
        return stats, self._charts(groups, pcts, origin, size, start, end, markers, filters, process + self._reads_chart(reads, cut, markers, size), turns), tables

    def _tables(self, conn, params: dict, filters: MetricsFilter, scan: _Scan) -> list[dict]:
        """Route and encoding tables: of the whole range, or of each compared window when A and B are given."""
        if filters.windows is None:
            return [scan.route_table(), scan.kind_table()]
        out = []
        for key, (lo, hi) in zip("ab", filters.windows):
            lo, hi = self._span(MetricsFilter(None, lo, hi, "day"))
            window = {**params, "start": lo, "end": hi}
            out += [route_table(conn, window, key), kind_table(conn, window, key)]
        return out

    def _reads_chart(self, series: list[dict], cut: int, markers: list[dict], size: int) -> list[dict]:
        note = "Chat reads seen from the same cookie in the 10 s after a reply; a tab sharing the cookie counts too. Windows cut short by a stop are left out."
        return [make_chart("net_reads", "Reads after a reply (approximate)", "line", "time", "count", series, subtitle=note,
                           empty_reason=None if series else "no complete reply window recorded", markers=markers,
                           bucket=self._bucket_name(size))]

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

    def deployments(self, filters: MetricsFilter) -> dict:
        """Builds seen in the window with their runs per role and unexpected stops, and the runs that started in it."""
        start, end = self._span(filters)
        with self._store.reader() as conn:
            data = deployments_section(conn, start, end, self._clock(), self._sample_s)
        if not data["tables"]:
            return {"kpis": [], "tables": [], "charts": [empty_chart("deployments_empty", "Deployments", NO_DATA, unit="count")]}
        return data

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
                kpi["reason"] = stats["reasons"].get(key) or (NO_DATA if not samples else _FEW_SAMPLES if key.endswith("p95_ms") else "no sample with a usable value")
            kpis.append(kpi)
        return kpis

    def _charts(self, groups, pcts, origin, size, start, end, markers, filters, process, turns) -> list[dict]:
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
            ], **common),
            make_chart("net_stream_duration", "Stream duration", "line", "time", "ms",
                       [line("p50", "p50", pc(1, 50)), line("p95", "p95", pc(1, 95))], **common),
            *process,
            make_chart("net_encoding", "Sent bytes per byte before encoding", "line", "time", "ratio",
                       [line("ratio", "Sent / before encoding", lambda k, g: _ratio(g.sent, g.pre))], subtitle="Only responses with both sizes known; 1 means not compressed", **common),
            make_chart("net_bytes_turn", "Response bytes per web turn", "line", "time", "bytes",
                       [line("bytes_turn", "Bytes per web turn", lambda k, g: _ratio(g.bytes, turns.get(k)) if g.nb else None)],
                       subtitle="Aggregate ratio over all traffic, not the cost of one message", **common),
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
        metrics = [self._compare_row(key, stats[0]["metrics"][key], stats[1]["metrics"][key], (stats[0]["reasons"].get(key), stats[1]["reasons"].get(key))) for key in stats[0]["metrics"]]
        return {"windows": windows, "metrics": metrics}

    @staticmethod
    def _compare_row(key: str, a: tuple, b: tuple, reasons: tuple = (None, None)) -> dict:
        (va, na, unit, label), (vb, nb, _, _) = a, b
        delta = None if va is None or vb is None else vb - va
        percent = None if delta is None or va == 0 else delta / abs(va) * 100
        row = {"id": key, "label": label, "unit": unit, "a": {"value": va, "samples": na}, "b": {"value": vb, "samples": nb},
               "delta": delta, "percent": percent}
        missing = [r for r, v in zip(reasons, (va, vb)) if v is None and r]
        if missing:
            row["reason"] = missing[0]
        return row
