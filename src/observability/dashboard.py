"""The admin dashboard payload: a section of a `MetricsSource` with every chart validated and drawn."""
from __future__ import annotations

from src.observability.charts import format_number, validate_chart
from src.observability.render_vegalite import render
from src.observability.source import SECTIONS, MetricsFilter, MetricsSource


def build_section(source: MetricsSource, section: str, filters: MetricsFilter, theme: str = "") -> dict:
    if section not in SECTIONS:
        raise ValueError(f"unknown dashboard section {section!r}: use one of {', '.join(SECTIONS)}")
    data = getattr(source, section)(filters)
    charts = []
    for spec in data.get("charts", []):
        validate_chart(spec)
        charts.append({"spec": spec, "svg": render(spec, theme)})
    kpis = [{**kpi, "text": format_number(kpi.get("value"), kpi.get("unit", "count"))} for kpi in data.get("kpis", [])]
    return {"section": section, "filters": filters.as_dict(), "kpis": kpis, "charts": charts, "tables": data.get("tables", [])}
