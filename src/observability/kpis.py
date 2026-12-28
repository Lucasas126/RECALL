"""KPI and percentile helpers shared by the dashboard sections: unknown stays null with a reason, p95 needs five samples."""
from __future__ import annotations

from typing import Any, Final

from src.observability.buckets import MIN_PERCENTILE_SAMPLES
from src.observability.source import NO_DATA

FEW_SAMPLES: Final = f"fewer than {MIN_PERCENTILE_SAMPLES} samples"


def percentile_of(entry: dict | None, pct: int):
    """A percentile of one group: null when unknown, and for p95 under the minimum sample count."""
    if not entry or entry.get(pct) is None or (pct == 95 and entry["n"] < MIN_PERCENTILE_SAMPLES):
        return None
    return entry[pct]


def kpi(id: str, label: str, value, unit: str, samples: int, reason: str | None = None) -> dict:
    item: dict[str, Any] = {"id": id, "label": label, "value": value, "unit": unit, "samples": samples}
    if value is None:
        item["reason"] = reason or NO_DATA
    return item


def percentile_kpi(id: str, label: str, entry: dict | None, pct: int, what: str) -> dict:
    n = entry["n"] if entry else 0
    reason = f"no {what} recorded" if not n else FEW_SAMPLES
    return kpi(id, label, percentile_of(entry, pct), "ms", n, reason)
