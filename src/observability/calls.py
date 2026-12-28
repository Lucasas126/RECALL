"""Overview, Tokens, Performance and Errors of the admin dashboard: aggregates over `model_calls`, never raw rows.

Everything is computed in SQL on a read-only connection. Unknown stays unknown: a call whose provider reported no usage
is counted apart and never adds 0 tokens, a percentile under five samples is null, and cost is only what a provider
reported as a charge.
"""
from __future__ import annotations

import math
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any, Final

from src.observability.buckets import (
    MAX_POINTS, MIN_PERCENTILE_SAMPLES, Layout, bucket_name, choose_bucket_seconds, cut_span, deployment_markers, rank, ratio,
)
from src.observability.charts import empty_chart, make_chart
from src.observability.source import NO_DATA, MetricsFilter

FEW_SAMPLES: Final = f"fewer than {MIN_PERCENTILE_SAMPLES} samples"
NOT_CHAT_DATA: Final = "chats are not recorded with model calls"
MAX_TABLE_ROWS: Final = 50
PROVIDER_LABELS: Final = {
    "openrouter": "OpenRouter", "claude_subscription": "Claude subscription", "chatgpt_subscription": "ChatGPT subscription",
    "ollama": "Ollama", "other": "Other",
}
NOT_INSTRUMENTED_CHARTS: Final = {
    "perf_memory_latency": ("Associative memory latency", "the search step is not timed: only the query model call is recorded"),
    "perf_tools": ("Tool execution time", "tool execution is not recorded yet"),
    "perf_approval": ("Approval wait time", "approval waits are not recorded yet"),
}
_FROM = (
    " FROM model_calls m LEFT JOIN runs r ON r.run_id = m.run_id"
    " WHERE m.at >= :start AND m.at < :end AND (:user IS NULL OR m.user_id = :user)"
)
_BUCKET = "CAST((m.at - :origin) / :size AS INTEGER)"
_DEP = "COALESCE(r.deployment_id, 0)"
_OK = " AND m.outcome = 'ok'"
_CHAT_OK = _OK + " AND m.function = 'chat_turn'"
_STREAMED = _OK + " AND m.ttft_ms IS NOT NULL"
_SPEED = _STREAMED + " AND m.output_tokens IS NOT NULL AND m.duration_ms > m.ttft_ms"


def _label(key: str) -> str:
    return PROVIDER_LABELS.get(key) or key.replace("_", " ").capitalize()


def _stamp(ts: float) -> str:
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def _p(entry: dict | None, pct: int):
    """A percentile of one group: null when unknown, and for p95 under the minimum sample count."""
    if not entry or entry.get(pct) is None or (pct == 95 and entry["n"] < MIN_PERCENTILE_SAMPLES):
        return None
    return entry[pct]


def _kpi(id: str, label: str, value, unit: str, samples: int, reason: str | None = None) -> dict:
    kpi: dict[str, Any] = {"id": id, "label": label, "value": value, "unit": unit, "samples": samples}
    if value is None:
        kpi["reason"] = reason or NO_DATA
    return kpi


def _percentile_kpi(id: str, label: str, entry: dict | None, pct: int, what: str) -> dict:
    n = entry["n"] if entry else 0
    value = _p(entry, pct)
    reason = f"no {what} recorded" if not n else FEW_SAMPLES
    return _kpi(id, label, value, "ms", n, reason)


class _Acc:
    """Additive sums of the calls of one group (a point, a function or a provider)."""

    FIELDS = ("n", "ok", "error", "cancelled", "abandoned", "in_sum", "in_n", "out_sum", "out_n", "cached_sum", "cached_n",
              "reasoning_sum", "reasoning_n", "cost_sum", "cost_n", "unknown")

    def __init__(self) -> None:
        for f in self.FIELDS:
            setattr(self, f, 0)
        self.first_at = math.inf

    def add(self, row: dict) -> None:
        for f in self.FIELDS:
            value = row[f]
            setattr(self, f, getattr(self, f) + (value if f.endswith("_sum") else int(value)))  # counts stay whole numbers
        self.first_at = min(self.first_at, row["first_at"])

    @property
    def known(self) -> int:
        """Calls that reported at least one token count."""
        return self.n - self.unknown

    @property
    def tokens(self) -> float | None:
        """Input plus output as reported; None when no call in the group reported either."""
        return self.in_sum + self.out_sum if self.in_n + self.out_n else None


_AGG = (
    f"SELECT {_BUCKET} AS b, {_DEP} AS dep, m.function AS fn, m.provider AS prov, count(*) AS n,"
    " total(m.outcome = 'ok') AS ok, total(m.outcome = 'error') AS error, total(m.outcome = 'cancelled') AS cancelled,"
    " total(m.outcome = 'abandoned') AS abandoned, total(m.input_tokens) AS in_sum, count(m.input_tokens) AS in_n,"
    " total(m.output_tokens) AS out_sum, count(m.output_tokens) AS out_n, total(m.cached_tokens) AS cached_sum,"
    " count(m.cached_tokens) AS cached_n, total(m.reasoning_tokens) AS reasoning_sum, count(m.reasoning_tokens) AS reasoning_n,"
    " total(m.cost_usd) AS cost_sum, count(m.cost_usd) AS cost_n,"
    " total(m.input_tokens IS NULL AND m.output_tokens IS NULL) AS unknown, min(m.at) AS first_at"
    + _FROM + " GROUP BY b, dep, fn, prov"
)


class _Window:
    """What the four sections need about one window: sums per point, function and provider, and percentile queries."""

    def __init__(self, conn, start: float, end: float, user: str | None) -> None:
        self.conn, self.start, self.end = conn, start, end
        self.size = choose_bucket_seconds(end - start)
        self.origin = math.floor(start / self.size) * self.size
        self.params = {"start": start, "end": end, "size": self.size, "origin": self.origin, "user": user}
        cur = conn.execute(_AGG, self.params)
        names = [c[0] for c in cur.description]
        self.total = _Acc()
        self.points: dict[tuple[int, int], _Acc] = defaultdict(_Acc)
        self.by_fn: dict[tuple[int, int], dict[str, _Acc]] = defaultdict(lambda: defaultdict(_Acc))
        self.by_prov: dict[tuple[int, int], dict[str, _Acc]] = defaultdict(lambda: defaultdict(_Acc))
        for values in cur.fetchall():
            row = dict(zip(names, values))
            key = (row["b"], row["dep"])
            for acc in (self.total, self.points[key], self.by_fn[key][row["fn"]], self.by_prov[key][row["prov"]]):
                acc.add(row)
        self.layout = Layout({k: acc.first_at for k, acc in self.points.items()}, self.origin, self.size, start, end)
        self.markers = deployment_markers(conn, start, end)

    def percentiles(self, where: str, value: str, extra: str | None = None, by_point: bool = True) -> dict[tuple, dict]:
        """Exact nearest-rank p50 and p95 of `value` computed from the stored rows inside SQL.

        Keys are (bucket, deployment[, extra]) per point, or (extra,) / () over the whole window.
        """
        keys = ([_BUCKET, _DEP] if by_point else []) + ([extra] if extra else [])
        cols = ", ".join(f"{k} AS k{i}" for i, k in enumerate(keys)) + (", " if keys else "")
        part = "PARTITION BY " + ", ".join(f"k{i}" for i in range(len(keys))) if keys else ""
        names = "".join(f"k{i}, " for i in range(len(keys)))
        cur = self.conn.execute(
            f"WITH base AS (SELECT {cols}{value} AS v{_FROM}{where}),"
            f" ranked AS (SELECT {names}v, row_number() OVER ({part} ORDER BY v) AS rn, count(*) OVER ({part}) AS cnt FROM base)"
            f" SELECT {names}cnt, rn, v FROM ranked WHERE rn IN ((cnt * 50 + 99) / 100, (cnt * 95 + 99) / 100)",
            self.params,
        )
        out: dict[tuple, dict] = {}
        for *key, cnt, rn, v in cur.fetchall():
            entry = out.setdefault(tuple(key), {"n": cnt})
            for pct in (50, 95):
                if rn == rank(cnt, pct):
                    entry[pct] = v
        return out

    @property
    def stacked(self) -> str:
        return "stacked_bar" if (self.end - self.start) / 86400 <= 14 else "stacked_area"

    @property
    def common(self) -> dict:
        return {"bucket": bucket_name(self.size), "markers": self.markers}

    @property
    def note(self) -> str | None:
        return f"showing the latest {MAX_POINTS} points" if self.layout.truncated else None


class CallsSections:
    """The four model call sections; mixed into the store-backed source, which provides `self._store`."""

    def _calls(self, section: str, filters: MetricsFilter, build) -> dict:
        start, end = cut_span(filters.start, filters.end)
        with self._store.reader() as conn:
            win = _Window(conn, start, end, filters.user)
            if not win.total.n:
                return self._calls_empty(section)
            return build(win)

    @staticmethod
    def _calls_empty(section: str) -> dict:
        title, unit = {
            "overview": ("Tokens by function", "tokens"), "tokens": ("Tokens by function", "tokens"),
            "performance": ("Response time", "ms"), "errors": ("Errors by type", "count"),
        }[section]
        kpis = {
            "overview": [("tokens", "Tokens", "tokens"), ("errors", "Errors", "count"), ("calls", "Model calls", "count"),
                         ("latency", "Median reply time", "ms")],
            "tokens": [("tokens", "Tokens", "tokens"), ("unknown_usage", "Calls without usage", "count")],
            "performance": [("response_p50_ms", "Reply time p50", "ms"), ("response_p95_ms", "Reply time p95", "ms")],
            "errors": [("errors", "Errors", "count"), ("error_rate", "Error rate", "percent")],
        }[section]
        return {"kpis": [_kpi(i, label, None, u, 0) for i, label, u in kpis], "tables": [],
                "charts": [empty_chart(f"{section}_empty", title, NO_DATA, unit=unit)]}

    # ------------------------------------------------------------------ tokens
    @staticmethod
    def _ranked(groups: dict) -> list[str]:
        totals: dict[str, float] = defaultdict(float)
        for per in groups.values():
            for name, acc in per.items():
                totals[name] += acc.tokens or 0
        return sorted(totals, key=lambda n: (-totals[n], n))

    @staticmethod
    def _token_series(win: _Window, groups: dict, names: list[str]) -> list[dict]:
        def at(name):
            return lambda k: groups[k][name].tokens if name in groups[k] else None
        return [win.layout.series(n, _label(n), at(n)) for n in names]

    def _tokens_by_function(self, win: _Window, cid: str) -> dict:
        names = self._ranked(win.by_fn)
        return make_chart(cid, "Tokens by function", win.stacked, "time", "tokens", self._token_series(win, win.by_fn, names),
                          stack="absolute", subtitle=self._token_subtitle(win), **win.common)

    @staticmethod
    def _token_subtitle(win: _Window) -> str:
        """The usage caveat (with the count when some calls reported none) and, when cut, the truncation note."""
        unknown = int(win.total.unknown)
        text = (f"Input plus output; {unknown} calls without usage not counted" if unknown
                else "Input plus output")
        return f"{text}; {win.note}" if win.note else text

    @staticmethod
    def _tokens_kpis(win: _Window) -> list[dict]:
        t = win.total
        return [
            _kpi("tokens", "Tokens", t.tokens, "tokens", t.known, "no call reported token usage"),
            _kpi("input_tokens", "Input tokens", t.in_sum if t.in_n else None, "tokens", t.in_n, "no call reported input tokens"),
            _kpi("output_tokens", "Output tokens", t.out_sum if t.out_n else None, "tokens", t.out_n, "no call reported output tokens"),
            _kpi("cached_tokens", "Cached input tokens", t.cached_sum if t.cached_n else None, "tokens", t.cached_n,
                 "no provider reported cached tokens"),
            _kpi("reasoning_tokens", "Reasoning tokens", t.reasoning_sum if t.reasoning_n else None, "tokens", t.reasoning_n,
                 "no provider reported reasoning tokens"),
            _kpi("unknown_usage", "Calls without usage", t.unknown, "count", t.n),
            _kpi("cost", "Cost reported by providers", t.cost_sum if t.cost_n else None, "usd", t.cost_n,
                 "no provider reported a cost"),
        ]

    def tokens(self, filters: MetricsFilter) -> dict:
        def build(win: _Window) -> dict:
            lay = win.layout

            def column(total: str, count: str):
                return lambda k: getattr(win.points[k], total) if getattr(win.points[k], count) else None

            io = [lay.series("input", "Input", column("in_sum", "in_n")), lay.series("output", "Output", column("out_sum", "out_n"))]
            if win.total.cached_n:
                io.append(lay.series("cached", "Cached (part of input)", column("cached_sum", "cached_n")))
            if win.total.reasoning_n:
                io.append(lay.series("reasoning", "Reasoning (part of output)", column("reasoning_sum", "reasoning_n")))
            fns, provs = self._ranked(win.by_fn), self._ranked(win.by_prov)
            unknown = [lay.series(n, _label(n), lambda k, n=n: win.by_fn[k][n].unknown if n in win.by_fn[k] else 0)
                       for n in sorted({f for per in win.by_fn.values() for f in per})]
            return {"kpis": self._tokens_kpis(win), "tables": [], "charts": [
                self._tokens_by_function(win, "tokens_area"),
                make_chart("tokens_provider", "Tokens by provider", "line", "time", "tokens", self._token_series(win, win.by_prov, provs),
                           subtitle="Input plus output", **win.common),
                make_chart("tokens_io", "Input, output, cache and reasoning", "line", "time", "tokens", io,
                           subtitle="Cached is part of input, reasoning of output: not stacked", **win.common),
                make_chart("tokens_share", "Share by function", "stacked_area", "time", "percent",
                           self._token_series(win, win.by_fn, fns), stack="normalized", subtitle="Normalized to 100%", **win.common),
                make_chart("tokens_unknown", "Calls without reported usage", win.stacked, "time", "count", unknown, stack="absolute",
                           subtitle="Counted apart, never as 0 tokens", **win.common),
            ]}
        return self._calls("tokens", filters, build)

    # ------------------------------------------------------------------ errors
    def _error_series(self, win: _Window) -> list[dict]:
        counts: dict[str, dict[tuple, int]] = defaultdict(dict)
        for b, dep, etype, n in win.conn.execute(
            f"SELECT {_BUCKET}, {_DEP}, m.error_type, count(*){_FROM} AND m.outcome = 'error' GROUP BY 1, 2, 3", win.params,
        ):
            counts[etype][(b, dep)] = n
        order = sorted(counts, key=lambda t: (-sum(counts[t].values()), t))
        return [win.layout.series(t, t, lambda k, t=t: counts[t].get(k, 0)) for t in order]

    @staticmethod
    def _outcome_series(win: _Window) -> list[dict]:
        return [win.layout.series(key, label, lambda k, key=key: getattr(win.points[k], key))
                for key, label in (("error", "Error"), ("cancelled", "Cancelled"), ("abandoned", "Abandoned")) if getattr(win.total, key)]

    @staticmethod
    def _issues_table(win: _Window) -> dict:
        rows = win.conn.execute(
            "SELECT m.error_type, m.function, m.provider, count(*) AS n, min(m.at), max(m.at), COALESCE(r.version, 'unknown')"
            f"{_FROM} AND m.outcome = 'error' GROUP BY m.error_type, m.function, m.provider, r.version"
            f" ORDER BY n DESC, m.error_type, m.function, m.provider, r.version LIMIT {MAX_TABLE_ROWS}", win.params,
        ).fetchall()
        return {"id": "issues", "title": "Grouped errors",
                "columns": ["Error type", "Function", "Provider", "Count", "First seen", "Last seen", "Version"],
                "rows": [[t, fn, _label(p), n, _stamp(a), _stamp(z), v] for t, fn, p, n, a, z, v in rows]}

    def errors(self, filters: MetricsFilter) -> dict:
        def build(win: _Window) -> dict:
            t, by_type = win.total, self._error_series(win)
            failed = t.error + t.cancelled + t.abandoned
            return {"kpis": [
                _kpi("errors", "Errors", t.error, "count", t.n),
                _kpi("error_rate", "Error rate", ratio(t.error, t.n, 100), "percent", t.n),
                _kpi("cancelled", "Cancelled", t.cancelled, "count", t.n),
                _kpi("abandoned", "Abandoned", t.abandoned, "count", t.n),
            ], "tables": [self._issues_table(win)] if t.error else [], "charts": [
                make_chart("errors_time", "Errors by type", win.stacked, "time", "count", by_type, stack="absolute",
                           empty_reason=None if by_type else "no errors in this window", subtitle=win.note, **win.common),
                make_chart("errors_outcome", "Errors, cancelled and abandoned calls", win.stacked, "time", "count",
                           self._outcome_series(win), stack="absolute", empty_reason=None if failed else "no failed calls in this window",
                           subtitle="Cancelled and abandoned are not provider errors", **win.common),
            ]}
        return self._calls("errors", filters, build)

    # ------------------------------------------------------------------ performance
    @staticmethod
    def _speed(win: _Window) -> dict[tuple, tuple[float | None, int]]:
        """Output tokens per second of generation per point and provider: sum(output) / sum(duration - first token)."""
        rows = win.conn.execute(
            f"SELECT {_BUCKET} AS b, {_DEP} AS dep, m.provider AS prov, total(m.output_tokens), total(m.duration_ms - m.ttft_ms),"
            f" count(*){_FROM}{_SPEED} GROUP BY b, dep, prov", win.params).fetchall()
        return {tuple(r[:-3]): (ratio(r[-3], r[-2] / 1000), r[-1]) for r in rows}

    def performance(self, filters: MetricsFilter) -> dict:
        def build(win: _Window) -> dict:
            lay = win.layout
            resp = win.percentiles(_CHAT_OK, "m.duration_ms")
            ttft = win.percentiles(_STREAMED, "m.ttft_ms", extra="m.provider")
            speed = self._speed(win)
            all_resp = win.percentiles(_CHAT_OK, "m.duration_ms", by_point=False).get(())
            all_ttft = win.percentiles(_STREAMED, "m.ttft_ms", by_point=False).get(())
            # one rate over every provider: pooled sums, not an average of the provider rates
            pooled = win.conn.execute(
                f"SELECT total(m.output_tokens), total(m.duration_ms - m.ttft_ms), count(*){_FROM}{_SPEED}", win.params).fetchone()
            kpis = [
                _percentile_kpi("response_p50_ms", "Reply time p50", all_resp, 50, "finished chat reply"),
                _percentile_kpi("response_p95_ms", "Reply time p95", all_resp, 95, "finished chat reply"),
                _percentile_kpi("ttft_p50_ms", "Time to first token p50", all_ttft, 50, "first-token time"),
                _percentile_kpi("ttft_p95_ms", "Time to first token p95", all_ttft, 95, "first-token time"),
                _kpi("output_speed", "Output tokens per second", ratio(pooled[0], pooled[1] / 1000) if pooled[2] else None, "rate",
                     pooled[2], "no call knows both its output tokens and its first-token time"),
            ]
            providers = sorted({k[2] for k in ttft} | {k[2] for k in speed}, key=lambda p: (_label(p), p))
            ttft_series = [lay.series(p, _label(p), lambda k, p=p: _p(ttft.get((*k, p)), 50), gaps=True) for p in providers]
            speed_series = [lay.series(p, _label(p), lambda k, p=p: (speed.get((*k, p)) or (None, 0))[0], gaps=True) for p in providers]
            ttft_series = [s for s in ttft_series if any(y is not None for _, y in s["points"])]
            speed_series = [s for s in speed_series if any(y is not None for _, y in s["points"])]
            replies = lambda k: win.by_fn[k]["chat_turn"].ok if "chat_turn" in win.by_fn[k] else 0
            charts = [
                make_chart("perf_response", "Response time", "line", "time", "ms", [
                    lay.series("median", "Median", lambda k: _p(resp.get(k), 50), gaps=True),
                    lay.series("p95", "95th percentile", lambda k: _p(resp.get(k), 95), gaps=True)],
                    subtitle="Chat replies that finished; p95 hidden under 5 samples", **win.common),
                make_chart("perf_ttft", "Time to first token", "line", "time", "ms", ttft_series,
                           empty_reason=None if ttft_series else "no streaming call reported a first-token time",
                           subtitle="Median per provider, streaming calls only", **win.common),
                make_chart("perf_speed", "Output speed", "line", "time", "rate", speed_series, y_label="tokens/s",
                           empty_reason=None if speed_series else "no call knows both its output tokens and its first-token time",
                           subtitle="Output tokens per second after the first token, per provider", **win.common),
            ]
            charts += [empty_chart(cid, title, "not available: " + why, unit="ms") for cid, (title, why) in NOT_INSTRUMENTED_CHARTS.items()]
            charts.append(make_chart("perf_samples", "Samples per bucket", "bar", "time", "count", [lay.series("samples", "Replies", replies)],
                                     subtitle="Low-volume buckets give weak percentiles", **win.common))
            return {"kpis": kpis, "tables": [], "charts": charts}
        return self._calls("performance", filters, build)

    # ------------------------------------------------------------------ overview
    def overview(self, filters: MetricsFilter) -> dict:
        def build(win: _Window) -> dict:
            resp = win.percentiles(_CHAT_OK, "m.duration_ms")
            all_resp = win.percentiles(_CHAT_OK, "m.duration_ms", by_point=False).get(())
            t, by_type = win.total, self._error_series(win)
            return {"kpis": [
                _kpi("tokens", "Tokens", t.tokens, "tokens", t.known, "no call reported token usage"),
                _kpi("errors", "Errors", t.error, "count", t.n),
                _kpi("calls", "Model calls", t.n, "count", t.n),
                _percentile_kpi("latency", "Median reply time", all_resp, 50, "finished chat reply"),
                _kpi("chats", "Active chats", None, "count", 0, NOT_CHAT_DATA),
            ], "tables": [], "charts": [
                self._tokens_by_function(win, "tokens_by_function"),
                make_chart("errors_by_type", "Errors by type", win.stacked, "time", "count", by_type, stack="absolute",
                           empty_reason=None if by_type else "no errors in this window", **win.common),
                make_chart("overview_response", "Median response time", "line", "time", "ms",
                           [win.layout.series("median", "Median", lambda k: _p(resp.get(k), 50), gaps=True)],
                           subtitle="Chat replies that finished", **win.common),
            ]}
        return self._calls("overview", filters, build)
