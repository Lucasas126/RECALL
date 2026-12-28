"""SyntheticSource: deterministic fictional metrics for tests and the demo; never part of the product."""
from __future__ import annotations

import random
from datetime import timedelta

from src.observability.charts import make_chart
from src.observability.source import MetricsFilter

FUNCTIONS = ("chat", "tools", "memory", "dream")
PROVIDERS = ("provider-a", "provider-b", "local")
ERROR_TYPES = ("timeout", "rate_limit", "tool_failed", "invalid_input")
USERS = ("user-a", "user-b")
LLM_PROVIDERS = {"openrouter": "OpenRouter", "claude_subscription": "Claude subscription", "chatgpt_subscription": "ChatGPT subscription"}
MIN_SAMPLES = 5  # below this a percentile means nothing: the point is a gap (None), never 0


def _steps(filters: MetricsFilter) -> list:
    step = timedelta(days=7 if filters.bucket == "week" else 1 if filters.bucket == "day" else 0.0416667)
    out, at = [], filters.start.replace(hour=0, minute=0, second=0)
    while at <= filters.end:
        out.append(at)
        at += step
    return out


def _stacked_kind(filters: MetricsFilter) -> str:
    """Bars read well for a week of days; longer windows would be thin slivers, so they stack as areas."""
    return "stacked_bar" if (filters.end - filters.start).days <= 14 else "stacked_area"


class SyntheticSource:
    def __init__(self, seed: int = 7) -> None:
        self.seed = seed

    def _rng(self, name: str, filters: MetricsFilter) -> random.Random:
        return random.Random(f"{self.seed}:{name}:{filters.user}:{filters.bucket}")

    def _series(self, name: str, keys, filters, scale: int, labels: dict | None = None) -> list[dict]:
        rng = self._rng(name, filters)
        factor = 0.4 if filters.user else 1.0
        result = []
        for key in keys:
            base = scale * rng.uniform(0.3, 1.0) * factor
            points = [[at.isoformat(), int(base * rng.uniform(0.4, 1.6))] for at in _steps(filters)]
            result.append({"key": key, "label": (labels or {}).get(key, key.replace("_", " ").title()), "points": points})
        return result

    def _markers(self, filters: MetricsFilter) -> list[dict]:
        steps = _steps(filters)
        marks = [(len(steps) // 3, "release", "Release 1.4.0"), (len(steps) * 2 // 3, "release", "Release 1.5.0")]
        return [{"at": steps[i].isoformat(), "label": label, "kind": kind} for i, kind, label in marks if steps]

    def _samples(self, filters: MetricsFilter) -> list[int]:
        """Requests per bucket; a few buckets are nearly empty so the gaps show."""
        rng = self._rng("samples", filters)
        factor = 0.4 if filters.user else 1.0
        counts = [int(rng.uniform(20, 120) * factor * (7 if filters.bucket == "week" else 1)) for _ in _steps(filters)]
        for i in range(2, len(counts), 7):
            counts[i] = rng.randint(0, MIN_SAMPLES - 1)
        return counts

    def _timing(self, name: str, keys, filters: MetricsFilter, base: float, labels: dict | None = None, spread: float = 0.35) -> list[dict]:
        """Median series in ms (or any unit) per key; one per key, a gap where the bucket had no samples."""
        rng = self._rng(name, filters)
        counts = self._samples(filters)
        result = []
        for key in keys:
            level = base * rng.uniform(0.6, 1.4)
            points = [[at.isoformat(), None if n == 0 else round(level * rng.uniform(1 - spread, 1 + spread), 1)]
                      for at, n in zip(_steps(filters), counts)]
            result.append({"key": key, "label": (labels or {}).get(key, key.replace("_", " ").title()), "points": points})
        return result

    def _response_time(self, filters: MetricsFilter) -> list[dict]:
        counts = self._samples(filters)
        median = self._timing("resp", ("median",), filters, 2400, {"median": "Median"})[0]
        rng = self._rng("resp95", filters)
        p95 = [[at, None if n < MIN_SAMPLES or m is None else round(m * rng.uniform(2.2, 3.4), 1)]
               for (at, m), n in zip(median["points"], counts)]
        return [median, {"key": "p95", "label": "95th percentile", "points": p95}]

    def performance(self, filters: MetricsFilter) -> dict:
        marks, bucket = self._markers(filters), filters.bucket
        counts = [[at.isoformat(), n] for at, n in zip(_steps(filters), self._samples(filters))]
        tool_keys = {"tool_execution": "Tool execution"}
        return {"kpis": [], "tables": [], "charts": [
            make_chart("perf_response", "Response time", "line", "time", "ms", self._response_time(filters), markers=marks, bucket=bucket,
                       subtitle="Median and p95 (p95 hidden under 5 samples)"),
            make_chart("perf_ttft", "Time to first token", "line", "time", "ms",
                       self._timing("ttft", tuple(LLM_PROVIDERS), filters, 900, LLM_PROVIDERS), subtitle="Median per provider",
                       markers=marks, bucket=bucket),
            make_chart("perf_speed", "Output speed", "line", "time", "count",
                       self._timing("speed", tuple(LLM_PROVIDERS), filters, 60, LLM_PROVIDERS), subtitle="Median tokens per second per provider",
                       markers=marks, bucket=bucket),
            make_chart("perf_memory_latency", "Associative memory latency", "line", "time", "ms",
                       self._timing("assoc", ("query_generation", "search"), filters, 400, {"query_generation": "Query generation", "search": "Search"}),
                       subtitle="Median", markers=marks, bucket=bucket),
            make_chart("perf_tools", "Tool execution time", "line", "time", "ms", self._timing("tools", tuple(tool_keys), filters, 1500, tool_keys),
                       subtitle="Median, without the wait for approval", markers=marks, bucket=bucket),
            make_chart("perf_approval", "Approval wait time", "line", "time", "ms",
                       self._timing("approval", ("approval_wait",), filters, 45_000, {"approval_wait": "Approval wait"}, spread=0.8),
                       subtitle="Median; a person deciding, not processing time", markers=marks, bucket=bucket),
            make_chart("perf_samples", "Samples per bucket", "bar", "time", "count", [{"key": "samples", "label": "Requests", "points": counts}],
                       subtitle="Low-volume buckets give weak percentiles", bucket=bucket),
        ]}

    def overview(self, filters: MetricsFilter) -> dict:
        tokens = self._series("fn", FUNCTIONS, filters, 120_000)
        errors = self._series("err", ERROR_TYPES, filters, 12)
        total = sum(p[1] for s in tokens for p in s["points"])
        failed = sum(p[1] for s in errors for p in s["points"])
        return {
            "kpis": [
                {"id": "tokens", "label": "Tokens", "value": total, "unit": "tokens"},
                {"id": "errors", "label": "Errors", "value": failed, "unit": "count"},
                {"id": "chats", "label": "Active chats", "value": 41 if not filters.user else 17, "unit": "count"},
                {"id": "latency", "label": "Median reply time", "value": 2400, "unit": "ms"},
            ],
            "charts": [
                make_chart("tokens_by_function", "Tokens by function", _stacked_kind(filters), "time", "tokens", tokens, stack="absolute",
                           markers=self._markers(filters), bucket=filters.bucket),
                make_chart("errors_by_type", "Errors by type", _stacked_kind(filters), "time", "count", errors, stack="absolute",
                           markers=self._markers(filters), bucket=filters.bucket),
                make_chart("overview_response", "Median response time", "line", "time", "ms", self._response_time(filters)[:1],
                           markers=self._markers(filters), bucket=filters.bucket),
            ],
            "tables": [],
        }

    def tokens(self, filters: MetricsFilter) -> dict:
        fn = self._series("fn", FUNCTIONS, filters, 120_000)
        prov = self._series("prov", PROVIDERS, filters, 90_000)
        io = self._series("io", ("input", "output", "cache_read"), filters, 100_000)
        return {"kpis": [], "tables": [], "charts": [
            make_chart("tokens_area", "Tokens by function", "stacked_area", "time", "tokens", fn, stack="absolute", bucket=filters.bucket,
                       markers=self._markers(filters)),
            make_chart("tokens_provider", "Tokens by provider", "line", "time", "tokens", prov, bucket=filters.bucket),
            make_chart("tokens_io", "Input, output and cache", _stacked_kind(filters), "time", "tokens", io, stack="absolute", bucket=filters.bucket),
            make_chart("tokens_share", "Share by function", "stacked_area", "time", "percent", fn, stack="normalized",
                       subtitle="Normalized to 100%", bucket=filters.bucket),
        ]}

    def errors(self, filters: MetricsFilter) -> dict:
        errors = self._series("err", ERROR_TYPES, filters, 12)
        rows = [["Request timed out", "timeout", 31, "user-a"], ["Provider rate limit", "rate_limit", 22, "user-b"],
                ["Tool exited with code 1", "tool_failed", 9, "user-a"]]
        return {"kpis": [], "charts": [
            make_chart("errors_time", "Errors by type", "line", "time", "count", errors, bucket=filters.bucket,
                       markers=self._markers(filters)),
        ], "tables": [{"id": "issues", "title": "Grouped issues", "columns": ["Issue", "Type", "Count", "Last user"], "rows": rows}]}

    def system(self, filters: MetricsFilter) -> dict:
        steps = _steps(filters)
        rng = self._rng("rss", filters)
        mem = [[at.isoformat(), 400_000_000 + int(rng.uniform(0, 120_000_000))] for at in steps]
        for i in range(len(mem) // 2, len(mem) // 2 + 2):
            mem[i][1] = None  # collector was not running: a gap, never zero
        restart = [{"at": steps[len(steps) // 2].isoformat(), "label": "Restart", "kind": "restart"}] if steps else []
        return {"kpis": [{"id": "uptime", "label": "Uptime", "value": 98.7, "unit": "percent"}], "tables": [], "charts": [
            make_chart("process_rss", "Process memory", "line", "time", "bytes", [{"key": "rss", "label": "RSS", "points": mem}],
                       markers=restart, bucket=filters.bucket),
        ]}

    def deployments(self, filters: MetricsFilter) -> dict:
        marks = self._markers(filters)
        rows = [[m["at"][:10], m["label"], "deployed"] for m in marks]
        return {"kpis": [], "tables": [{"id": "deploys", "title": "Deployments", "columns": ["Date", "Version", "Result"], "rows": rows}],
                "charts": [make_chart("deploy_tokens", "Tokens around releases", "line", "time", "tokens",
                                      self._series("dep", ("chat",), filters, 100_000), markers=marks, bucket=filters.bucket)]}

    def network(self, filters: MetricsFilter) -> dict:
        steps = _steps(filters)
        return {"kpis": [], "tables": [], "charts": [
            make_chart("net_bytes_route", "Response bytes by route group", "line", "time", "bytes",
                       self._series("net", ("chats", "static"), filters, 5_000_000), bucket=filters.bucket),
        ] if steps else []}
