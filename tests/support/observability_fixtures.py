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
            make_chart("disk_io", "Disk throughput", "line", "time", "bytes", [], empty_reason="not available on this platform"),
        ]}

    def deployments(self, filters: MetricsFilter) -> dict:
        marks = self._markers(filters)
        rows = [[m["at"][:10], m["label"], "deployed"] for m in marks]
        return {"kpis": [], "tables": [{"id": "deploys", "title": "Deployments", "columns": ["Date", "Version", "Result"], "rows": rows}],
                "charts": [make_chart("deploy_tokens", "Tokens around releases", "line", "time", "tokens",
                                      self._series("dep", ("chat",), filters, 100_000), markers=marks, bucket=filters.bucket)]}
