"""Where the dashboard gets its numbers: the `MetricsSource` protocol and the `NullSource` used until metrics are recorded."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Final, Protocol

from src.observability.charts import empty_chart

NO_DATA: Final = "no data recorded yet"
SECTIONS: Final = ("overview", "tokens", "performance", "errors", "system", "deployments", "network")
VARIANTS: Final = ("provider", "model")
RANGES: Final = {"7d": (7, "day"), "30d": (30, "day"), "90d": (90, "week"), "1y": (365, "week")}


@dataclass(frozen=True)
class MetricsFilter:
    """What the dashboard asks for: one user (None = everyone), a time window and the bucket size."""

    user: str | None
    start: datetime
    end: datetime
    bucket: str
    windows: tuple[tuple[datetime, datetime], tuple[datetime, datetime]] | None = None  # network: windows A and B inside start..end
    overlay: bool = False  # draw B over A by relative time instead of the absolute timeline
    variant: str = "provider"  # tokens: which breakdown the token and cache charts carry, "provider" or "model"

    @classmethod
    def for_range(cls, range_key: str, user: str | None = None, now: datetime | None = None) -> "MetricsFilter":
        if range_key not in RANGES:
            raise ValueError(f"unknown range {range_key!r}: use one of {', '.join(RANGES)}")
        days, bucket = RANGES[range_key]
        end = (now or datetime.now(timezone.utc)).replace(microsecond=0)
        return cls(user=user or None, start=end - timedelta(days=days), end=end, bucket=bucket)

    def as_dict(self) -> dict:
        return {"user": self.user, "start": self.start.isoformat(), "end": self.end.isoformat(), "bucket": self.bucket}


class MetricsSource(Protocol):
    """The source owns how dense a chart is: it picks `bucket` handling and `kind` (bars for a week of days, stacked areas
    for longer windows); the renderer draws what the spec says. Each method returns `{"kpis": [{id, label, value, unit}], "charts": [ChartSpec], "tables": [{id, title, columns, rows}]}`."""

    def overview(self, filters: MetricsFilter) -> dict: ...
    def tokens(self, filters: MetricsFilter) -> dict: ...
    def performance(self, filters: MetricsFilter) -> dict: ...
    def errors(self, filters: MetricsFilter) -> dict: ...
    def system(self, filters: MetricsFilter) -> dict: ...
    def deployments(self, filters: MetricsFilter) -> dict: ...
    def network(self, filters: MetricsFilter) -> dict: ...


class NullSource:
    """No metrics are recorded yet: every section is empty and says so."""

    _TITLES = {
        "overview": ("Tokens per day", "tokens"), "tokens": ("Tokens by function", "tokens"),
        "performance": ("Response time", "ms"), "errors": ("Errors", "count"), "system": ("Memory", "bytes"), "deployments": ("Deployments", "count"), "network": ("Downloaded bytes", "bytes"),
    }

    def _empty(self, section: str) -> dict:
        title, unit = self._TITLES[section]
        return {"kpis": [], "tables": [], "charts": [empty_chart(f"{section}_empty", title, NO_DATA, unit=unit)]}

    def overview(self, filters: MetricsFilter) -> dict:
        return self._empty("overview")

    def tokens(self, filters: MetricsFilter) -> dict:
        return self._empty("tokens")

    def performance(self, filters: MetricsFilter) -> dict:
        return self._empty("performance")

    def errors(self, filters: MetricsFilter) -> dict:
        return self._empty("errors")

    def system(self, filters: MetricsFilter) -> dict:
        return self._empty("system")

    def deployments(self, filters: MetricsFilter) -> dict:
        return self._empty("deployments")

    def network(self, filters: MetricsFilter) -> dict:
        return self._empty("network")
