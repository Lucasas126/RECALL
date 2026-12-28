"""Performance charts, KPIs and tables over `agent_steps`: associative lookups, tool execution and approvals.

Same rules as the call sections: aggregates computed in SQL on the read-only connection, server buckets, deployment
splits, unknown stays null (never 0), nearest-rank percentiles and a p95 only from five samples.
`win` is the calls window (connection, bucket parameters, markers and the user filter are shared with it).
"""
from __future__ import annotations

import math
from collections import defaultdict
from typing import Final

from src.observability.buckets import MAX_POINTS, Layout, ratio, rank
from src.observability.charts import make_chart
from src.observability.kpis import kpi as _kpi, percentile_of as _p

MAX_TABLE_ROWS: Final = 50
OUTCOME_LABELS: Final = {
    "declined": "No lookup needed", "discarded": "Query discarded", "no_match": "No matches", "found": "Found",
    "error": "Error", "cancelled": "Cancelled",
}
APPROVAL_COLUMNS: Final = (
    ("user_approved", "Approved by user"), ("denied", "Denied"), ("timed_out", "Timed out"), ("cancelled", "Cancelled"),
    ("shutdown", "Shutdown"), ("approved", "Reviewer approved"), ("escalated", "Reviewer escalated"), ("error", "Error"),
)
APPROVAL_KIND_LABELS: Final = {
    "local": "Local", "sandbox": "Sandbox", "machine": "Machine", "internal": "Internal", "reviewer": "Reviewer",
}
_DECIDED: Final = ("user_approved", "denied", "approved", "escalated")
_FROM = (
    " FROM agent_steps a LEFT JOIN runs r ON r.run_id = a.run_id"
    " WHERE a.at >= :start AND a.at < :end AND (:user IS NULL OR a.user_id = :user)"
)
_BUCKET = "CAST((a.at - :origin) / :size AS INTEGER)"
_DEP = "COALESCE(r.deployment_id, 0)"
_REVIEWER = "a.kind = 'reviewer'"
_IN = lambda values: "(" + ", ".join(f"'{v}'" for v in values) + ")"  # closed enum values only, never user text


def _percentiles(win, where: str, extra: str | None = None, by_point: bool = True) -> dict[tuple, dict]:
    """Exact nearest-rank p50 and p95 of the step durations; keys are (bucket, deployment[, extra]) or (extra,) / ()."""
    keys = ([_BUCKET, _DEP] if by_point else []) + ([extra] if extra else [])
    cols = ", ".join(f"{k} AS k{i}" for i, k in enumerate(keys)) + (", " if keys else "")
    names = "".join(f"k{i}, " for i in range(len(keys)))
    part = "PARTITION BY " + ", ".join(f"k{i}" for i in range(len(keys))) if keys else ""
    cur = win.conn.execute(
        f"WITH base AS (SELECT {cols}a.duration_ms AS v{_FROM} AND {where}),"
        f" ranked AS (SELECT {names}v, row_number() OVER ({part} ORDER BY v) AS rn, count(*) OVER ({part}) AS cnt FROM base)"
        f" SELECT {names}cnt, rn, v FROM ranked WHERE rn IN ((cnt * 50 + 99) / 100, (cnt * 95 + 99) / 100)", win.params,
    )
    out: dict[tuple, dict] = {}
    for *key, cnt, rn, v in cur.fetchall():
        entry = out.setdefault(tuple(key), {"n": cnt})
        for pct in (50, 95):
            if rn == rank(cnt, pct):
                entry[pct] = v
    return out


def _counts(win, where: str, group: str) -> dict[tuple, list]:
    """(bucket, deployment, group) -> [rows, sum of count, first at]."""
    cur = win.conn.execute(
        f"SELECT {_BUCKET} AS b, {_DEP} AS dep, {group} AS g, count(*), total(a.count), min(a.at){_FROM} AND {where} GROUP BY b, dep, g",
        win.params)
    return {(b, dep, g): [n, int(total), first] for b, dep, g, n, total, first in cur.fetchall()}


def _firsts(win, where: str) -> dict[tuple, list]:
    """The points that hold at least one step of `where`: (bucket, deployment, 0) -> [rows, 0, first at]."""
    return _counts(win, where, "0")


def _layout(win, *sources: dict) -> Layout:
    firsts: dict[tuple[int, int], float] = {}
    for source in sources:
        for (b, dep, _g), (_n, _t, first) in source.items():
            firsts[(b, dep)] = min(firsts.get((b, dep), math.inf), first)
    return Layout(firsts, win.origin, win.size, win.start, win.end)


def _subtitle(text: str, lay: Layout) -> str:
    return f"{text}; showing the latest {MAX_POINTS} points" if lay.truncated else text


def _percentile_series(lay: Layout, key: str, label: str, table: dict, pct: int, extra=None) -> dict:
    return lay.series(key, label, lambda k: _p(table.get((*k, *extra)) if extra else table.get(k), pct), gaps=True)


def _live(series: list[dict]) -> list[dict]:
    return [s for s in series if any(y is not None for _, y in s["points"])]


# ---------------------------------------------------------------------- associative
def _memory_latency(win) -> dict:
    finished = "a.step = 'associative' AND a.outcome IN ('declined', 'discarded', 'no_match', 'found')"
    search = "a.step = 'associative_search' AND a.outcome = 'ok'"
    whole, by_mode, found = _percentiles(win, finished), _percentiles(win, finished, "a.kind"), _percentiles(win, search)
    lay = _layout(win, _firsts(win, finished), _firsts(win, search))
    modes = sorted({k[2] for k in by_mode})
    series: list[dict] = []
    if len(modes) > 1:
        for mode in modes:
            series += [_percentile_series(lay, f"{mode}_p50", f"{mode.capitalize()} median", by_mode, 50, (mode,)),
                       _percentile_series(lay, f"{mode}_p95", f"{mode.capitalize()} p95", by_mode, 95, (mode,))]
    else:
        series += [_percentile_series(lay, "p50", "Median", whole, 50), _percentile_series(lay, "p95", "95th percentile", whole, 95)]
    series.append(_percentile_series(lay, "search_p95", "Index search p95", found, 95))
    series = _live(series)
    return make_chart("perf_memory_latency", "Associative memory latency", "line", "time", "ms", series,
                      empty_reason=None if series else "no finished associative lookup recorded",
                      subtitle=_subtitle("Whole lookup (query model, search, selection); p95 hidden under 5 samples", lay),
                      **win.common)


def _memory_outcomes(win) -> tuple[dict, list[dict]]:
    where = "a.step = 'associative'"
    table = _counts(win, where, "a.outcome")
    lay = _layout(win, table)
    present = [o for o in OUTCOME_LABELS if any(k[2] == o for k in table)]
    series = [lay.series(o, OUTCOME_LABELS[o], lambda k, o=o: table[(*k, o)][0] if (*k, o) in table else 0) for o in present]
    chart = make_chart("perf_memory_outcomes", "Associative lookup outcomes", win.stacked, "time", "count", series, stack="absolute",
                       empty_reason=None if series else "no associative lookup recorded",
                       subtitle=_subtitle("Lookups per outcome", lay), **win.common)
    total = defaultdict(lambda: [0, 0])  # outcome -> [lookups, fragments]
    for (_b, _d, outcome), (n, fragments, _f) in table.items():
        total[outcome][0] += n
        total[outcome][1] += fragments
    found, no_match = total["found"], total["no_match"]
    uses = win.conn.execute(
        f"SELECT total(a.outcome = 'late'), count(*){_FROM} AND a.step = 'associative_use'", win.params).fetchone()
    kpis = [
        _kpi("fragments_per_found", "Fragments per found lookup", ratio(found[1], found[0]), "rate", found[0],
             "no lookup found fragments"),
        _kpi("late_hits", "Late hits", ratio(uses[0], uses[1], 100), "percent", uses[1], "no found lookup reached its turn yet"),
        _kpi("lookups_with_matches", "Lookups with matches", ratio(found[0], found[0] + no_match[0], 100), "percent",
             found[0] + no_match[0], "no lookup ran a search"),
    ]
    return chart, kpis


# ---------------------------------------------------------------------- tools
def _tools(win) -> tuple[dict, list[dict], dict | None]:
    done = "a.step = 'tool' AND a.outcome IN ('ok', 'error')"
    whole, by_kind = _percentiles(win, done), _percentiles(win, done, "a.kind", by_point=False)
    lay = _layout(win, _firsts(win, done))
    series = [_percentile_series(lay, "p50", "Median", whole, 50), _percentile_series(lay, "p95", "95th percentile", whole, 95)]
    chart = make_chart("perf_tools", "Tool execution time", "line", "time", "ms", _live(series),
                       empty_reason=None if any(whole) else "no finished tool call recorded",
                       subtitle=_subtitle("Without the wait for approval; ok and error calls; p95 hidden under 5 samples", lay),
                       **win.common)
    rows = win.conn.execute(
        f"SELECT a.kind, count(*), total(a.outcome = 'error'){_FROM} AND a.step = 'tool' GROUP BY a.kind", win.params).fetchall()
    calls = sum(n for _, n, _ in rows)
    errors = int(sum(e for _, _, e in rows))
    kpis = [_kpi("tool_error_share", "Tool error share", ratio(errors, calls, 100), "percent", calls, "no tool call recorded")]
    table = None
    if rows:
        ordered = sorted(rows, key=lambda r: (-r[1], r[0]))[:MAX_TABLE_ROWS]
        table = {"id": "tools", "title": "Tools by kind", "columns": ["Tool", "Calls", "p50 (ms)", "p95 (ms)", "Error share (%)"],
                 "rows": [[("MCP tools" if kind == "mcp" else kind), n, _p(by_kind.get((kind,)), 50), _p(by_kind.get((kind,)), 95),
                           round(err * 100 / n, 1)] for kind, n, err in ordered]}
    return chart, kpis, table


# ---------------------------------------------------------------------- approvals
def _approvals(win) -> tuple[dict, list[dict], dict | None]:
    decided = f"a.step = 'approval' AND a.outcome IN {_IN(_DECIDED)}"
    side = f"CASE WHEN {_REVIEWER} THEN 'reviewer' ELSE 'card' END"
    by_side = _percentiles(win, decided, side)
    lay = _layout(win, _firsts(win, decided))
    series = []
    for name, label in (("card", "Card"), ("reviewer", "Reviewer")):
        series += [_percentile_series(lay, f"{name}_p50", f"{label} median", by_side, 50, (name,)),
                   _percentile_series(lay, f"{name}_p95", f"{label} p95", by_side, 95, (name,))]
    series = _live(series)
    chart = make_chart("perf_approval", "Approval wait time", "line", "time", "ms", series,
                       empty_reason=None if series else "no decided approval recorded",
                       subtitle=_subtitle("Decided approvals: a person on a card, or the smart reviewer; timed-out and cancelled waits excluded",
                                          lay), **win.common)
    cards = _percentiles(win, f"{decided} AND NOT {_REVIEWER}", by_point=False).get((), None)
    kpis = [_kpi("card_wait_p50", "Median card wait", _p(cards, 50), "ms", cards["n"] if cards else 0, "no decided card approval recorded")]
    rows = win.conn.execute(f"SELECT a.kind, a.outcome, count(*){_FROM} AND a.step = 'approval' GROUP BY a.kind, a.outcome", win.params).fetchall()
    per_kind: dict[str, dict[str, int]] = defaultdict(dict)
    for kind, outcome, n in rows:
        per_kind[kind][outcome] = n
    table = None
    if per_kind:
        ordered = sorted(per_kind, key=lambda k: (-sum(per_kind[k].values()), k))[:MAX_TABLE_ROWS]
        table = {"id": "approvals", "title": "Approvals by kind", "columns": ["Kind", *(label for _, label in APPROVAL_COLUMNS)],
                 "rows": [[APPROVAL_KIND_LABELS.get(k, k), *(per_kind[k].get(o, 0) for o, _ in APPROVAL_COLUMNS)] for k in ordered]}
    return chart, kpis, table


def step_sections(win) -> dict:
    """The step charts of the Performance section (in grid order), their KPIs and tables."""
    latency = _memory_latency(win)
    outcomes, outcome_kpis = _memory_outcomes(win)
    tools, tool_kpis, tool_table = _tools(win)
    approvals, approval_kpis, approval_table = _approvals(win)
    return {"charts": [latency, outcomes, tools, approvals], "kpis": [*outcome_kpis, *tool_kpis, *approval_kpis],
            "tables": [t for t in (tool_table, approval_table) if t]}
