"""Overview additions over `turns`: finished turns by channel and the distinct users who had a turn (not presence)."""
from __future__ import annotations

from collections import defaultdict
from typing import Final

from src.observability.buckets import Layout
from src.observability.charts import make_chart
from src.observability.kpis import kpi

CHANNELS: Final = ("web", "telegram", "task", "automation", "dream", "other")
LABELS: Final = {"web": "Web", "telegram": "Telegram", "task": "Task", "automation": "Automation", "dream": "Dream", "other": "Other"}
_FROM = (
    " FROM turns t LEFT JOIN runs r ON r.run_id = t.run_id"
    " WHERE t.at >= :start AND t.at < :end AND (:user IS NULL OR t.user_id = :user)"
)
_BUCKET = "CAST((t.at - :origin) / :size AS INTEGER)"
_DEP = "COALESCE(r.deployment_id, 0)"
NO_TURNS: Final = "no turn recorded in this window"


def turn_section(win) -> tuple[list[dict], list[dict]]:
    """KPIs and charts of the turns of a calls window `win` (same bucket size, origin, user filter and deployment split)."""
    counts: dict[str, dict[tuple[int, int], int]] = defaultdict(dict)
    firsts: dict[tuple[int, int], float] = {}
    for b, dep, channel, n, first in win.conn.execute(
        f"SELECT {_BUCKET}, {_DEP}, t.channel, count(*), min(t.at){_FROM} GROUP BY 1, 2, 3", win.params,
    ):
        counts[channel][(b, dep)] = n
        firsts[(b, dep)] = min(first, firsts.get((b, dep), first))
    total = sum(sum(per.values()) for per in counts.values())
    users = win.conn.execute(f"SELECT count(DISTINCT t.user_id){_FROM}", win.params).fetchone()[0]
    kpis = [
        kpi("turns", "Turns", total or None, "count", total, NO_TURNS),
        kpi("turn_users", "Users with a turn", users or None, "count", total, NO_TURNS),
    ]
    layout = Layout(firsts, win.origin, win.size, win.start, win.end)
    order = [c for c in CHANNELS if c in counts] + sorted(set(counts) - set(CHANNELS))
    series = [layout.series(c, LABELS.get(c, c.capitalize()), lambda k, c=c: counts[c].get(k, 0)) for c in order]
    chart = make_chart(
        "turns_by_channel", "Turns by channel", win.stacked, "time", "count", series, stack="absolute",
        subtitle="Finished turns; users counted when they had a turn, not when they were present",
        empty_reason=None if series else NO_TURNS, **win.common)
    return kpis, [chart]
