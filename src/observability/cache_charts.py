"""Tokens section, prompt-cache part: tokens, reuse and retention by (provider, model), computed in SQL over `model_calls`.

The unit of comparison is the pair (provider, vetted model id): the same model id on two providers is two pairs, and a
call without a recorded model is the "model not recorded" pair of its own provider, never merged with another provider.
Every figure is a weighted sum, never an average of ratios, and a figure nobody reported is null, never 0:
- Reuse = sum(cache read) / sum(input) over successful chat and task worker calls that reported BOTH (matched figures only).
- Retention (estimated) = sum(min(read, prior)) / sum(prior) over calls whose class is `comparable` only. The prior is the
  previous call's cache read + write (Anthropic) or its whole input (OpenAI proxy), so the two bases are never pooled in one
  retention figure. Retention is an estimate: the denominator is what the previous call could have left in the cache.
- A full loss is a comparable call that read 0; a partial loss read more than 0 but under 95% of the prior (provisional: a
  short gap or an eviction cannot be told apart from a prompt change).
Each Agent (a chat, a task worker) has its own chain, so the two functions never share a baseline; they are summed together
and listed apart in the function table.
Cardinality is bounded: charts show the top pairs by tokens plus one "Other" series, the breakdown table the top rows.
"""
from __future__ import annotations

from collections import defaultdict
from typing import Final

from src.observability.buckets import ratio
from src.observability.charts import empty_chart, format_number, make_chart
from src.observability.kpis import kpi as _kpi

MAX_PAIRS: Final = 10  # series per chart before the rest is folded into "Other"
MAX_TABLE_ROWS: Final = 50
PARTIAL_BELOW: Final = 95  # percent: a comparable call under it, but above 0, is a partial loss
OTHER_KEY: Final = "other"  # a pair key always contains "|", so it cannot collide
OTHER_LABEL: Final = "Other models"
NO_MODEL: Final = "model not recorded"
PROVIDER_LABELS: Final = {
    "openrouter": "OpenRouter", "claude_subscription": "Anthropic", "chatgpt_subscription": "OpenAI",
    "ollama": "Ollama", "other": "Other",
}
SHORT_PROVIDERS: Final = {"openrouter": "OpenRouter", "claude_subscription": "Anthropic", "chatgpt_subscription": "OpenAI", "ollama": "Ollama", "other": "Other"}
PAIR_SEP: Final = " \u00b7 "  # middle dot: neither a provider word nor a model id (ids use letters, digits and _.:@+-/) contains it
BASIS_LABELS: Final = {"read_write": "Cache read + write", "input_proxy": "Previous input (proxy)"}
STEP_LABELS: Final = {"new_turn": "First call of a turn", "tool_followup": "Tool follow-up call"}
CLASS_LABELS: Final = {
    "initial": "First call seen", "model_changed": "Model changed", "provider_changed": "Provider changed",
    "tools_changed": "Tools changed", "after_compaction": "After compaction", "after_context_reset": "After context reset",
    "after_incomplete": "After an incomplete call", "call_incomplete": "Call not completed", "usage_unknown": "No usage reported",
    "unsupported_provider": "Provider reports no cache figures", "prior_unreported": "Previous call lacked cache figures",
    "current_unreported": "No cache read reported", "prior_empty": "Previous call had nothing cached",
    "model_unknown": "Model id not recognised", "tools_unknown": "Tools could not be compared",
    "not_measured": "Not measured (recorded before retention tracking)",
}
BINS: Final = (("<50%", "0"), ("50-80%", "1"), ("80-95%", "2"), ("95-99%", "3"), ("99-100%", "4"))  # language-neutral axis labels

FUNCTIONS: Final = ("chat_turn", "task_worker")  # each Agent (a chat or a task worker) has its own chain: contexts never mix
FUNCTION_LABELS: Final = {"chat_turn": "Chat replies", "task_worker": "Task workers"}
_CHAT = " AND m.function IN ('chat_turn', 'task_worker')"
_OK = _CHAT + " AND m.outcome = 'ok'"
_COMP = "(m.cache_class = 'comparable' AND m.cached_tokens IS NOT NULL AND m.cache_prior_tokens > 0)"
_LOSS_RATIO = "m.cached_tokens * 100"


def _t(cond: str) -> str:
    return f"total({cond})"


def _tv(cond: str, value: str) -> str:
    return f"total(CASE WHEN {cond} THEN {value} END)"


_RW, _PX = f"{_COMP} AND m.cache_basis = 'read_write'", f"{_COMP} AND m.cache_basis = 'input_proxy'"
_MATCH = "(m.input_tokens IS NOT NULL AND m.cached_tokens IS NOT NULL)"
_CACHE_FIELDS: Final = (
    ("n", "count(*)"), ("in_sum", "total(m.input_tokens)"), ("in_n", "count(m.input_tokens)"),
    ("read_sum", "total(m.cached_tokens)"), ("read_n", "count(m.cached_tokens)"),
    ("write_sum", "total(m.cache_write_tokens)"), ("write_n", "count(m.cache_write_tokens)"),
    ("mi_sum", _tv(_MATCH, "m.input_tokens")), ("mr_sum", _tv(_MATCH, "m.cached_tokens")), ("match_n", _t(_MATCH)),
    ("read_missing", _t("m.cached_tokens IS NULL")),
    ("rw_num", _tv(_RW, "min(m.cached_tokens, m.cache_prior_tokens)")), ("rw_den", _tv(_RW, "m.cache_prior_tokens")), ("rw_n", _t(_RW)),
    ("px_num", _tv(_PX, "min(m.cached_tokens, m.cache_prior_tokens)")), ("px_den", _tv(_PX, "m.cache_prior_tokens")), ("px_n", _t(_PX)),
    ("full", _t(f"{_COMP} AND m.cached_tokens = 0")),
    ("partial", _t(f"{_COMP} AND m.cached_tokens > 0 AND {_LOSS_RATIO} < m.cache_prior_tokens * {PARTIAL_BELOW}")),
    ("bin0", _t(f"{_COMP} AND {_LOSS_RATIO} < m.cache_prior_tokens * 50")),
    ("bin1", _t(f"{_COMP} AND {_LOSS_RATIO} >= m.cache_prior_tokens * 50 AND {_LOSS_RATIO} < m.cache_prior_tokens * 80")),
    ("bin2", _t(f"{_COMP} AND {_LOSS_RATIO} >= m.cache_prior_tokens * 80 AND {_LOSS_RATIO} < m.cache_prior_tokens * 95")),
    ("bin3", _t(f"{_COMP} AND {_LOSS_RATIO} >= m.cache_prior_tokens * 95 AND {_LOSS_RATIO} < m.cache_prior_tokens * 99")),
    ("bin4", _t(f"{_COMP} AND {_LOSS_RATIO} >= m.cache_prior_tokens * 99")),
)
FIELDS: Final = tuple(name for name, _ in _CACHE_FIELDS)
_SELECT = ", ".join(f"{expr} AS {name}" for name, expr in _CACHE_FIELDS)


class Acc:
    """Additive sums of one group of successful chat calls."""

    def __init__(self) -> None:
        for f in FIELDS:
            setattr(self, f, 0)

    def add(self, row: dict) -> None:
        for f in FIELDS:
            setattr(self, f, getattr(self, f) + row[f])

    @property
    def comparable(self) -> int:
        return int(self.rw_n + self.px_n)

    @property
    def reuse(self) -> float | None:
        return ratio(self.mr_sum, self.mi_sum, 100) if self.match_n else None

    @property
    def retention_rw(self) -> float | None:
        return ratio(self.rw_num, self.rw_den, 100) if self.rw_n else None

    @property
    def retention_px(self) -> float | None:
        return ratio(self.px_num, self.px_den, 100) if self.px_n else None

    @property
    def retention(self) -> float | None:
        """One figure for the group; None when it mixes both bases (they are never pooled)."""
        if self.rw_n and self.px_n:
            return None
        return self.retention_rw if self.rw_n else self.retention_px

    @property
    def basis(self) -> str | None:
        parts = [BASIS_LABELS[k] for k, n in (("read_write", self.rw_n), ("input_proxy", self.px_n)) if n]
        return " and ".join(parts) or None


def pair_key(provider: str, model: str | None) -> str:
    return f"{provider}|{model or ''}"


def pair_label(provider: str, model: str | None) -> str:
    """Short provider and the FULL model id, unambiguous: no provider word contains the separator and a model id cannot."""
    return f"{SHORT_PROVIDERS.get(provider, provider.replace('_', ' ').capitalize())}{PAIR_SEP}{model or NO_MODEL}"


def _prov_label(provider: str) -> str:
    return PROVIDER_LABELS.get(provider, provider.replace("_", " ").capitalize())


class Pairs:
    """Every figure of the window, per point and per (provider, model)."""

    def __init__(self, win) -> None:
        self.win = win
        bucket, dep = "CAST((m.at - :origin) / :size AS INTEGER)", "COALESCE(r.deployment_id, 0)"
        base = (" FROM model_calls m LEFT JOIN runs r ON r.run_id = m.run_id WHERE m.at >= :start AND m.at < :end"
                " AND (:user IS NULL OR m.user_id = :user)")
        tok = win.conn.execute(
            f"SELECT {bucket}, {dep}, m.provider, m.model, total(m.input_tokens), count(m.input_tokens), total(m.output_tokens),"
            f" count(m.output_tokens){base} GROUP BY 1, 2, 3, 4", win.params).fetchall()
        self.tokens: dict[tuple, dict[tuple, float | None]] = defaultdict(dict)  # point -> pair -> tokens
        self.totals: dict[tuple, float] = defaultdict(float)  # pair -> tokens
        self.pairs: set[tuple] = set()
        for b, d, prov, model, i_sum, i_n, o_sum, o_n in tok:
            pair = (prov, model)
            self.pairs.add(pair)
            if i_n + o_n:
                self.tokens[(b, d)][pair] = i_sum + o_sum
                self.totals[pair] += i_sum + o_sum
        names = ["b", "d", "prov", "model", *FIELDS]
        cur = win.conn.execute(
            f"SELECT {bucket}, {dep}, m.provider, m.model, {_SELECT}{base}{_OK} GROUP BY 1, 2, 3, 4", win.params)
        self.cache: dict[tuple, dict[tuple, Acc]] = defaultdict(lambda: defaultdict(Acc))  # point -> pair -> Acc
        self.pair_acc: dict[tuple, Acc] = defaultdict(Acc)
        self.total = Acc()
        for values in cur.fetchall():
            row = dict(zip(names, values))
            pair = (row["prov"], row["model"])
            self.pairs.add(pair)
            self.cache[(row["b"], row["d"])][pair].add(row)
            self.pair_acc[pair].add(row)
            self.total.add(row)
        self.order = sorted(self.pairs, key=lambda p: (-self.totals.get(p, 0), pair_label(*p)))
        self.top = self.order[:MAX_PAIRS]
        self.folded = len(self.order) > MAX_PAIRS

    def group(self, pair: tuple) -> str:
        return pair_key(*pair) if pair in self.top else OTHER_KEY

    def series_keys(self, pairs: list[tuple]) -> list[tuple[str, str]]:
        keys = [(pair_key(*p), pair_label(*p)) for p in pairs if p in self.top]
        if any(p not in self.top for p in pairs):
            keys.append((OTHER_KEY, OTHER_LABEL))
        return keys

    def point_acc(self, point: tuple, key: str) -> Acc | None:
        merged, found = Acc(), False
        for pair, acc in self.cache.get(point, {}).items():
            if self.group(pair) == key:
                merged.add({f: getattr(acc, f) for f in FIELDS})
                found = True
        return merged if found else None

    def provider_acc(self, point: tuple, provider: str) -> Acc | None:
        merged, found = Acc(), False
        for pair, acc in self.cache.get(point, {}).items():
            if pair[0] == provider:
                merged.add({f: getattr(acc, f) for f in FIELDS})
                found = True
        return merged if found else None


def tokens_by_pair_chart(win, data: Pairs) -> dict:
    """Input plus output per (provider, model) over time; the same figure as `tokens_provider`, one level finer."""
    pairs = [p for p in data.order if data.totals.get(p)]
    series = []
    for key, label in data.series_keys(pairs):
        def at(point, key=key):
            values = [v for pair, v in data.tokens.get(point, {}).items() if data.group(pair) == key]
            return sum(values) if values else None
        series.append(win.layout.series(key, label, at))
    return make_chart("tokens_provider_model", "Tokens by provider and model", "line", "time", "tokens", series,
                      subtitle="Input plus output; the same model on two providers is two lines"
                               + ("; only the top models by tokens, the rest as Other" if data.folded else ""),
                      empty_reason=None if series else "no call reported token usage", **win.common)


def _pct(value: float | None) -> str | None:
    return None if value is None else format_number(value, "percent")


def _basis_note(acc: Acc) -> str:
    return "" if not (acc.rw_n and acc.px_n) else "; bases differ"


def cache_section(win, data: Pairs, variant: str = "provider") -> dict:
    """KPIs, charts and tables of the cache part of the Tokens section; only the `variant` pair of reuse and retention charts is built."""
    t = data.total
    lay = win.layout
    reuse_why = "no successful call reported both input and cache read tokens"
    ret_why = "no comparable call in this window"
    kpis = [
        _kpi("cache_reuse", "Reuse", t.reuse, "percent", int(t.match_n), reuse_why),
        _kpi("cache_retention", "Retention \u00b7 Anthropic", t.retention_rw, "percent", int(t.rw_n),
             "no comparable call with a cache read and write basis"),
        _kpi("cache_retention_proxy", "Retention \u00b7 OpenAI (est.)", t.retention_px, "percent", int(t.px_n),
             "no comparable call with a previous input basis"),
        _kpi("cache_full_losses", "Full losses", int(t.full) if t.comparable else None, "count", t.comparable, ret_why),
        _kpi("cache_partial_losses", "Partial losses", int(t.partial) if t.comparable else None, "count",
             t.comparable, ret_why),
        _kpi("cache_comparable", "Comparable calls", t.comparable if t.comparable else None, "count", t.comparable, ret_why),
        _kpi("cache_coverage", "Cache coverage", ratio(t.match_n, t.n, 100) if t.n else None, "percent", int(t.n),
             "no successful call in this window"),
        _kpi("cache_write_tokens", "Cache writes", t.write_sum if t.write_n else None, "tokens", int(t.write_n),
             "no provider reported cache write tokens"),
    ]
    pairs = data.order

    # ---- reuse and retention over time, by provider and by pair
    providers = sorted({p[0] for p in data.order}, key=lambda p: (_prov_label(p), p))

    def provider_series(value, only=None):
        out = []
        for prov in providers:
            s = lay.series(prov, _prov_label(prov), lambda k, prov=prov: _value(data.provider_acc(k, prov), value))
            if any(y is not None for _, y in s["points"]):
                out.append(s)
        return out

    def pair_series(value):
        out = []
        for key, label in data.series_keys(pairs):
            s = lay.series(key, label, lambda k, key=key: _value(data.point_acc(k, key), value))
            if any(y is not None for _, y in s["points"]):
                out.append(s)
        return out

    by_model = variant == "model"
    cap = "; only the top models by tokens, the rest as Other" if data.folded else ""

    def line(cid, title, series, why, subtitle):
        return make_chart(cid, title, "line", "time", "percent", series, subtitle=subtitle,
                          empty_reason=None if series else why, **win.common)

    hist = [[label, int(getattr(t, f"bin{i}"))] for label, i in BINS]
    if by_model:
        reuse = line("cache_reuse_model", "Cache reuse by provider and model", pair_series("reuse"), reuse_why,
                     "Includes providers that report no retention figures" + cap)
        retention = line("cache_retention_model", "Estimated cache retention by provider and model", pair_series("retention"), ret_why,
                         "Comparable calls only; points with no comparable call are gaps, never 0" + cap)
    else:
        reuse = line("cache_reuse_provider", "Cache reuse by provider", provider_series("reuse"), reuse_why,
                     "Cache read over input, weighted, successful calls that reported both (chat replies and task workers)")
        retention = line("cache_retention_provider", "Estimated cache retention by provider", provider_series("retention"), ret_why,
                         "Sum of min(read, previous) over sum of previous, comparable calls only; each provider has its own basis")
    charts = [
        reuse,
        retention,
        make_chart("cache_retention_histogram", "Retention of comparable calls", "bar", "category", "count",
                   [{"key": "calls", "label": "Comparable calls", "points": hist}] if t.comparable else [],
                   x_label="Share of the previous cache kept", y_label="Calls", empty_reason=None if t.comparable else ret_why,
                   subtitle="Per call, capped at 100%" + _basis_note(t)),
    ]
    return {"kpis": kpis, "charts": charts, "tables": [_breakdown(data), _by_group(win, "cache_functions", "Prompt cache by function", "Function",
                                                                          "m.function", FUNCTION_LABELS),
                                                       _by_group(win, "cache_steps", "Prompt cache by call position", "Call position",
                                                                 "m.cache_step", STEP_LABELS), _exclusions(win)]}


def _value(acc: Acc | None, which: str) -> float | None:
    if acc is None:
        return None
    return acc.reuse if which == "reuse" else acc.retention


def _breakdown(data: Pairs) -> dict:
    def row(provider: str, model: str, acc: Acc) -> list:
        return [provider, model, int(acc.n), acc.in_sum if acc.in_n else None, acc.read_sum if acc.read_n else None,
                acc.write_sum if acc.write_n else None, _pct(acc.reuse), int(acc.match_n) or None, _pct(acc.retention),
                acc.comparable or None, acc.basis, int(acc.full) if acc.comparable else None,
                int(acc.partial) if acc.comparable else None, int(acc.read_missing)]
    ranked = [p for p in data.order if p in data.pair_acc]
    rows = [row(_prov_label(p[0]), p[1] or NO_MODEL, data.pair_acc[p]) for p in ranked[:MAX_TABLE_ROWS]]
    rest = ranked[MAX_TABLE_ROWS:]
    if rest:
        merged = Acc()
        for p in rest:
            merged.add({f: getattr(data.pair_acc[p], f) for f in FIELDS})
        rows.append(row("All providers", f"{len(rest)} other models", merged))
    return {"id": "cache_breakdown", "title": "Prompt cache by provider and model",
            "columns": ["Provider", "Model", "Calls", "Input tokens", "Cache read tokens", "Cache write tokens", "Reuse",
                        "Reuse calls", "Estimated retention", "Comparable calls", "Retention basis", "Full losses",
                        "Partial losses (provisional)", "Calls without cache read"], "rows": rows}


def _by_group(win, table_id: str, title: str, first: str, column: str, labels: dict) -> dict:
    """The cache figures of successful calls grouped by one closed column (function or call position)."""
    names = ["grp", *FIELDS]
    rows = []
    cur = win.conn.execute(
        f"SELECT {column}, {_SELECT} FROM model_calls m LEFT JOIN runs r ON r.run_id = m.run_id"
        f" WHERE m.at >= :start AND m.at < :end AND (:user IS NULL OR m.user_id = :user){_OK} AND {column} IS NOT NULL GROUP BY {column}",
        win.params)
    found = {row[0]: dict(zip(names, row)) for row in cur.fetchall()}
    for key, label in labels.items():
        if key not in found:
            continue
        acc = Acc()
        acc.add(found[key])
        rows.append([label, int(acc.n), _pct(acc.reuse), int(acc.match_n) or None, _pct(acc.retention), acc.comparable or None, acc.basis,
                     int(acc.full) if acc.comparable else None, int(acc.partial) if acc.comparable else None])
    return {"id": table_id, "title": title,
            "columns": [first, "Calls", "Reuse", "Reuse calls", "Estimated retention", "Comparable calls", "Retention basis",
                        "Full losses", "Partial losses (provisional)"], "rows": rows}


def _exclusions(win) -> dict:
    rows = win.conn.execute(
        "SELECT m.provider, m.model, COALESCE(m.cache_class, 'not_measured') AS cls, count(*) AS n"
        " FROM model_calls m WHERE m.at >= :start AND m.at < :end AND (:user IS NULL OR m.user_id = :user)"
        f"{_CHAT} AND COALESCE(m.cache_class, 'not_measured') != 'comparable' GROUP BY m.provider, m.model, cls"
        f" ORDER BY n DESC, m.provider, m.model, cls LIMIT {MAX_TABLE_ROWS}", win.params).fetchall()
    return {"id": "cache_exclusions", "title": "Calls left out of cache retention",
            "columns": ["Provider", "Model", "Reason", "Calls"],
            "rows": [[_prov_label(p), m or NO_MODEL, CLASS_LABELS.get(c, c), n] for p, m, c, n in rows]}


def empty_cache_chart() -> dict:
    return empty_chart("cache_empty", "Prompt cache", "no data recorded yet", unit="percent")
